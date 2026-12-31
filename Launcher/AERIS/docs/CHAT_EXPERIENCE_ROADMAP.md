# Aeris Chat Experience Upgrade

This roadmap upgrades the presentation and composition layers without changing the model-provider architecture or requiring a larger model. Work is split into small, reviewable slices. Kestrel main remains untouched until feature branches are verified; shared changes can then be ported to standalone Aeris.

## Existing foundation
- KaTeX, Mermaid and Recharts are implemented on the rich-content branch.
- Aeris has a lightweight built-in syntax highlighter and copyable code blocks; evaluate its coverage before adding Shiki.
- Markdown tables have spreadsheet-style cell, row, column and range selection on the table branch.
- PDF, image, audio and video attachment previews already exist in the composer.
- DOCX extraction preserves paragraph/table boundaries; XLSX extraction retains cell addresses; CSV currently becomes pipe-separated text.
- Uploads are immutable originals; model context is built from bounded extracted text and image payloads.

## Phase 1 — Essential presentation and input fidelity

### Output
- Finish and visually verify KaTeX, Mermaid, Recharts and spreadsheet-style table selection.
- Improve existing code blocks first: language coverage, line numbers, copy feedback, wrapping/scrolling and collapse for long blocks. Add Shiki only if the existing highlighter is insufficient and bundle cost is acceptable.
- Add a bounded, safe JSON/YAML tree viewer with collapse/expand, copy and validation feedback. Never render arbitrary HTML from file contents.
- Improve Markdown/GFM tables, accessible headers, horizontal scrolling and copy-as-TSV while preserving independent row/column/range selection.
- Improve source/reference cards and document previews, reusing existing attachment preview infrastructure.
- Add image lightbox/zoom and side-by-side comparison where current presentation needs it.

### Input and composer
- Accept common source-code/configuration files as UTF-8 text, preview with the existing code renderer and send source text (not a screenshot) to the model.
- Detect explicitly delimited LaTeX in the draft and show a KaTeX preview while preserving the original typed source.
- Add structured CSV/TSV preview with row/column boundaries and selection before sending.
- Preserve spreadsheet sheet names, coordinates, empty cells and row/column boundaries in XLSX extraction; add safe preview/selection support where feasible.
- Keep original attachments immutable; separate preview data from model-ready data.
- Make context truncation or omitted content explicit to the user and model.

## Phase 2 — Interactive explanations
- Interactive mind maps and node/edge diagrams (evaluate React Flow).
- Interactive mathematical plots with local parameter controls; slider updates must not call the model.
- Geometry and scientific diagrams using validated structured data and SVG.
- Circuit/block diagrams for ECE concepts, with validation of component and connection descriptions.
- Timelines and Gantt/project dependency views.
- Diff viewer for code and text comparisons.
- Small local calculators and unit converters.
- Treat structured payloads as data, validate assumptions, and never imply a natural-language description guarantees a correct engineering schematic.

## Phase 3 — Chat experience polish
- Message actions, edit/regenerate and conversation branching.
- Long-answer navigation and collapsible sections.
- Stable streaming of rich content without layout flicker.
- Responsive behaviour for narrow screens and long equations/tables.
- Keyboard navigation, accessible labels, contrast and reduced-motion support.
- Consistent loading, empty, error and fallback states.

## Shared engineering rules
1. Presentation is deterministic and local wherever possible; no new inference is needed just to render or interact.
2. Model output is data, never executable HTML, JavaScript or untrusted SVG.
3. Validate schemas, cap input size/depth/node counts and provide readable fallbacks.
4. Preserve source fidelity; never silently rewrite uploaded code, equations or table values.
5. Separate original attachment, user-facing preview and model representation.
6. Add focused frontend/backend tests for each slice; run CI and request local visual verification before merging.
7. Avoid new dependencies when existing code can safely provide the capability. Document dependency trade-offs.
8. Keep Kestrel-specific integrations out of the standalone Aeris port.

## Current implementation slice
The first slice on feature/aeris-chat-experience-v1 adds source-code attachment support and composer previews, plus explicit LaTeX draft previews. It does not alter the Ollama/provider contract.