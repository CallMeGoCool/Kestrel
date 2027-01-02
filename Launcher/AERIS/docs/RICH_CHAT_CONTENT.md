# Aeris rich chat content

Aeris renders selected, declarative content directly in chat. It does not execute
model-generated HTML or JavaScript. These renderers run locally in the frontend
and do not require ComfyUI.

## Mathematical notation

Use KaTeX-compatible LaTeX:
- Inline: $E = mc^2$ or \\(E = mc^2\\)
- Display: put $$ on its own line before and after the expression, or use \\[ and \\].

KaTeX runs locally in the frontend with `trust: false`. Unsupported commands
fall back to readable source. The composer previews the first detected equation
while preserving the original LaTeX text sent to the model.

## Diagrams

Use a fenced code block labelled `mermaid`:

~~~mermaid
flowchart TD
  A[Question] --> B{Needs a visual?}
  B -->|Yes| C[Render diagram]
  B -->|No| D[Explain in text]
~~~

Mermaid is configured with strict security and HTML labels disabled. The source
can be inspected in chat. A diagram block is also auto-detected when a model
omits the `mermaid` fence label. Common supported Mermaid families include:

- Flowcharts and process diagrams (`flowchart`, `graph`)
- Sequence, class, state and entity-relationship diagrams
- Gantt charts, timelines, user journeys and quadrant charts
- Mind maps, git graphs, requirement diagrams and C4 diagrams
- XY charts, Sankey, block, packet, architecture and Kanban diagrams (when
  supported by the installed Mermaid version)
- Phylogenetic trees / cladograms emitted as Aeris' indented tree format

Aeris also accepts the older `vennDiagram ...` shorthand and converts it to
its native Venn renderer. HTML line breaks accidentally included in Mermaid
labels are normalized before parsing. Invalid source stays inside the diagram
card; Mermaid parser diagnostics are not injected into the chat page.

For simple mathematical sketches, use a fenced `geometry` block with JSON.
Coordinates use a 0–1000 canvas:

~~~geometry
{
  "title": "Triangle ABC",
  "width": 420,
  "height": 300,
  "shapes": [
    {"type": "line", "x1": 70, "y1": 240, "x2": 350, "y2": 240},
    {"type": "line", "x1": 70, "y1": 240, "x2": 210, "y2": 35},
    {"type": "line", "x1": 210, "y1": 35, "x2": 350, "y2": 240},
    {"type": "point", "x": 70, "y": 240, "label": "A"},
    {"type": "point", "x": 210, "y": 35, "label": "B"},
    {"type": "point", "x": 350, "y": 240, "label": "C"}
  ]
}
~~~

Supported shapes are point, line, circle, rectangle and polygon. Prefer Mermaid
for process diagrams and geometry blocks for coordinate-based sketches.

## Charts and interactive tools

Use a fenced code block labelled `chart` containing JSON, not HTML or JavaScript.

~~~chart
{"type":"bar","title":"Example","data":[{"label":"Cats","value":4},{"label":"Fish","value":3}]}
~~~

Supported data-chart types:
- `bar`, `line`, `area`
- `pie`, `donut`
- `scatter`, `radar`
- `venn` (two or three sets, including subset relationships)

Additional interactive chart blocks:

~~~chart
{"type":"timeline","title":"Project plan","tasks":[{"name":"Research","start":"2026-01-01","end":"2026-01-05"},{"name":"Build","start":"2026-01-06","end":"2026-01-15"}]}
~~~

~~~chart
{"type":"function","title":"Quadratic curve","expression":"a*x^2","xMin":-5,"xMax":5,"parameters":[{"key":"a","label":"Coefficient","min":-3,"max":3,"default":1}]}
~~~

~~~chart
{"type":"calculator","title":"Compound growth","expression":"principal*(1+rate/100)^years","parameters":[{"key":"principal","min":1,"max":100000,"default":1000},{"key":"rate","min":0,"max":20,"default":5},{"key":"years","min":1,"max":40,"default":10}]}
~~~

~~~chart
{"type":"converter","category":"frequency","initialValue":2.4,"from":"GHz","to":"MHz"}
~~~

Unit converter categories: length, area, mass, time, speed, volume,
temperature, energy, power, pressure, frequency, angle and data.

Function plots and calculators use a small arithmetic expression parser; they
do not use `eval`, `Function`, or execute model-supplied JavaScript.
Parameters are bounded and calculations happen locally in the browser.

Timeline blocks accept both `tasks` and common model-generated `events` fields;
`start_date` / `end_date` are normalized to `start` / `end`. Geological ranges
such as `54 MYA` and `50 MYA` are supported alongside calendar dates.

Chart data must be supported by the conversation or clearly labelled as
illustrative. Keep explanations and visuals together.

## Tables and structured data

Markdown tables render as interactive tables. Users can:
- Select individual cells or drag a rectangular range.
- Select an entire row or column using its numbered axis control.
- Extend a selection with Shift or add non-contiguous ranges with Ctrl/Cmd.
- Copy selected cells as tab-separated values.

CSV/TSV attachments have a preview with the same selection model. When a
selection is sent, the backend passes only those selected ranges (with column
headings) to document processing rather than extracting the entire table.
JSON and YAML fenced blocks receive structured, collapsible previews.

## Code changes

Fenced `diff` and `patch` blocks render with added/deleted line styling and a
copy-patch action. Other code blocks retain language-aware syntax highlighting.

## Composer input

The composer has formatting helpers for code blocks, display equations,
Markdown tables and Mermaid diagrams. It also supports:
- Pasting Excel/spreadsheet clipboard data as a fenced TSV block.
- Pasting PNG, JPEG or WEBP screenshots as image attachments.
- Previewing LaTeX while retaining the source expression in the outgoing message.
- Previewing source-code attachments before sending them.

## Security boundary

- Never render arbitrary model-generated HTML, scripts, event handlers or raw SVG.
- Mermaid uses strict security mode and disables HTML labels.
- Charts accept a bounded JSON schema and render through React/Recharts.
- Geometry accepts bounded coordinates and hex colors, then renders native SVG
  elements through React.
- KaTeX uses `trust: false`.
- Function and calculator expressions are tokenized and evaluated by a limited
  arithmetic parser, never by JavaScript evaluation.
