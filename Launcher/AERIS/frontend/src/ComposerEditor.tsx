import { useEffect, useRef, type ClipboardEvent, type KeyboardEvent } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import MessageRenderer from './MessageRenderer'
import './ComposerEditor.css'

type Props = {
  value: string
  resetKey: number
  disabled?: boolean
  placeholder?: string
  onChange: (value: string) => void
  onImagePaste?: (event: ClipboardEvent<HTMLDivElement>) => boolean
  onKeyDown?: (event: KeyboardEvent<HTMLDivElement>) => void
}

type TableData = string[][]

function escapeHtml(value: string) {
  return value.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;')
}
function parseMarkdownTable(lines: string[], index: number): { rows: TableData; end: number } | null {
  if (index + 1 >= lines.length || !lines[index].includes('|') || !/^\s*\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)+\|?\s*$/.test(lines[index + 1])) return null
  const parse = (line: string) => line.trim().replace(/^\|/, '').replace(/\|$/, '').split('|').map((cell) => cell.trim().replace(/\\\|/g, '|'))
  const rows: TableData = [parse(lines[index])]
  let cursor = index + 2
  while (cursor < lines.length && lines[cursor].includes('|') && lines[cursor].trim()) {
    rows.push(parse(lines[cursor]))
    cursor += 1
  }
  return { rows, end: cursor }
}
function tableHtml(rows: TableData) {
  if (!rows.length) return ''
  const width = Math.max(1, ...rows.map((row) => row.length))
  const normalized = rows.map((row) => Array.from({ length: width }, (_, index) => row[index] ?? ''))
  const header = normalized[0]
  const body = normalized.slice(1)
  // A blank final row gives the user an obvious place to continue editing.
  if (!body.length || body[body.length - 1].some((cell) => cell.trim())) body.push(Array(width).fill(''))
  return '<table class="composer-inline-table"><thead><tr>' + header.map((cell) => '<th>' + escapeHtml(cell) + '</th>').join('') + '</tr></thead><tbody>' +
    body.map((row) => '<tr>' + row.map((cell) => '<td>' + escapeHtml(cell) + '</td>').join('') + '</tr>').join('') +
    '</tbody></table><p><br></p>'
}
function rowsFromHtml(html: string): TableData {
  const parsed = new DOMParser().parseFromString(html, 'text/html')
  return Array.from(parsed.querySelectorAll('table tr')).map((row) =>
    Array.from(row.querySelectorAll('th,td')).map((cell) => (cell.textContent ?? '').replace(/[\t\r\n]+/g, ' ').trim()),
  ).filter((row) => row.length > 0)
}
function tableMarkdown(table: HTMLTableElement) {
  const rows = Array.from(table.querySelectorAll('tr')).map((row) =>
    Array.from(row.querySelectorAll('th,td')).map((cell) => (cell.innerText || cell.textContent || '').replace(/[\r\n]+/g, ' ').trim()),
  )
  while (rows.length > 1 && rows[rows.length - 1].every((cell) => !cell)) rows.pop()
  if (!rows.length) return ''
  const width = Math.max(1, ...rows.map((row) => row.length))
  const normalized = rows.map((row) => Array.from({ length: width }, (_, index) => (row[index] ?? '').replace(/\|/g, '\\|')))
  const line = (row: string[]) => '| ' + row.join(' | ') + ' |'
  return [line(normalized[0]), line(Array(width).fill('---')), ...normalized.slice(1).map(line)].join('\n')
}
function renderSource(value: string) {
  const chunks: string[] = []
  const fence = /`{3,}([\w+-]*)[^\S\r\n]*\r?\n([\s\S]*?)\r?\n`{3,}/g
  let cursor = 0
  let match: RegExpExecArray | null
  const appendText = (text: string) => {
    if (!text) return
    const lines = text.replace(/\r\n?/g, '\n').split('\n')
    let index = 0
    while (index < lines.length) {
      const table = parseMarkdownTable(lines, index)
      if (table) {
        chunks.push(tableHtml(table.rows))
        index = table.end
        continue
      }
      const paragraph: string[] = []
      while (index < lines.length && lines[index].trim() && !parseMarkdownTable(lines, index)) {
        paragraph.push(lines[index])
        index += 1
      }
      if (paragraph.length) chunks.push('<p>' + paragraph.map(escapeHtml).join('<br>') + '</p>')
      else { chunks.push('<p><br></p>'); index += 1 }
    }
  }
  while ((match = fence.exec(value))) {
    appendText(value.slice(cursor, match.index))
    const language = (match[1] || 'text').toLowerCase()
    const content = match[2] ?? ''
    if (['tsv', 'csv', 'tab-separated', 'tab-separated-values'].includes(language)) {
      const delimiter = language === 'csv' ? ',' : '\t'
      const rows = content.split(/\r?\n/).map((line) => line.split(delimiter))
      chunks.push(tableHtml(rows))
    } else if (['mermaid', 'chart', 'aeris-chart', 'geometry', 'aeris-geometry'].includes(language)) {
      const source = '```' + language + '\n' + content + '\n```'
      chunks.push('<div class="composer-inline-visual" contenteditable="false" data-composer-visual data-source="' + escapeHtml(source) + '"></div><p><br></p>')
    } else {
      chunks.push('<pre class="composer-inline-code" data-language="' + escapeHtml(language) + '"><code>' + escapeHtml(content) + '</code></pre><p><br></p>')
    }
    cursor = fence.lastIndex
  }
  appendText(value.slice(cursor))
  return chunks.join('') || '<p><br></p>'
}
function serializeEditor(root: HTMLElement) {
  const serialize = (node: Node): string => {
    if (node.nodeType === Node.TEXT_NODE) return node.textContent ?? ''
    if (!(node instanceof HTMLElement)) return ''
    if (node.matches('[data-composer-visual]')) return node.dataset.source ?? ''
    if (node.tagName === 'TABLE') return tableMarkdown(node as HTMLTableElement)
    if (node.tagName === 'PRE') {
      const language = node.dataset.language || 'text'
      const code = node.querySelector('code')?.innerText ?? node.innerText
      return '```' + language + '\n' + code.replace(/\n+$/, '') + '\n```'
    }
    if (node.tagName === 'BR') return '\n'
    if (node.tagName === 'P' || node.tagName === 'DIV' || node.tagName === 'LI') {
      return Array.from(node.childNodes).map(serialize).join('') + '\n'
    }
    if (node.tagName === 'THEAD' || node.tagName === 'TBODY' || node.tagName === 'TR' || node.tagName === 'TH' || node.tagName === 'TD') {
      return Array.from(node.childNodes).map(serialize).join('')
    }
    return Array.from(node.childNodes).map(serialize).join('')
  }
  return Array.from(root.childNodes).map(serialize).join('').replace(/\n{3,}/g, '\n\n').replace(/^\n+|\n+$/g, '')
}

export default function ComposerEditor({ value, resetKey, disabled = false, placeholder = 'Message AERIS…', onChange, onImagePaste, onKeyDown }: Props) {
  const editorRef = useRef<HTMLDivElement | null>(null)
  const onChangeRef = useRef(onChange)
  const imagePasteRef = useRef(onImagePaste)
  const keyDownRef = useRef(onKeyDown)
  const visualRoots = useRef(new Map<HTMLElement, Root>())
  onChangeRef.current = onChange
  imagePasteRef.current = onImagePaste
  keyDownRef.current = onKeyDown

  const mountVisuals = () => {
    const editor = editorRef.current
    if (!editor) return
    const active = new Set(Array.from(editor.querySelectorAll<HTMLElement>('[data-composer-visual]')))
    for (const [element, root] of visualRoots.current) {
      if (!active.has(element)) { root.unmount(); visualRoots.current.delete(element) }
    }
    for (const element of active) {
      if (visualRoots.current.has(element)) continue
      const source = element.dataset.source ?? ''
      const root = createRoot(element)
      visualRoots.current.set(element, root)
      root.render(<MessageRenderer content={source} />)
    }
  }
  const sync = () => {
    const editor = editorRef.current
    if (!editor) return
    onChangeRef.current(serializeEditor(editor))
    mountVisuals()
  }

  useEffect(() => {
    const editor = editorRef.current
    if (!editor) return
    editor.innerHTML = renderSource(value)
    mountVisuals()
    const observer = new MutationObserver(() => mountVisuals())
    observer.observe(editor, { childList: true, subtree: true })
    return () => {
      observer.disconnect()
      for (const root of visualRoots.current.values()) root.unmount()
      visualRoots.current.clear()
    }
  // resetKey is deliberately the external reset signal; ordinary keystrokes
  // must not replace the DOM or disturb the browser's native undo/caret state.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [resetKey])

  function insertHtml(html: string) {
    const editor = editorRef.current
    if (!editor) return
    editor.focus()
    document.execCommand('insertHTML', false, html)
    requestAnimationFrame(sync)
  }
  function handlePaste(event: ClipboardEvent<HTMLDivElement>) {
    if (imagePasteRef.current?.(event)) return
    const html = event.clipboardData.getData('text/html')
    const plain = event.clipboardData.getData('text/plain')
    let rows: TableData | null = null
    if (html && /<table[\s>]/i.test(html)) {
      const extracted = rowsFromHtml(html)
      if (extracted.length && extracted.some((row) => row.length > 1)) rows = extracted
    }
    const trimmed = plain.trim()
    const fenced = /^`{3,}(tsv|csv|tab-separated|tab-separated-values)[^\S\r\n]*\r?\n([\s\S]*?)\r?\n`{3,}$/i.exec(trimmed)
    if (!rows && fenced) {
      const delimiter = fenced[1].toLowerCase() === 'csv' ? ',' : '\t'
      rows = fenced[2].split(/\r?\n/).map((line) => line.split(delimiter))
    }
    if (!rows && plain.includes('\t') && plain.trim().includes('\n')) {
      rows = plain.replace(/\r\n?/g, '\n').trim().split('\n').map((line) => line.split('\t'))
    }
    if (!rows) {
      const lines = trimmed.split(/\r?\n/)
      const markdown = parseMarkdownTable(lines, 0)
      if (markdown && markdown.end >= 3) rows = markdown.rows
    }
    if (rows) {
      event.preventDefault()
      insertHtml(tableHtml(rows))
      return
    }
    const codeFence = /^`{3,}([\w+-]*)[^\S\r\n]*\r?\n([\s\S]*?)\r?\n`{3,}$/.exec(trimmed)
    if (codeFence) {
      event.preventDefault()
      const language = (codeFence[1] || 'text').toLowerCase()
      const content = codeFence[2] ?? ''
      if (['mermaid', 'chart', 'aeris-chart', 'geometry', 'aeris-geometry'].includes(language)) {
        const source = '```' + language + '\n' + content + '\n```'
        insertHtml('<div class="composer-inline-visual" contenteditable="false" data-composer-visual data-source="' + escapeHtml(source) + '"></div><p><br></p>')
      } else if (['tsv', 'csv', 'tab-separated', 'tab-separated-values'].includes(language)) {
        const delimiter = language === 'csv' ? ',' : '\t'
        insertHtml(tableHtml(content.split(/\r?\n/).map((line) => line.split(delimiter))))
      } else {
        insertHtml('<pre class="composer-inline-code" data-language="' + escapeHtml(language) + '"><code>' + escapeHtml(content) + '</code></pre><p><br></p>')
      }
      return
    }
    const codeLines = trimmed.split(/\r?\n/)
    const looksLikeCode = codeLines.length >= 2 && (
      /^(?:import |export |from |def |class |function |const |let |var |interface |type |SELECT |CREATE |INSERT |UPDATE |async |#include|using )/m.test(trimmed)
      || /[{};]\s*$/m.test(trimmed) && codeLines.some((line) => /^\s{2,}\S/.test(line))
    )
    if (looksLikeCode) {
      event.preventDefault()
      const language = /^(?:from |import |def |class )/m.test(trimmed) ? 'python' : /^(?:SELECT |CREATE |INSERT |UPDATE )/im.test(trimmed) ? 'sql' : /^(?:const |let |var |function |export |import |interface |type )/m.test(trimmed) ? 'typescript' : 'text'
      insertHtml('<pre class="composer-inline-code" data-language="' + language + '"><code>' + escapeHtml(trimmed) + '</code></pre><p><br></p>')
    }
  }
  function handleKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    const editor = editorRef.current
    const selection = window.getSelection()
    if (event.key === 'Backspace' && selection?.isCollapsed && selection.anchorNode) {
      const anchorElement = selection.anchorNode instanceof HTMLElement ? selection.anchorNode : selection.anchorNode.parentElement
      const currentBlock = anchorElement?.closest('p,div,pre')
      if (currentBlock && currentBlock.tagName === 'P' && !currentBlock.textContent?.trim()) {
        const previous = currentBlock.previousElementSibling
        if (previous?.matches('table,[data-composer-visual],pre')) {
          event.preventDefault()
          const range = document.createRange()
          range.selectNode(previous)
          selection.removeAllRanges()
          selection.addRange(range)
          document.execCommand('delete')
          requestAnimationFrame(sync)
          return
        }
      }
    }
    if (event.key === 'Tab' && selection?.anchorNode) {
      const anchorElement = selection.anchorNode instanceof HTMLElement ? selection.anchorNode : selection.anchorNode.parentElement
      const code = anchorElement?.closest('pre')
      if (code) {
        event.preventDefault()
        document.execCommand('insertText', false, '  ')
        requestAnimationFrame(sync)
        return
      }
    }
    keyDownRef.current?.(event)
  }

  return <div
    ref={editorRef}
    className="composer-rich-editor"
    contentEditable={!disabled}
    suppressContentEditableWarning
    role="textbox"
    aria-label="Message composer"
    aria-multiline="true"
    data-placeholder={placeholder}
    data-disabled={disabled ? 'true' : 'false'}
    onInput={sync}
    onPaste={handlePaste}
    onKeyDown={handleKeyDown}
    spellCheck
  />
}
