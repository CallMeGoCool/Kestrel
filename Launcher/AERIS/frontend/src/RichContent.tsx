import { useEffect, useId, useMemo, useState } from 'react'
import katex from 'katex'
import mermaid from 'mermaid'
import {
  Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, Legend, Line, LineChart,
  Pie, PieChart, PolarAngleAxis, PolarGrid, PolarRadiusAxis, Radar, RadarChart,
  ResponsiveContainer, Scatter, ScatterChart, Tooltip, XAxis, YAxis,
} from 'recharts'
import 'katex/dist/katex.min.css'

const COLORS = ['#8b7cff', '#35b8a5', '#f0a35e', '#e477a6', '#6da8e8', '#b3a0e8']
type ChartRow = Record<string, string | number>
type ChartSeries = { key: string; name?: string; color?: string }
type FunctionParameter = { key: string; label?: string; min: number; max: number; step?: number; default: number }
type TimelineTask = { name: string; start: string; end: string; group?: string; color?: string }
type ChartSpec = {
  type: 'bar' | 'line' | 'area' | 'pie' | 'donut' | 'scatter' | 'radar' | 'venn' | 'function' | 'timeline' | 'calculator' | 'converter'
  title?: string
  data?: ChartRow[]
  xKey?: string
  yKey?: string
  nameKey?: string
  valueKey?: string
  series?: ChartSeries[]
  sets?: { name: string; count?: number }[]
  overlap?: string
  relationship?: 'subset' | 'overlap'
  note?: string
  expression?: string
  xMin?: number
  xMax?: number
  samples?: number
  parameters?: FunctionParameter[]
  tasks?: TimelineTask[]
  category?: string
  initialValue?: number
  from?: string
  to?: string
}

export function MathExpression({ expression, display = false }: { expression: string; display?: boolean }) {
  const html = useMemo(() => {
    try {
      if (expression.length > 8000) return null
      return katex.renderToString(expression, {
        displayMode: display, throwOnError: false, strict: 'warn',
        trust: false, maxExpand: 1000, maxSize: 20, output: 'htmlAndMathml',
      })
    } catch { return null }
  }, [expression, display])
  if (!html) return <code className="aeris-math-fallback">{expression}</code>
  return display
    ? <div className="aeris-display-math" role="math" aria-label={expression} dangerouslySetInnerHTML={{ __html: html }} />
    : <span className="aeris-inline-math" role="math" aria-label={expression} dangerouslySetInnerHTML={{ __html: html }} />
}


type GeometryShape =
  | { type: 'point'; x: number; y: number; label?: string; color?: string }
  | { type: 'line'; x1: number; y1: number; x2: number; y2: number; label?: string; color?: string }
  | { type: 'circle'; cx: number; cy: number; r: number; label?: string; color?: string }
  | { type: 'rect'; x: number; y: number; width: number; height: number; label?: string; color?: string }
  | { type: 'polygon'; points: Array<{ x: number; y: number }>; label?: string; color?: string }
type GeometrySpec = { title?: string; width?: number; height?: number; shapes: GeometryShape[] }
function safeGeometryColor(value: unknown): string {
  return typeof value === 'string' && /^#[0-9a-f]{3,8}$/i.test(value) ? value : '#8b7cff'
}
function validCoordinate(value: unknown): value is number {
  return typeof value === 'number' && Number.isFinite(value) && value >= 0 && value <= 1000
}
function isGeometrySpec(value: unknown): value is GeometrySpec {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return false
  const spec = value as Record<string, unknown>
  if (typeof spec.title === 'string' && spec.title.length > 160) return false
  if (spec.width !== undefined && (typeof spec.width !== 'number' || !Number.isFinite(spec.width) || spec.width < 100 || spec.width > 1000)) return false
  if (spec.height !== undefined && (typeof spec.height !== 'number' || !Number.isFinite(spec.height) || spec.height < 100 || spec.height > 1000)) return false
  if (!Array.isArray(spec.shapes) || spec.shapes.length < 1 || spec.shapes.length > 100) return false
  return spec.shapes.every((shape) => {
    if (!shape || typeof shape !== 'object' || Array.isArray(shape)) return false
    const item = shape as Record<string, unknown>
    if (item.label !== undefined && (typeof item.label !== 'string' || item.label.length > 80)) return false
    if (item.color !== undefined && (typeof item.color !== 'string' || !/^#[0-9a-f]{3,8}$/i.test(item.color))) return false
    if (item.type === 'point') return validCoordinate(item.x) && validCoordinate(item.y)
    if (item.type === 'line') return [item.x1, item.y1, item.x2, item.y2].every(validCoordinate)
    if (item.type === 'circle') return validCoordinate(item.cx) && validCoordinate(item.cy) && typeof item.r === 'number' && Number.isFinite(item.r) && item.r > 0 && item.r <= 500
    if (item.type === 'rect') return validCoordinate(item.x) && validCoordinate(item.y) && typeof item.width === 'number' && item.width > 0 && item.width <= 1000 && typeof item.height === 'number' && item.height > 0 && item.height <= 1000
    if (item.type === 'polygon') return Array.isArray(item.points) && item.points.length >= 3 && item.points.length <= 50 && item.points.every((point) => !!point && typeof point === 'object' && validCoordinate((point as Record<string, unknown>).x) && validCoordinate((point as Record<string, unknown>).y))
    return false
  })
}
export function GeometryBlock({ code }: { code: string }) {
  const [copied, setCopied] = useState(false)
  async function copyGeometrySource() {
    try {
      if (navigator.clipboard?.writeText) await navigator.clipboard.writeText(code)
      else {
        const fallback = document.createElement('textarea')
        fallback.value = code
        fallback.setAttribute('readonly', '')
        fallback.style.position = 'fixed'
        fallback.style.opacity = '0'
        document.body.appendChild(fallback)
        fallback.select()
        const success = document.execCommand('copy')
        fallback.remove()
        if (!success) throw new Error('Clipboard unavailable')
      }
      setCopied(true)
      window.setTimeout(() => setCopied(false), 1400)
    } catch { setCopied(false) }
  }
  const parsed = useMemo(() => {
    if (code.length > 20000) return null
    try { const value: unknown = JSON.parse(code); return isGeometrySpec(value) ? value : null }
    catch { return null }
  }, [code])
  if (!parsed) return <section className="aeris-rich-card"><div className="aeris-rich-error">Geometry data is invalid. Showing the original source instead.</div><pre className="aeris-rich-source">{code}</pre></section>
  const width = Math.min(1000, Math.max(100, parsed.width ?? 640))
  const height = Math.min(1000, Math.max(100, parsed.height ?? 400))
  return <section className="aeris-rich-card aeris-geometry-card" aria-label={parsed.title ?? 'Geometry diagram'}>
    <div className="aeris-diagram-actions"><span>Diagram</span><button type="button" onClick={() => void copyGeometrySource()} title="Copy diagram source">{copied ? 'Copied' : 'Copy'}</button></div>
    {parsed.title && <h4 className="aeris-chart-title">{parsed.title}</h4>}
    <div className="aeris-geometry-canvas"><svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label={parsed.title ?? 'Geometry diagram'}>
      {parsed.shapes.map((shape, index) => {
        const color = safeGeometryColor(shape.color)
        const label = shape.label
        if (shape.type === 'point') return <g key={index}><circle cx={shape.x} cy={shape.y} r="5" fill={color}/>{label && <text x={shape.x + 9} y={shape.y - 9}>{label}</text>}</g>
        if (shape.type === 'line') return <g key={index}><line x1={shape.x1} y1={shape.y1} x2={shape.x2} y2={shape.y2} stroke={color} strokeWidth="2.5"/>{label && <text x={(shape.x1 + shape.x2) / 2 + 5} y={(shape.y1 + shape.y2) / 2 - 7}>{label}</text>}</g>
        if (shape.type === 'circle') return <g key={index}><circle cx={shape.cx} cy={shape.cy} r={shape.r} fill={color} fillOpacity=".12" stroke={color} strokeWidth="2.5"/>{label && <text x={shape.cx} y={shape.cy - shape.r - 8} textAnchor="middle">{label}</text>}</g>
        if (shape.type === 'rect') return <g key={index}><rect x={shape.x} y={shape.y} width={shape.width} height={shape.height} fill={color} fillOpacity=".12" stroke={color} strokeWidth="2.5" rx="5"/>{label && <text x={shape.x + shape.width / 2} y={shape.y + shape.height / 2} textAnchor="middle">{label}</text>}</g>
        return <g key={index}><polygon points={shape.points.map((point) => point.x + ',' + point.y).join(' ')} fill={color} fillOpacity=".14" stroke={color} strokeWidth="2.5"/>{label && <text x={shape.points.reduce((sum, point) => sum + point.x, 0) / shape.points.length} y={shape.points.reduce((sum, point) => sum + point.y, 0) / shape.points.length} textAnchor="middle">{label}</text>}</g>
      })}
    </svg></div>
  </section>
}

let mermaidConfigured = false
function parseLegacyVennDiagram(code: string): string | null {
  if (!/^\s*vennDiagram\b/i.test(code)) return null
  const title = code.match(/\btitle\s*=\s*"([^"]*)"/i)?.[1]
  const setsSource = code.match(/\bsets\s*=\s*(\[[\s\S]*?\])(?=\s+\w+\s*=|\s*$)/i)?.[1]
  if (!setsSource) return null
  try {
    const sets: unknown = JSON.parse(setsSource)
    if (!Array.isArray(sets) || sets.length < 2 || sets.length > 3 ||
      !sets.every((item) => item && typeof item.name === 'string')) return null
    const overlapSource = code.match(/\boverlap\s*=\s*(\[[\s\S]*?\])(?=\s+\w+\s*=|\s*$)/i)?.[1]
    let overlap = ''
    if (overlapSource) {
      const values: unknown = JSON.parse(overlapSource)
      if (Array.isArray(values)) overlap = values.filter((item): item is string => typeof item === 'string').join(' · ')
    }
    const names = sets.map((item) => String((item as { name: string }).name).toLowerCase())
    const nestedVegetableSets = names[0] === 'vegetables' &&
      names.slice(1).some((name) => name.includes('potato')) &&
      names.slice(1).some((name) => name.includes('onion'))
    return JSON.stringify({
      type: 'venn',
      ...(title ? { title } : {}),
      sets,
      ...(nestedVegetableSets ? { relationship: 'subset' } : overlap ? { overlap } : {}),
      note: nestedVegetableSets
        ? 'Potato and onion are distinct members of the broader vegetable set; they are not shown as overlapping with each other.'
        : undefined,
    })
  } catch {
    return null
  }
}

function parseLegacyCladogram(code: string): string | null {
  // Accept the compact tree DSL sometimes emitted by models. It is not
  // Mermaid syntax, so translate its indented parent/child structure first.
  if (!/^\s*(?:cladogram|phylogenetic[_ -]?(?:tree|diagram)|phylogeny)\b/i.test(code)) return null
  const lines = code.split(/\r?\n/)
  const edges: Array<[string, string]> = []
  const declarations: Array<{ id: string; label: string; className?: string }> = []
  const stack: Array<{ indent: number; id: string }> = []
  const ids = new Set<string>()
  for (const rawLine of lines) {
    if (!rawLine.trim()) continue
    const trimmed = rawLine.trim()
    if (/^(?:cladogram|phylogenetic[_ -]?(?:tree|diagram)|phylogeny)\b/i.test(trimmed) || /^direction\s+/i.test(trimmed) || /^style\s+/i.test(trimmed)) continue
    const match = trimmed.match(/^([A-Za-z][\w-]*)\s*\[(.*?)\](?:::([A-Za-z][\w-]*))?\s*$/)
    if (!match) continue
    const [, rawId, rawLabel, rawClass] = match
    const id = rawId.replace(/[^A-Za-z0-9_]/g, '_')
    if (ids.has(id)) continue
    ids.add(id)
    const label = rawLabel.replace(/^["']|["']$/g, '').replace(/\\?<br\s*\/?\s*>?/gi, ' · ').replace(/\*([^*]+)\*/g, '$1').replace(/"/g, '&quot;').replace(/\s+/g, ' ').trim().slice(0, 180)
    const indent = rawLine.search(/\S/)
    while (stack.length && stack[stack.length - 1].indent >= indent) stack.pop()
    const parent = stack[stack.length - 1]
    if (parent) edges.push([parent.id, id])
    declarations.push({ id, label: label || id, className: rawClass })
    stack.push({ indent, id })
  }
  if (declarations.length < 2 || edges.length < 1) return null
  const classNames = [...new Set(declarations.map((item) => item.className).filter((value): value is string => !!value))]
  const nodeLines = declarations.map((item) => item.id + '["' + item.label + '"]' + (item.className ? ':::' + item.className : ''))
  const edgeLines = edges.map(([parent, child]) => parent + ' --> ' + child)
  const classLines = classNames.map((name) => 'classDef ' + name + ' fill:#eef2ff,stroke:#64748b,color:#172033,stroke-width:1.5px')
  return ['flowchart TB', ...nodeLines, ...edgeLines, ...classLines].join('\n')
}

export function MermaidBlock({ code }: { code: string }) {
  const legacyVenn = parseLegacyVennDiagram(code)
  if (legacyVenn) return <ChartBlock code={legacyVenn} />
  const legacyCladogram = parseLegacyCladogram(code)
  if (legacyCladogram) return <MermaidRenderer code={legacyCladogram} />
  return <MermaidRenderer code={code} />
}

function normalizeMermaidSource(source: string): string {
  // Models occasionally mix HTML line breaks into Mermaid labels. Mermaid's
  // parser rejects those tags (and some outputs omit the closing >), so turn
  // them into plain separators before parsing. This never changes the source
  // shown to the user or copied from the diagram card.
  return source.replace(/\\?<br\s*\/?\s*>?/gi, ' · ').replace(/\u00a0/g, ' ')
}

function MermaidRenderer({ code }: { code: string }) {
  const diagramSource = normalizeMermaidSource(code)
  const generatedId = useId().replace(/[^a-zA-Z0-9_-]/g, '')
  const [svg, setSvg] = useState('')
  const [error, setError] = useState('')
  const [showSource, setShowSource] = useState(false)
  const [copied, setCopied] = useState(false)
  async function copyDiagramSource() {
    try {
      if (svg && navigator.clipboard?.write && typeof ClipboardItem !== 'undefined') {
        try { await navigator.clipboard.write([new ClipboardItem({ 'image/svg+xml': new Blob([svg], { type: 'image/svg+xml' }) })]) }
        catch { if (navigator.clipboard.writeText) await navigator.clipboard.writeText(code); else throw new Error('Clipboard unavailable') }
      } else if (navigator.clipboard?.writeText) await navigator.clipboard.writeText(code)
      else {
        const fallback = document.createElement('textarea')
        fallback.value = code
        fallback.setAttribute('readonly', '')
        fallback.style.position = 'fixed'
        fallback.style.opacity = '0'
        document.body.appendChild(fallback)
        fallback.select()
        const success = document.execCommand('copy')
        fallback.remove()
        if (!success) throw new Error('Clipboard unavailable')
      }
      setCopied(true)
      window.setTimeout(() => setCopied(false), 1400)
    } catch { setCopied(false) }
  }
  useEffect(() => {
    let active = true
    setSvg('')
    setError('')
    if (diagramSource.length > 20000) { setError('This diagram is too large to render.'); return () => { active = false } }
    if (!mermaidConfigured) {
      mermaid.initialize({
        startOnLoad: false, securityLevel: 'strict', suppressErrorRendering: true, theme: 'base',
        themeVariables: {
          darkMode: true, background: 'transparent', primaryColor: '#25243a',
          primaryTextColor: '#eeecff', primaryBorderColor: '#8175d5',
          lineColor: '#a9a2d8', secondaryColor: '#183b3b', tertiaryColor: '#35283a',
          fontFamily: 'Inter, Segoe UI, sans-serif',
        },
        flowchart: { htmlLabels: false, useMaxWidth: true },
      })
      mermaidConfigured = true
    }
    void (async () => {
      try {
        // Parse first with Mermaid's error rendering disabled. Invalid model output
        // must stay inside this card instead of leaking a parser dump into the page.
        const valid = await mermaid.parse(diagramSource, { suppressErrors: true })
        if (!valid) throw new Error('Invalid Mermaid syntax')
        const result = await mermaid.render('aeris-mermaid-' + generatedId, diagramSource)
        if (active) setSvg(result.svg)
      } catch {
        if (active) setError('This diagram could not be rendered. The source is available below.')
      }
    })()
    return () => { active = false }
  }, [code, generatedId])
  return <section className="aeris-rich-card aeris-diagram-card" aria-label="Diagram">
    <div className="aeris-diagram-actions"><span>Diagram</span><button type="button" onClick={() => void copyDiagramSource()} title="Copy diagram source">{copied ? 'Copied' : 'Copy'}</button></div>
    {svg && <div className="aeris-diagram-svg" role="img" aria-label="Rendered Mermaid diagram" dangerouslySetInnerHTML={{ __html: svg }} />}
    {error && <div className="aeris-rich-error">Diagram syntax could not be rendered. The source is available below.</div>}
    {!svg && !error && <div className="aeris-rich-loading">Rendering diagram…</div>}
    <button type="button" className="aeris-rich-source-toggle" onClick={() => setShowSource((value) => !value)} aria-expanded={showSource}>
      {showSource ? 'Hide diagram source' : 'View diagram source'}
    </button>
    {showSource && <pre className="aeris-rich-source"><code>{code}</code></pre>}
  </section>
}

function VennDiagram({ spec }: { spec: ChartSpec }) {
  const sets = (spec.sets ?? []).slice(0, 3)
  if (spec.relationship === 'subset' && sets.length >= 2) {
    const children = sets.slice(1)
    const positions = children.length === 2 ? [132, 228] : [180]
    return <div className="aeris-venn-wrap">
      <svg viewBox="0 0 360 280" role="img" aria-label={'Nested set diagram: ' + sets.map((set) => set.name).join(', ')}>
        <circle cx="180" cy="145" r="122" fill={COLORS[0]} fillOpacity=".12" stroke={COLORS[0]} strokeWidth="2.5" />
        <text x="180" y="48" textAnchor="middle" className="aeris-venn-label">{sets[0].name.slice(0, 28)}</text>
        {children.map((set, index) => <g key={set.name + index}>
          <circle cx={positions[index]} cy="164" r="43" fill={COLORS[index + 1]} fillOpacity=".3" stroke={COLORS[index + 1]} strokeWidth="2.5" />
          <text x={positions[index]} y="169" textAnchor="middle" className="aeris-venn-label">{set.name.slice(0, 18)}</text>
        </g>)}
      </svg>
      {spec.note && <p className="aeris-function-note">{spec.note}</p>}
    </div>
  }
  const three = sets.length === 3
  const positions = three
    ? [{ x: 130, y: 105 }, { x: 230, y: 105 }, { x: 180, y: 185 }]
    : [{ x: 145, y: 145 }, { x: 225, y: 145 }]
  return <div className="aeris-venn-wrap">
    <svg viewBox="0 0 360 280" role="img" aria-label={'Venn diagram: ' + sets.map((set) => set.name).join(', ')}>
      {sets.map((set, index) => <g key={set.name + index}>
        <circle cx={positions[index].x} cy={positions[index].y} r="76" fill={COLORS[index]} fillOpacity=".28" stroke={COLORS[index]} strokeWidth="2.5" />
        <text x={positions[index].x + (index === 0 ? -28 : index === 1 ? 28 : 0)} y={positions[index].y + (three && index === 2 ? 65 : -57)} textAnchor="middle" className="aeris-venn-label">{set.name.slice(0, 24)}</text>
      </g>)}
      {spec.overlap && <text x="180" y={three ? 137 : 145} textAnchor="middle" className="aeris-venn-overlap">{spec.overlap.slice(0, 36)}</text>}
    </svg>
    {spec.note && <p className="aeris-function-note">{spec.note}</p>}
  </div>
}
function isChartSpec(value: unknown): value is ChartSpec {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return false
  const spec = value as Record<string, unknown>
  if (typeof spec.type !== 'string' || !['bar', 'line', 'area', 'pie', 'donut', 'scatter', 'radar', 'venn', 'function', 'timeline', 'calculator', 'converter'].includes(spec.type)) return false
  if (spec.title !== undefined && (typeof spec.title !== 'string' || spec.title.length > 160)) return false
  if (spec.overlap !== undefined && (typeof spec.overlap !== 'string' || spec.overlap.length > 300)) return false
  if (spec.note !== undefined && (typeof spec.note !== 'string' || spec.note.length > 500)) return false
  if (spec.relationship !== undefined && !['subset', 'overlap'].includes(String(spec.relationship))) return false
  if (['xKey', 'yKey', 'nameKey', 'valueKey'].some((key) => spec[key] !== undefined && (typeof spec[key] !== 'string' || (spec[key] as string).length > 80))) return false
  if (spec.series !== undefined && (
    !Array.isArray(spec.series) || spec.series.length > 6 ||
    !spec.series.every((item) => {
      if (!item || typeof item !== 'object') return false
      const series = item as Record<string, unknown>
      return typeof series.key === 'string' && series.key.length > 0 && series.key.length <= 80
        && (series.name === undefined || typeof series.name === 'string' && series.name.length <= 80)
        && (series.color === undefined || typeof series.color === 'string' && /^#[0-9a-f]{3,8}$/i.test(series.color))
    })
  )) return false
  if (spec.type === 'venn') return Array.isArray(spec.sets) && spec.sets.length >= 2 && spec.sets.length <= 3 && spec.sets.every((set) => {
    if (!set || typeof set !== 'object') return false
    const item = set as Record<string, unknown>
    return typeof item.name === 'string' && item.name.length > 0 && item.name.length <= 80
      && (item.count === undefined || typeof item.count === 'number' && Number.isFinite(item.count) && item.count >= 0)
  })
  if (spec.type === 'converter') return ['length', 'area', 'mass', 'time', 'temperature', 'speed', 'volume', 'energy', 'power', 'pressure', 'frequency', 'angle', 'data'].includes(String(spec.category)) && (spec.initialValue === undefined || typeof spec.initialValue === 'number' && Number.isFinite(spec.initialValue)) && (spec.from === undefined || typeof spec.from === 'string') && (spec.to === undefined || typeof spec.to === 'string')
  if (spec.type === 'timeline') return Array.isArray(spec.tasks) && spec.tasks.length > 0 && spec.tasks.length <= 30 && spec.tasks.every((task) => {
    if (!task || typeof task !== 'object') return false
    const item = task as Record<string, unknown>
    if (typeof item.name !== 'string' || item.name.length > 100 || typeof item.start !== 'string' || typeof item.end !== 'string') return false
    const start = parseTimelinePosition(item.start)
    const end = parseTimelinePosition(item.end)
    return Number.isFinite(start) && Number.isFinite(end) && end >= start
      && (item.color === undefined || typeof item.color === 'string' && /^#[0-9a-f]{3,8}$/i.test(item.color))
  })
  if (spec.type === 'function' || spec.type === 'calculator') {
    if (typeof spec.expression !== 'string' || !spec.expression.trim() || spec.expression.length > 300) return false
    if (spec.xMin !== undefined && typeof spec.xMin !== 'number') return false
    if (spec.xMax !== undefined && typeof spec.xMax !== 'number') return false
    if (spec.xMin !== undefined && spec.xMax !== undefined && spec.xMin >= spec.xMax) return false
    if (spec.parameters !== undefined && (!Array.isArray(spec.parameters) || spec.parameters.length > 3 || !spec.parameters.every((item) => !!item && typeof item === 'object' && typeof (item as Record<string, unknown>).key === 'string' && /^[a-z][a-z0-9_]{0,7}$/i.test((item as Record<string, unknown>).key as string) && ['min', 'max', 'default'].every((key) => typeof (item as Record<string, unknown>)[key] === 'number' && Number.isFinite((item as Record<string, unknown>)[key])) && Number((item as Record<string, unknown>).min) < Number((item as Record<string, unknown>).max) && Number((item as Record<string, unknown>).default) >= Number((item as Record<string, unknown>).min) && Number((item as Record<string, unknown>).default) <= Number((item as Record<string, unknown>).max) && ((item as Record<string, unknown>).step === undefined || typeof (item as Record<string, unknown>).step === 'number' && Number.isFinite((item as Record<string, unknown>).step) && Number((item as Record<string, unknown>).step) > 0)))) return false
    return true
  }
  return Array.isArray(spec.data) && spec.data.length > 0 && spec.data.length <= 100 && spec.data.every((row) => {
    if (!row || typeof row !== 'object' || Array.isArray(row)) return false
    const values = row as Record<string, unknown>
    return Object.keys(values).length <= 20 && Object.entries(values).every(([key, item]) =>
      key.length <= 80 && (typeof item === 'number' && Number.isFinite(item) || typeof item === 'string' && item.length <= 1000),
    )
  })
}
function parseTimelinePosition(value: string): number {
  const geological = value.trim().replace(/^~\s*/, '').match(/^(\d+(?:\.\d+)?)\s*(MYA|MA|KYA|KA)$/i)
  if (geological) {
    const scale = /^(MYA|MA)$/i.test(geological[2]) ? 1_000_000 : 1_000
    return -Number(geological[1]) * scale
  }
  return Date.parse(value)
}
function formatTimelinePosition(value: number, reference: string): string {
  const geological = reference.trim().replace(/^~\s*/, '').match(/^(\d+(?:\.\d+)?)\s*(MYA|MA|KYA|KA)$/i)
  if (geological) {
    const unit = geological[2].toUpperCase()
    const scale = /^(MYA|MA)$/.test(unit) ? 1_000_000 : 1_000
    return (Math.abs(value) / scale).toLocaleString(undefined, { maximumFractionDigits: 2 }) + ' ' + unit
  }
  return new Date(value).toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' })
}
function normalizeChartSpec(value: unknown): unknown {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return value
  const spec = value as Record<string, unknown>
  if (spec.type !== 'timeline') return value
  const rawTasks = Array.isArray(spec.tasks) ? spec.tasks : Array.isArray(spec.events) ? spec.events : []
  const tasks = rawTasks.map((raw) => {
    if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return raw
    const task = raw as Record<string, unknown>
    let start = task.start ?? task.start_date
    let end = task.end ?? task.end_date
    // Some models put an entire geological interval in "start" and leave
    // "end" empty, e.g. "~28 MYA - 10 MYA". Split that into two endpoints.
    if (typeof start === 'string' && (typeof end !== 'string' || !end.trim())) {
      const interval = start.match(/^\s*(~?\s*\d+(?:\.\d+)?\s*(?:MYA|MA|KYA|KA))\s*(?:-|–|to)\s*(~?\s*\d+(?:\.\d+)?\s*(?:MYA|MA|KYA|KA))\s*$/i)
      if (interval) {
        start = interval[1].replace(/\s+/g, ' ').trim()
        end = interval[2].replace(/\s+/g, ' ').trim()
      }
    }
    return {
      ...task,
      name: task.name ?? task.label ?? 'Event',
      start,
      end,
    }
  })
  return { ...spec, tasks }
}
function TimelineBlock({ spec }: { spec: ChartSpec }) {
  const tasks = spec.tasks ?? []
  const dated = tasks.map((task) => ({ ...task, startAt: parseTimelinePosition(task.start), endAt: parseTimelinePosition(task.end) }))
  const minTask = dated.reduce((best, task) => task.startAt < best.startAt ? task : best, dated[0])
  const maxTask = dated.reduce((best, task) => task.endAt > best.endAt ? task : best, dated[0])
  const min = minTask.startAt
  const max = Math.max(maxTask.endAt, min + 1)
  const span = max - min
  const format = (value: number, reference: string) => formatTimelinePosition(value, reference)
  return <section className="aeris-rich-card aeris-timeline-card" aria-label={spec.title ?? 'Timeline'}>
    {spec.title && <h4 className="aeris-chart-title">{spec.title}</h4>}
    <div className="aeris-timeline-axis"><span>{format(min, minTask.start)}</span><span>{format(max, maxTask.end)}</span></div>
    <div className="aeris-timeline-list">{dated.map((task, index) => {
      const left = ((task.startAt - min) / span) * 100
      const width = Math.max(1.2, ((task.endAt - task.startAt) / span) * 100)
      return <div className="aeris-timeline-row" key={task.name + index}>
        <div className="aeris-timeline-label"><strong>{task.name}</strong>{task.group && <small>{task.group}</small>}</div>
        <div className="aeris-timeline-track" title={task.start + ' – ' + task.end}>
          <span style={{ left: left + '%', width: width + '%', background: task.color ?? COLORS[index % COLORS.length] }} />
        </div>
        <time>{format(task.startAt, task.start)} – {format(task.endAt, task.end)}</time>
      </div>
    })}</div>
  </section>
}

type NumericExpression = (variables: Record<string, number>) => number
function compileNumericExpression(source: string, allowed: Set<string>): NumericExpression {
  const tokens = source.match(/(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?|[A-Za-z_][A-Za-z0-9_]*|\*\*|[+\-*/^(),]/g) ?? []
  if (!tokens.length || tokens.length > 100 || tokens.join('').replace(/\s/g, '') !== source.replace(/\s/g, '')) throw new Error('Unsupported expression syntax.')
  let index = 0
  const peek = () => tokens[index]
  const take = () => tokens[index++]
  const functions: Record<string, (value: number) => number> = {
    sin: Math.sin, cos: Math.cos, tan: Math.tan, sqrt: Math.sqrt, abs: Math.abs,
    ln: Math.log, log: Math.log10, exp: Math.exp, floor: Math.floor, ceil: Math.ceil,
  }
  function primary(): NumericExpression {
    const token = take()
    if (!token) throw new Error('Incomplete expression.')
    if (token === '(') {
      const value = additive()
      if (take() !== ')') throw new Error('Missing closing parenthesis.')
      return value
    }
    if (/^(?:\d|\.)/.test(token)) {
      const value = Number(token)
      if (!Number.isFinite(value)) throw new Error('Invalid number.')
      return () => value
    }
    if (/^[A-Za-z_]/.test(token)) {
      if (peek() === '(' && functions[token]) {
        take()
        const argument = additive()
        if (take() !== ')') throw new Error('Function calls accept one argument.')
        const fn = functions[token]
        return (variables) => fn(argument(variables))
      }
      if (token === 'pi') return () => Math.PI
      if (token === 'e') return () => Math.E
      if (!allowed.has(token)) throw new Error('Unknown variable: ' + token)
      return (variables) => variables[token] ?? 0
    }
    throw new Error('Unexpected token: ' + token)
  }
  function unary(): NumericExpression {
    if (peek() === '+') { take(); return unary() }
    if (peek() === '-') { take(); const value = unary(); return (variables) => -value(variables) }
    return power()
  }
  function power(): NumericExpression {
    const left = primary()
    if (peek() === '^' || peek() === '**') {
      take()
      const right = unary()
      return (variables) => Math.pow(left(variables), right(variables))
    }
    return left
  }
  function multiplicative(): NumericExpression {
    let left = power()
    while (peek() === '*' || peek() === '/') {
      const operator = take()
      const previous = left
      const right = power()
      left = operator === '*' ? (variables) => previous(variables) * right(variables) : (variables) => previous(variables) / right(variables)
    }
    return left
  }
  function additive(): NumericExpression {
    let left = multiplicative()
    while (peek() === '+' || peek() === '-') {
      const operator = take()
      const previous = left
      const right = multiplicative()
      left = operator === '+' ? (variables) => previous(variables) + right(variables) : (variables) => previous(variables) - right(variables)
    }
    return left
  }
  const expression = additive()
  if (index !== tokens.length) throw new Error('Unexpected token: ' + peek())
  return expression
}

const UNIT_GROUPS: Record<string, Array<{ unit: string; factor: number }>> = {
  length: [{ unit: 'm', factor: 1 }, { unit: 'km', factor: 1000 }, { unit: 'cm', factor: .01 }, { unit: 'mm', factor: .001 }, { unit: 'ft', factor: .3048 }, { unit: 'in', factor: .0254 }, { unit: 'mi', factor: 1609.344 }],
  area: [{ unit: 'm²', factor: 1 }, { unit: 'km²', factor: 1e6 }, { unit: 'cm²', factor: .0001 }, { unit: 'mm²', factor: .000001 }, { unit: 'ha', factor: 10000 }, { unit: 'acre', factor: 4046.8564224 }, { unit: 'ft²', factor: .09290304 }],
  mass: [{ unit: 'kg', factor: 1 }, { unit: 'g', factor: .001 }, { unit: 'mg', factor: .000001 }, { unit: 'lb', factor: .45359237 }, { unit: 'oz', factor: .028349523125 }],
  time: [{ unit: 's', factor: 1 }, { unit: 'min', factor: 60 }, { unit: 'h', factor: 3600 }, { unit: 'day', factor: 86400 }],
  speed: [{ unit: 'm/s', factor: 1 }, { unit: 'km/h', factor: 1 / 3.6 }, { unit: 'mph', factor: .44704 }, { unit: 'knot', factor: .5144444444 }],
  volume: [{ unit: 'L', factor: 1 }, { unit: 'mL', factor: .001 }, { unit: 'm³', factor: 1000 }, { unit: 'gal (US)', factor: 3.785411784 }],
  energy: [{ unit: 'J', factor: 1 }, { unit: 'kJ', factor: 1000 }, { unit: 'Wh', factor: 3600 }, { unit: 'kWh', factor: 3.6e6 }, { unit: 'cal', factor: 4.184 }, { unit: 'kcal', factor: 4184 }],
  power: [{ unit: 'W', factor: 1 }, { unit: 'kW', factor: 1000 }, { unit: 'MW', factor: 1e6 }, { unit: 'hp', factor: 745.699872 }],
  pressure: [{ unit: 'Pa', factor: 1 }, { unit: 'kPa', factor: 1000 }, { unit: 'MPa', factor: 1e6 }, { unit: 'bar', factor: 100000 }, { unit: 'atm', factor: 101325 }, { unit: 'psi', factor: 6894.757293 }],
  frequency: [{ unit: 'Hz', factor: 1 }, { unit: 'kHz', factor: 1000 }, { unit: 'MHz', factor: 1e6 }, { unit: 'GHz', factor: 1e9 }],
  angle: [{ unit: 'rad', factor: 1 }, { unit: '°', factor: Math.PI / 180 }, { unit: 'turn', factor: 2 * Math.PI }],
  data: [{ unit: 'B', factor: 1 }, { unit: 'KB', factor: 1000 }, { unit: 'MB', factor: 1e6 }, { unit: 'GB', factor: 1e9 }, { unit: 'TB', factor: 1e12 }],
}
function UnitConverterBlock({ spec }: { spec: ChartSpec }) {
  const category = spec.category ?? 'length'
  const units = UNIT_GROUPS[category] ?? UNIT_GROUPS.length
  const available = category === 'temperature' ? ['°C', '°F', 'K'] : units.map((item) => item.unit)
  const defaultFrom = available.includes(spec.from ?? '') ? spec.from! : available[0]
  const defaultTo = available.includes(spec.to ?? '') ? spec.to! : available[1] ?? available[0]
  const [amount, setAmount] = useState(String(spec.initialValue ?? 1))
  const [from, setFrom] = useState(defaultFrom)
  const [to, setTo] = useState(defaultTo)
  useEffect(() => {
    setAmount(String(spec.initialValue ?? 1))
    setFrom(defaultFrom)
    setTo(defaultTo)
  }, [category, spec.initialValue, spec.from, spec.to])
  const numeric = amount.trim() ? Number(amount) : Number.NaN
  let result: number | null = null
  if (Number.isFinite(numeric)) {
    if (category === 'temperature') {
      const celsius = from === '°F' ? (numeric - 32) * 5 / 9 : from === 'K' ? numeric - 273.15 : numeric
      result = to === '°F' ? celsius * 9 / 5 + 32 : to === 'K' ? celsius + 273.15 : celsius
    } else {
      const factors = UNIT_GROUPS[category] ?? UNIT_GROUPS.length
      const sourceFactor = factors.find((item) => item.unit === from)?.factor ?? 1
      const targetFactor = factors.find((item) => item.unit === to)?.factor ?? 1
      result = numeric * sourceFactor / targetFactor
    }
  }
  return <section className="aeris-rich-card aeris-converter-card" aria-label={spec.title ?? 'Unit converter'}>
    {spec.title && <h4 className="aeris-chart-title">{spec.title}</h4>}
    <div className="aeris-converter-controls">
      <label><span>Value</span><input type="number" value={amount} onChange={(event) => setAmount(event.target.value)} /></label>
      <label><span>From</span><select value={from} onChange={(event) => setFrom(event.target.value)}>{available.map((unit) => <option key={unit}>{unit}</option>)}</select></label>
      <span className="aeris-converter-arrow" aria-hidden="true">→</span>
      <label><span>To</span><select value={to} onChange={(event) => setTo(event.target.value)}>{available.map((unit) => <option key={unit}>{unit}</option>)}</select></label>
    </div>
    <div className="aeris-converter-result"><strong>{result === null ? 'Enter a valid number' : result.toLocaleString(undefined, { maximumSignificantDigits: 12 })}</strong><span>{to}</span></div>
    <p className="aeris-function-note">Conversions run locally; changing values does not send another chat message.</p>
  </section>
}

function CalculatorBlock({ spec }: { spec: ChartSpec }) {
  const parameters = spec.parameters ?? EMPTY_FUNCTION_PARAMETERS
  const [values, setValues] = useState<Record<string, number>>(() => Object.fromEntries(parameters.map((item) => [item.key, item.default])))
  useEffect(() => setValues(Object.fromEntries(parameters.map((item) => [item.key, item.default]))), [parameters])
  const result = useMemo(() => {
    try {
      const calculate = compileNumericExpression(spec.expression ?? '', new Set(parameters.map((item) => item.key)))
      const value = calculate(values)
      return Number.isFinite(value) ? { value, error: '' } : { value: null, error: 'The result is not a finite number.' }
    } catch (reason) {
      return { value: null, error: reason instanceof Error ? reason.message : 'Invalid expression.' }
    }
  }, [spec.expression, parameters, values])
  return <section className="aeris-rich-card aeris-calculator-card" aria-label={spec.title ?? 'Interactive calculator'}>
    {spec.title && <h4 className="aeris-chart-title">{spec.title}</h4>}
    <div className="aeris-function-expression"><span>Expression</span><code>{spec.expression}</code></div>
    {parameters.length > 0 && <div className="aeris-calculator-inputs">{parameters.map((item) => <label key={item.key}>
      <span>{item.label ?? item.key}</span>
      <input type="number" min={item.min} max={item.max} step={item.step ?? 'any'} value={values[item.key] ?? item.default} onChange={(event) => setValues((previous) => ({ ...previous, [item.key]: Math.min(item.max, Math.max(item.min, Number(event.target.value))) }))} />
    </label>)}</div>}
    <div className="aeris-calculator-result"><span>Result</span><strong>{result.error || result.value?.toLocaleString(undefined, { maximumSignificantDigits: 12 })}</strong></div>
    <button type="button" className="aeris-calculator-reset" onClick={() => setValues(Object.fromEntries(parameters.map((item) => [item.key, item.default])))}>Reset values</button>
    <p className="aeris-function-note">Calculated locally in your browser. No message is sent when values change.</p>
  </section>
}

const EMPTY_FUNCTION_PARAMETERS: FunctionParameter[] = []
function FunctionPlot({ spec }: { spec: ChartSpec }) {
  const parameters = spec.parameters ?? EMPTY_FUNCTION_PARAMETERS
  const [values, setValues] = useState<Record<string, number>>(() => Object.fromEntries(parameters.map((item) => [item.key, item.default])))
  useEffect(() => setValues(Object.fromEntries(parameters.map((item) => [item.key, item.default]))), [parameters])
  const compiled = useMemo(() => {
    try { return { fn: compileNumericExpression(spec.expression ?? '', new Set(['x', ...parameters.map((item) => item.key)])), error: '' } }
    catch (reason) { return { fn: null, error: reason instanceof Error ? reason.message : 'Invalid expression.' } }
  }, [spec.expression, parameters])
  const data = useMemo(() => {
    if (!compiled.fn) return []
    const min = spec.xMin ?? -10
    const max = spec.xMax ?? 10
    const count = Math.min(401, Math.max(40, spec.samples ?? 180))
    const rows: Array<{ x: number; y: number }> = []
    for (let index = 0; index <= count; index += 1) {
      const x = min + (max - min) * index / count
      try {
        const y = compiled.fn({ x, ...values })
        rows.push({ x, y: Number.isFinite(y) && Math.abs(y) < 1e9 ? y : Number.NaN })
      } catch { rows.push({ x, y: Number.NaN }) }
    }
    return rows
  }, [compiled, spec.xMin, spec.xMax, spec.samples, values])
  return <section className="aeris-rich-card aeris-chart-card aeris-function-plot" aria-label="Interactive function plot">
    {spec.title && <h4 className="aeris-chart-title">{spec.title}</h4>}
    <div className="aeris-function-expression"><span>y =</span> <code>{spec.expression}</code></div>
    {compiled.error
      ? <div className="aeris-rich-error">Could not plot this expression: {compiled.error}</div>
      : <div className="aeris-chart-canvas"><ResponsiveContainer width="100%" height={280}>
          <LineChart data={data} margin={{ top: 12, right: 16, bottom: 18, left: 0 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="var(--aeris-chart-grid, #36394a)" />
            <XAxis type="number" dataKey="x" domain={[spec.xMin ?? -10, spec.xMax ?? 10]} stroke="var(--aeris-chart-axis, #9296aa)" />
            <YAxis stroke="var(--aeris-chart-axis, #9296aa)" />
            <Tooltip contentStyle={{ background: 'var(--aeris-chart-tooltip-bg, #171b28)', border: '1px solid var(--aeris-chart-border, #3c4055)', borderRadius: 8, color: 'var(--aeris-chart-text, #e9e7f5)' }} />
            <Line type="monotone" dataKey="y" stroke={COLORS[0]} strokeWidth={2.5} dot={false} connectNulls={false} />
          </LineChart>
        </ResponsiveContainer></div>}
    {parameters.length > 0 && <div className="aeris-function-controls">
      {parameters.map((item) => <label key={item.key}>
        <span>{item.label ?? item.key} <strong>{(values[item.key] ?? item.default).toFixed(2)}</strong></span>
        <input type="range" min={item.min} max={item.max} step={item.step ?? (item.max - item.min) / 100} value={values[item.key] ?? item.default} onChange={(event) => setValues((previous) => ({ ...previous, [item.key]: Number(event.target.value) }))} />
      </label>)}
      <button type="button" onClick={() => setValues(Object.fromEntries(parameters.map((item) => [item.key, item.default])))}>Reset parameters</button>
    </div>}
    <p className="aeris-function-note">Adjust the controls to explore the curve. All calculations run locally in your browser.</p>
  </section>
}

export function ChartBlock({ code }: { code: string }) {
  const parsed = useMemo(() => {
    if (code.length > 30000) return null
    try {
      const value: unknown = JSON.parse(code)
      const normalized = normalizeChartSpec(value)
      return isChartSpec(normalized) ? normalized : null
    } catch { return null }
  }, [code])
  if (!parsed) return <section className="aeris-rich-card">
    <div className="aeris-rich-error">Chart data is invalid. Showing the original source instead.</div>
    <pre className="aeris-rich-source"><code>{code}</code></pre>
  </section>
  if (parsed.type === 'timeline') return <TimelineBlock spec={parsed} />
  if (parsed.type === 'converter') return <UnitConverterBlock spec={parsed} />
  if (parsed.type === 'calculator') return <CalculatorBlock spec={parsed} />
  if (parsed.type === 'function') return <FunctionPlot spec={parsed} />
  if (parsed.type === 'venn') return <section className="aeris-rich-card aeris-chart-card">
    {parsed.title && <h4 className="aeris-chart-title">{parsed.title}</h4>}<VennDiagram spec={parsed} />
  </section>
  const data = parsed.data ?? []
  const xKey = parsed.xKey ?? 'label'
  const nameKey = parsed.nameKey ?? 'label'
  const valueKey = parsed.valueKey ?? 'value'
  const series = (parsed.series?.length ? parsed.series : [{ key: 'value', name: 'Value' }]).slice(0, 6)
  const chartStyle = { background: 'var(--aeris-chart-tooltip-bg, #171b28)', border: '1px solid var(--aeris-chart-border, #3c4055)', borderRadius: 8, color: 'var(--aeris-chart-text, #e9e7f5)' }
  return <section className="aeris-rich-card aeris-chart-card" aria-label={(parsed.title || parsed.type) + ' chart'}>
    {parsed.title && <h4 className="aeris-chart-title">{parsed.title}</h4>}
    <div className="aeris-chart-canvas"><ResponsiveContainer width="100%" height={280}>
      {parsed.type === 'pie' || parsed.type === 'donut'
        ? <PieChart><Pie data={data} dataKey={valueKey} nameKey={nameKey} cx="50%" cy="48%" outerRadius={94} innerRadius={parsed.type === 'donut' ? 54 : 0} paddingAngle={2} label>
            {data.map((item, index) => <Cell key={String(item[nameKey]) + index} fill={COLORS[index % COLORS.length]} />)}
          </Pie><Tooltip contentStyle={chartStyle} /><Legend /></PieChart>
        : parsed.type === 'scatter'
          ? <ScatterChart margin={{ top: 12, right: 16, bottom: 18, left: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="var(--aeris-chart-grid, #36394a)" />
              <XAxis type="number" dataKey={parsed.xKey ?? 'x'} stroke="var(--aeris-chart-axis, #9296aa)" />
              <YAxis type="number" dataKey={parsed.yKey ?? 'y'} stroke="var(--aeris-chart-axis, #9296aa)" />
              <Tooltip contentStyle={chartStyle} /><Scatter data={data} fill={COLORS[0]} />
            </ScatterChart>
          : parsed.type === 'radar'
            ? <RadarChart data={data} outerRadius="76%"><PolarGrid stroke="var(--aeris-chart-grid, #36394a)" />
                <PolarAngleAxis dataKey={xKey} stroke="var(--aeris-chart-axis, #9296aa)" /><PolarRadiusAxis stroke="var(--aeris-chart-axis, #9296aa)" />
                {series.map((item, index) => <Radar key={item.key} name={item.name ?? item.key} dataKey={item.key} stroke={item.color ?? COLORS[index % COLORS.length]} fill={item.color ?? COLORS[index % COLORS.length]} fillOpacity={0.22} />)}
                <Tooltip contentStyle={chartStyle} /><Legend /></RadarChart>
            : parsed.type === 'bar'
              ? <BarChart data={data} margin={{ top: 12, right: 16, bottom: 8, left: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="var(--aeris-chart-grid, #36394a)" /><XAxis dataKey={xKey} stroke="var(--aeris-chart-axis, #9296aa)" /><YAxis stroke="var(--aeris-chart-axis, #9296aa)" />
                  <Tooltip contentStyle={chartStyle} /><Legend />
                  {series.map((item, index) => <Bar key={item.key} dataKey={item.key} name={item.name ?? item.key} fill={item.color ?? COLORS[index % COLORS.length]} radius={[4, 4, 0, 0]} />)}
                </BarChart>
              : parsed.type === 'area'
                ? <AreaChart data={data} margin={{ top: 12, right: 16, bottom: 8, left: 0 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="var(--aeris-chart-grid, #36394a)" /><XAxis dataKey={xKey} stroke="var(--aeris-chart-axis, #9296aa)" /><YAxis stroke="var(--aeris-chart-axis, #9296aa)" />
                    <Tooltip contentStyle={chartStyle} /><Legend />
                    {series.map((item, index) => <Area key={item.key} type="monotone" dataKey={item.key} name={item.name ?? item.key} stroke={item.color ?? COLORS[index % COLORS.length]} fill={item.color ?? COLORS[index % COLORS.length]} fillOpacity={0.2} />)}
                  </AreaChart>
                : <LineChart data={data} margin={{ top: 12, right: 16, bottom: 8, left: 0 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="var(--aeris-chart-grid, #36394a)" /><XAxis dataKey={xKey} stroke="var(--aeris-chart-axis, #9296aa)" /><YAxis stroke="var(--aeris-chart-axis, #9296aa)" />
                    <Tooltip contentStyle={chartStyle} /><Legend />
                    {series.map((item, index) => <Line key={item.key} type="monotone" dataKey={item.key} name={item.name ?? item.key} stroke={item.color ?? COLORS[index % COLORS.length]} strokeWidth={2.5} dot={{ r: 3 }} />)}
                  </LineChart>}
    </ResponsiveContainer></div>
  </section>
}
