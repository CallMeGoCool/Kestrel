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
type ChartSpec = {
  type: 'bar' | 'line' | 'area' | 'pie' | 'donut' | 'scatter' | 'radar' | 'venn'
  title?: string
  data?: ChartRow[]
  xKey?: string
  yKey?: string
  nameKey?: string
  valueKey?: string
  series?: ChartSeries[]
  sets?: { name: string; count?: number }[]
  overlap?: string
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

let mermaidConfigured = false
export function MermaidBlock({ code }: { code: string }) {
  const generatedId = useId().replace(/[^a-zA-Z0-9_-]/g, '')
  const [svg, setSvg] = useState('')
  const [error, setError] = useState('')
  const [showSource, setShowSource] = useState(false)
  useEffect(() => {
    let active = true
    setSvg('')
    setError('')
    if (code.length > 20000) { setError('This diagram is too large to render.'); return () => { active = false } }
    if (!mermaidConfigured) {
      mermaid.initialize({
        startOnLoad: false, securityLevel: 'strict', theme: 'base',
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
    void mermaid.render('aeris-mermaid-' + generatedId, code)
      .then((result) => { if (active) setSvg(result.svg) })
      .catch((reason: unknown) => {
        if (active) setError(reason instanceof Error ? reason.message : 'This diagram could not be rendered.')
      })
    return () => { active = false }
  }, [code, generatedId])
  return <section className="aeris-rich-card aeris-diagram-card" aria-label="Diagram">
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
  </div>
}
function isChartSpec(value: unknown): value is ChartSpec {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return false
  const spec = value as Record<string, unknown>
  if (typeof spec.type !== 'string' || !['bar', 'line', 'area', 'pie', 'donut', 'scatter', 'radar', 'venn'].includes(spec.type)) return false
  if (typeof spec.title === 'string' && spec.title.length > 160) return false
  if (spec.overlap !== undefined && typeof spec.overlap !== 'string') return false
  if (spec.series !== undefined && (!Array.isArray(spec.series) || spec.series.length > 6 || !spec.series.every((item) => !!item && typeof item === 'object' && typeof (item as Record<string, unknown>).key === 'string'))) return false
  if (spec.type === 'venn') return Array.isArray(spec.sets) && spec.sets.length >= 2 && spec.sets.length <= 3 && spec.sets.every((set) => !!set && typeof set === 'object' && typeof (set as Record<string, unknown>).name === 'string')
  return Array.isArray(spec.data) && spec.data.length > 0 && spec.data.length <= 100 && spec.data.every((row) => !!row && typeof row === 'object' && !Array.isArray(row) && Object.values(row).every((item) => typeof item === 'string' || typeof item === 'number'))
}
export function ChartBlock({ code }: { code: string }) {
  const parsed = useMemo(() => {
    if (code.length > 30000) return null
    try { const value: unknown = JSON.parse(code); return isChartSpec(value) ? value : null }
    catch { return null }
  }, [code])
  if (!parsed) return <section className="aeris-rich-card">
    <div className="aeris-rich-error">Chart data is invalid. Showing the original source instead.</div>
    <pre className="aeris-rich-source"><code>{code}</code></pre>
  </section>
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
