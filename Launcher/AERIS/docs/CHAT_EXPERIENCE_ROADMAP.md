# Aeris Chat Experience Upgrade

This roadmap upgrades the presentation and composition layers without changing
the model-provider architecture or requiring a larger model. The current
implementation is on `feature/aeris-ui-complete-v1`. It remains unmerged until
local visual and functional acceptance testing is complete.

## Phase 1 — Essential presentation and input fidelity

### Implemented
- KaTeX inline/display rendering and composer equation preview.
- Mermaid flowcharts/sequence diagrams using strict security and disabled HTML labels.
- Recharts bar, line, area, pie, donut, scatter and radar charts.
- Interactive Venn diagrams, local function plots, calculators, unit converters
  and timeline/Gantt-style visuals.
- Bounded geometry JSON rendered as native SVG shapes.
- Existing lightweight syntax highlighting improved with line numbers, copy
  feedback, line wrapping and collapse for long code blocks.
- Bounded JSON/YAML tree viewer with collapse/expand and readable fallback.
- Interactive Markdown tables with cell/range selection, independent row and
  column selection, multi-range selection and copy-as-TSV.
- Source-code/config attachment preview; original source text is preserved for
  model processing.
- CSV/TSV attachment preview and structured row/column/range selection.
- Spreadsheet clipboard paste converted into fenced TSV; screenshot paste
  creates image attachments.
- Selected CSV/TSV ranges are validated and passed through chat orchestration
  into document processing, with column headings retained as context.

### Still deferred or requiring local verification
- XLSX sheet preview and interactive selection in the frontend. Backend XLSX
  extraction already preserves sheet names and cell addresses.
- Explicit UI indicators for every form of document-context truncation.
- Side-by-side image comparison and more advanced image zoom controls.
- Visual verification of long equations, wide tables, source previews and
  light/dark theme details on the Windows desktop.

## Phase 2 — Interactive explanations

### Implemented
- Local parameterized mathematical plots; slider changes do not call the model.
- Safe geometry sketches for points, lines, circles, rectangles and polygons.
- Timeline/Gantt-style views.
- Unified diff/patch viewer.
- Local calculators with bounded parameters.
- Unit conversion for length, area, mass, time, speed, volume, temperature,
  energy, power, pressure, frequency, angle and data.

### Still deferred
- Interactive mind maps and general node/edge diagrams (evaluate React Flow).
- Circuit/block diagrams with validation of components and connections.
- More advanced scientific diagrams beyond the current geometry primitives.
- Any engineering schematic must communicate that a visual is an explanatory
  representation, not a verified circuit design.

## Phase 3 — Chat experience polish

### Existing or implemented
- Message actions, edit/regenerate and continue-response actions.
- Minimal composer with automatic paste detection for tables, screenshots, source code and Mermaid diagrams; no formatting toolbar.
- Native clipboard insertion for spreadsheet/code transformations, preserving normal undo history.
- Alphabetic and numeric Markdown list rendering.
- Loading, empty, error and readable fallback states for rich content.
- Responsive styling for tables, diagrams, charts and composer controls.

### Remaining acceptance work
- Local verification of stable streaming and rich-content layout behaviour.
- Keyboard-only navigation and screen-reader review of table selection and
  diagram controls.
- Contrast and reduced-motion review across appearance themes.
- Confirm message actions and attachment behaviour during edit/retry flows.
- Refine long-answer navigation/collapsible sections if local testing shows a
  clear need.

## Shared engineering rules

1. Presentation is deterministic and local wherever possible; no new inference
   is needed just to render or interact.
2. Model output is data, never executable HTML, JavaScript or untrusted SVG.
3. Validate schemas, cap input size/depth/node counts and provide readable
   fallbacks.
4. Preserve source fidelity; never silently rewrite uploaded code, equations or
   table values.
5. Separate original attachment, user-facing preview and model representation.
6. Add focused frontend/backend tests for each slice; run CI and request local
   visual verification before merging.
7. Avoid new dependencies when existing code can safely provide the capability.
8. Keep Kestrel-specific integrations out of the standalone Aeris port.

## Current branch

The draft PR `#5` contains the current implementation. GitHub Actions validates
the frontend TypeScript/production build and backend unit/integration tests.
The branch is intentionally not merged into `main`; the next milestone is
local acceptance testing, followed by porting the shared changes to standalone
Aeris once they are approved.
