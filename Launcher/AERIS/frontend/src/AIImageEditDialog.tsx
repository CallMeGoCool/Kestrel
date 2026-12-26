import { useMemo, useState } from 'react'
import './AIImageEditDialog.css'

const API = import.meta.env.VITE_AERIS_API_URL ?? 'http://127.0.0.1:8001'
type OllamaModel = { name: string; metadata?: { capabilities?: string[] } | null }
type Job = { id: string; status: string; metadata?: Record<string, unknown> }
type Props = {
  src: string
  title: string
  models: OllamaModel[]
  originalPrompt?: string
  chatContext?: string
  onClose: () => void
  onQueued: (job: Job, preparedPrompt: string) => void
}

function readAsBase64(blob: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => {
      const result = String(reader.result ?? '')
      const comma = result.indexOf(',')
      if (comma < 0) reject(new Error('Could not encode the reference image.'))
      else resolve(result.slice(comma + 1))
    }
    reader.onerror = () => reject(new Error('Could not read the reference image.'))
    reader.readAsDataURL(blob)
  })
}

export default function AIImageEditDialog({ src, title, models, originalPrompt = '', chatContext = '', onClose, onQueued }: Props) {
  const visionModels = useMemo(() => models.filter((item) => {
    const name = item.name.toLowerCase().replace(/[._-]/g, '')
    return name.includes('qwen35') && item.metadata?.capabilities?.includes('vision')
  }), [models])
  const [visionModel, setVisionModel] = useState(visionModels[0]?.name ?? '')
  const [prompt, setPrompt] = useState('')
  const [denoise, setDenoise] = useState(0.45)
  const [size, setSize] = useState(768)
  const [steps, setSteps] = useState(8)
  const [busy, setBusy] = useState(false)
  const [phase, setPhase] = useState('')
  const [error, setError] = useState('')

  async function submit() {
    if (!visionModel || !prompt.trim() || busy) return
    setBusy(true)
    setError('')
    setPhase('Loading reference image…')
    try {
      const response = await fetch(src)
      if (!response.ok) throw new Error('Could not load the selected reference image.')
      const blob = await response.blob()
      if (!['image/png', 'image/jpeg', 'image/webp'].includes(blob.type)) {
        throw new Error('AI editing supports PNG, JPEG and WebP reference images.')
      }
      if (blob.size > 20 * 1024 * 1024) throw new Error('Reference images must be 20 MB or smaller.')
      const imageBase64 = await readAsBase64(blob)
      setPhase('Qwen3.5 is inspecting the reference…')
      const result = await fetch(API + '/api/tools/comfyui/ai-edit', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          image_base64: imageBase64,
          image_mime_type: blob.type,
          vision_model: visionModel,
          prompt: prompt.trim(),
          original_prompt: originalPrompt,
          conversation_context: chatContext,
          denoise,
          width: size,
          height: size,
          steps,
          seed: 0,
        }),
      })
      if (!result.ok) {
        let message = 'AI edit request failed (' + result.status + ').'
        try { message = (await result.json()).detail ?? message } catch { /* ignore */ }
        throw new Error(message)
      }
      const data = await result.json() as { job: Job; prepared_prompt: string }
      onQueued(data.job, data.prepared_prompt)
      onClose()
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Could not queue the AI edit.')
    } finally {
      setBusy(false)
      setPhase('')
    }
  }

  return <div className="ai-edit-backdrop" role="presentation" onMouseDown={event => { if (event.target === event.currentTarget && !busy) onClose() }}>
    <section className="ai-edit-dialog" role="dialog" aria-modal="true" aria-label="AI image edit">
      <header><div><span>VISION-GUIDED IMAGE TRANSFORMATION</span><h2>AI Edit</h2><small>{title}</small></div><button onClick={onClose} disabled={busy} aria-label="Close">×</button></header>
      <div className="ai-edit-content">
        <div className="ai-edit-preview"><img src={src} alt="Selected reference"/></div>
        <div className="ai-edit-controls">
          <label>VISION MODEL · QWEN3.5
            <select value={visionModel} onChange={event => setVisionModel(event.target.value)} disabled={busy}>
              <option value="">Choose a vision-capable Qwen3.5 model</option>
              {visionModels.map(item => <option key={item.name} value={item.name}>{item.name}</option>)}
            </select>
          </label>
          {!visionModels.length && <p className="ai-edit-hint">No installed Qwen3.5 model currently advertises vision capability. Install/select a vision-capable Qwen3.5 model in Ollama, then reopen this editor.</p>}
          <label>WHAT SHOULD CHANGE?
            <textarea rows={5} value={prompt} onChange={event => setPrompt(event.target.value)} placeholder="e.g. Change the background to a misty pine forest while keeping the person, pose and framing unchanged." disabled={busy}/>
          </label>
          <label>EDIT STRENGTH <output>{Math.round(denoise * 100)}%</output>
            <input type="range" min="15" max="85" value={Math.round(denoise * 100)} onChange={event => setDenoise(Number(event.target.value) / 100)} disabled={busy}/>
          </label>
          <p className="ai-edit-hint">Lower strength preserves more of the original. Higher strength allows more substantial changes.</p>
          <div className="ai-edit-fields">
            <label>OUTPUT SIZE<select value={size} onChange={event => setSize(Number(event.target.value))} disabled={busy}>{[512, 640, 768, 896, 1024].map(value => <option key={value} value={value}>{value} × {value}</option>)}</select></label>
            <label>STEPS<select value={steps} onChange={event => setSteps(Number(event.target.value))} disabled={busy}>{[4, 6, 8, 12, 16, 20].map(value => <option key={value} value={value}>{value}</option>)}</select></label>
          </div>
          <p className="ai-edit-hint">Qwen3.5 analyses the reference first. FLUX.2 Klein then creates a new image; the original stays untouched.</p>
          {(originalPrompt || chatContext) && <details className="ai-edit-context"><summary>Original intent & chat context included</summary>{originalPrompt && <div><strong>Original image prompt</strong><p>{originalPrompt}</p></div>}{chatContext && <div><strong>Recent conversation</strong><p>{chatContext}</p></div>}</details>}
          {error && <p className="ai-edit-error">{error}</p>}
          <footer><button onClick={onClose} disabled={busy}>Cancel</button><button className="ai-edit-submit" onClick={() => void submit()} disabled={busy || !visionModel || !prompt.trim()}>{busy ? phase || 'Preparing…' : '✧ Analyse & edit'}</button></footer>
        </div>
      </div>
    </section>
  </div>
}
