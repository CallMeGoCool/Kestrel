import { useState } from 'react'
import './DiffBlock.css'

export default function DiffBlock({ code }: { code: string }) {
  const [copied, setCopied] = useState(false)
  const lines = code.slice(0, 100_000).replace(/\r\n?/g, '\n').split('\n').slice(0, 5000)
  const additions = lines.filter((line) => line.startsWith('+') && !line.startsWith('+++')).length
  const deletions = lines.filter((line) => line.startsWith('-') && !line.startsWith('---')).length
  const file = lines.find((line) => line.startsWith('+++ '))?.replace(/^\+\+\+ (?:b\/)?/, '') ?? 'Change preview'
  async function copyPatch() {
    try {
      await navigator.clipboard.writeText(code)
      setCopied(true)
      window.setTimeout(() => setCopied(false), 1400)
    } catch { setCopied(false) }
  }
  return <section className="aeris-diff-viewer" aria-label="Code diff">
    <div className="aeris-diff-toolbar">
      <span className="aeris-diff-file" title={file}>{file}</span>
      <span className="aeris-diff-stats"><b>+{additions}</b><i>−{deletions}</i></span>
      <button type="button" onClick={() => void copyPatch()}>{copied ? 'Copied' : 'Copy patch'}</button>
    </div>
    <pre className="aeris-diff-lines">{lines.map((line, index) => {
      const kind = line.startsWith('+++') || line.startsWith('---') || line.startsWith('@@') || line.startsWith('diff ') || line.startsWith('index ') ? 'meta'
        : line.startsWith('+') ? 'add' : line.startsWith('-') ? 'delete' : 'context'
      return <span className={'aeris-diff-line is-' + kind} key={index}><span className="aeris-diff-number">{index + 1}</span><span>{line || ' '}</span></span>
    })}</pre>
    {code.length > 100_000 && <p className="aeris-diff-truncated">Diff preview limited to the first 100 KB.</p>}
  </section>
}
