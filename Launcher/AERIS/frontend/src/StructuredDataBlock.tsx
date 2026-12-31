import { useState, type CSSProperties } from 'react'
import './StructuredDataBlock.css'

type JsonValue = null | boolean | number | string | JsonValue[] | { [key: string]: JsonValue }


type YamlLine = { indent: number; text: string; line: number }
function parseYamlScalar(raw: string): JsonValue {
  const value = raw.trim()
  if (!value) return ''
  if (value === 'null' || value === '~') return null
  if (value === 'true') return true
  if (value === 'false') return false
  if (/^-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?$/.test(value)) return Number(value)
  if (value.startsWith('"')) return JSON.parse(value) as string
  if (value.startsWith("'") && value.endsWith("'")) return value.slice(1, -1).replace(/''/g, "'")
  if (value.startsWith('{') || value.startsWith('[')) {
    try { return JSON.parse(value) as JsonValue } catch { throw new Error('Inline collections must use JSON syntax.') }
  }
  if (/^[&*!]|\s[&*!]/.test(value) || value === '|' || value === '>') throw new Error('YAML anchors, tags and block scalars are not supported in the safe preview.')
  return value.replace(/\s+#.*$/, '').trim()
}
function parseYamlSubset(source: string): JsonValue {
  const lines: YamlLine[] = source.split(/\r?\n/).map((raw, index) => ({
    indent: raw.match(/^\s*/)?.[0].replace(/\t/g, '  ').length ?? 0,
    text: raw.trim(),
    line: index + 1,
  })).filter((line) => line.text && !line.text.startsWith('#') && line.text !== '---' && line.text !== '...')
  if (!lines.length) return {}
  if (lines.length > 5000) throw new Error('This YAML has too many lines for the interactive preview.')
  let cursor = 0
  function parseBlock(indent: number, depth: number): JsonValue {
    if (depth > 20) throw new Error('YAML nesting exceeds the safe preview depth.')
    const isArray = lines[cursor]?.indent === indent && lines[cursor]?.text.startsWith('- ')
    if (isArray) {
      const output: JsonValue[] = []
      while (cursor < lines.length && lines[cursor].indent === indent && lines[cursor].text.startsWith('- ')) {
        const raw = lines[cursor].text.slice(2).trim()
        cursor += 1
        if (!raw) {
          if (cursor < lines.length && lines[cursor].indent > indent) output.push(parseBlock(lines[cursor].indent, depth + 1))
          else output.push(null)
          continue
        }
        const pair = raw.match(/^([^:]+):(?:\s+(.*))?$/)
        if (pair) {
          const object: Record<string, JsonValue> = {}
          const key = pair[1].trim().replace(/^['"]|['"]$/g, '')
          object[key] = pair[2] ? parseYamlScalar(pair[2]) : (cursor < lines.length && lines[cursor].indent > indent + 1 ? parseBlock(lines[cursor].indent, depth + 1) : null)
          while (cursor < lines.length && lines[cursor].indent > indent) {
            const childIndent = lines[cursor].indent
            const childPair = lines[cursor].text.match(/^([^:]+):(?:\s+(.*))?$/)
            if (!childPair) throw new Error('Unsupported YAML list item at line ' + lines[cursor].line)
            cursor += 1
            const childKey = childPair[1].trim().replace(/^['"]|['"]$/g, '')
            object[childKey] = childPair[2] ? parseYamlScalar(childPair[2]) : (cursor < lines.length && lines[cursor].indent > childIndent ? parseBlock(lines[cursor].indent, depth + 1) : null)
          }
          output.push(object)
        } else output.push(parseYamlScalar(raw))
        if (output.length > 5000) throw new Error('This YAML has too many values for the interactive preview.')
      }
      return output
    }
    const output: Record<string, JsonValue> = {}
    while (cursor < lines.length && lines[cursor].indent === indent && !lines[cursor].text.startsWith('- ')) {
      const current = lines[cursor]
      const pair = current.text.match(/^([^:]+):(?:\s+(.*))?$/)
      if (!pair) throw new Error('Expected a key/value pair at line ' + current.line)
      const key = pair[1].trim().replace(/^['"]|['"]$/g, '')
      if (!key || key.length > 200) throw new Error('Invalid YAML key at line ' + current.line)
      cursor += 1
      if (pair[2]) output[key] = parseYamlScalar(pair[2])
      else if (cursor < lines.length && lines[cursor].indent > indent) output[key] = parseBlock(lines[cursor].indent, depth + 1)
      else output[key] = null
      if (Object.keys(output).length > 5000) throw new Error('This YAML has too many keys for the interactive preview.')
    }
    return output
  }
  const parsed = parseBlock(lines[0].indent, 0)
  if (cursor !== lines.length) throw new Error('Unexpected indentation at line ' + lines[cursor].line)
  return parsed
}

function isContainer(value: JsonValue): value is JsonValue[] | { [key: string]: JsonValue } {
  return value !== null && typeof value === 'object'
}
function countNodes(value: JsonValue, max = 5000): number {
  const stack: Array<{ value: JsonValue; depth: number }> = [{ value, depth: 0 }]
  let count = 0
  while (stack.length) {
    const current = stack.pop()!
    count += 1
    if (count > max || current.depth > 20) return count
    if (Array.isArray(current.value)) {
      for (const child of current.value) stack.push({ value: child, depth: current.depth + 1 })
    } else if (current.value && typeof current.value === 'object') {
      for (const child of Object.values(current.value)) stack.push({ value: child, depth: current.depth + 1 })
    }
  }
  return count
}
function copyText(value: string) {
  if (navigator.clipboard?.writeText) void navigator.clipboard.writeText(value).catch(() => undefined)
}

function TreeNode({ name, value, depth = 0 }: { name: string; value: JsonValue; depth?: number }) {
  const [open, setOpen] = useState(depth === 0)
  const container = isContainer(value)
  const entries: Array<[string, JsonValue]> = Array.isArray(value)
    ? value.map((item, index) => [String(index), item])
    : container ? Object.entries(value) : []
  const kind = Array.isArray(value) ? 'Array' : 'Object'
  const summary = Array.isArray(value) ? entries.length + ' items' : entries.length + ' keys'
  const scalar = value === null ? 'null' : typeof value === 'string' ? JSON.stringify(value) : String(value)
  return <div className="aeris-json-node" style={{ '--json-depth': depth } as CSSProperties}>
    <div className="aeris-json-row">
      {container
        ? <button type="button" className="aeris-json-toggle" onClick={() => setOpen((current) => !current)} aria-expanded={open} aria-label={(open ? 'Collapse ' : 'Expand ') + name}>{open ? '▾' : '▸'}</button>
        : <span className="aeris-json-toggle-spacer" />}
      <span className="aeris-json-key">{name}</span>
      {container
        ? <><span className="aeris-json-kind">{kind}</span><span className="aeris-json-summary">{open ? '{' : summary}</span><button type="button" className="aeris-json-copy" onClick={() => copyText(JSON.stringify(value, null, 2))} title={'Copy ' + name}>Copy</button></>
        : <><span className={'aeris-json-scalar ' + (typeof value)}>{scalar}</span></>}
    </div>
    {container && open && <div className="aeris-json-children">
      {entries.map(([key, child]) => <TreeNode key={key} name={key} value={child} depth={depth + 1} />)}
      <div className="aeris-json-close">{Array.isArray(value) ? ']' : '}'}</div>
    </div>}
  </div>
}

export default function StructuredDataBlock({ code, format = 'json' }: { code: string; format?: 'json' | 'yaml' }) {
  const [copied, setCopied] = useState(false)
  let parsed: JsonValue | null = null
  let error = ''
  if (code.length > 150_000) error = 'This structured-data block is too large for the interactive viewer.'
  else {
    try {
      parsed = format === 'yaml' ? parseYamlSubset(code) : JSON.parse(code) as JsonValue
      if (countNodes(parsed) > 5000) error = 'This structured data contains too many nested values for the interactive viewer.'
    } catch (reason) {
      error = reason instanceof Error ? reason.message : 'Invalid JSON.'
    }
  }
  if (error || parsed === null && code.trim() !== 'null') {
    return <div className="aeris-json-fallback">
      <div className="aeris-json-fallback-label">{format.toUpperCase()} preview unavailable · source preserved</div>
      <pre>{code}</pre>
      {error && <small>{error}</small>}
    </div>
  }
  function copyAll() {
    copyText(JSON.stringify(parsed, null, 2))
    setCopied(true)
    window.setTimeout(() => setCopied(false), 1400)
  }
  return <section className="aeris-json-viewer" aria-label="Interactive JSON viewer">
    <div className="aeris-json-toolbar"><span>{format.toUpperCase()} · interactive tree</span><button type="button" onClick={copyAll}>{copied ? 'Copied' : 'Copy data'}</button></div>
    <div className="aeris-json-tree"><TreeNode name="root" value={parsed} /></div>
  </section>
}
