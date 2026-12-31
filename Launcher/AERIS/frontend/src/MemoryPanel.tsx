import { useCallback, useEffect, useState } from 'react'
import './MemoryPanel.css'

const API = import.meta.env.VITE_AERIS_API_URL ?? 'http://127.0.0.1:8001'

type MemorySource = {
  id: string
  conversation_id: string
  message_id?: string | null
  note?: string | null
  created_at?: string
  source_role?: string
  evidence_kind?: string
  quote?: string
}
type MemoryRecord = {
  id: string
  content: string
  category: string
  scope: 'universal' | 'project' | 'conversation' | string
  importance: number
  confidence: number
  status: 'active' | 'archived' | 'outdated' | string
  expires_at?: string | null
  updated_at?: string
  created_at?: string
  sources?: MemorySource[]
}
type MemoryCandidate = {
  id: string
  content: string
  category: string
  scope: string
  importance: number
  confidence: number
  validation_note?: string
  sources?: MemorySource[]
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(API + '/api' + path, {
    ...init,
    headers: { 'Content-Type': 'application/json', ...init?.headers },
  })
  if (!response.ok) {
    let detail = 'Request failed (' + response.status + ')'
    try {
      const body = await response.json() as { detail?: string; message?: string }
      detail = body.detail ?? body.message ?? detail
    } catch { /* Non-JSON response. */ }
    throw new Error(detail)
  }
  return response.json() as Promise<T>
}

function formatDate(value?: string | null) {
  if (!value) return ''
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleDateString()
}

function isExpired(value?: string | null) {
  if (!value) return false
  const date = new Date(value)
  return !Number.isNaN(date.getTime()) && date.getTime() < Date.now()
}

export default function MemoryPanel({ conversationId }: { conversationId: string | null }) {
  const [status, setStatus] = useState<'active' | 'archived' | 'outdated'>('active')
  const [memories, setMemories] = useState<MemoryRecord[]>([])
  const [candidates, setCandidates] = useState<MemoryCandidate[]>([])
  const [loading, setLoading] = useState(false)
  const [busyId, setBusyId] = useState<string | null>(null)
  const [error, setError] = useState('')
  const [editingId, setEditingId] = useState<string | null>(null)
  const [editContent, setEditContent] = useState('')
  const [editCategory, setEditCategory] = useState('')
  const [editExpiry, setEditExpiry] = useState('')
  const [deleteId, setDeleteId] = useState<string | null>(null)

  const refresh = useCallback(async () => {
    if (!conversationId) {
      setMemories([])
      setCandidates([])
      return
    }
    setLoading(true)
    setError('')
    try {
      const [memoryResult, candidateResult] = await Promise.all([
        request<{ memories: MemoryRecord[] }>(
          '/inspect/' + conversationId + '/memories?status=' + status,
        ),
        request<{ candidates: MemoryCandidate[] }>(
          '/memory/candidates?status=pending&limit=100&conversation_id=' + encodeURIComponent(conversationId),
        ),
      ])
      setMemories(memoryResult.memories ?? [])
      setCandidates(candidateResult.candidates ?? [])
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Could not load memory records.')
    } finally {
      setLoading(false)
    }
  }, [conversationId, status])

  useEffect(() => { void refresh() }, [refresh])

  function beginEdit(memory: MemoryRecord) {
    setEditingId(memory.id)
    setEditContent(memory.content)
    setEditCategory(memory.category)
    setEditExpiry(memory.expires_at ? memory.expires_at.slice(0, 10) : '')
    setDeleteId(null)
  }

  async function saveEdit(memoryId: string) {
    if (!conversationId) return
    setBusyId(memoryId)
    setError('')
    try {
      await request('/memory/' + memoryId + '?conversation_id=' + encodeURIComponent(conversationId), {
        method: 'PATCH',
        body: JSON.stringify({
          content: editContent,
          category: editCategory,
          expires_at: editExpiry ? editExpiry + 'T23:59:59Z' : null,
        }),
      })
      setEditingId(null)
      await refresh()
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Could not save memory.')
    } finally {
      setBusyId(null)
    }
  }

  async function changeStatus(memoryId: string, nextStatus: 'active' | 'archived' | 'outdated') {
    if (!conversationId) return
    setBusyId(memoryId)
    setError('')
    try {
      await request('/memory/' + memoryId + '?conversation_id=' + encodeURIComponent(conversationId), {
        method: 'PATCH',
        body: JSON.stringify({ status: nextStatus }),
      })
      await refresh()
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Could not update memory status.')
    } finally {
      setBusyId(null)
    }
  }

  async function permanentlyDelete(memoryId: string) {
    if (!conversationId) return
    setBusyId(memoryId)
    setError('')
    try {
      await request('/memory/' + memoryId + '?conversation_id=' + encodeURIComponent(conversationId), {
        method: 'DELETE',
      })
      setDeleteId(null)
      await refresh()
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Could not delete memory.')
    } finally {
      setBusyId(null)
    }
  }

  async function reviewCandidate(candidateId: string, action: 'approve' | 'reject') {
    setBusyId(candidateId)
    setError('')
    try {
      await request('/memory/candidates/' + candidateId + '/review', {
        method: 'POST',
        body: JSON.stringify({
          action,
          note: action === 'reject' ? 'Rejected in the AERIS Memory panel.' : null,
        }),
      })
      await refresh()
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Could not review memory candidate.')
    } finally {
      setBusyId(null)
    }
  }

  if (!conversationId) {
    return <div className="memory-panel-empty"><strong>Open a conversation</strong><p>Memory records are shown in the context of the active conversation.</p></div>
  }

  return (
    <div className="memory-panel">
      <div className="memory-panel-heading">
        <div><span className="inspector-section-title">MEMORY LIBRARY</span><p>Review what AERIS remembers and where it came from.</p></div>
        <button type="button" className="memory-refresh" onClick={() => void refresh()} disabled={loading} title="Refresh memories">↻</button>
      </div>

      {error && <div className="memory-error" role="alert">{error}</div>}

      {candidates.length > 0 && <section className="memory-review-queue">
        <div className="memory-subheading"><strong>Needs review</strong><span>{candidates.length} pending</span></div>
        <p className="memory-helper">Assistant suggestions are not promoted until you approve them.</p>
        {candidates.map((candidate) => <article className="memory-candidate" key={candidate.id}>
          <div className="memory-record-tags"><span>{candidate.category || 'general'}</span><span>{candidate.scope}</span></div>
          <p>{candidate.content}</p>
          {candidate.validation_note && <small className="memory-validation-note">{candidate.validation_note}</small>}
          {!!candidate.sources?.length && <details className="memory-sources">
            <summary>Evidence · {candidate.sources.length}</summary>
            {candidate.sources.map((source) => <blockquote key={source.id}>{source.quote || source.note || 'Source evidence'}<small>{source.evidence_kind || source.source_role || 'source'} · {source.message_id ? 'message ' + source.message_id.slice(0, 8) : 'source unavailable'}</small></blockquote>)}
          </details>}
          <div className="memory-actions">
            <button type="button" className="memory-action-primary" disabled={busyId === candidate.id} onClick={() => void reviewCandidate(candidate.id, 'approve')}>Approve</button>
            <button type="button" disabled={busyId === candidate.id} onClick={() => void reviewCandidate(candidate.id, 'reject')}>Reject</button>
          </div>
        </article>)}
      </section>}

      <div className="memory-list-heading">
        <div className="memory-list-title">
          <strong>Stored memories</strong>
          <span>{memories.length} {status} memories</span>
        </div>
        <div className="memory-status-tabs" role="group" aria-label="Memory status">
          <button type="button" className={status === 'active' ? 'active' : ''} onClick={() => setStatus('active')}>Active</button>
          <button type="button" className={status === 'archived' ? 'active' : ''} onClick={() => setStatus('archived')}>Archived</button>
          <button type="button" className={status === 'outdated' ? 'active' : ''} onClick={() => setStatus('outdated')}>Outdated</button>
        </div>
      </div>

      {loading && <div className="memory-panel-empty">Loading memory records…</div>}
      {!loading && memories.length === 0 && <div className="memory-panel-empty"><strong>No {status} memories</strong><p>{status === 'active' ? 'Validated memories will appear here as AERIS learns durable facts and preferences.' : 'There are no records in this section.'}</p></div>}

      {!loading && memories.map((memory) => <article className="memory-record" key={memory.id}>
        {editingId === memory.id ? <div className="memory-edit-form">
          <label>Memory content<textarea value={editContent} maxLength={1000} onChange={(event) => setEditContent(event.target.value)} /></label>
          <div className="memory-edit-fields">
            <label>Category<input value={editCategory} maxLength={80} onChange={(event) => setEditCategory(event.target.value)} /></label>
            <label>Expires<input type="date" value={editExpiry} onChange={(event) => setEditExpiry(event.target.value)} /></label>
          </div>
          <div className="memory-actions"><button type="button" className="memory-action-primary" disabled={busyId === memory.id || !editContent.trim() || !editCategory.trim()} onClick={() => void saveEdit(memory.id)}>Save changes</button><button type="button" onClick={() => setEditingId(null)}>Cancel</button></div>
        </div> : <>
          <div className="memory-record-top"><div className="memory-record-tags"><span>{memory.category || 'general'}</span><span>{memory.scope}</span>{isExpired(memory.expires_at) && <span className="memory-expired">Expired</span>}</div><span className="memory-score">I {Math.round(memory.importance * 100)} · C {Math.round(memory.confidence * 100)}</span></div>
          <p className="memory-record-content">{memory.content}</p>
          <div className="memory-record-meta"><span>Updated {formatDate(memory.updated_at)}</span>{memory.expires_at && <span>Expires {formatDate(memory.expires_at)}</span>}</div>
          {!!memory.sources?.length && <details className="memory-sources">
            <summary>Sources · {memory.sources.length}</summary>
            {memory.sources.map((source) => <blockquote key={source.id}>{source.note || 'Source evidence'}<small>{source.created_at ? formatDate(source.created_at) + ' · ' : ''}{source.message_id ? 'message ' + source.message_id.slice(0, 8) : 'original message unavailable'}</small></blockquote>)}
          </details>}
          <div className="memory-actions">
            <button type="button" disabled={busyId === memory.id} onClick={() => beginEdit(memory)}>Edit</button>
            {status === 'active' ? <>
              <button type="button" disabled={busyId === memory.id} onClick={() => void changeStatus(memory.id, 'archived')}>Archive</button>
              <button type="button" disabled={busyId === memory.id} onClick={() => void changeStatus(memory.id, 'outdated')}>Mark outdated</button>
            </> : <button type="button" disabled={busyId === memory.id} onClick={() => void changeStatus(memory.id, 'active')}>Restore</button>}
            <button type="button" className="memory-delete-action" disabled={busyId === memory.id} onClick={() => setDeleteId(deleteId === memory.id ? null : memory.id)}>Delete</button>
          </div>
          {deleteId === memory.id && <div className="memory-delete-confirm"><span>Delete this memory permanently? Its provenance records will also be removed.</span><button type="button" disabled={busyId === memory.id} onClick={() => void permanentlyDelete(memory.id)}>Delete permanently</button><button type="button" onClick={() => setDeleteId(null)}>Cancel</button></div>}
        </>}
      </article>)}
    </div>
  )
}
