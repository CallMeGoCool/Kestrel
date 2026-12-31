import { useEffect, useMemo, useRef, useState, type PointerEvent, type ReactNode } from 'react'
import './InteractiveTable.css'

type Cell = { row: number; column: number }
type Range = { top: number; bottom: number; left: number; right: number }
function rangeBetween(a: Cell, b: Cell): Range {
  return {
    top: Math.min(a.row, b.row), bottom: Math.max(a.row, b.row),
    left: Math.min(a.column, b.column), right: Math.max(a.column, b.column),
  }
}
function includes(range: Range, cell: Cell) {
  return cell.row >= range.top && cell.row <= range.bottom && cell.column >= range.left && cell.column <= range.right
}
export default function InteractiveTable({
  headers, rows, renderCell, label = 'Table',
}: {
  headers: string[]
  rows: string[][]
  renderCell: (value: string, key: string) => ReactNode
  label?: string
}) {
  const columns = headers.length
  const rowCount = rows.length
  const [ranges, setRanges] = useState<Range[]>([])
  const [dragRange, setDragRange] = useState<Range | null>(null)
  const [copied, setCopied] = useState(false)
  const anchor = useRef<Cell | null>(null)
  const dragging = useRef(false)
  const additive = useRef(false)
  const dragRangeRef = useRef<Range | null>(null)
  dragRangeRef.current = dragRange

  useEffect(() => {
    if (!copied) return
    const timeout = window.setTimeout(() => setCopied(false), 1400)
    return () => window.clearTimeout(timeout)
  }, [copied])

  useEffect(() => {
    const finish = () => {
      if (!dragging.current) return
      dragging.current = false
      const current = dragRangeRef.current
      if (current) setRanges((previous) => additive.current ? [...previous, current] : [current])
      dragRangeRef.current = null
      setDragRange(null)
    }
    window.addEventListener('pointerup', finish)
    window.addEventListener('pointercancel', finish)
    return () => {
      window.removeEventListener('pointerup', finish)
      window.removeEventListener('pointercancel', finish)
    }
  }, [])

  const activeRanges = dragRange ? (additive.current ? [...ranges, dragRange] : [dragRange]) : ranges
  const selectedCells = useMemo(() => {
    const selected = new Set<string>()
    for (const range of activeRanges) {
      for (let row = range.top; row <= range.bottom; row += 1) {
        for (let column = range.left; column <= range.right; column += 1) selected.add(row + ':' + column)
      }
    }
    return selected
  }, [activeRanges])
  const selectedCount = selectedCells.size

  function startSelection(cell: Cell, event: PointerEvent<HTMLElement>) {
    if (event.button !== 0) return
    const extend = event.shiftKey && anchor.current !== null
    const add = (event.ctrlKey || event.metaKey) && !extend
    const next = extend ? rangeBetween(anchor.current!, cell) : rangeBetween(cell, cell)
    if (!extend && !add) anchor.current = cell
    else if (add) anchor.current = cell
    additive.current = add
    dragging.current = true
    setDragRange(next)
    dragRangeRef.current = next
    if (extend) {
      dragging.current = false
      setRanges([next])
      setDragRange(null)
      dragRangeRef.current = null
    }
  }
  function extendSelection(cell: Cell) {
    if (!dragging.current || !anchor.current) return
    const next = rangeBetween(anchor.current, cell)
    dragRangeRef.current = next
    setDragRange(next)
  }
  function selectRange(range: Range, add = false) {
    dragging.current = false
    anchor.current = { row: range.top, column: range.left }
    additive.current = add
    setRanges((previous) => add ? [...previous, range] : [range])
    dragRangeRef.current = null
    setDragRange(null)
  }
  function isSelected(row: number, column: number) {
    return selectedCells.has(row + ':' + column)
  }
  function copySelection() {
    if (!selectedCells.size) return
    const blocks = activeRanges.map((range) => {
      const lines: string[] = []
      for (let row = range.top; row <= range.bottom; row += 1) {
        const values: string[] = []
        for (let column = range.left; column <= range.right; column += 1) {
          const value = row === -1 ? headers[column] ?? '' : rows[row]?.[column] ?? ''
          values.push(value.replace(/\t/g, ' ').replace(/\r?\n/g, ' '))
        }
        lines.push(values.join('\t'))
      }
      return lines.join('\n')
    })
    const text = blocks.join('\n\n')
    if (navigator.clipboard?.writeText) {
      void navigator.clipboard.writeText(text).then(() => setCopied(true)).catch(() => setCopied(false))
      return
    }
    const fallback = document.createElement('textarea')
    fallback.value = text
    fallback.setAttribute('readonly', '')
    fallback.style.position = 'fixed'
    fallback.style.opacity = '0'
    document.body.appendChild(fallback)
    fallback.select()
    try { setCopied(document.execCommand('copy')) } catch { setCopied(false) }
    fallback.remove()
  }

  return <section className="aeris-table-widget" aria-label={label}>
    <div className="aeris-table-toolbar">
      <span className="aeris-table-selection-count" aria-live="polite">
        {selectedCount ? selectedCount + (selectedCount === 1 ? ' cell selected' : ' cells selected') : 'Select cells, rows or columns'}
      </span>
      <div className="aeris-table-toolbar-actions">
        <button type="button" className="aeris-table-action" onClick={copySelection} disabled={!selectedCount} title="Copy selected cells as tab-separated values">
          {copied ? 'Copied' : 'Copy selection'}
        </button>
        <button type="button" className="aeris-table-action" onClick={() => { setRanges([]); setDragRange(null); dragRangeRef.current = null; anchor.current = null }} disabled={!selectedCount}>
          Clear
        </button>
      </div>
    </div>
    <div className="aeris-table-wrap">
      <table className="aeris-md-table aeris-selectable-table">
        <thead><tr>
          <th className="aeris-table-corner" scope="col">
            <button type="button" aria-label="Select entire table" title="Select entire table" onClick={() => selectRange({ top: -1, bottom: rowCount - 1, left: 0, right: columns - 1 })}>↖</button>
          </th>
          {headers.map((header, column) => <th key={column} scope="col" aria-selected={isSelected(-1, column)} className={isSelected(-1, column) ? 'is-selected' : ''}>
            <button type="button" className="aeris-table-axis-button" onClick={(event) => selectRange({ top: -1, bottom: rowCount - 1, left: column, right: column }, event.ctrlKey || event.metaKey)} aria-label={'Select column ' + (column + 1)} title={'Select column ' + (column + 1)}>
              <span className="aeris-table-axis-index">{column + 1}</span>{renderCell(header, 'header-' + column)}
            </button>
          </th>)}
        </tr></thead>
        <tbody>{rows.map((row, rowIndex) => <tr key={rowIndex}>
          <th scope="row" className={Array.from({ length: columns }, (_, column) => isSelected(rowIndex, column)).every(Boolean) ? 'is-selected' : ''}>
            <button type="button" className="aeris-table-row-button" onClick={(event) => selectRange({ top: rowIndex, bottom: rowIndex, left: 0, right: columns - 1 }, event.ctrlKey || event.metaKey)} aria-label={'Select row ' + (rowIndex + 1)} title={'Select row ' + (rowIndex + 1)}>{rowIndex + 1}</button>
          </th>
          {headers.map((_, column) => <td
            key={column}
            className={isSelected(rowIndex, column) ? 'is-selected' : ''}
            aria-selected={isSelected(rowIndex, column)}
            onPointerDown={(event) => startSelection({ row: rowIndex, column }, event)}
            onPointerEnter={() => extendSelection({ row: rowIndex, column })}
          >{renderCell(row[column] ?? '', 'row-' + rowIndex + '-cell-' + column)}</td>)}
        </tr>)}</tbody>
      </table>
    </div>
    <p className="aeris-table-hint">Click or drag to select cells · Shift to extend · Ctrl/Cmd to add a selection · Select row or column using its numbered header</p>
  </section>
}
