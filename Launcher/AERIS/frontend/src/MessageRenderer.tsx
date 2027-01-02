import { useState, type ReactNode } from 'react'
import './MessageRenderer.css'
import { ChartBlock, GeometryBlock, MathExpression, MermaidBlock } from './RichContent'
import InteractiveTable from './InteractiveTable'
import StructuredDataBlock from './StructuredDataBlock'
import DiffBlock from './DiffBlock'

type ListNode = { ordered: boolean; markerType?: 'a' | 'A'; items: { text: string; continuation: string[]; children: ListNode[] }[] }
const KEYWORDS: Record<string, string> = {
  python: 'and as assert async await break class continue def del elif else except finally for from global if import in is lambda nonlocal not or pass raise return try while with yield self True False None',
  javascript: 'async await break case catch class const continue debugger default delete do else export extends false finally for from function if import in instanceof let new null of return static super switch this throw true try typeof var void while with yield',
  typescript: 'abstract any as asserts async await bigint boolean break case catch class const constructor continue debugger declare default delete do else enum export extends false finally for from function get if implements import in infer instanceof interface is keyof let module namespace never new null number object of package private protected public readonly require return set static string super switch symbol this throw true try type typeof undefined unique unknown var void while with yield',
  json: 'false null true',
  bash: 'case do done elif else esac fi for function if in select then time until while',
  powershell: 'begin break catch class continue data define do dynamicparam else elseif end enum exit filter finally for foreach from function if in param process return switch throw trap try until using var while workflow',
  sql: 'add all alter and any as asc backup between by case check column constraint create database default delete desc distinct drop else end exec exists foreign from full group having in index inner insert into is join key left like limit not null on or order outer primary procedure references right row select set table then top truncate union unique update values view when where',
  yaml: 'false null true yes no on off',
  c: 'auto break case char const continue default do double else enum extern float for goto if inline int long register restrict return short signed sizeof static struct switch typedef union unsigned void volatile while',
  cpp: 'alignas alignof and asm auto bool break case catch char class const constexpr continue decltype default delete do double else enum explicit export extern false float for friend goto if inline int long mutable namespace new noexcept not nullptr operator private protected public register return short signed sizeof static static_assert struct switch template this thread_local throw true try typedef typeid typename union unsigned using virtual void volatile wchar_t while',
  java: 'abstract assert boolean break byte case catch char class const continue default do double else enum extends final finally float for if implements import instanceof int interface long native new package private protected public return short static strictfp super switch synchronized this throw throws transient try void volatile while',
  csharp: 'abstract as base bool break byte case catch char checked class const continue decimal default delegate do double else enum event explicit extern false finally fixed float for foreach goto if implicit in int interface internal is lock long namespace new null object operator out override params private protected public readonly ref return sbyte sealed short sizeof stackalloc static string struct switch this throw true try typeof uint ulong unchecked unsafe ushort using virtual void volatile while',
  go: 'break case chan const continue default defer else fallthrough for func go goto if import interface map package range return select struct switch type var',
  rust: 'as async await break const continue crate dyn else enum extern false fn for if impl in let loop match mod move mut pub ref return self Self static struct super trait true type unsafe use where while',
  ruby: 'alias and begin BEGIN break case class def defined do else elsif END end ensure false for if in module next nil not or redo rescue retry return self super then true undef unless until when while yield'}
function languageName(language: string) {
  const value = language.toLowerCase().trim()
  if (['js', 'jsx', 'mjs', 'cjs'].includes(value)) return 'javascript'
  if (['ts', 'tsx'].includes(value)) return 'typescript'
  if (['py', 'pyw'].includes(value)) return 'python'
  if (['ps1', 'psm1', 'pwsh'].includes(value)) return 'powershell'
  if (['sh', 'zsh', 'shell', 'console', 'terminal'].includes(value)) return 'bash'
  if (['c++', 'cc', 'cxx', 'hpp', 'hxx'].includes(value)) return 'cpp'
  if (['h'].includes(value)) return 'c'
  if (['cs'].includes(value)) return 'csharp'
  if (['rs'].includes(value)) return 'rust'
  if (['rb'].includes(value)) return 'ruby'
  if (['golang'].includes(value)) return 'go'
  if (value === 'yml') return 'yaml'
  if (value === 'htm') return 'html'
  return value || 'text'
}
function isChartPayload(code: string): boolean {
  if (code.length > 30000) return false
  try {
    const value: unknown = JSON.parse(code)
    if (!value || typeof value !== 'object' || Array.isArray(value)) return false
    const type = (value as Record<string, unknown>).type
    return typeof type === 'string' && ['bar', 'line', 'area', 'pie', 'donut', 'scatter', 'radar', 'venn', 'function', 'timeline', 'calculator', 'converter'].includes(type)
  } catch { return false }
}
function isLegacyVennPayload(code: string): boolean {
  return /^\s*vennDiagram\b/i.test(code)
}
function isDiagramPayload(code: string): boolean {
  const sample = code.trim()
  if (/^\\s*vennDiagram\\b/i.test(sample)) return true
  if (/^(?:cladogram|phylogenetic[_ -]?(?:tree|diagram)|phylogeny)\b/i.test(sample)) return true
  // Mermaid supports many diagram families. Detect the directive even when a
  // model forgets to label its fenced block as ```mermaid.
  return /^(?:flowchart|graph|sequencediagram|classdiagram|statediagram(?:-v2)?|erdiagram|gantt|journey|pie|gitgraph|mindmap|timeline|quadrantchart|requirementdiagram|c4(?:context|container|component|dynamic|deployment)|sankey(?:-beta)?|block(?:-beta)?|packet(?:-beta)?|architecture(?:-beta)?|xychart(?:-beta)?|kanban|radar(?:-beta)?|treemap(?:-beta)?)\b/im.test(sample)
}
function inferLanguage(code: string, language: string) {
  if (language && language !== 'text') return language
  const sample = code.trim()
  if (/^(?:\{|\[)[\s\S]*["']?\w+["']?\s*:/m.test(sample) && /[}\]]$/.test(sample)) return 'json'
  if (/^\s*(?:def |class |from \w+ import |import \w+|print\()/m.test(sample)) return 'python'
  if (/^\s*(?:const |let |function |export |import .* from |interface |type )/m.test(sample)) return 'typescript'
  if (/^\s*(?:\$[\w:]+\s*=|Write-Host\b|Get-\w+\b|param\s*\()/im.test(sample)) return 'powershell'
  if (/^\s*(?:#!.*(?:bash|sh)|(?:echo|cd|grep|sudo|npm|git|python)\s)/m.test(sample)) return 'bash'
  return language || 'text'
}
function highlightCode(code: string, language: string): ReactNode[] {
  const lang = languageName(language)
  const words = KEYWORDS[lang]
  const keywordPattern = words ? words.split(' ').filter(Boolean).join('|') : ''
  const lineComment = ['python', 'bash', 'powershell', 'yaml', 'ruby'].includes(lang) ? '#[^\\n]*' : lang === 'sql' ? '--[^\\n]*' : lang === 'html' ? '<!--[\\s\\S]*?-->' : '\\/\\/[^\\n]*'
  const pattern = new RegExp(
    '(' + lineComment + '|\\/\\*[\\s\\S]*?\\*\\/)' +
    '|("(?:\\\\.|[^"\\\\])*"|\\x27(?:\\\\.|[^\\x27\\\\])*\\x27|\\x60(?:\\\\.|[^\\x60\\\\])*\\x60)' +
    '|(\\b\\d+(?:\\.\\d+)?\\b)' +
    '|(\\b(?:' + (keywordPattern || '(?!)') + ')\\b)' +
    '|(\\b[A-Za-z_$][\\w$]*(?=\\s*\\())' +
    '|(<\\/?[A-Za-z][^>]*>)' +
    '|([{}[\\]();,.])' +
    '|(===|!==|=>|==|!=|<=|>=|\\+\\+|--|&&|\\|\\||\\?\\?|\\+=|-=|\\*=|\\/=|[=+\\-*\\/%<>!&|?:])',
    'g',
  )
  const output: ReactNode[] = []
  let last = 0
  let match: RegExpExecArray | null
  while ((match = pattern.exec(code)) !== null) {
    if (match.index > last) output.push(code.slice(last, match.index))
    const kind = match[1] ? 'comment' : match[2] ? 'string' : match[3] ? 'number' : match[4] ? 'keyword' : match[5] ? 'function' : match[6] ? 'tag' : match[7] ? 'punctuation' : 'operator'
    output.push(<span className={'syntax-' + kind} key={match.index}>{match[0]}</span>)
    last = match.index + match[0].length
  }
  if (last < code.length) output.push(code.slice(last))
  return output
}
function CodeBlock({ code, language }: { code: string; language: string }) {
  const [copied, setCopied] = useState(false)
  const [expanded, setExpanded] = useState(false)
  const [wrap, setWrap] = useState(false)
  const lang = inferLanguage(code, language)
  const lines = code.replace(/\n$/, '').split('\n')
  const collapsible = lines.length > 18
  const visibleLines = collapsible && !expanded ? lines.slice(0, 14) : lines
  async function copyCode() {
    try {
      if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(code)
      } else {
        const fallback = document.createElement('textarea')
        fallback.value = code
        fallback.setAttribute('readonly', '')
        fallback.style.position = 'fixed'
        fallback.style.opacity = '0'
        document.body.appendChild(fallback)
        fallback.select()
        const copied = document.execCommand('copy')
        fallback.remove()
        if (!copied) throw new Error('Clipboard copy is unavailable.')
      }
      setCopied(true)
      window.setTimeout(() => setCopied(false), 1600)
    } catch { setCopied(false) }
  }
  return <div className="aeris-code-block">
    <div className="aeris-code-toolbar">
      <span className="aeris-code-language">{lang === 'text' ? 'Code' : lang}</span>
      <div className="aeris-code-actions">
        <button type="button" className={'aeris-code-tool' + (wrap ? ' is-active' : '')} onClick={() => setWrap((value) => !value)} aria-pressed={wrap} title={wrap ? 'Disable line wrapping' : 'Wrap long lines'}>Wrap</button>
        <button type="button" className="aeris-code-copy" onClick={() => void copyCode()} title="Copy code" aria-label={copied ? "Code copied" : "Copy code"}><span aria-hidden="true">{copied ? '✓' : '▢'}</span>{copied ? 'Copied' : 'Copy'}</button>
      </div>
    </div>
    <pre className={'aeris-code-pre' + (wrap ? ' is-wrapped' : '')}><code>{visibleLines.map((line, index) => <span className="aeris-code-line" key={index}><span className="aeris-code-line-number" aria-hidden="true">{index + 1}</span><span className="aeris-code-line-content">{highlightCode(line, lang)}</span></span>)}</code></pre>
    {collapsible && <button type="button" className="aeris-code-expand" onClick={() => setExpanded((value) => !value)} aria-expanded={expanded}>{expanded ? 'Show fewer lines' : 'Show all ' + lines.length + ' lines'} <span aria-hidden="true">{expanded ? '↑' : '↓'}</span></button>}
  </div>
}
export function CodePreview({ code, language }: { code: string; language: string }) {
  return <CodeBlock code={code} language={language} />
}

function highlightSearchText(value: string, prefix: string, query: string): ReactNode[] {
  if (!query.trim()) return [value]
  const escaped = query.trim().replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
  const parts = value.split(new RegExp('(' + escaped + ')', 'ig'))
  return parts.map((part, index) => part.toLocaleLowerCase() === query.trim().toLocaleLowerCase()
    ? <mark className="aeris-search-highlight" key={prefix + '-hit-' + index}>{part}</mark>
    : part)
}
function renderInlinePlain(text: string, prefix: string, searchQuery = ''): ReactNode[] {
  const pattern = /(\x60+)(.+?)\1|\*\*(.+?)\*\*|__(.+?)__|~~(.+?)~~|\*([^*\n]+)\*|_([^_\n]+)_|\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)|(https?:\/\/[^\s<]+)/g
  const output: ReactNode[] = []
  let last = 0
  let match: RegExpExecArray | null
  while ((match = pattern.exec(text)) !== null) {
    if (match.index > last) output.push(...highlightSearchText(text.slice(last, match.index), prefix + '-plain-' + last, searchQuery))
    if (match[2]) output.push(<code className="aeris-inline-code" key={prefix + match.index}>{highlightSearchText(match[2], prefix + '-code-' + match.index, searchQuery)}</code>)
    else if (match[3] || match[4]) output.push(<strong key={prefix + match.index}>{highlightSearchText(match[3] ?? match[4] ?? '', prefix + '-strong-' + match.index, searchQuery)}</strong>)
    else if (match[5]) output.push(<del key={prefix + match.index}>{highlightSearchText(match[5], prefix + '-del-' + match.index, searchQuery)}</del>)
    else if (match[6] || match[7]) output.push(<em key={prefix + match.index}>{highlightSearchText(match[6] ?? match[7] ?? '', prefix + '-em-' + match.index, searchQuery)}</em>)
    else if (match[8] && match[9]) output.push(<a href={match[9]} target="_blank" rel="noreferrer" key={prefix + match.index}>{highlightSearchText(match[8], prefix + '-link-' + match.index, searchQuery)}</a>)
    else if (match[10]) {
      const url = match[10].replace(/[),.!?]+$/, '')
      output.push(<a href={url} target="_blank" rel="noreferrer" key={prefix + match.index}>{highlightSearchText(url, prefix + '-url-' + match.index, searchQuery)}</a>)
      if (url.length < match[10].length) output.push(match[10].slice(url.length))
    }
    last = match.index + match[0].length
  }
  if (last < text.length) output.push(...highlightSearchText(text.slice(last), prefix + '-plain-' + last, searchQuery))
  return output
}

function renderInline(text: string, prefix: string, searchQuery = ''): ReactNode[] {
  const pattern = /(\$\$[\s\S]+?\$\$|\\\[[\s\S]+?\\\]|\$\$(?!\$)[^\n]+?\$\$|(?<!\\)\$(?!\$)(?:\\.|[^$\n])+?\$(?!\$)|\\\([\s\S]+?\\\))/g
  const output: ReactNode[] = []
  let last = 0
  let match: RegExpExecArray | null
  while ((match = pattern.exec(text)) !== null) {
    if (match.index > last) output.push(...renderInlinePlain(text.slice(last, match.index), prefix + '-plain-' + last, searchQuery))
    const token = match[0]
    const display = token.startsWith('$$') || token.startsWith('\\[')
    const expression = token.startsWith('$$') ? token.slice(2, -2)
      : token.startsWith('\\[') ? token.slice(2, -2)
        : token.startsWith('\\(') ? token.slice(2, -2) : token.slice(1, -1)
    output.push(<MathExpression expression={expression} display={display} key={prefix + '-math-' + match.index} />)
    last = match.index + token.length
  }
  if (last < text.length) output.push(...renderInlinePlain(text.slice(last), prefix + '-plain-' + last, searchQuery))
  return output
}

function splitTableRow(line: string) {
  return line.trim().replace(/^\|/, '').replace(/\|$/, '').split(/(?<!\\)\|/).map((cell) => cell.trim().replace(/\\\|/g, '|'))
}
function isTableDivider(line: string) {
  return /^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)+\|?\s*$/.test(line)
}
function isBlockStart(lines: string[], index: number) {
  const line = lines[index] ?? ''
  return /^\s{0,3}(\x60{3,}|~{3,})/.test(line) || /^\s{0,3}#{1,6}\s/.test(line) || /^\s{0,3}>\s?/.test(line)
    || /^\s{0,3}(?:[-*_]\s*){3,}$/.test(line) || /^\s{0,3}(?:[-+*]|\d+[.)]|[a-zA-Z][.)])\s+/.test(line)
    || line.trimStart().startsWith(String.fromCharCode(36).repeat(2)) || line.trimStart().startsWith('\\[') || (index + 1 < lines.length && line.includes('|') && isTableDivider(lines[index + 1]))
}
function parseList(lines: string[], start: number): { node: ListNode; next: number } {
  const first = lines[start].match(/^(\s*)([-+*]|\d+[.)]|[a-zA-Z][.)])\s+(.*)$/)!
  const baseIndent = first[1].length
  const ordered = /^\d|^[a-zA-Z][.)]$/.test(first[2])
  const markerType = /^[a-z]/.test(first[2]) ? 'a' : /^[A-Z]/.test(first[2]) ? 'A' : undefined
  let index = start
  const items: ListNode['items'] = []
  while (index < lines.length) {
    const match = lines[index].match(/^(\s*)([-+*]|\d+[.)]|[a-zA-Z][.)])\s+(.*)$/)
    if (!match || match[1].length !== baseIndent || (/^\d|^[a-zA-Z][.)]$/.test(match[2])) !== ordered) break
    const item = { text: match[3], continuation: [] as string[], children: [] as ListNode[] }
    index += 1
    while (index < lines.length) {
      const next = lines[index]
      const nested = next.match(/^(\s*)([-+*]|\d+[.)]|[a-zA-Z][.)])\s+(.*)$/)
      if (nested) {
        if (nested[1].length > baseIndent) {
          const child = parseList(lines, index)
          item.children.push(child.node)
          index = child.next
          continue
        }
        break
      }
      if (!next.trim()) {
        const lookahead = lines.slice(index + 1).find((line) => line.trim())
        const nextMatch = lookahead?.match(/^(\s*)([-+*]|\d+[.)]|[a-zA-Z][.)])\s+/)
        if (nextMatch && nextMatch[1].length >= baseIndent) { index += 1; continue }
        break
      }
      const indent = next.match(/^\s*/)?.[0].length ?? 0
      if (indent > baseIndent) { item.continuation.push(next.trim()); index += 1; continue }
      break
    }
    items.push(item)
  }
  return { node: { ordered, markerType, items }, next: index }
}
function renderList(node: ListNode, prefix: string, searchQuery = ''): ReactNode {
  const Tag = node.ordered ? 'ol' : 'ul'
  return <Tag key={prefix} {...(node.markerType ? { type: node.markerType } : {})}>{node.items.map((item, index) => {
    const task = item.text.match(/^\[([ xX])\]\s+(.*)$/)
    return <li key={prefix + '-' + index}>
      {task ? <><span className="aeris-task-box" aria-label={task[1] === ' ' ? 'Not completed' : 'Completed'}>{task[1] === ' ' ? ' ' : '✓'}</span>{renderInline(task[2], prefix + index, searchQuery)}</> : renderInline(item.text, prefix + index, searchQuery)}
      {item.continuation.length > 0 && <div className="aeris-list-continuation">{renderBlocks(item.continuation, prefix + index + '-c', searchQuery)}</div>}
      {item.children.map((child, childIndex) => renderList(child, prefix + index + '-n' + childIndex, searchQuery))}
    </li>
  })}</Tag>
}
function renderBlocks(sourceLines: string[], prefix: string, searchQuery = ''): ReactNode[] {
  const nodes: ReactNode[] = []
  let index = 0
  while (index < sourceLines.length) {
    const line = sourceLines[index]
    if (!line.trim()) { index += 1; continue }
    const displayMath = line.match(/^\s{0,3}(\$\$|\\\[)\s*(.*)$/)
    if (displayMath) {
      const opening = displayMath[1]
      const closing = opening === '$$' ? '$$' : '\\]'
      let expression = displayMath[2] ?? ''
      const closeAt = expression.indexOf(closing)
      if (closeAt >= 0) {
        expression = expression.slice(0, closeAt)
        index += 1
      } else {
        const parts = [expression]
        index += 1
        while (index < sourceLines.length) {
          const closeIndex = sourceLines[index].indexOf(closing)
          if (closeIndex >= 0) {
            parts.push(sourceLines[index].slice(0, closeIndex))
            index += 1
            break
          }
          parts.push(sourceLines[index])
          index += 1
        }
        expression = parts.join('\n')
      }
      nodes.push(<MathExpression expression={expression.trim()} display key={prefix + '-display-math-' + index} />)
      continue
    }
    const fence = line.match(/^\s{0,3}(\x60{3,}|~{3,})\s*([^\s\x60]*)?.*$/)
    if (fence) {
      const codeLines: string[] = []
      index += 1
      const close = new RegExp('^\\s{0,3}' + fence[1][0] + '{' + fence[1].length + ',}\\s*$')
      while (index < sourceLines.length && !close.test(sourceLines[index])) { codeLines.push(sourceLines[index]); index += 1 }
      if (index < sourceLines.length) index += 1
      const code = codeLines.join('\n')
      const language = (fence[2] ?? '').toLowerCase()
      if (language === 'mermaid' || language === 'diagram' || isDiagramPayload(code)) nodes.push(<MermaidBlock code={code} key={prefix + '-mermaid-' + index} />)
      else if (language === 'chart' || language === 'aeris-chart' || isChartPayload(code)) nodes.push(<ChartBlock code={code} key={prefix + '-chart-' + index} />)
      else if (language === 'json') nodes.push(<StructuredDataBlock code={code} key={prefix + '-json-' + index} />)
      else if (language === 'yaml' || language === 'yml') nodes.push(<StructuredDataBlock code={code} format="yaml" key={prefix + '-yaml-' + index} />)
      else if (language === 'tsv' || language === 'tab-separated' || language === 'tab-separated-values') {
        const rows = code.split(/\r?\n/).filter((row) => row.length > 0).map((row) => row.split('\t'))
        if (rows.length > 1 && rows[0].length > 1) {
          const width = Math.max(...rows.map((row) => row.length))
          const padded = rows.map((row) => Array.from({ length: width }, (_, column) => row[column] ?? ''))
          nodes.push(<InteractiveTable headers={padded[0]} rows={padded.slice(1)} renderCell={(value, cellKey) => renderInline(value, prefix + '-tsv-' + cellKey, searchQuery)} label="Pasted spreadsheet table" key={prefix + '-tsv-' + index} />)
        } else nodes.push(<CodeBlock code={code} language={language} key={prefix + '-tsv-fallback-' + index} />)
      }
            else if (language === 'geometry' || language === 'aeris-geometry') nodes.push(<GeometryBlock code={code} key={prefix + '-geometry-' + index} />)
      else if (language === 'diff' || language === 'patch') nodes.push(<DiffBlock code={code} key={prefix + '-diff-' + index} />)
      else nodes.push(<CodeBlock code={code} language={language} key={prefix + '-code-' + index}/>)
      continue
    }
    const heading = line.match(/^\s{0,3}(#{1,6})\s+(.*)$/)
    if (heading) {
      const content = heading[2].replace(/\s+#+\s*$/, '')
      const tags = ['h1', 'h2', 'h3', 'h4', 'h5', 'h6'] as const
      const Tag = tags[heading[1].length - 1]
      nodes.push(<Tag className="aeris-md-heading" key={prefix + '-h-' + index}>{renderInline(content, prefix + index, searchQuery)}</Tag>)
      index += 1
      continue
    }
    if (/^\s{0,3}(?:[-*_]\s*){3,}$/.test(line)) { nodes.push(<hr className="aeris-md-rule" key={prefix + '-hr-' + index}/>); index += 1; continue }
    if (/^\s{0,3}>\s?/.test(line)) {
      const quote: string[] = []
      while (index < sourceLines.length && /^\s{0,3}>\s?/.test(sourceLines[index])) { quote.push(sourceLines[index].replace(/^\s{0,3}>\s?/, '')); index += 1 }
      nodes.push(<blockquote className="aeris-md-quote" key={prefix + '-quote-' + index}>{renderBlocks(quote, prefix + '-q-' + index, searchQuery)}</blockquote>)
      continue
    }
    if (index + 1 < sourceLines.length && line.includes('|') && isTableDivider(sourceLines[index + 1])) {
      const headers = splitTableRow(line)
      const rows: string[][] = []
      index += 2
      while (index < sourceLines.length && sourceLines[index].trim() && sourceLines[index].includes('|')) { rows.push(splitTableRow(sourceLines[index])); index += 1 }
      nodes.push(<InteractiveTable headers={headers} rows={rows} key={prefix + '-table-' + index} label={'Markdown table with ' + headers.length + ' columns and ' + rows.length + ' rows'} renderCell={(value, key) => renderInline(value, prefix + '-table-' + key, searchQuery)} />)
      continue
    }
    if (/^\s{0,3}(?:[-+*]|\d+[.)]|[a-zA-Z][.)])\s+/.test(line)) {
      const list = parseList(sourceLines, index)
      nodes.push(renderList(list.node, prefix + '-list-' + index, searchQuery))
      index = Math.max(index + 1, list.next)
      continue
    }
    const paragraph = [line]
    index += 1
    while (index < sourceLines.length && sourceLines[index].trim() && !isBlockStart(sourceLines, index)) { paragraph.push(sourceLines[index]); index += 1 }
    nodes.push(<p className="aeris-md-paragraph" key={prefix + '-p-' + index}>{paragraph.map((part, partIndex) => <span key={partIndex}>{partIndex > 0 && <br/>}{renderInline(part, prefix + index + '-' + partIndex, searchQuery)}</span>)}</p>)
  }
  return nodes
}
export default function MessageRenderer({ content, searchQuery = '' }: { content: string; searchQuery?: string }) {
  return <div className="aeris-markdown">{renderBlocks(content.replace(/\r\n?/g, '\n').split('\n'), 'md', searchQuery)}</div>
}
