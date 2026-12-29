"""Deterministic document creation service."""
from __future__ import annotations

import csv
import html
import io
import json
import re
import uuid
from pathlib import Path
from typing import Any

from app.database import DATA_ROOT, connect

MAX_BLOCKS = 250
MAX_TEXT_CHARS = 150000
SUPPORTED_FORMATS = {"md", "txt", "html", "csv", "docx", "xlsx", "pdf"}

class DocumentCreationError(ValueError):
    pass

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
            clean.append(item)
            total += len(text)
        elif kind == "list":
            items = block.get("items")
            if not isinstance(items, list) or not items or len(items) > 500 or any(not isinstance(x, str) for x in items):
                raise DocumentCreationError(f"Block {index} has invalid list items.")
            clean.append({"type": "list", "ordered": bool(block.get("ordered", False)), "items": items})
            total += sum(len(x) for x in items)
        elif kind == "table":
            headers, rows = block.get("headers"), block.get("rows")
            if not isinstance(headers, list) or not headers or len(headers) > 30 or any(not isinstance(x, str) for x in headers):
                raise DocumentCreationError(f"Block {index} has invalid table headers.")
            if not isinstance(rows, list) or len(rows) > 1000 or any(not isinstance(row, list) or len(row) != len(headers) or any(not isinstance(x, str) for x in row) for row in rows):
                raise DocumentCreationError(f"Block {index} has invalid table rows.")
            clean.append({"type": "table", "headers": headers, "rows": rows})
            total += sum(map(len, headers)) + sum(len(x) for row in rows for x in row)
        elif kind in {"divider", "page_break"}:
            clean.append({"type": kind})
        else:
            raise DocumentCreationError(f"Block {index} uses unsupported type {kind!r}.")
    if total > MAX_TEXT_CHARS:
        raise DocumentCreationError("Document content exceeds the 150,000-character limit.")
    metadata = value.get("metadata", {})
    if not isinstance(metadata, dict):
        raise DocumentCreationError("Document metadata must be an object.")
    return {"version": 1, "title": title.strip(), "metadata": metadata, "blocks": clean}

def render_blueprint(value: dict[str, Any], output_format: str) -> tuple[bytes, str, str]:
    doc = validate_blueprint(value)
    fmt = output_format.lower().lstrip(".")
    if fmt not in SUPPORTED_FORMATS:
        raise DocumentCreationError("Unsupported output format.")
    if fmt == "md":
        out = [f"# {doc['title']}", ""]
        for block in doc["blocks"]:
            kind = block["type"]
            if kind == "heading": out += ["#" * block["level"] + " " + block["text"], ""]
            elif kind in {"paragraph", "quote", "code"}: out += [block["text"], ""]
            elif kind == "list": out += [f"{i}. {item}" if block["ordered"] else f"- {item}" for i, item in enumerate(block["items"], 1)] + [""]
            elif kind == "table":
                out += ["| " + " | ".join(block["headers"]) + " |", "| " + " | ".join("---" for _ in block["headers"]) + " |"]
                out += ["| " + " | ".join(row) + " |" for row in block["rows"]] + [""]
            elif kind == "divider": out += ["---", ""]
            elif kind == "page_break": out += ["<!-- page break -->", ""]
        return ("\n".join(out).rstrip() + "\n").encode("utf-8"), "text/markdown; charset=utf-8", ".md"
    if fmt == "txt":
        out = [doc["title"], "=" * len(doc["title"]), ""]
        for block in doc["blocks"]:
            if block["type"] in {"paragraph", "heading", "quote", "code"}: out += [block["text"], ""]
            elif block["type"] == "list": out += ["- " + x for x in block["items"]] + [""]
            elif block["type"] == "table": out += [" | ".join(block["headers"])] + [" | ".join(row) for row in block["rows"]] + [""]
            else: out += ["-" * 40, ""]
        return ("\n".join(out).rstrip() + "\n").encode("utf-8"), "text/plain; charset=utf-8", ".txt"
    if fmt == "html":
        out = ["<!doctype html><html><head><meta charset=\"utf-8\"><title>" + html.escape(doc["title"]) + "</title></head><body><h1>" + html.escape(doc["title"]) + "</h1>"]
        for block in doc["blocks"]:
            kind = block["type"]
            if kind == "heading": out.append(f"<h{block['level']}>" + html.escape(block["text"]) + f"</h{block['level']}>")
            elif kind == "paragraph": out.append("<p>" + html.escape(block["text"]) + "</p>")
            elif kind == "quote": out.append("<blockquote>" + html.escape(block["text"]) + "</blockquote>")
            elif kind == "code": out.append("<pre><code>" + html.escape(block["text"]) + "</code></pre>")
            elif kind == "list":
                tag = "ol" if block["ordered"] else "ul"
                out.append("<" + tag + ">" + "".join("<li>" + html.escape(x) + "</li>" for x in block["items"]) + "</" + tag + ">")
            elif kind == "table":
                out.append("<table><thead><tr>" + "".join("<th>" + html.escape(x) + "</th>" for x in block["headers"]) + "</tr></thead><tbody>")
                out += ["<tr>" + "".join("<td>" + html.escape(x) + "</td>" for x in row) + "</tr>" for row in block["rows"]]
                out.append("</tbody></table>")
            elif kind == "divider": out.append("<hr>")
            elif kind == "page_break": out.append("<div style=\"break-before:page\"></div>")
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
            from docx.shared import Pt
        except ImportError as exc:
            raise DocumentCreationError("DOCX export requires python-docx; install requirements-file-creation.txt.") from exc
        document = Document()
        document.add_heading(doc["title"], 0)
        for block in doc["blocks"]:
            kind = block["type"]
            if kind == "heading": document.add_heading(block["text"], level=block["level"])
            elif kind == "paragraph": document.add_paragraph(block["text"])
            elif kind == "quote": document.add_paragraph(block["text"], style="Quote")
            elif kind == "code":
                run = document.add_paragraph().add_run(block["text"])
                run.font.name = "Consolas"
                run.font.size = Pt(9)
            elif kind == "list":
                for item in block["items"]: document.add_paragraph(item, style="List Number" if block["ordered"] else "List Bullet")
            elif kind == "table":
                table = document.add_table(rows=1, cols=len(block["headers"]))
                table.style = "Light Shading Accent 1"
                for cell, text in zip(table.rows[0].cells, block["headers"]): cell.text = text
                for row in block["rows"]:
                    cells = table.add_row().cells
                    for cell, text in zip(cells, row): cell.text = text
            elif kind == "divider": document.add_paragraph("─" * 40)
            elif kind == "page_break": document.add_page_break()
        buffer = io.BytesIO()
        document.save(buffer)
        return buffer.getvalue(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document", ".docx"
    if fmt == "xlsx":
        try:
            from openpyxl import Workbook
            from openpyxl.styles import Font, PatternFill
        except ImportError as exc:
            raise DocumentCreationError("XLSX export requires openpyxl; install requirements-file-creation.txt.") from exc
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "Document"
        sheet.append([doc["title"]])
        sheet["A1"].font = Font(bold=True, size=16)
        for block in doc["blocks"]:
            if block["type"] == "table":
                sheet.append([])
                sheet.append(block["headers"])
                for cell in sheet[sheet.max_row]:
                    cell.font = Font(bold=True, color="FFFFFF")
                    cell.fill = PatternFill("solid", fgColor="344054")
                for row in block["rows"]: sheet.append(row)
            elif block["type"] in {"paragraph", "heading", "quote", "code"}: sheet.append([block["text"]])
            elif block["type"] == "list":
                for item in block["items"]: sheet.append([item])
        for column in sheet.columns:
            letter = column[0].column_letter
            sheet.column_dimensions[letter].width = min(60, max(12, max(len(str(c.value or "")) for c in column) + 2))
        buffer = io.BytesIO()
        workbook.save(buffer)
        return buffer.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", ".xlsx"
    if fmt == "pdf":
        try:
            from reportlab.lib import colors
            from reportlab.lib.pagesizes import A4
            from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
            from reportlab.lib.units import mm
            from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak, Preformatted
        except ImportError as exc:
            raise DocumentCreationError("PDF export requires reportlab; install requirements-file-creation.txt.") from exc
        buffer = io.BytesIO()
        pdf = SimpleDocTemplate(buffer, pagesize=A4, rightMargin=18*mm, leftMargin=18*mm, topMargin=18*mm, bottomMargin=18*mm)
        styles = getSampleStyleSheet()
        styles.add(ParagraphStyle(name="AerisCode", parent=styles["Code"], fontName="Courier", fontSize=8, leading=10))
        styles.add(ParagraphStyle(name="AerisQuote", parent=styles["BodyText"], leftIndent=12, textColor=colors.HexColor("#475467")))
        story = [Paragraph(html.escape(doc["title"]), styles["Title"]), Spacer(1, 8)]
        for block in doc["blocks"]:
            kind = block["type"]
            if kind == "heading": story.append(Paragraph(html.escape(block["text"]), styles["Heading" + str(min(block["level"], 3))]))
            elif kind == "paragraph": story.append(Paragraph(html.escape(block["text"]).replace("\n", "<br/>"), styles["BodyText"]))
            elif kind == "quote": story.append(Paragraph(html.escape(block["text"]).replace("\n", "<br/>"), styles["AerisQuote"]))
            elif kind == "code": story.append(Preformatted(block["text"], styles["AerisCode"]))
            elif kind == "list":
                story.extend(Paragraph(("&#8226; " if not block["ordered"] else str(i) + ". ") + html.escape(item), styles["BodyText"]) for i, item in enumerate(block["items"], 1))
            elif kind == "table":
                data = [[Paragraph(html.escape(x), styles["BodyText"]) for x in block["headers"]]]
                data += [[Paragraph(html.escape(x), styles["BodyText"]) for x in row] for row in block["rows"]]
                table = Table(data, repeatRows=1)
                table.setStyle(TableStyle([("BACKGROUND", (0,0), (-1,0), colors.HexColor("#344054")), ("TEXTCOLOR", (0,0), (-1,0), colors.white), ("GRID", (0,0), (-1,-1), .4, colors.HexColor("#D0D5DD")), ("VALIGN", (0,0), (-1,-1), "TOP"), ("PADDING", (0,0), (-1,-1), 6)]))
                story += [table, Spacer(1, 8)]
            elif kind == "divider": story.append(Spacer(1, 10))
            elif kind == "page_break": story.append(PageBreak())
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
