"""Deterministic chart rasterisation for document renderers."""
from __future__ import annotations

import io
import math
from pathlib import Path
from typing import Any

PALETTE = ["#3B63C4", "#2D9D78", "#D97735", "#8B5CF6", "#C34D73", "#64748B"]


def _font(size: int):
    try:
        from PIL import ImageFont
        candidates = [
            "C:/Windows/Fonts/segoeui.ttf",
            "C:/Windows/Fonts/arial.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
        ]
        for candidate in candidates:
            if Path(candidate).is_file():
                return ImageFont.truetype(candidate, size=size)
        return ImageFont.load_default()
    except Exception:
        from PIL import ImageFont
        return ImageFont.load_default()


def render_chart_png(block: dict[str, Any], accent_color: str = "#3B63C4") -> bytes:
    """Render a validated bar, line or pie chart without a model or network call."""
    from PIL import Image, ImageDraw

    width, height = 960, 540
    image = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(image)
    title_font = _font(28)
    label_font = _font(17)
    small_font = _font(14)
    title = str(block.get("title") or "Chart")
    draw.text((48, 28), title, fill="#20242B", font=title_font)

    categories = block["categories"]
    series = block["series"]
    colors = [accent_color, *PALETTE[1:]]
    chart_type = block["chart_type"]

    if chart_type == "pie":
        values = [max(0.0, float(value)) for value in series[0]["values"]]
        total = sum(values)
        if total <= 0:
            raise ValueError("A pie chart requires a positive total.")
        bounds = (110, 110, 500, 500)
        start = 0.0
        for index, value in enumerate(values):
            end = start + value / total * 360.0
            draw.pieslice(bounds, start=start, end=end, fill=colors[index % len(colors)], outline="white", width=3)
            start = end
        legend_x, legend_y = 560, 130
        for index, category in enumerate(categories):
            y = legend_y + index * 42
            draw.rectangle((legend_x, y, legend_x + 20, y + 20), fill=colors[index % len(colors)])
            draw.text((legend_x + 32, y - 1), category[:34], fill="#344054", font=label_font)
            draw.text((legend_x + 32, y + 20), f"{values[index]:g}", fill="#667085", font=small_font)
    else:
        left, top, right, bottom = 90, 115, 910, 440
        all_values = [float(value) for item in series for value in item["values"]]
        low, high = min([0.0] + all_values), max([0.0] + all_values)
        if math.isclose(low, high):
            high = low + 1.0
        pad = (high - low) * 0.08
        low -= pad
        high += pad

        def y_for(value: float) -> int:
            return int(bottom - (value - low) / (high - low) * (bottom - top))

        zero_y = y_for(0.0)
        for tick in range(5):
            value = low + (high - low) * tick / 4
            y = y_for(value)
            draw.line((left, y, right, y), fill="#E6EAF0", width=1)
            draw.text((12, y - 10), f"{value:g}", fill="#667085", font=small_font)
        draw.line((left, top, left, bottom), fill="#98A2B3", width=2)
        draw.line((left, zero_y, right, zero_y), fill="#98A2B3", width=2)
        slot = (right - left) / max(1, len(categories))
        if chart_type == "bar":
            group_width = slot * 0.72
            bar_width = group_width / max(1, len(series))
            for category_index, category in enumerate(categories):
                center = left + slot * (category_index + 0.5)
                draw.text((int(center - 35), bottom + 14), category[:10], fill="#475467", font=small_font)
                for series_index, item in enumerate(series):
                    value = float(item["values"][category_index])
                    x0 = center - group_width / 2 + series_index * bar_width + 2
                    x1 = x0 + max(2, bar_width - 4)
                    y = y_for(value)
                    draw.rectangle((int(x0), min(y, zero_y), int(x1), max(y, zero_y)), fill=colors[series_index % len(colors)])
        else:
            for series_index, item in enumerate(series):
                points = []
                for category_index, value in enumerate(item["values"]):
                    x = int(left + slot * (category_index + 0.5))
                    y = y_for(float(value))
                    points.append((x, y))
                    draw.ellipse((x - 6, y - 6, x + 6, y + 6), fill=colors[series_index % len(colors)])
                if len(points) > 1:
                    draw.line(points, fill=colors[series_index % len(colors)], width=4)
            for category_index, category in enumerate(categories):
                center = left + slot * (category_index + 0.5)
                draw.text((int(center - 35), bottom + 14), category[:10], fill="#475467", font=small_font)

        legend_x = 110
        for index, item in enumerate(series):
            x = legend_x + index * 230
            draw.line((x, 485, x + 22, 485), fill=colors[index % len(colors)], width=5)
            draw.text((x + 30, 474), item["name"][:25], fill="#475467", font=small_font)

    buffer = io.BytesIO()
    image.save(buffer, format="PNG", optimize=True)
    image.close()
    return buffer.getvalue()
