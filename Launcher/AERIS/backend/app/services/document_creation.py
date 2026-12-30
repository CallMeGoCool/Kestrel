"""Deterministic document creation service."""
from __future__ import annotations

import csv
import html
import io
import json
import math
import os
import re
import uuid
from pathlib import Path
from typing import Any

from app.database import DATA_ROOT, connect

MAX_BLOCKS = 250
MAX_TEXT_CHARS = 150000
SUPPORTED_FORMATS = {"json", "md", "txt", "html", "csv", "docx", "xlsx", "pdf"}

class DocumentCreationError(ValueError):
    pass

def _validate_style(value: Any, *, block_index: int | None = None) -> dict[str, Any]:
    if value is None:
        value = {}
    if not isinstance(value, dict):
        raise DocumentCreationError("Document styles must be objects.")
    style: dict[str, Any] = {}
    font_family = value.get("font_family")
    if font_family is not None:
        if not isinstance(font_family, str) or not re.fullmatch(r"[A-Za-z0-9 _-]{1,80}", font_family.strip()):
            raise DocumentCreationError("Font family must be a short system font name.")
        style["font_family"] = font_family.strip()
    font_size = value.get("font_size")
    if font_size is not None:
        if not isinstance(font_size, (int, float)) or isinstance(font_size, bool) or not 7 <= font_size <= 48:
            raise DocumentCreationError("Font size must be between 7 and 48 points.")
        style["font_size"] = float(font_size)
    for key in ("color", "accent_color", "background_color"):
        color = value.get(key)
        if color is not None:
            if not isinstance(color, str) or not re.fullmatch(r"#[0-9A-Fa-f]{6}", color):
                raise DocumentCreationError(f"{key} must be a six-digit hexadecimal colour.")
            style[key] = color.upper()
    for key in ("bold", "italic"):
        if key in value:
            if not isinstance(value[key], bool):
                raise DocumentCreationError(f"{key} must be a boolean.")
            style[key] = value[key]
    alignment = value.get("alignment")
    if alignment is not None:
        if alignment not in {"left", "center", "right", "justify"}:
            raise DocumentCreationError("Text alignment must be left, center, right or justify.")
        style["alignment"] = alignment
    page_size = value.get("page_size")
    if page_size is not None:
        if page_size not in {"A4", "Letter"}:
            raise DocumentCreationError("Page size must be A4 or Letter.")
        style["page_size"] = page_size
    orientation = value.get("orientation")
    if orientation is not None:
        if orientation not in {"portrait", "landscape"}:
            raise DocumentCreationError("Page orientation must be portrait or landscape.")
        style["orientation"] = orientation
    margins = value.get("margins")
    if margins is not None:
        if not isinstance(margins, dict):
            raise DocumentCreationError("Page margins must be an object.")
        clean_margins = {}
        for side in ("top", "right", "bottom", "left"):
            number = margins.get(side, 18)
            if not isinstance(number, (int, float)) or isinstance(number, bool) or not 5 <= number <= 50:
                raise DocumentCreationError("Page margins must be between 5 and 50 millimetres.")
            clean_margins[side] = float(number)
        style["margins"] = clean_margins
    return style


def validate_blueprint(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict) or value.get("version") != 1:
        raise DocumentCreationError("A version 1 document blueprint is required.")
    title = value.get("title", "Untitled document")
    if not isinstance(title, str) or not title.strip() or len(title) > 200:
        raise DocumentCreationError("The document title must contain 1-200 characters.")
    blocks = value.get("blocks")
    if not isinstance(blocks, list) or not blocks or len(blocks) > MAX_BLOCKS:
        raise DocumentCreationError("A document must contain 1-250 blocks.")
    clean = []
    total = 0
    for index, block in enumerate(blocks, 1):
        if not isinstance(block, dict):
            raise DocumentCreationError(f"Block {index} must be an object.")
        kind = block.get("type")
        block_style = _validate_style(block.get("style"), block_index=index)
        if kind in {"paragraph", "heading", "quote", "code"}:
            text = block.get("text", "")
            if not isinstance(text, str):
                raise DocumentCreationError(f"Block {index} text must be a string.")
            item = {"type": kind, "text": text}
            if kind == "heading":
                level = block.get("level", 1)
                if level not in (1, 2, 3, 4, 5, 6):
                    raise DocumentCreationError(f"Block {index} has invalid heading level.")
                item["level"] = level
            if block_style:
                item["style"] = block_style
            clean.append(item)
            total += len(text)
        elif kind == "list":
            items = block.get("items")
            if not isinstance(items, list) or not items or len(items) > 500 or any(not isinstance(x, str) for x in items):
                raise DocumentCreationError(f"Block {index} has invalid list items.")
            item = {"type": "list", "ordered": bool(block.get("ordered", False)), "items": items}
            if block_style:
                item["style"] = block_style
            clean.append(item)
            total += sum(len(x) for x in items)
        elif kind == "table":
            headers, rows = block.get("headers"), block.get("rows")
            if not isinstance(headers, list) or not headers or len(headers) > 30 or any(not isinstance(x, str) for x in headers):
                raise DocumentCreationError(f"Block {index} has invalid table headers.")
            if not isinstance(rows, list) or len(rows) > 1000 or any(not isinstance(row, list) or len(row) != len(headers) or any(not isinstance(x, str) for x in row) for row in rows):
                raise DocumentCreationError(f"Block {index} has invalid table rows.")
            item = {"type": "table", "headers": headers, "rows": rows}
            if block_style:
                item["style"] = block_style
            clean.append(item)
            total += sum(map(len, headers)) + sum(len(x) for row in rows for x in row)
        elif kind == "chart":
            chart_type = block.get("chart_type", "bar")
            categories, series = block.get("categories"), block.get("series")
            if chart_type not in {"bar", "line", "pie"}:
                raise DocumentCreationError(f"Block {index} has an unsupported chart type.")
            if not isinstance(categories, list) or not categories or len(categories) > 50 or any(not isinstance(x, str) for x in categories):
                raise DocumentCreationError(f"Block {index} chart categories are invalid.")
            if not isinstance(series, list) or not series or len(series) > 8:
                raise DocumentCreationError(f"Block {index} chart series are invalid.")
            if chart_type == "pie" and len(series) != 1:
                raise DocumentCreationError("Pie charts support exactly one data series.")
            normalized_series = []
            for entry in series:
                if not isinstance(entry, dict) or not isinstance(entry.get("name"), str):
                    raise DocumentCreationError(f"Block {index} chart series are invalid.")
                values = entry.get("values")
                if not isinstance(values, list) or len(values) != len(categories) or any(not isinstance(v, (int, float)) or isinstance(v, bool) or not math.isfinite(float(v)) for v in values):
                    raise DocumentCreationError(f"Block {index} chart values must be finite numbers matching the categories.")
                if chart_type == "pie" and any(float(v) < 0 for v in values):
                    raise DocumentCreationError("Pie chart values cannot be negative.")
                normalized_series.append({"name": entry["name"][:100], "values": values})
            if chart_type == "pie" and sum(float(v) for v in normalized_series[0]["values"]) <= 0:
                raise DocumentCreationError("A pie chart requires a positive total.")
            item = {"type": "chart", "chart_type": chart_type, "title": str(block.get("title", ""))[:200], "categories": categories, "series": normalized_series}
            if block_style:
                item["style"] = block_style
            clean.append(item)
            total += sum(map(len, categories)) + sum(len(s["name"]) for s in normalized_series)
        elif kind in {"divider", "page_break"}:
            item = {"type": kind}
            if block_style:
                item["style"] = block_style
            clean.append(item)
        else:
            raise DocumentCreationError(f"Block {index} uses unsupported type {kind!r}.")
    if total > MAX_TEXT_CHARS:
        raise DocumentCreationError("Document content exceeds the 150,000-character limit.")
    metadata = value.get("metadata", {})
    if not isinstance(metadata, dict):
        raise DocumentCreationError("Document metadata must be an object.")
    style = _validate_style(value.get("style"))
    style.setdefault("font_family", "Arial")
    style.setdefault("font_size", 11.0)
    style.setdefault("color", "#20242B")
    style.setdefault("accent_color", "#3B63C4")
    style.setdefault("page_size", "A4")
    style.setdefault("orientation", "portrait")
    style.setdefault("margins", {"top": 18.0, "right": 18.0, "bottom": 18.0, "left": 18.0})
    return {"version": 1, "title": title.strip(), "metadata": metadata, "style": style, "blocks": clean}

def _chart_table_rows(block: dict[str, Any]) -> tuple[list[str], list[list[str]]]:
    headers = ["Category"] + [item["name"] for item in block["series"]]
    rows = [
        [category] + [str(item["values"][index]) for item in block["series"]]
        for index, category in enumerate(block["categories"])
    ]
    return headers, rows


def _inline_style(style: dict[str, Any]) -> str:
    rules = []
    if style.get("font_family"):
        rules.append("font-family:" + style["font_family"])
    if style.get("font_size"):
        rules.append("font-size:" + str(style["font_size"]) + "pt")
    if style.get("color"):
        rules.append("color:" + style["color"])
    if style.get("background_color"):
        rules.append("background-color:" + style["background_color"])
    if style.get("bold"):
        rules.append("font-weight:700")
    if style.get("italic"):
        rules.append("font-style:italic")
    if style.get("alignment"):
        rules.append("text-align:" + style["alignment"])
    return ";".join(rules)


def _pdf_font_name(family: str, *, bold: bool = False, italic: bool = False) -> str:
    """Resolve a safe system font to an embedded PDF font, with built-in fallbacks."""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    key = family.strip().lower()
    windows_fonts = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    variants = {
        "arial": ("arial.ttf", "arialbd.ttf", "ariali.ttf", "arialbi.ttf"),
        "calibri": ("calibri.ttf", "calibrib.ttf", "calibrii.ttf", "calibriz.ttf"),
        "segoe ui": ("segoeui.ttf", "segoeuib.ttf", "segoeuii.ttf", "segoeuiz.ttf"),
        "times new roman": ("times.ttf", "timesbd.ttf", "timesi.ttf", "timesbi.ttf"),
        "courier new": ("cour.ttf", "courbd.ttf", "couri.ttf", "courbi.ttf"),
    }
    linux_variants = {
        "arial": ("LiberationSans-Regular.ttf", "LiberationSans-Bold.ttf", "LiberationSans-Italic.ttf", "LiberationSans-BoldItalic.ttf"),
        "calibri": ("Carlito-Regular.ttf", "Carlito-Bold.ttf", "Carlito-Italic.ttf", "Carlito-BoldItalic.ttf"),
        "segoe ui": ("DejaVuSans.ttf", "DejaVuSans-Bold.ttf", "DejaVuSans-Oblique.ttf", "DejaVuSans-BoldOblique.ttf"),
        "times new roman": ("LiberationSerif-Regular.ttf", "LiberationSerif-Bold.ttf", "LiberationSerif-Italic.ttf", "LiberationSerif-BoldItalic.ttf"),
        "courier new": ("LiberationMono-Regular.ttf", "LiberationMono-Bold.ttf", "LiberationMono-Italic.ttf", "LiberationMono-BoldItalic.ttf"),
    }
    win_names = variants.get(key)
    linux_names = linux_variants.get(key, linux_variants["arial"])
    candidates = []
    if win_names:
        candidates.append(tuple(windows_fonts / name for name in win_names))
    candidates.append(tuple(Path("/usr/share/fonts/truetype/liberation2") / name for name in linux_names))
    candidates.append(tuple(Path("/usr/share/fonts/truetype/dejavu") / name for name in linux_variants["segoe ui"]))
    for paths in candidates:
        regular, bold_path, italic_path, bold_italic_path = paths
        if not regular.is_file():
            continue
        base_name = "AerisPDF" + re.sub(r"[^A-Za-z0-9]", "", family)[:32]
        registered = set(pdfmetrics.getRegisteredFontNames())
        try:
            font_paths = {
                "normal": regular,
                "bold": bold_path if bold_path.is_file() else regular,
                "italic": italic_path if italic_path.is_file() else regular,
                "boldItalic": bold_italic_path if bold_italic_path.is_file() else (bold_path if bold_path.is_file() else regular),
            }
            for variant, font_path in font_paths.items():
                font_name = base_name + variant
                if font_name not in registered:
                    pdfmetrics.registerFont(TTFont(font_name, str(font_path)))
            pdfmetrics.registerFontFamily(
                base_name,
                normal=base_name + "normal",
                bold=base_name + "bold",
                italic=base_name + "italic",
                boldItalic=base_name + "boldItalic",
            )
            variant = "boldItalic" if bold and italic else "bold" if bold else "italic" if italic else "normal"
            return base_name + variant
        except Exception:
            continue

    base = family if family in {"Helvetica", "Times-Roman", "Courier"} else "Helvetica"
    if base == "Times-Roman":
        return "Times-BoldItalic" if bold and italic else "Times-Bold" if bold else "Times-Italic" if italic else "Times-Roman"
    suffix = "-BoldOblique" if bold and italic else "-Bold" if bold else "-Oblique" if italic else ""
    return base + suffix


def render_blueprint(value: dict[str, Any], output_format: str) -> tuple[bytes, str, str]:
    doc = validate_blueprint(value)
    fmt = output_format.lower().lstrip(".")
    if fmt not in SUPPORTED_FORMATS:
        raise DocumentCreationError("Unsupported output format.")
    style = doc["style"]

    if fmt == "json":
        return (json.dumps(doc, ensure_ascii=False, indent=2) + "\\n").encode("utf-8"), "application/json; charset=utf-8", ".json"

    if fmt == "md":
        out = [f"# {doc['title']}", ""]
        for block in doc["blocks"]:
            kind = block["type"]
            if kind == "heading":
                out += ["#" * block["level"] + " " + block["text"], ""]
            elif kind in {"paragraph", "quote", "code"}:
                out += [block["text"], ""]
            elif kind == "list":
                out += [f"{i}. {item}" if block["ordered"] else f"- {item}" for i, item in enumerate(block["items"], 1)] + [""]
            elif kind == "table":
                out += ["| " + " | ".join(block["headers"]) + " |", "| " + " | ".join("---" for _ in block["headers"]) + " |"]
                out += ["| " + " | ".join(row) + " |" for row in block["rows"]] + [""]
            elif kind == "chart":
                headers, rows = _chart_table_rows(block)
                out += [f"**{block['title'] or 'Chart data'}**", "", "| " + " | ".join(headers) + " |", "| " + " | ".join("---" for _ in headers) + " |"]
                out += ["| " + " | ".join(row) + " |" for row in rows] + [""]
            elif kind == "divider":
                out += ["---", ""]
            elif kind == "page_break":
                out += ["<!-- page break -->", ""]
        return ("\n".join(out).rstrip() + "\n").encode("utf-8"), "text/markdown; charset=utf-8", ".md"

    if fmt == "txt":
        out = [doc["title"], "=" * len(doc["title"]), ""]
        for block in doc["blocks"]:
            kind = block["type"]
            if kind in {"paragraph", "heading", "quote", "code"}:
                out += [block["text"], ""]
            elif kind == "list":
                out += ["- " + x for x in block["items"]] + [""]
            elif kind == "table":
                out += [" | ".join(block["headers"])] + [" | ".join(row) for row in block["rows"]] + [""]
            elif kind == "chart":
                headers, rows = _chart_table_rows(block)
                out += [block["title"] or "Chart data", " | ".join(headers)] + [" | ".join(row) for row in rows] + [""]
            else:
                out += ["-" * 40, ""]
        return ("\n".join(out).rstrip() + "\n").encode("utf-8"), "text/plain; charset=utf-8", ".txt"

    if fmt == "html":
        font_family = html.escape(style["font_family"], quote=True)
        css = (
            "body{font-family:" + font_family + ";font-size:" + str(style["font_size"]) + "pt;color:" + style["color"] + ";"
            "max-width:900px;margin:40px auto;padding:0 24px;line-height:1.6}"
            "h1,h2,h3{color:" + style["accent_color"] + "}"
            "table{border-collapse:collapse;width:100%;margin:1em 0}"
            "th,td{border:1px solid #CCD2DA;padding:8px;text-align:left}"
            "th{background:" + style["accent_color"] + ";color:white}"
            "blockquote{border-left:3px solid " + style["accent_color"] + ";padding-left:1em}"
            "pre{white-space:pre-wrap;background:#F4F5F7;padding:1em;border-radius:8px}"
            ".page-break{break-before:page}"
        )
        out = ["<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width,initial-scale=1\"><title>" + html.escape(doc["title"]) + "</title><style>" + css + "</style></head><body><h1>" + html.escape(doc["title"]) + "</h1>"]
        for block in doc["blocks"]:
            kind = block["type"]
            inline = _inline_style(block.get("style", {}))
            attr = ' style="' + html.escape(inline, quote=True) + '"' if inline else ""
            if kind == "heading":
                out.append(f"<h{block['level']}{attr}>" + html.escape(block["text"]) + f"</h{block['level']}>")
            elif kind == "paragraph":
                out.append("<p" + attr + ">" + html.escape(block["text"]).replace("\n", "<br>") + "</p>")
            elif kind == "quote":
                out.append("<blockquote" + attr + ">" + html.escape(block["text"]).replace("\n", "<br>") + "</blockquote>")
            elif kind == "code":
                out.append("<pre" + attr + "><code>" + html.escape(block["text"]) + "</code></pre>")
            elif kind == "list":
                tag = "ol" if block["ordered"] else "ul"
                out.append("<" + tag + attr + ">" + "".join("<li>" + html.escape(x) + "</li>" for x in block["items"]) + "</" + tag + ">")
            elif kind == "table":
                out.append("<table><thead><tr>" + "".join("<th>" + html.escape(x) + "</th>" for x in block["headers"]) + "</tr></thead><tbody>")
                out += ["<tr>" + "".join("<td>" + html.escape(x) + "</td>" for x in row) + "</tr>" for row in block["rows"]]
                out.append("</tbody></table>")
            elif kind == "chart":
                from app.services.chart_rendering import render_chart_png
                import base64
                png = render_chart_png(block, style["accent_color"])
                encoded = base64.b64encode(png).decode("ascii")
                out.append("<figure><img alt=\"" + html.escape(block["title"] or "Chart", quote=True) + "\" style=\"max-width:100%;height:auto\" src=\"data:image/png;base64," + encoded + "\"><figcaption>" + html.escape(block["title"] or "Chart") + "</figcaption></figure>")
            elif kind == "divider":
                out.append("<hr>")
            elif kind == "page_break":
                out.append('<div class="page-break"></div>')
        return ("\n".join(out + ["</body></html>"])).encode("utf-8"), "text/html; charset=utf-8", ".html"

    if fmt == "csv":
        tables = [b for b in doc["blocks"] if b["type"] == "table"]
        if len(tables) != 1 or any(b["type"] not in {"table", "heading"} for b in doc["blocks"]):
            raise DocumentCreationError("CSV export requires exactly one table and optional headings.")
        stream = io.StringIO()
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(tables[0]["headers"])
        writer.writerows(tables[0]["rows"])
        return stream.getvalue().encode("utf-8-sig"), "text/csv; charset=utf-8", ".csv"

    if fmt == "docx":
        try:
            from docx import Document
            from docx.shared import Inches, Pt, RGBColor
        except ImportError as exc:
            raise DocumentCreationError("DOCX export requires python-docx; install requirements-file-creation.txt.") from exc
        document = Document()
        section = document.sections[0]
        section.top_margin = Inches(style["margins"]["top"] / 25.4)
        section.right_margin = Inches(style["margins"]["right"] / 25.4)
        section.bottom_margin = Inches(style["margins"]["bottom"] / 25.4)
        section.left_margin = Inches(style["margins"]["left"] / 25.4)
        if style["orientation"] == "landscape":
            from docx.enum.section import WD_ORIENT
            section.orientation = WD_ORIENT.LANDSCAPE
            section.page_width, section.page_height = section.page_height, section.page_width
        normal = document.styles["Normal"]
        normal.font.name = style["font_family"]
        normal.font.size = Pt(style["font_size"])
        normal.font.color.rgb = RGBColor.from_string(style["color"].lstrip("#"))

        def apply_docx_style(paragraph, block_style):
            merged = {**style, **block_style}
            from docx.enum.text import WD_ALIGN_PARAGRAPH
            alignment = {"left": WD_ALIGN_PARAGRAPH.LEFT, "center": WD_ALIGN_PARAGRAPH.CENTER, "right": WD_ALIGN_PARAGRAPH.RIGHT, "justify": WD_ALIGN_PARAGRAPH.JUSTIFY}
            if merged.get("alignment"):
                paragraph.alignment = alignment[merged["alignment"]]
            for run in paragraph.runs:
                run.font.name = merged.get("font_family", style["font_family"])
                run.font.size = Pt(merged.get("font_size", style["font_size"]))
                run.font.color.rgb = RGBColor.from_string(merged.get("color", style["color"]).lstrip("#"))
                if "bold" in merged:
                    run.bold = merged["bold"]
                if "italic" in merged:
                    run.italic = merged["italic"]

        title_paragraph = document.add_heading(doc["title"], 0)
        apply_docx_style(title_paragraph, {})
        for block in doc["blocks"]:
            kind = block["type"]
            block_style = block.get("style", {})
            if kind == "heading":
                paragraph = document.add_heading(block["text"], level=block["level"])
                apply_docx_style(paragraph, block_style)
            elif kind == "paragraph":
                paragraph = document.add_paragraph(block["text"])
                apply_docx_style(paragraph, block_style)
            elif kind == "quote":
                paragraph = document.add_paragraph(block["text"], style="Quote")
                apply_docx_style(paragraph, block_style)
            elif kind == "code":
                paragraph = document.add_paragraph()
                run = paragraph.add_run(block["text"])
                run.font.name = "Consolas"
                run.font.size = Pt(block_style.get("font_size", 9))
                apply_docx_style(paragraph, {**block_style, "font_family": block_style.get("font_family", "Consolas"), "font_size": block_style.get("font_size", 9)})
            elif kind == "list":
                for item in block["items"]:
                    paragraph = document.add_paragraph(item, style="List Number" if block["ordered"] else "List Bullet")
                    apply_docx_style(paragraph, block_style)
            elif kind == "table":
                table = document.add_table(rows=1, cols=len(block["headers"]))
                table.style = "Light Shading Accent 1"
                for cell, text in zip(table.rows[0].cells, block["headers"]):
                    cell.text = text
                for row in block["rows"]:
                    cells = table.add_row().cells
                    for cell, text in zip(cells, row):
                        cell.text = text
                for row in table.rows:
                    for cell in row.cells:
                        for paragraph in cell.paragraphs:
                            apply_docx_style(paragraph, block_style)
            elif kind == "chart":
                from app.services.chart_rendering import render_chart_png
                paragraph = document.add_paragraph(block["title"] or "Chart")
                apply_docx_style(paragraph, block_style)
                document.add_picture(io.BytesIO(render_chart_png(block, style["accent_color"])), width=Inches(6.0))
            elif kind == "divider":
                document.add_paragraph("─" * 40)
            elif kind == "page_break":
                document.add_page_break()
        buffer = io.BytesIO()
        document.save(buffer)
        return buffer.getvalue(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document", ".docx"

    if fmt == "xlsx":
        try:
            from openpyxl import Workbook
            from openpyxl.styles import Font, PatternFill
            from openpyxl.chart import BarChart, LineChart, PieChart, Reference
        except ImportError as exc:
            raise DocumentCreationError("XLSX export requires openpyxl; install requirements-file-creation.txt.") from exc
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "Document"
        sheet.append([doc["title"]])
        sheet["A1"].font = Font(name=style["font_family"], bold=True, size=16, color=style["accent_color"].lstrip("#"))
        for block in doc["blocks"]:
            kind = block["type"]
            if kind == "table":
                sheet.append([])
                sheet.append(block["headers"])
                for cell in sheet[sheet.max_row]:
                    cell.font = Font(name=style["font_family"], bold=True, color="FFFFFF")
                    cell.fill = PatternFill("solid", fgColor=style["accent_color"].lstrip("#"))
                for row in block["rows"]:
                    sheet.append(row)
            elif kind == "chart":
                sheet.append([])
                start_row = sheet.max_row + 1
                headers, rows = _chart_table_rows(block)
                sheet.append(headers)
                for row in rows:
                    sheet.append([row[0]] + [float(value) for value in row[1:]])
                if block["chart_type"] == "bar":
                    chart = BarChart()
                    chart.type = "col"
                elif block["chart_type"] == "line":
                    chart = LineChart()
                else:
                    chart = PieChart()
                data = Reference(sheet, min_col=2, max_col=len(headers), min_row=start_row, max_row=start_row + len(rows))
                cats = Reference(sheet, min_col=1, min_row=start_row + 1, max_row=start_row + len(rows))
                chart.add_data(data, titles_from_data=True)
                chart.set_categories(cats)
                chart.title = block["title"] or "Chart"
                chart.height = 8
                chart.width = 16
                sheet.add_chart(chart, "A" + str(sheet.max_row + 2))
            elif kind in {"paragraph", "heading", "quote", "code"}:
                sheet.append([block["text"]])
            elif kind == "list":
                for item in block["items"]:
                    sheet.append([item])
            elif kind in {"divider", "page_break"}:
                sheet.append([])
        for column in sheet.columns:
            letter = column[0].column_letter
            width = min(60, max(12, max(len(str(c.value or "")) for c in column) + 2))
            sheet.column_dimensions[letter].width = width
        buffer = io.BytesIO()
        workbook.save(buffer)
        return buffer.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", ".xlsx"

    if fmt == "pdf":
        try:
            from reportlab.lib import colors
            from reportlab.lib.pagesizes import A4, letter, landscape
            from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
            from reportlab.lib.units import mm
            from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak, Preformatted, Image, HRFlowable
        except ImportError as exc:
            raise DocumentCreationError("PDF export requires reportlab; install requirements-file-creation.txt.") from exc
        page = A4 if style["page_size"] == "A4" else letter
        if style["orientation"] == "landscape":
            page = landscape(page)
        buffer = io.BytesIO()
        pdf = SimpleDocTemplate(buffer, pagesize=page, rightMargin=style["margins"]["right"] * mm, leftMargin=style["margins"]["left"] * mm, topMargin=style["margins"]["top"] * mm, bottomMargin=style["margins"]["bottom"] * mm)
        styles = getSampleStyleSheet()
        styles.add(ParagraphStyle(name="AerisCode", parent=styles["Code"], fontName="Courier", fontSize=8, leading=10))
        styles.add(ParagraphStyle(name="AerisQuote", parent=styles["BodyText"], leftIndent=12, textColor=colors.HexColor("#475467")))
        pdf_font = _pdf_font_name(style["font_family"])
        styles["BodyText"].fontName = pdf_font
        styles["BodyText"].fontSize = style["font_size"]
        styles["BodyText"].leading = style["font_size"] * 1.45
        styles["BodyText"].textColor = colors.HexColor(style["color"])
        styles["Title"].fontName = _pdf_font_name(style["font_family"], bold=True)
        styles["Title"].textColor = colors.HexColor(style["accent_color"])
        styles["Heading1"].fontName = _pdf_font_name(style["font_family"], bold=True)
        styles["Heading1"].textColor = colors.HexColor(style["accent_color"])
        styles["Heading2"].textColor = colors.HexColor(style["accent_color"])
        styles["Heading3"].textColor = colors.HexColor(style["accent_color"])
        story = [Paragraph(html.escape(doc["title"]), styles["Title"]), Spacer(1, 8)]
        for block in doc["blocks"]:
            kind = block["type"]
            block_style = block.get("style", {})
            paragraph_style = ParagraphStyle(
                name="AerisBlock" + str(len(story)),
                parent=styles["BodyText"],
                fontSize=block_style.get("font_size", style["font_size"]),
                textColor=colors.HexColor(block_style.get("color", style["color"])),
                alignment={"left": 0, "center": 1, "right": 2, "justify": 4}.get(block_style.get("alignment", "left"), 0),
                fontName=_pdf_font_name(block_style.get("font_family", style["font_family"]), bold=bool(block_style.get("bold")), italic=bool(block_style.get("italic"))),
            )
            if kind == "heading":
                story.append(Paragraph(html.escape(block["text"]), styles["Heading" + str(min(block["level"], 3))]))
            elif kind == "paragraph":
                story.append(Paragraph(html.escape(block["text"]).replace("\n", "<br/>"), paragraph_style))
            elif kind == "quote":
                story.append(Paragraph(html.escape(block["text"]).replace("\n", "<br/>"), styles["AerisQuote"]))
            elif kind == "code":
                story.append(Preformatted(block["text"], styles["AerisCode"]))
            elif kind == "list":
                story.extend(Paragraph(("&#8226; " if not block["ordered"] else str(i) + ". ") + html.escape(item), paragraph_style) for i, item in enumerate(block["items"], 1))
            elif kind == "table":
                headers = block["headers"]
                rows = block["rows"]
                data = [[Paragraph(html.escape(x), styles["BodyText"]) for x in headers]]
                data += [[Paragraph(html.escape(x), styles["BodyText"]) for x in row] for row in rows]
                table = Table(data, repeatRows=1)
                table.setStyle(TableStyle([("BACKGROUND", (0,0), (-1,0), colors.HexColor(style["accent_color"])), ("TEXTCOLOR", (0,0), (-1,0), colors.white), ("GRID", (0,0), (-1,-1), .4, colors.HexColor("#D0D5DD")), ("VALIGN", (0,0), (-1,-1), "TOP"), ("PADDING", (0,0), (-1,-1), 6)]))
                story += [table, Spacer(1, 8)]
            elif kind == "chart":
                from app.services.chart_rendering import render_chart_png
                if block["title"]:
                    story.append(Paragraph(html.escape(block["title"]), styles["Heading3"]))
                story.append(Image(io.BytesIO(render_chart_png(block, style["accent_color"])), width=165*mm, height=92.8*mm))
                story.append(Spacer(1, 8))
            elif kind == "divider":
                story.append(HRFlowable(width="100%", thickness=0.7, color=colors.HexColor("#98A2B3")))
            elif kind == "page_break":
                story.append(PageBreak())
        pdf.build(story)
        return buffer.getvalue(), "application/pdf", ".pdf"
    raise DocumentCreationError("Unsupported output format.")

def _public_record(row) -> dict[str, Any]:
    result = dict(row)
    result.pop("storage_path", None)
    result["metadata"] = json.loads(result.pop("metadata_json", "{}"))
    return result

def save_generated_document(conversation_id: str, blueprint: dict[str, Any], output_format: str) -> dict[str, Any]:
    doc = validate_blueprint(blueprint)
    content, mime_type, suffix = render_blueprint(doc, output_format)
    stem = re.sub(r"[^A-Za-z0-9._-]+", "-", doc["title"]).strip("-.")[:100] or "document"
    file_id = str(uuid.uuid4())
    root = (DATA_ROOT / "files" / "generated").resolve()
    root.mkdir(parents=True, exist_ok=True)
    target = (root / (file_id + suffix)).resolve()
    if root not in target.parents: raise DocumentCreationError("Invalid generated-file destination.")
    target.write_bytes(content)
    try:
        with connect() as conn:
            conn.execute("INSERT INTO media (id, conversation_id, message_id, kind, storage_path, mime_type, original_name, size_bytes, metadata_json) VALUES (?, ?, NULL, 'generated', ?, ?, ?, ?, ?)", (file_id, conversation_id, str(target), mime_type, stem + suffix, len(content), json.dumps({"format": output_format.lower().lstrip("."), "blueprint": doc}, ensure_ascii=False)))
            row = conn.execute("SELECT * FROM media WHERE id = ?", (file_id,)).fetchone()
    except Exception:
        target.unlink(missing_ok=True)
        raise
    return _public_record(row)

def list_generated_documents(conversation_id: str) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute("SELECT * FROM media WHERE conversation_id = ? AND kind = 'generated' ORDER BY created_at DESC, rowid DESC", (conversation_id,)).fetchall()
    records = [_public_record(row) for row in rows]
    for record in records:
        record.get("metadata", {}).pop("blueprint", None)
    return records

def get_generated_document(conversation_id: str, file_id: str) -> dict[str, Any] | None:
    with connect() as conn:
        row = conn.execute("SELECT * FROM media WHERE id = ? AND conversation_id = ? AND kind = 'generated'", (file_id, conversation_id)).fetchone()
    return dict(row) if row else None

def rename_generated_document(conversation_id: str, file_id: str, name: str) -> dict[str, Any]:
    item = get_generated_document(conversation_id, file_id)
    if item is None: raise DocumentCreationError("Generated document not found.")
    suffix = Path(item["original_name"]).suffix
    stem = re.sub(r"[^A-Za-z0-9._ -]+", "", Path(name).stem).strip(" .")[:100]
    if not stem: raise DocumentCreationError("A valid document name is required.")
    if Path(name).suffix and Path(name).suffix.lower() != suffix.lower(): raise DocumentCreationError("A rename cannot change the generated document format.")
    with connect() as conn:
        conn.execute("UPDATE media SET original_name = ? WHERE id = ? AND conversation_id = ? AND kind = 'generated'", (stem + suffix, file_id, conversation_id))
        row = conn.execute("SELECT * FROM media WHERE id = ?", (file_id,)).fetchone()
    return _public_record(row)

def delete_generated_document(conversation_id: str, file_id: str) -> bool:
    item = get_generated_document(conversation_id, file_id)
    if item is None: return False
    path = Path(item["storage_path"]).resolve()
    root = (DATA_ROOT / "files" / "generated").resolve()
    if root not in path.parents: raise DocumentCreationError("Refusing to delete a file outside generated-file storage.")
    with connect() as conn:
        conn.execute("DELETE FROM media WHERE id = ? AND conversation_id = ? AND kind = 'generated'", (file_id, conversation_id))
    path.unlink(missing_ok=True)
    return True
