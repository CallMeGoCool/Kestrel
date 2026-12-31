import { useEffect, useState } from 'react'
import InteractiveTable, { type InteractiveTableSelection } from './InteractiveTable'

const MAX_PREVIEW_BYTES = 512 * 1024
const MAX_PREVIEW_ROWS = 200
const MAX_PREVIEW_COLUMNS = 30

type ParsedTable = { headers: string[]; rows: string[][]; truncated: boolean }

function parseDelimitedText(source: string, delimiter: string): ParsedTable {
  const parsed: string[][] = []
  let row: string[] = []
  let cell = ''
  let quoted = false
  let truncated = false
  for (let index = 0; index < source.length; index += 1) {
    const character = source[index]
    if (quoted) {
      if (character === '"' && source[index + 1] === '"') {
        cell += '"'
        index += 1
      } else if (character === '"') {
        quoted = false
      } else {
        cell += character
      }
      continue
    }
    if (character === '"' && cell.length === 0) {
      quoted = true
    } else if (character === delimiter) {
      row.push(cell)
      cell = ''
    } else if (character === '\n' || character === '\r') {
      if (character === '\r' && source[index + 1] === '\n') index += 1
      row.push(cell)
      if (row.some((value) => value.length > 0)) parsed.push(row)
      row = []
      cell = ''
      if (parsed.length >= MAX_PREVIEW_ROWS + 1) {
        truncated = index < source.length - 1
        break
      }
    } else {
      cell += character
    }
  }
  if (cell.length || row.length) {
    row.push(cell)
    if (row.some((value) => value.length > 0)) parsed.push(row)
  }
  if (parsed.length > MAX_PREVIEW_ROWS + 1) {
    parsed.length = MAX_PREVIEW_ROWS + 1
    truncated = true
  }
  const width = Math.min(MAX_PREVIEW_COLUMNS, Math.max(0, ...parsed.map((values) => values.length)))
  if (parsed.some((values) => values.length > width)) truncated = true
  if (parsed.length === 0 || width === 0) return { headers: [], rows: [], truncated }
  const headerRow = parsed[0].slice(0, width)
  const headers = Array.from({ length: width }, (_, column) => headerRow[column]?.trim() || 'Column ' + (column + 1))
  const rows = parsed.slice(1).map((values) => Array.from({ length: width }, (_, column) => values[column] ?? ''))
  return { headers, rows, truncated }
}

export default function StructuredTablePreview({
  file, onSelectionChange,
}: {
  file: File
  onSelectionChange: (selection: InteractiveTableSelection | null) => void
}) {
  const [table, setTable] = useState<ParsedTable | null>(null)
  const [error, setError] = useState('')
  const delimiter = file.name.toLowerCase().endsWith('.tsv') ? '\t' : ','
  useEffect(() => {
    let active = true
    setTable(null)
    setError('')
    void file.slice(0, MAX_PREVIEW_BYTES).text().then((text) => {
      if (!active) return
      const parsed = parseDelimitedText(text, delimiter)
      if (!parsed.headers.length) setError('No tabular rows were found in this file.')
      else setTable({ ...parsed, truncated: parsed.truncated || file.size > MAX_PREVIEW_BYTES })
    }).catch(() => { if (active) setError('This file could not be read as UTF-8 text.') })
    return () => { active = false }
  }, [file, delimiter])

  return <div className="aeris-structured-table-preview">
    <div className="aeris-structured-table-heading">
      <strong>{file.name.endsWith('.tsv') ? 'TSV table preview' : 'CSV table preview'}</strong>
      <span>Select cells, rows or columns. A selection is sent instead of the full table.</span>
    </div>
    {error && <p className="aeris-structured-table-error">{error}</p>}
    {!table && !error && <p className="aeris-structured-table-loading">Reading table preview…</p>}
    {table && <>
      <InteractiveTable
        headers={table.headers}
        rows={table.rows}
        label={'Attachment table preview: ' + file.name}
        renderCell={(value) => value}
        onSelectionChange={onSelectionChange}
      />
      {table.truncated && <p className="aeris-structured-table-note">Preview limited to the first {MAX_PREVIEW_BYTES / 1024} KB and {MAX_PREVIEW_ROWS} data rows. Select only from the visible preview; the omitted data will not be included in that selection.</p>}
    </>}
  </div>
}
