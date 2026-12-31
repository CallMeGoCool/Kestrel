# Aeris rich chat content

Aeris renders selected, declarative content directly in chat. It does not execute model-generated HTML or JavaScript.

## Mathematical notation

Use KaTeX-compatible LaTeX:
- Inline: $E = mc^2$ or \(E = mc^2\)
- Display: put $$ on its own line before and after the expression, or use \[ and \].

KaTeX runs locally in the frontend. Unsupported commands fall back to readable source.

## Diagrams

Use a fenced code block labelled mermaid:

~~~mermaid
flowchart TD
  A[Question] --> B{Needs a visual?}
  B -->|Yes| C[Render diagram]
  B -->|No| D[Explain in text]
~~~

Mermaid is configured with strict security and HTML labels disabled. The source can be inspected in chat.

## Charts

Use a fenced code block labelled chart containing JSON, not HTML or JavaScript.

~~~chart
{"type":"bar","title":"Example","data":[{"label":"Cats","value":4},{"label":"Fish","value":3}]}
~~~

Supported types: bar, line, area, pie, donut, scatter, radar, and venn.

For multi-series time series:

~~~chart
{"type":"line","xKey":"month","series":[{"key":"cats","name":"Cats"},{"key":"fish","name":"Fish"}],"data":[{"month":"Jan","cats":4,"fish":2},{"month":"Feb","cats":6,"fish":3}]}
~~~

For a Venn diagram:

~~~chart
{"type":"venn","title":"Shared ancestry","sets":[{"name":"Cats"},{"name":"Fishes"}],"overlap":"Common ancestor"}
~~~

Chart data must be supported by the conversation or clearly labelled as illustrative. Keep explanations and visuals together.

## Security boundary

- Never render arbitrary model-generated HTML, scripts, event handlers or raw SVG.
- Mermaid uses strict security mode and disables HTML labels.
- Charts accept a small JSON schema and render through React/Recharts.
- KaTeX uses trust: false.
