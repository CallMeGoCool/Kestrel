# AERIS Document Blueprint — Version 1

The Document Blueprint is the format-neutral content representation used by the deterministic File Creation renderer. The selected model prepares this structured content; AERIS validates it and produces files using ordinary rendering libraries.

## Current top-level shape

```json
{
  "version": 1,
  "title": "Quarterly Report",
  "metadata": {
    "author": "AERIS"
  },
  "style": {
    "font_family": "Arial",
    "font_size": 11,
    "color": "#20242B",
    "accent_color": "#3B63C4",
    "page_size": "A4",
    "orientation": "portrait",
    "margins": { "top": 18, "right": 18, "bottom": 18, "left": 18 }
  },
  "blocks": [
    { "type": "heading", "level": 1, "text": "Overview" },
    { "type": "paragraph", "text": "Revenue increased during the quarter." },
    {
      "type": "table",
      "headers": ["Region", "Revenue"],
      "rows": [["North", "120"], ["South", "95"]]
    },
    {
      "type": "list",
      "ordered": false,
      "items": ["First point", "Second point"]
    },
    {
      "type": "chart",
      "chart_type": "bar",
      "title": "Regional revenue",
      "categories": ["North", "South"],
      "series": [{ "name": "Revenue", "values": [120, 95] }]
    }
  ]
}
```

## Version 1 content blocks

| Block | Required fields | Notes |
|---|---|---|
| paragraph | text | Plain text; line breaks are retained where the renderer supports them. |
| heading | text, optional level | Level is 1–6. |
| quote | text | Rendered as a quote block where supported. |
| code | text | Uses a monospace style in DOCX/PDF. |
| list | items, optional ordered | One to 500 string items. |
| table | headers, rows | One to 30 columns and up to 1,000 rows; every row must match header width. |
| chart | chart_type, categories, series | Bar, line or pie chart; values must be finite numbers and match the category count. Pie charts require one non-negative series. |
| divider | — | A semantic separator. |
| page_break | — | Explicit page break for page-aware formats. |

The validator currently limits a document to 250 blocks and 150,000 characters of textual content. Unsupported block types, malformed tables, unsafe font names, invalid colours, invalid page settings and malformed chart data are rejected before rendering.

Document-wide style supports a system font family, font size, text/accent colours, A4/Letter page size, portrait/landscape orientation and bounded page margins. Per-block style supports font family, size, colour, background colour, bold, italic and alignment. Font names are identifiers only; they cannot contain paths or CSS syntax.

## Current renderer behaviour

- Markdown and TXT retain semantic text, lists and tables; charts become explicit data tables and visual styling is intentionally omitted.
- HTML applies safe document styling and embeds deterministic chart artwork generated from the structured datasets.
- CSV requires exactly one table and optional headings. It rejects mixed content instead of silently discarding it.
- DOCX applies document/page typography, tables and deterministic chart artwork. Code blocks use a monospace font.
- XLSX creates editable worksheets and native spreadsheet charts from chart datasets.
- PDF applies page size, orientation, margins, typography, colours, tables and deterministic chart artwork.
- DOCX, XLSX and PDF require the optional packages in `backend/requirements-file-creation.txt`.

## Lifecycle

1. The File Creation capability is checked on the backend.
2. The selected conversation model receives a bounded recent conversation snapshot and the user's document brief.
3. The model returns JSON only; the blueprint validator normalises and checks it.
4. The user chooses one or more output formats.
5. The renderer produces each file from the same validated blueprint.
6. Generated files are recorded in the existing `media` table with `kind='generated'` and stored under AERIS-managed generated-file storage.
7. The blueprint is retained in the media metadata for later re-export. Generated-file list responses omit the blueprint payload to keep listing requests small.

## Planned schema extensions

The current version is an initial vertical slice. Future compatible schema versions should add:

- Page columns, section breaks, headers, footers and page numbering.
- Rich table presentation (column widths, cell alignment, fills, borders and safe merge rules).
- Chart axes, legends, data labels, chart palettes and per-series styling.
- References to existing AERIS-managed assets, validated against conversation ownership and storage.
- Structured footnotes, captions, links and accessible descriptions.

Renderers must explicitly document unsupported features per output format. A renderer must reject a required feature it cannot represent or apply a clearly defined fallback; it must not silently claim full fidelity.
