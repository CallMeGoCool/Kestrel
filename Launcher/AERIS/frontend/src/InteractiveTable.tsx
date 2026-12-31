import { useEffect, useMemo, useRef, useState, type PointerEvent, type ReactNode } from 'react'
import './InteractiveTable.css'

type Cell = { row: number; column: number }
type Range = { top: number; bottom: number; left: number; right: number }
export type InteractiveTableSelection = { json: string; tsv: string; cellCount: number }
function rangeBetween(a: Cell, b: Cell): Range {
  return {
    top: Math.min(a.row, b.row), bottom: Math.max(a.row, b.row),
    left: Math.min(a.column, b.column), right: Math.max(a.column, b.column),
  }
}
export default function InteractiveTable({
  headers, rows, renderCell, label = 'Table', onSelectionChange,
}: {
  headers: string[]
  rows: string[][]
  renderCell: (value: string, key: string) => ReactNode
  label?: string
  onSelectionChange?: (selection: InteractiveTableSelection | null) => void
}) {
  const columns = headers.length
  const rowCount = rows.length
  const [ranges, setRanges] = useState<Range[]>([])
  const [dragRange, setDragRange] = useState<Range | null>(null)
  const [copied, setCopied] = useState(false)
  const anchor = useRef<Cell | null>(null)
  const rootRef = useRef<HTMLElement | null>(null)
  const dragging = useRef(false)
  const additive = useRef(false)
  const dragRangeRef = useRef<Range | null>(null)
  const rangesRef = useRef<Range[]>(ranges)
  const onSelectionChangeRef = useRef(onSelectionChange)
  dragRangeRef.current = dragRange
  rangesRef.current = ranges
  onSelectionChangeRef.current = onSelectionChange

  useEffect(() => {
    if (!copied) return
    const timeout = window.setTimeout(() => setCopied(false), 1400)
    return () => window.clearTimeout(timeout)
  }, [copied])

  useEffect(() => {
    // A cell/range selection is local to this table. Clicking anywhere else
    // (including non-focusable page chrome) clears the highlight immediately.
    const clearWhenOutside = (event: globalThis.PointerEvent) => {
      const root = rootRef.current
      if (!root || (event.target instanceof Node && root.contains(event.target))) return
      dragging.current = false
      anchor.current = null
      additive.current = false
      dragRangeRef.current = null
      setDragRange(null)
      setRanges([])
      onSelectionChangeRef.current?.(null)
      if (document.activeElement === root) root.blur()
    }
    document.addEventListener('pointerdown', clearWhenOutside, true)
    return () => document.removeEventListener('pointerdown', clearWhenOutside, true)
  }, [])

  useEffect(() => {
    const finish = () => {
      if (!dragging.current) return
      dragging.current = false
      const current = dragRangeRef.current
      if (current) {
        const next = additive.current ? [...rangesRef.current, current] : [current]
        setRanges(next)
        onSelectionChangeRef.current?.(buildSelection(next))
      }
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

  function buildSelection(rangesToSerialize: Range[]): InteractiveTableSelection | null {
    if (!rangesToSerialize.length) return null
    const selected = new Set<string>()
    const blocks = rangesToSerialize.map((range) => {
      const columnIndexes = Array.from({ length: Math.max(0, range.right - range.left + 1) }, (_, index) => range.left + index)
      const selectedRows = Array.from({ length: Math.max(0, range.bottom - Math.max(0, range.top) + 1) }, (_, index) => Math.max(0, range.top) + index)
      const headerValues = columnIndexes.map((column) => headers[column] ?? '')
      const values = selectedRows.map((row) => ({
        row: row + 1,
        cells: columnIndexes.map((column) => rows[row]?.[column] ?? ''),
      }))
      for (let row = range.top; row <= range.bottom; row += 1) {
        for (let column = range.left; column <= range.right; column += 1) selected.add(row + ':' + column)
      }
      const tsvLines = range.top >= 0
        ? [headerValues, ...values.map((entry) => entry.cells)]
        : [...(range.top === -1 ? [headerValues] : []), ...values.map((entry) => entry.cells)]
      return {
        range: { top: range.top, bottom: range.bottom, left: range.left, right: range.right },
        column_indexes: columnIndexes.map((column) => column + 1),
        headers: headerValues,
        rows: values,
        tsv: tsvLines.map((line) => line.map((value) => value.replace(/\t/g, ' ').replace(/\r?\n/g, ' ')).join('\t')).join('\n'),
      }
    })
    return {
      json: JSON.stringify({ type: 'aeris.table-selection.v1', ranges: blocks }),
      tsv: blocks.map((block) => block.tsv).join('\n\n'),
      cellCount: selected.size,
    }
  }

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
      onSelectionChangeRef.current?.(buildSelection([next]))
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
    const next = add ? [...rangesRef.current, range] : [range]
    setRanges(next)
    onSelectionChangeRef.current?.(buildSelection(next))
    dragRangeRef.current = null
    setDragRange(null)
  }
  function isSelected(row: number, column: number) {
    return selectedCells.has(row + ':' + column)
  }
  function selectedText() {
    if (!activeRanges.length) return [headers, ...rows].map((row) => row.join('\t')).join('\n')
    return activeRanges.map((range) => {
      const lines: string[] = []
      for (let row = range.top; row <= range.bottom; row += 1) {
        const values: string[] = []
        for (let column = range.left; column <= range.right; column += 1) {
          const value = row === -1 ? headers[column] ?? '' : rows[row]?.[column] ?? ''
          values.push(value.replace(/\\t/g, ' ').replace(/\\r?\\n/g, ' '))
        }
        lines.push(values.join('\\t'))
      }
      return lines.join('\\n')
    }).join('\\n\\n')
  }
  function copySelection() {
    const text = selectedText()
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
  function handleTableCopy(event: { clipboardData: DataTransfer; preventDefault: () => void }) {
    if (!selectedCells.size) return
    event.preventDefault()
    event.clipboardData.setData('text/plain', selectedText())
  }

  return <section ref={rootRef} className="aeris-table-widget" aria-label={label} tabIndex={0} onCopy={handleTableCopy} onPointerDown={(event) => { if (event.target instanceof HTMLTableCellElement) event.currentTarget.focus({ preventScroll: true }) }}>
    <div className="aeris-table-toolbar">
      <span className="aeris-table-selection-count" aria-live="polite">
        {selectedCount ? selectedCount + (selectedCount === 1 ? ' cell selected' : ' cells selected') : 'Select cells, rows or columns'}
      </span>
      <div className="aeris-table-toolbar-actions">
        <button type="button" className="aeris-table-action" onClick={copySelection} title={selectedCount ? "Copy selected cells as tab-separated values" : "Copy entire table as tab-separated values"}>
          {copied ? "Copied" : "Copy"}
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
