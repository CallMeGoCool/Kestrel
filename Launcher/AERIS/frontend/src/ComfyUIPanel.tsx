import { useCallback, useEffect, useMemo, useState } from 'react'
import './ComfyUIPanel.css'

const API = import.meta.env.VITE_AERIS_API_URL ?? 'http://127.0.0.1:8001'
type Status = { status: string; owner?: string; queue_running?: number; queue_pending?: number; error?: string; system?: Record<string, unknown> }
type Job = { id: string; status: string; created_at: number; updated_at: number; error?: string | null; outputs?: { filename: string; subfolder?: string; type?: string }[] }
type Props = { ollamaModel: string; onClose: () => void }
async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(API + '/api/tools/comfyui' + path, { ...init, headers: { 'Content-Type': 'application/json', ...init?.headers } })
  if (!response.ok) { let message = 'Request failed (' + response.status + ')'; try { message = (await response.json()).detail ?? message } catch { /* ignore */ }; throw new Error(message) }
  return response.json() as Promise<T>
}
function imageUrl(image: { filename: string; subfolder?: string; type?: string }) {
  return API + '/api/tools/comfyui/image?filename=' + encodeURIComponent(image.filename) + '&subfolder=' + encodeURIComponent(image.subfolder ?? '') + '&type=' + encodeURIComponent(image.type ?? 'output')
}
function makeWorkflow(checkpoint: string, prompt: string, negative: string, width: number, height: number, steps: number, seed: number) {
  return {
    '1': { class_type: 'CheckpointLoaderSimple', inputs: { ckpt_name: checkpoint } },
    '2': { class_type: 'CLIPTextEncode', inputs: { text: prompt, clip: ['1', 1] } },
    '3': { class_type: 'CLIPTextEncode', inputs: { text: negative, clip: ['1', 1] } },
    '4': { class_type: 'EmptyLatentImage', inputs: { width, height, batch_size: 1 } },
    '5': { class_type: 'KSampler', inputs: { seed, steps, cfg: 7, sampler_name: 'euler', scheduler: 'normal', denoise: 1, model: ['1', 0], positive: ['2', 0], negative: ['3', 0], latent_image: ['4', 0] } },
    '6': { class_type: 'VAEDecode', inputs: { samples: ['5', 0], vae: ['1', 2] } },
    '7': { class_type: 'SaveImage', inputs: { filename_prefix: 'AERIS', images: ['6', 0] } },
  }
}
export default function ComfyUIPanel({ ollamaModel, onClose }: Props) {
  const [status, setStatus] = useState<Status | null>(null)
  const [checkpoints, setCheckpoints] = useState<string[]>([])
  const [checkpoint, setCheckpoint] = useState('')
  const [prompt, setPrompt] = useState('')
  const [negative, setNegative] = useState('low quality, blurry, distorted, watermark, text')
  const [width, setWidth] = useState(512)
  const [height, setHeight] = useState(512)
  const [steps, setSteps] = useState(20)
  const [seed, setSeed] = useState(-1)
  const [jobs, setJobs] = useState<Job[]>([])
  const [preparing, setPreparing] = useState(false)
  const [generating, setGenerating] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState(false)
  const refresh = useCallback(async () => {
    try {
      const [nextStatus, nextJobs] = await Promise.all([request<Status>('/status'), request<Job[]>('/jobs')])
      setStatus(nextStatus); setJobs(nextJobs)
      if (nextStatus.status === 'ready' || nextStatus.status === 'busy') {
        const data = await request<{ checkpoints: string[] }>('/models')
        setCheckpoints(data.checkpoints ?? [])
        setCheckpoint((current) => current || data.checkpoints?.[0] || '')
      }
    } catch (reason) { setError(reason instanceof Error ? reason.message : 'Could not reach ComfyUI.') }
  }, [])
  useEffect(() => { void refresh(); const timer = window.setInterval(() => void refresh(), 2500); return () => window.clearInterval(timer) }, [refresh])
  const activeJob = jobs.find((job) => ['queued', 'running', 'submitting'].includes(job.status))
  const latestImages = useMemo(() => jobs.flatMap((job) => (job.outputs ?? []).map((output) => ({ ...output, jobId: job.id }))), [jobs])
  async function start() { setBusy(true); setError(''); try { await request('/start', { method: 'POST' }); await refresh() } catch (reason) { setError(reason instanceof Error ? reason.message : 'Could not start ComfyUI.') } finally { setBusy(false) } }
  async function prepare() {
    if (!ollamaModel || !prompt.trim()) return
    setPreparing(true); setError('')
    try { const result = await request<{ prompt: string }>('/prepare-prompt', { method: 'POST', body: JSON.stringify({ model: ollamaModel, prompt }) }); setPrompt(result.prompt); setNotice('Prompt refined with ' + ollamaModel + '.') }
    catch (reason) { setError(reason instanceof Error ? reason.message : 'Prompt preparation failed.') }
    finally { setPreparing(false) }
  }
  async function generate() {
    if (!checkpoint || !prompt.trim()) return
    setGenerating(true); setError(''); setNotice('')
    try {
      await request<Job>('/generate', { method: 'POST', body: JSON.stringify({ workflow: makeWorkflow(checkpoint, prompt, negative, width, height, steps, seed < 0 ? Math.floor(Math.random() * 2147483647) : seed), timeout: 900 }) })
      setNotice('Generation queued. You can close this panel; the job will continue in AERIS.')
      await refresh()
    } catch (reason) { setError(reason instanceof Error ? reason.message : 'Could not queue generation.') }
    finally { setGenerating(false) }
  }
  return <div className="studio-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose() }}>
    <section className="studio-panel" role="dialog" aria-modal="true" aria-label="AERIS Image Studio">
      <header className="studio-header"><div><span>LOCAL MEDIA GENERATION</span><h2>Image Studio</h2></div><button onClick={onClose} aria-label="Close Image Studio">×</button></header>
      <div className="studio-status"><span className={'studio-dot ' + (status?.status === 'ready' || status?.status === 'busy' ? 'online' : '')}/><strong>{status?.status ?? 'Checking ComfyUI…'}</strong><span>{status?.owner ? (status.owner === 'aeris' ? 'Managed by AERIS' : 'External instance') : ''}</span><span className="studio-queue">Queue {status?.queue_running ?? 0} running · {status?.queue_pending ?? 0} pending</span>{status?.status === 'not_running' && <button disabled={busy} onClick={() => void start()}>{busy ? 'Starting…' : 'Start ComfyUI'}</button>}</div>
      {status?.status === 'not_running' && <p className="studio-hint">ComfyUI is not reachable. AERIS can launch it when COMFYUI_LAUNCH_SCRIPT is configured, or connect automatically when you start it yourself.</p>}
      <div className="studio-form">
        <label>CHECKPOINT<select value={checkpoint} onChange={(event) => setCheckpoint(event.target.value)} disabled={!checkpoints.length}><option value="">{checkpoints.length ? 'Choose installed checkpoint' : 'No checkpoints detected'}</option>{checkpoints.map((name) => <option key={name}>{name}</option>)}</select></label>
        <label>IMAGE PROMPT<textarea value={prompt} onChange={(event) => setPrompt(event.target.value)} placeholder="Describe the image you want to create…" rows={5}/></label>
        <div className="studio-actions"><button className="studio-secondary" onClick={() => void prepare()} disabled={preparing || !prompt.trim() || !ollamaModel}>{preparing ? 'Refining…' : '✧ Refine with Ollama'}</button><span>Uses {ollamaModel || 'no selected Ollama model'} before GPU handoff</span></div>
        <label>NEGATIVE PROMPT<textarea value={negative} onChange={(event) => setNegative(event.target.value)} rows={2}/></label>
        <div className="studio-fields"><label>WIDTH<select value={width} onChange={(event) => setWidth(Number(event.target.value))}>{[512, 576, 640, 704, 768].map((value) => <option key={value} value={value}>{value}px</option>)}</select></label><label>HEIGHT<select value={height} onChange={(event) => setHeight(Number(event.target.value))}>{[512, 576, 640, 704, 768].map((value) => <option key={value} value={value}>{value}px</option>)}</select></label><label>STEPS<select value={steps} onChange={(event) => setSteps(Number(event.target.value))}>{[12, 16, 20, 24, 28, 32].map((value) => <option key={value} value={value}>{value}</option>)}</select></label><label>SEED<input type="number" value={seed} onChange={(event) => setSeed(Number(event.target.value))}/></label></div>
        <button className="studio-generate" onClick={() => void generate()} disabled={generating || !checkpoint || !prompt.trim() || !['ready', 'busy'].includes(status?.status ?? '')}>{generating ? 'Queueing…' : 'Generate image'}</button>
      </div>
      {notice && <p className="studio-notice">{notice}</p>}{error && <p className="studio-error">{error}</p>}
      <div className="studio-history"><h3>JOB HISTORY {activeJob ? '· GENERATING' : ''}</h3>{jobs.length === 0 ? <p>No image jobs yet.</p> : jobs.slice(0, 8).map((job) => <div className="studio-job" key={job.id}><div><strong>{job.status}</strong><small>{new Date(job.created_at * 1000).toLocaleString()}</small>{job.error && <small className="studio-error">{job.error}</small>}</div><span>{job.outputs?.length ?? 0} image(s)</span></div>)}</div>
      {latestImages.length > 0 && <div className="studio-gallery"><h3>GENERATED IMAGES</h3>{latestImages.slice(0, 8).map((item) => <a key={item.jobId + item.filename} href={imageUrl(item)} target="_blank" rel="noreferrer"><img src={imageUrl(item)} alt="Generated by AERIS" loading="lazy"/></a>)}</div>}
    </section>
  </div>
}
