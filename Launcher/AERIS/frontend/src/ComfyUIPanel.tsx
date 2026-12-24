import { useCallback, useEffect, useMemo, useState } from 'react'
import './ComfyUIPanel.css'

const API = import.meta.env.VITE_AERIS_API_URL ?? 'http://127.0.0.1:8001'
type Status = { status: string; owner?: string; queue_running?: number; queue_pending?: number; error?: string; system?: Record<string, unknown> }
type Job = { id: string; status: string; created_at: number; updated_at: number; error?: string | null; outputs?: { filename: string; subfolder?: string; type?: string }[] }
type Architecture = {
  id: string
  label: string
  ready: boolean
  missing_nodes: string[]
  missing_components: string[]
  diffusion_models: string[]
  text_encoders: string[]
  clip_types: string[]
  vaes: string[]
  loras: string[]
  lora_supported: boolean
  defaults: { width: number; height: number; steps: number; cfg: number; sampler_name: string; scheduler: string }
}
type ModelCatalog = { checkpoints: string[]; architectures: Record<string, Architecture>; nodes: Record<string, boolean> }
type Props = { ollamaModel: string; onClose: () => void }
async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(API + '/api/tools/comfyui' + path, { ...init, headers: { 'Content-Type': 'application/json', ...init?.headers } })
  if (!response.ok) { let message = 'Request failed (' + response.status + ')'; try { message = (await response.json()).detail ?? message } catch { /* ignore */ }; throw new Error(message) }
  return response.json() as Promise<T>
}
function imageUrl(image: { filename: string; subfolder?: string; type?: string }) {
  return API + '/api/tools/comfyui/image?filename=' + encodeURIComponent(image.filename) + '&subfolder=' + encodeURIComponent(image.subfolder ?? '') + '&type=' + encodeURIComponent(image.type ?? 'output')
}
function makeCheckpointWorkflow(checkpoint: string, prompt: string, negative: string, width: number, height: number, steps: number, seed: number) {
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
  const [catalog, setCatalog] = useState<ModelCatalog | null>(null)
  const [architecture, setArchitecture] = useState('auto')
  const [checkpoint, setCheckpoint] = useState('')
  const [unetName, setUnetName] = useState('')
  const [clipName, setClipName] = useState('')
  const [vaeName, setVaeName] = useState('')
  const [loraName, setLoraName] = useState('')
  const [loraStrength, setLoraStrength] = useState(0.75)
  const [prompt, setPrompt] = useState('')
  const [negative, setNegative] = useState('low quality, blurry, distorted, watermark, text')
  const [width, setWidth] = useState(1024)
  const [height, setHeight] = useState(1024)
  const [fluxSteps, setFluxSteps] = useState(4)
  const [checkpointSteps, setCheckpointSteps] = useState(20)
  const [seed, setSeed] = useState(-1)
  const [jobs, setJobs] = useState<Job[]>([])
  const [preparing, setPreparing] = useState(false)
  const [preparePhase, setPreparePhase] = useState('')
  const [generating, setGenerating] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState(false)

  const flux = catalog?.architectures?.flux2_klein_gguf
  const isFlux = architecture === 'flux2_klein_gguf'
  const selectedCheckpoint = architecture === 'checkpoint' && !!checkpoint
  const fluxReady = !!flux?.ready && !!unetName && !!clipName && !!vaeName

  const refresh = useCallback(async () => {
    try {
      const [nextStatus, nextJobs] = await Promise.all([request<Status>('/status'), request<Job[]>('/jobs')])
      setStatus(nextStatus)
      setJobs(nextJobs)
      if (nextStatus.status === 'ready' || nextStatus.status === 'busy') {
        const data = await request<ModelCatalog>('/models')
        setCatalog(data)
        setCheckpoint(current => current || data.checkpoints?.[0] || '')
        const nextFlux = data.architectures?.flux2_klein_gguf
        setUnetName(current => current || nextFlux?.diffusion_models?.[0] || '')
        setClipName(current => current || nextFlux?.text_encoders?.[0] || '')
        setVaeName(current => current || nextFlux?.vaes?.find(name => name.toLowerCase().includes('flux2')) || nextFlux?.vaes?.[0] || '')
        setArchitecture(current => current === 'auto' ? (nextFlux?.ready ? 'flux2_klein_gguf' : 'checkpoint') : current)
      }
    } catch (reason) { setError(reason instanceof Error ? reason.message : 'Could not reach ComfyUI.') }
  }, [])

  useEffect(() => { void refresh(); const timer = window.setInterval(() => void refresh(), 2500); return () => window.clearInterval(timer) }, [refresh])
  const activeJob = jobs.find((job) => ['queued', 'running', 'submitting'].includes(job.status))
  const latestImages = useMemo(() => jobs.flatMap((job) => (job.outputs ?? []).map((output) => ({ ...output, jobId: job.id }))), [jobs])

  async function start() {
    setBusy(true); setError('')
    try { await request('/start', { method: 'POST' }); await refresh() }
    catch (reason) { setError(reason instanceof Error ? reason.message : 'Could not start ComfyUI.') }
    finally { setBusy(false) }
  }

  async function prepare() {
    if (!ollamaModel || !prompt.trim()) return
    setPreparing(true); setError(''); setNotice(''); setPreparePhase('Checking GPU availability…')
    try {
      const gpu = await request<{ owner?: string }>('/gpu-status')
      if (gpu.owner === 'comfyui' || gpu.owner === 'ollama') {
        setPreparePhase('Waiting for GPU access…')
      } else {
        setPreparePhase('Sending prompt to Ollama…')
      }
      const result = await request<{ prompt: string }>('/prepare-prompt', { method: 'POST', body: JSON.stringify({ model: ollamaModel, prompt }) })
      setPrompt(result.prompt)
      setNotice('Prompt refined with ' + ollamaModel + '.')
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Prompt preparation failed.')
    } finally {
      setPreparing(false)
      setPreparePhase('')
    }
  }

  async function generate() {
    if ((!isFlux && !selectedCheckpoint) || (isFlux && !fluxReady) || !prompt.trim()) return
    setGenerating(true); setError(''); setNotice('')
    try {
      const actualSeed = seed < 0 ? Math.floor(Math.random() * 2147483647) : seed
      let workflow: Record<string, unknown>
      if (isFlux) {
        const result = await request<{ workflow: Record<string, unknown> }>('/workflow/flux2-klein', {
          method: 'POST',
          body: JSON.stringify({
            unet_name: unetName,
            clip_name: clipName,
            vae_name: vaeName,
            prompt,
            negative_prompt: negative,
            width,
            height,
            steps: fluxSteps,
            seed: actualSeed,
            lora_name: loraName || null,
            lora_strength: loraStrength,
          }),
        })
        workflow = result.workflow
      } else {
        workflow = makeCheckpointWorkflow(checkpoint, prompt, negative, Math.min(width, 768), Math.min(height, 768), checkpointSteps, actualSeed)
      }
      await request<Job>('/generate', { method: 'POST', body: JSON.stringify({ workflow, timeout: 900 }) })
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
        <label>WORKFLOW / ARCHITECTURE<select value={architecture} onChange={(event) => setArchitecture(event.target.value)}>
          {flux?.ready && <option value="flux2_klein_gguf">FLUX.2 Klein · GGUF</option>}
          <option value="checkpoint" disabled={!catalog?.checkpoints?.length}>Standard checkpoint {!catalog?.checkpoints?.length ? '(none detected)' : ''}</option>
        </select></label>

        {isFlux ? <>
          <label>DIFFUSION MODEL<select value={unetName} onChange={(event) => setUnetName(event.target.value)}>{(flux?.diffusion_models ?? []).map(name => <option key={name} value={name}>{name}</option>)}</select></label>
          <label>TEXT ENCODER<select value={clipName} onChange={(event) => setClipName(event.target.value)}>{(flux?.text_encoders ?? []).map(name => <option key={name} value={name}>{name}</option>)}</select></label>
          <label>VAE<select value={vaeName} onChange={(event) => setVaeName(event.target.value)}>{(flux?.vaes ?? []).map(name => <option key={name} value={name}>{name}</option>)}</select></label>
          <label>LoRA <span className="studio-inline-hint">Optional · disabled by default</span><select value={loraName} onChange={(event) => setLoraName(event.target.value)}><option value="">None — use base model</option>{(flux?.loras ?? []).map(name => <option key={name} value={name}>{name}</option>)}</select></label>
          {loraName && <label>LoRA STRENGTH<input type="number" min="-2" max="2" step="0.05" value={loraStrength} onChange={(event) => setLoraStrength(Number(event.target.value))}/></label>}
        </> : <label>CHECKPOINT<select value={checkpoint} onChange={(event) => setCheckpoint(event.target.value)} disabled={!catalog?.checkpoints?.length}><option value="">Choose installed checkpoint</option>{(catalog?.checkpoints ?? []).map(name => <option key={name} value={name}>{name}</option>)}</select></label>}

        <label>IMAGE PROMPT<textarea value={prompt} onChange={(event) => setPrompt(event.target.value)} placeholder="Describe the image you want to create…" rows={5}/></label>
        <div className="studio-actions"><button className="studio-secondary" onClick={() => void prepare()} disabled={preparing || !prompt.trim() || !ollamaModel}>{preparing ? (preparePhase || 'Refining…') : '✧ Refine with Ollama'}</button><span>{preparing ? 'This can take a little while while Ollama loads the model.' : 'Uses ' + (ollamaModel || 'no selected Ollama model') + ' before GPU handoff'}</span></div>
        <label>NEGATIVE PROMPT<textarea value={negative} onChange={(event) => setNegative(event.target.value)} rows={2}/></label>
        {isFlux && <p className="studio-hint">FLUX.2 Klein preset: CFG 1.0 · Euler · Simple scheduler. Negative prompts have little to no effect at CFG 1.0.</p>}
        <div className="studio-fields">
          <label>WIDTH<select value={isFlux ? width : Math.min(width, 768)} onChange={(event) => setWidth(Number(event.target.value))}>{(isFlux ? [512, 640, 768, 896, 1024] : [512, 576, 640, 704, 768]).map(value => <option key={value} value={value}>{value}px</option>)}</select></label>
          <label>HEIGHT<select value={isFlux ? height : Math.min(height, 768)} onChange={(event) => setHeight(Number(event.target.value))}>{(isFlux ? [512, 640, 768, 896, 1024] : [512, 576, 640, 704, 768]).map(value => <option key={value} value={value}>{value}px</option>)}</select></label>
          <label>STEPS<select value={isFlux ? fluxSteps : checkpointSteps} onChange={(event) => isFlux ? setFluxSteps(Number(event.target.value)) : setCheckpointSteps(Number(event.target.value))}>{(isFlux ? [4, 6, 8, 12, 16, 20] : [12, 16, 20, 24, 28, 32]).map(value => <option key={value} value={value}>{value}</option>)}</select></label>
          <label>SEED<input type="number" value={seed} onChange={(event) => setSeed(Number(event.target.value))}/></label>
        </div>
        <button className="studio-generate" onClick={() => void generate()} disabled={generating || (isFlux ? !fluxReady : !selectedCheckpoint) || !prompt.trim() || !['ready', 'busy'].includes(status?.status ?? '')}>{generating ? 'Queueing…' : 'Generate image'}</button>
      </div>
      {notice && <p className="studio-notice">{notice}</p>}{error && <p className="studio-error">{error}</p>}
      <div className="studio-history"><h3>JOB HISTORY {activeJob ? '· GENERATING' : ''}</h3>{jobs.length === 0 ? <p>No image jobs yet.</p> : jobs.slice(0, 8).map(job => <div className="studio-job" key={job.id}><div><strong>{job.status}</strong><small>{new Date(job.created_at * 1000).toLocaleString()}</small>{job.error && <small className="studio-error">{job.error}</small>}</div><span>{job.outputs?.length ?? 0} image(s)</span></div>)}</div>
      {latestImages.length > 0 && <div className="studio-gallery"><h3>GENERATED IMAGES</h3>{latestImages.slice(0, 8).map(item => <a key={item.jobId + item.filename} href={imageUrl(item)} target="_blank" rel="noreferrer"><img src={imageUrl(item)} alt="Generated by AERIS" loading="lazy"/></a>)}</div>}
    </section>
  </div>
}
