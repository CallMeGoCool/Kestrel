import { useState, type ReactNode } from 'react'
import './MessageRenderer.css'

type ListNode = { ordered: boolean; items: { text: string; continuation: string[]; children: ListNode[] }[] }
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
  const lang = inferLanguage(code, language)
  const lines = code.replace(/\n$/, '').split('\n')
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
    <div className="aeris-code-toolbar"><span className="aeris-code-language">{lang === 'text' ? 'Code' : lang}</span><button type="button" className="aeris-code-copy" onClick={() => void copyCode()} title="Copy code" aria-label={copied ? "Code copied" : "Copy code"}><span aria-hidden="true">{copied ? '✓' : '▢'}</span>{copied ? 'Copied' : 'Copy'}</button></div>
    <pre className="aeris-code-pre"><code>{lines.map((line, index) => <span className="aeris-code-line" key={index}>{lines.length > 8 && <span className="aeris-code-line-number" aria-hidden="true">{index + 1}</span>}<span className="aeris-code-line-content">{highlightCode(line, lang)}</span></span>)}</code></pre>
  </div>
}
function renderInlinePlain(text: string, prefix: string): ReactNode[] {
  const pattern = /(\x60+)(.+?)\1|\*\*(.+?)\*\*|__(.+?)__|~~(.+?)~~|\*([^*\n]+)\*|_([^_\n]+)_|\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)|(https?:\/\/[^\s<]+)/g
  const output: ReactNode[] = []
  let last = 0
  let match: RegExpExecArray | null
  while ((match = pattern.exec(text)) !== null) {
    if (match.index > last) output.push(text.slice(last, match.index))
    if (match[2]) output.push(<code className="aeris-inline-code" key={prefix + match.index}>{match[2]}</code>)
    else if (match[3] || match[4]) output.push(<strong key={prefix + match.index}>{match[3] ?? match[4]}</strong>)
    else if (match[5]) output.push(<del key={prefix + match.index}>{match[5]}</del>)
    else if (match[6] || match[7]) output.push(<em key={prefix + match.index}>{match[6] ?? match[7]}</em>)
    else if (match[8] && match[9]) output.push(<a href={match[9]} target="_blank" rel="noreferrer" key={prefix + match.index}>{match[8]}</a>)
    else if (match[10]) {
      const url = match[10].replace(/[),.!?]+$/, '')
      output.push(<a href={url} target="_blank" rel="noreferrer" key={prefix + match.index}>{url}</a>)
      if (url.length < match[10].length) output.push(match[10].slice(url.length))
    }
    last = match.index + match[0].length
  }
  if (last < text.length) output.push(text.slice(last))
  return output
}

function renderMath(expression: string): string {
  const symbols: Record<string, string> = {
    to: '→', rightarrow: '→', leftarrow: '←', leftrightarrow: '↔',
    times: '×', cdot: '·', approx: '≈', leq: '≤', le: '≤',
    geq: '≥', ge: '≥', neq: '≠', pm: '±', infty: '∞',
    pi: 'π', alpha: 'α', beta: 'β', theta: 'θ', lambda: 'λ',
    mu: 'μ', Delta: 'Δ', sigma: 'σ', sum: '∑', int: '∫',
  }
  let value = expression.trim()
  value = value.replace(/\\frac\{([^{}]+)\}\{([^{}]+)\}/g, '($1)/($2)')
  value = value.replace(/\\sqrt\{([^{}]+)\}/g, '√($1)')
  value = value.replace(/\\(?:text|mathrm)\{([^{}]*)\}/g, '$1')
  value = value.replace(/\\([A-Za-z]+)\b/g, (match, name: string) => symbols[name] ?? match)
  return value.replace(/\s+/g, ' ').trim()
}
function renderInline(text: string, prefix: string): ReactNode[] {
  const segments = text.split(/(\$\$?[^$\n]+\$\$?|\\\([^\n]*?\\\))/g)
  return segments.flatMap((segment, index) => {
    const isDollarMath = segment.startsWith('
  return line.trim().replace(/^\|/, '').replace(/\|$/, '').split(/(?<!\\)\|/).map((cell) => cell.trim().replace(/\\\|/g, '|'))
}
function isTableDivider(line: string) {
  return /^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)+\|?\s*$/.test(line)
}
function isBlockStart(lines: string[], index: number) {
  const line = lines[index] ?? ''
  return /^\s{0,3}(\x60{3,}|~{3,})/.test(line) || /^\s{0,3}#{1,6}\s/.test(line) || /^\s{0,3}>\s?/.test(line)
    || /^\s{0,3}(?:[-*_]\s*){3,}$/.test(line) || /^\s{0,3}(?:[-+*]|\d+[.)])\s+/.test(line)
    || (index + 1 < lines.length && line.includes('|') && isTableDivider(lines[index + 1]))
}
function parseList(lines: string[], start: number): { node: ListNode; next: number } {
  const first = lines[start].match(/^(\s*)([-+*]|\d+[.)])\s+(.*)$/)!
  const baseIndent = first[1].length
  const ordered = /^\d/.test(first[2])
  let index = start
  const items: ListNode['items'] = []
  while (index < lines.length) {
    const match = lines[index].match(/^(\s*)([-+*]|\d+[.)])\s+(.*)$/)
    if (!match || match[1].length !== baseIndent || /^\d/.test(match[2]) !== ordered) break
    const item = { text: match[3], continuation: [] as string[], children: [] as ListNode[] }
    index += 1
    while (index < lines.length) {
      const next = lines[index]
      const nested = next.match(/^(\s*)([-+*]|\d+[.)])\s+(.*)$/)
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
        const nextMatch = lookahead?.match(/^(\s*)([-+*]|\d+[.)])\s+/)
        if (nextMatch && nextMatch[1].length >= baseIndent) { index += 1; continue }
        break
      }
      const indent = next.match(/^\s*/)?.[0].length ?? 0
      if (indent > baseIndent) { item.continuation.push(next.trim()); index += 1; continue }
      break
    }
    items.push(item)
  }
  return { node: { ordered, items }, next: index }
}
function renderList(node: ListNode, prefix: string): ReactNode {
  const Tag = node.ordered ? 'ol' : 'ul'
  return <Tag key={prefix}>{node.items.map((item, index) => {
    const task = item.text.match(/^\[([ xX])\]\s+(.*)$/)
    return <li key={prefix + '-' + index}>
      {task ? <><span className="aeris-task-box" aria-label={task[1] === ' ' ? 'Not completed' : 'Completed'}>{task[1] === ' ' ? ' ' : '✓'}</span>{renderInline(task[2], prefix + index)}</> : renderInline(item.text, prefix + index)}
      {item.continuation.length > 0 && <div className="aeris-list-continuation">{renderBlocks(item.continuation, prefix + index + '-c')}</div>}
      {item.children.map((child, childIndex) => renderList(child, prefix + index + '-n' + childIndex))}
    </li>
  })}</Tag>
}
function renderBlocks(sourceLines: string[], prefix: string): ReactNode[] {
  const nodes: ReactNode[] = []
  let index = 0
  while (index < sourceLines.length) {
    const line = sourceLines[index]
    if (!line.trim()) { index += 1; continue }
    const fence = line.match(/^\s{0,3}(\x60{3,}|~{3,})\s*([^\s\x60]*)?.*$/)
    if (fence) {
      const codeLines: string[] = []
      index += 1
      const close = new RegExp('^\\s{0,3}' + fence[1][0] + '{' + fence[1].length + ',}\\s*$')
      while (index < sourceLines.length && !close.test(sourceLines[index])) { codeLines.push(sourceLines[index]); index += 1 }
      if (index < sourceLines.length) index += 1
      nodes.push(<CodeBlock code={codeLines.join('\n')} language={fence[2] ?? ''} key={prefix + '-code-' + index}/>)
      continue
    }
    const heading = line.match(/^\s{0,3}(#{1,6})\s+(.*)$/)
    if (heading) {
      const content = heading[2].replace(/\s+#+\s*$/, '')
      const tags = ['h1', 'h2', 'h3', 'h4', 'h5', 'h6'] as const
      const Tag = tags[heading[1].length - 1]
      nodes.push(<Tag className="aeris-md-heading" key={prefix + '-h-' + index}>{renderInline(content, prefix + index)}</Tag>)
      index += 1
      continue
    }
    if (/^\s{0,3}(?:[-*_]\s*){3,}$/.test(line)) { nodes.push(<hr className="aeris-md-rule" key={prefix + '-hr-' + index}/>); index += 1; continue }
    if (/^\s{0,3}>\s?/.test(line)) {
      const quote: string[] = []
      while (index < sourceLines.length && /^\s{0,3}>\s?/.test(sourceLines[index])) { quote.push(sourceLines[index].replace(/^\s{0,3}>\s?/, '')); index += 1 }
      nodes.push(<blockquote className="aeris-md-quote" key={prefix + '-quote-' + index}>{renderBlocks(quote, prefix + '-q-' + index)}</blockquote>)
      continue
    }
    if (index + 1 < sourceLines.length && line.includes('|') && isTableDivider(sourceLines[index + 1])) {
      const headers = splitTableRow(line)
      const rows: string[][] = []
      index += 2
      while (index < sourceLines.length && sourceLines[index].trim() && sourceLines[index].includes('|')) { rows.push(splitTableRow(sourceLines[index])); index += 1 }
      nodes.push(<div className="aeris-table-wrap" key={prefix + '-table-' + index}><table className="aeris-md-table"><thead><tr>{headers.map((cell, cellIndex) => <th key={cellIndex}>{renderInline(cell, prefix + 'th' + cellIndex)}</th>)}</tr></thead><tbody>{rows.map((row, rowIndex) => <tr key={rowIndex}>{headers.map((_, cellIndex) => <td key={cellIndex}>{renderInline(row[cellIndex] ?? '', prefix + rowIndex + '-' + cellIndex)}</td>)}</tr>)}</tbody></table></div>)
      continue
    }
    if (/^\s{0,3}(?:[-+*]|\d+[.)])\s+/.test(line)) {
      const list = parseList(sourceLines, index)
      nodes.push(renderList(list.node, prefix + '-list-' + index))
      index = Math.max(index + 1, list.next)
      continue
    }
    const paragraph = [line]
    index += 1
    while (index < sourceLines.length && sourceLines[index].trim() && !isBlockStart(sourceLines, index)) { paragraph.push(sourceLines[index]); index += 1 }
    nodes.push(<p className="aeris-md-paragraph" key={prefix + '-p-' + index}>{paragraph.map((part, partIndex) => <span key={partIndex}>{partIndex > 0 && <br/>}{renderInline(part, prefix + index + '-' + partIndex)}</span>)}</p>)
  }
  return nodes
}
export default function MessageRenderer({ content }: { content: string }) {
  return <div className="aeris-markdown">{renderBlocks(content.replace(/\r\n?/g, '\n').split('\n'), 'md')}</div>
}
) && segment.endsWith('
  return line.trim().replace(/^\|/, '').replace(/\|$/, '').split(/(?<!\\)\|/).map((cell) => cell.trim().replace(/\\\|/g, '|'))
}
function isTableDivider(line: string) {
  return /^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)+\|?\s*$/.test(line)
}
function isBlockStart(lines: string[], index: number) {
  const line = lines[index] ?? ''
  return /^\s{0,3}(\x60{3,}|~{3,})/.test(line) || /^\s{0,3}#{1,6}\s/.test(line) || /^\s{0,3}>\s?/.test(line)
    || /^\s{0,3}(?:[-*_]\s*){3,}$/.test(line) || /^\s{0,3}(?:[-+*]|\d+[.)])\s+/.test(line)
    || (index + 1 < lines.length && line.includes('|') && isTableDivider(lines[index + 1]))
}
function parseList(lines: string[], start: number): { node: ListNode; next: number } {
  const first = lines[start].match(/^(\s*)([-+*]|\d+[.)])\s+(.*)$/)!
  const baseIndent = first[1].length
  const ordered = /^\d/.test(first[2])
  let index = start
  const items: ListNode['items'] = []
  while (index < lines.length) {
    const match = lines[index].match(/^(\s*)([-+*]|\d+[.)])\s+(.*)$/)
    if (!match || match[1].length !== baseIndent || /^\d/.test(match[2]) !== ordered) break
    const item = { text: match[3], continuation: [] as string[], children: [] as ListNode[] }
    index += 1
    while (index < lines.length) {
      const next = lines[index]
      const nested = next.match(/^(\s*)([-+*]|\d+[.)])\s+(.*)$/)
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
        const nextMatch = lookahead?.match(/^(\s*)([-+*]|\d+[.)])\s+/)
        if (nextMatch && nextMatch[1].length >= baseIndent) { index += 1; continue }
        break
      }
      const indent = next.match(/^\s*/)?.[0].length ?? 0
      if (indent > baseIndent) { item.continuation.push(next.trim()); index += 1; continue }
      break
    }
    items.push(item)
  }
  return { node: { ordered, items }, next: index }
}
function renderList(node: ListNode, prefix: string): ReactNode {
  const Tag = node.ordered ? 'ol' : 'ul'
  return <Tag key={prefix}>{node.items.map((item, index) => {
    const task = item.text.match(/^\[([ xX])\]\s+(.*)$/)
    return <li key={prefix + '-' + index}>
      {task ? <><span className="aeris-task-box" aria-label={task[1] === ' ' ? 'Not completed' : 'Completed'}>{task[1] === ' ' ? ' ' : '✓'}</span>{renderInline(task[2], prefix + index)}</> : renderInline(item.text, prefix + index)}
      {item.continuation.length > 0 && <div className="aeris-list-continuation">{renderBlocks(item.continuation, prefix + index + '-c')}</div>}
      {item.children.map((child, childIndex) => renderList(child, prefix + index + '-n' + childIndex))}
    </li>
  })}</Tag>
}
function renderBlocks(sourceLines: string[], prefix: string): ReactNode[] {
  const nodes: ReactNode[] = []
  let index = 0
  while (index < sourceLines.length) {
    const line = sourceLines[index]
    if (!line.trim()) { index += 1; continue }
    const fence = line.match(/^\s{0,3}(\x60{3,}|~{3,})\s*([^\s\x60]*)?.*$/)
    if (fence) {
      const codeLines: string[] = []
      index += 1
      const close = new RegExp('^\\s{0,3}' + fence[1][0] + '{' + fence[1].length + ',}\\s*$')
      while (index < sourceLines.length && !close.test(sourceLines[index])) { codeLines.push(sourceLines[index]); index += 1 }
      if (index < sourceLines.length) index += 1
      nodes.push(<CodeBlock code={codeLines.join('\n')} language={fence[2] ?? ''} key={prefix + '-code-' + index}/>)
      continue
    }
    const heading = line.match(/^\s{0,3}(#{1,6})\s+(.*)$/)
    if (heading) {
      const content = heading[2].replace(/\s+#+\s*$/, '')
      const tags = ['h1', 'h2', 'h3', 'h4', 'h5', 'h6'] as const
      const Tag = tags[heading[1].length - 1]
      nodes.push(<Tag className="aeris-md-heading" key={prefix + '-h-' + index}>{renderInline(content, prefix + index)}</Tag>)
      index += 1
      continue
    }
    if (/^\s{0,3}(?:[-*_]\s*){3,}$/.test(line)) { nodes.push(<hr className="aeris-md-rule" key={prefix + '-hr-' + index}/>); index += 1; continue }
    if (/^\s{0,3}>\s?/.test(line)) {
      const quote: string[] = []
      while (index < sourceLines.length && /^\s{0,3}>\s?/.test(sourceLines[index])) { quote.push(sourceLines[index].replace(/^\s{0,3}>\s?/, '')); index += 1 }
      nodes.push(<blockquote className="aeris-md-quote" key={prefix + '-quote-' + index}>{renderBlocks(quote, prefix + '-q-' + index)}</blockquote>)
      continue
    }
    if (index + 1 < sourceLines.length && line.includes('|') && isTableDivider(sourceLines[index + 1])) {
      const headers = splitTableRow(line)
      const rows: string[][] = []
      index += 2
      while (index < sourceLines.length && sourceLines[index].trim() && sourceLines[index].includes('|')) { rows.push(splitTableRow(sourceLines[index])); index += 1 }
      nodes.push(<div className="aeris-table-wrap" key={prefix + '-table-' + index}><table className="aeris-md-table"><thead><tr>{headers.map((cell, cellIndex) => <th key={cellIndex}>{renderInline(cell, prefix + 'th' + cellIndex)}</th>)}</tr></thead><tbody>{rows.map((row, rowIndex) => <tr key={rowIndex}>{headers.map((_, cellIndex) => <td key={cellIndex}>{renderInline(row[cellIndex] ?? '', prefix + rowIndex + '-' + cellIndex)}</td>)}</tr>)}</tbody></table></div>)
      continue
    }
    if (/^\s{0,3}(?:[-+*]|\d+[.)])\s+/.test(line)) {
      const list = parseList(sourceLines, index)
      nodes.push(renderList(list.node, prefix + '-list-' + index))
      index = Math.max(index + 1, list.next)
      continue
    }
    const paragraph = [line]
    index += 1
    while (index < sourceLines.length && sourceLines[index].trim() && !isBlockStart(sourceLines, index)) { paragraph.push(sourceLines[index]); index += 1 }
    nodes.push(<p className="aeris-md-paragraph" key={prefix + '-p-' + index}>{paragraph.map((part, partIndex) => <span key={partIndex}>{partIndex > 0 && <br/>}{renderInline(part, prefix + index + '-' + partIndex)}</span>)}</p>)
  }
  return nodes
}
export default function MessageRenderer({ content }: { content: string }) {
  return <div className="aeris-markdown">{renderBlocks(content.replace(/\r\n?/g, '\n').split('\n'), 'md')}</div>
}
)
    const isParenMath = segment.startsWith('\\(') && segment.endsWith('\\)')
    if (isDollarMath || isParenMath) {
      const expression = isDollarMath
        ? segment.replace(/^\$+|\$+$/g, '')
        : segment.slice(2, -2)
      return [<span className="aeris-inline-math" key={prefix + '-math-' + index}>{renderMath(expression)}</span>]
    }
    return renderInlinePlain(segment, prefix + '-text-' + index)
  })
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
    || /^\s{0,3}(?:[-*_]\s*){3,}$/.test(line) || /^\s{0,3}(?:[-+*]|\d+[.)])\s+/.test(line)
    || (index + 1 < lines.length && line.includes('|') && isTableDivider(lines[index + 1]))
}
function parseList(lines: string[], start: number): { node: ListNode; next: number } {
  const first = lines[start].match(/^(\s*)([-+*]|\d+[.)])\s+(.*)$/)!
  const baseIndent = first[1].length
  const ordered = /^\d/.test(first[2])
  let index = start
  const items: ListNode['items'] = []
  while (index < lines.length) {
    const match = lines[index].match(/^(\s*)([-+*]|\d+[.)])\s+(.*)$/)
    if (!match || match[1].length !== baseIndent || /^\d/.test(match[2]) !== ordered) break
    const item = { text: match[3], continuation: [] as string[], children: [] as ListNode[] }
    index += 1
    while (index < lines.length) {
      const next = lines[index]
      const nested = next.match(/^(\s*)([-+*]|\d+[.)])\s+(.*)$/)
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
        const nextMatch = lookahead?.match(/^(\s*)([-+*]|\d+[.)])\s+/)
        if (nextMatch && nextMatch[1].length >= baseIndent) { index += 1; continue }
        break
      }
      const indent = next.match(/^\s*/)?.[0].length ?? 0
      if (indent > baseIndent) { item.continuation.push(next.trim()); index += 1; continue }
      break
    }
    items.push(item)
  }
  return { node: { ordered, items }, next: index }
}
function renderList(node: ListNode, prefix: string): ReactNode {
  const Tag = node.ordered ? 'ol' : 'ul'
  return <Tag key={prefix}>{node.items.map((item, index) => {
    const task = item.text.match(/^\[([ xX])\]\s+(.*)$/)
    return <li key={prefix + '-' + index}>
      {task ? <><span className="aeris-task-box" aria-label={task[1] === ' ' ? 'Not completed' : 'Completed'}>{task[1] === ' ' ? ' ' : '✓'}</span>{renderInline(task[2], prefix + index)}</> : renderInline(item.text, prefix + index)}
      {item.continuation.length > 0 && <div className="aeris-list-continuation">{renderBlocks(item.continuation, prefix + index + '-c')}</div>}
      {item.children.map((child, childIndex) => renderList(child, prefix + index + '-n' + childIndex))}
    </li>
  })}</Tag>
}
function renderBlocks(sourceLines: string[], prefix: string): ReactNode[] {
  const nodes: ReactNode[] = []
  let index = 0
  while (index < sourceLines.length) {
    const line = sourceLines[index]
    if (!line.trim()) { index += 1; continue }
    const fence = line.match(/^\s{0,3}(\x60{3,}|~{3,})\s*([^\s\x60]*)?.*$/)
    if (fence) {
      const codeLines: string[] = []
      index += 1
      const close = new RegExp('^\\s{0,3}' + fence[1][0] + '{' + fence[1].length + ',}\\s*$')
      while (index < sourceLines.length && !close.test(sourceLines[index])) { codeLines.push(sourceLines[index]); index += 1 }
      if (index < sourceLines.length) index += 1
      nodes.push(<CodeBlock code={codeLines.join('\n')} language={fence[2] ?? ''} key={prefix + '-code-' + index}/>)
      continue
    }
    const heading = line.match(/^\s{0,3}(#{1,6})\s+(.*)$/)
    if (heading) {
      const content = heading[2].replace(/\s+#+\s*$/, '')
      const tags = ['h1', 'h2', 'h3', 'h4', 'h5', 'h6'] as const
      const Tag = tags[heading[1].length - 1]
      nodes.push(<Tag className="aeris-md-heading" key={prefix + '-h-' + index}>{renderInline(content, prefix + index)}</Tag>)
      index += 1
      continue
    }
    if (/^\s{0,3}(?:[-*_]\s*){3,}$/.test(line)) { nodes.push(<hr className="aeris-md-rule" key={prefix + '-hr-' + index}/>); index += 1; continue }
    if (/^\s{0,3}>\s?/.test(line)) {
      const quote: string[] = []
      while (index < sourceLines.length && /^\s{0,3}>\s?/.test(sourceLines[index])) { quote.push(sourceLines[index].replace(/^\s{0,3}>\s?/, '')); index += 1 }
      nodes.push(<blockquote className="aeris-md-quote" key={prefix + '-quote-' + index}>{renderBlocks(quote, prefix + '-q-' + index)}</blockquote>)
      continue
    }
    if (index + 1 < sourceLines.length && line.includes('|') && isTableDivider(sourceLines[index + 1])) {
      const headers = splitTableRow(line)
      const rows: string[][] = []
      index += 2
      while (index < sourceLines.length && sourceLines[index].trim() && sourceLines[index].includes('|')) { rows.push(splitTableRow(sourceLines[index])); index += 1 }
      nodes.push(<div className="aeris-table-wrap" key={prefix + '-table-' + index}><table className="aeris-md-table"><thead><tr>{headers.map((cell, cellIndex) => <th key={cellIndex}>{renderInline(cell, prefix + 'th' + cellIndex)}</th>)}</tr></thead><tbody>{rows.map((row, rowIndex) => <tr key={rowIndex}>{headers.map((_, cellIndex) => <td key={cellIndex}>{renderInline(row[cellIndex] ?? '', prefix + rowIndex + '-' + cellIndex)}</td>)}</tr>)}</tbody></table></div>)
      continue
    }
    if (/^\s{0,3}(?:[-+*]|\d+[.)])\s+/.test(line)) {
      const list = parseList(sourceLines, index)
      nodes.push(renderList(list.node, prefix + '-list-' + index))
      index = Math.max(index + 1, list.next)
      continue
    }
    const paragraph = [line]
    index += 1
    while (index < sourceLines.length && sourceLines[index].trim() && !isBlockStart(sourceLines, index)) { paragraph.push(sourceLines[index]); index += 1 }
    nodes.push(<p className="aeris-md-paragraph" key={prefix + '-p-' + index}>{paragraph.map((part, partIndex) => <span key={partIndex}>{partIndex > 0 && <br/>}{renderInline(part, prefix + index + '-' + partIndex)}</span>)}</p>)
  }
  return nodes
}
export default function MessageRenderer({ content }: { content: string }) {
  return <div className="aeris-markdown">{renderBlocks(content.replace(/\r\n?/g, '\n').split('\n'), 'md')}</div>
}
