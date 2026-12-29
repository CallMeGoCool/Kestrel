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
| divider | — | A semantic separator. |
| page_break | — | Explicit page break for page-aware formats. |

The validator currently limits a document to 250 blocks and 150,000 characters of textual content. Unsupported block types, malformed tables and invalid heading levels are rejected before rendering.

## Current renderer behaviour

- Markdown, TXT and HTML render the supported text and table blocks.
- CSV requires exactly one table and optional headings. It rejects mixed content instead of silently discarding it.
- DOCX and XLSX are editable outputs with basic formatting.
- PDF uses a deterministic page layout with basic typography and table formatting.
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

The current version is intentionally a first vertical slice. Future compatible schema versions should add:

- Document-wide and per-block typography (system font family, size, weight, colour, alignment and spacing).
- Page settings (paper size, orientation, margins, columns and section breaks).
- Rich table presentation (column widths, cell alignment, fills, borders and safe merge rules).
- Chart blocks with validated datasets, labels, axes, legends and styles.
- References to existing AERIS-managed assets, validated against conversation ownership and storage.
- Structured footnotes, captions, links and accessible descriptions.

Renderers must explicitly document unsupported features per output format. A renderer must reject a required feature it cannot represent or apply a clearly defined fallback; it must not silently claim full fidelity.
