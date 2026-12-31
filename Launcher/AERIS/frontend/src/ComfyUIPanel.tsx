import { useCallback, useEffect, useState } from 'react'
import './ComfyUIPanel.css'
import ManualImageEditor from './ManualImageEditor'
import AIImageEditDialog from './AIImageEditDialog'

const API = import.meta.env.VITE_AERIS_API_URL ?? 'http://127.0.0.1:8001'
type Status = { status: string; owner?: string; queue_running?: number; queue_pending?: number; error?: string; system?: Record<string, unknown> }
type GPUStatus = { owner: string; last_error?: string | null; waiting_ollama?: number; waiting_comfyui?: number; owner_since?: number | null }
type Job = { id: string; status: string; phase?: string; progress?: number; created_at: number; updated_at: number; error?: string | null; metadata?: Record<string, unknown>; outputs?: { filename: string; subfolder?: string; type?: string; aeris_image_id?: string; aeris_url?: string; aeris_filename?: string }[] }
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
type OllamaModel = { name: string; metadata?: { capabilities?: string[] } | null }
type ManualEdit = { id: string; filename: string; url: string; created_at: number }
type AerisImage = { aeris_image_id: string; filename: string; category: "generated" | "ai-edits"; aeris_url: string; created_at: number; job_id?: string; prompt?: string; original_prompt?: string }
type Props = { ollamaModel: string; ollamaModels: OllamaModel[]; chatContext?: string; onClose: () => void }
async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(API + '/api/tools/comfyui' + path, { ...init, headers: { 'Content-Type': 'application/json', ...init?.headers } })
  if (!response.ok) { let message = 'Request failed (' + response.status + ')'; try { message = (await response.json()).detail ?? message } catch { /* ignore */ }; throw new Error(message) }
  return response.json() as Promise<T>
}
function imageUrl(image: { filename: string; subfolder?: string; type?: string; aeris_url?: string }, download = false) {
  if (image.aeris_url) return API + image.aeris_url + (download ? '?download=true' : '')
  return API + '/api/tools/comfyui/image?filename=' + encodeURIComponent(image.filename) + '&subfolder=' + encodeURIComponent(image.subfolder ?? '') + '&type=' + encodeURIComponent(image.type ?? 'output') + (download ? '&download=true' : '')
}
function makeCheckpointWorkflow(checkpoint: string, prompt: string, negative: string, width: number, height: number, steps: number, seed: number) {
  return {
    '1': { class_type: 'CheckpointLoaderSimple', inputs: { ckpt_name: checkpoint } },
    '2': { class_type: 'CLIPTextEncode', inputs: { text: prompt, clip: ['1', 1] } },
    '3': { class_type: 'CLIPTextEncode', inputs: { text: negative, clip: ['1', 1] } },
    '4': { class_type: 'EmptyLatentImage', inputs: { width, height, batch_size: 1 } },
    '5': { class_type: 'KSampler', inputs: { seed, steps, cfg: 7, sampler_name: 'euler', scheduler: 'normal', denoise: 1, model: ['1', 0], positive: ['2', 0], negative: ['3', 0], latent_image: ['4', 0] } },
    '6': { class_type: 'VAEDecode', inputs: { samples: ['5', 0], vae: ['1', 2] } },
    '7': { class_type: 'PreviewImage', inputs: { images: ['6', 0] } },
  }
}

export default function ComfyUIPanel({ ollamaModel, ollamaModels, chatContext = '', onClose }: Props) {
  const [status, setStatus] = useState<Status | null>(null)
  const [gpuStatus, setGpuStatus] = useState<GPUStatus | null>(null)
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
  const [aerisImages, setAerisImages] = useState<AerisImage[]>([])
  const [manualEdits, setManualEdits] = useState<ManualEdit[]>([])
  const [galleryExpanded, setGalleryExpanded] = useState(false)
  const [jobHistoryExpanded, setJobHistoryExpanded] = useState(false)
  const [galleryVisibleCount, setGalleryVisibleCount] = useState(8)
  const [jobVisibleCount, setJobVisibleCount] = useState(8)
  const [editorTarget, setEditorTarget] = useState<{ src: string; title: string } | null>(null)
  const [aiEditTarget, setAiEditTarget] = useState<{ src: string; title: string; originalPrompt: string } | null>(null)
  const [deletingManualEditId, setDeletingManualEditId] = useState<string | null>(null)
  const [deletingAerisImageId, setDeletingAerisImageId] = useState<string | null>(null)
  const [preparing, setPreparing] = useState(false)
  const [preparePhase, setPreparePhase] = useState('')
  const [refinementModel, setRefinementModel] = useState(ollamaModel)
  const [refinementThinking, setRefinementThinking] = useState(false)
  const [sessionLoaded, setSessionLoaded] = useState(false)
  const [generating, setGenerating] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState(false)
  const [confirmDialog, setConfirmDialog] = useState<{ message: string; confirmLabel: string; onConfirm: () => Promise<void> } | null>(null)

  const flux = catalog?.architectures?.flux2_klein_gguf
  const isFlux = architecture === 'flux2_klein_gguf'
  const selectedCheckpoint = architecture === 'checkpoint' && !!checkpoint
  const fluxReady = !!flux?.ready && !!unetName && !!clipName && !!vaeName

  const refresh = useCallback(async () => {
    try {
      const [nextStatus, nextJobs, nextAerisImages, nextManualEdits, nextGpuStatus] = await Promise.all([request<Status>('/status'), request<Job[]>('/jobs'), request<AerisImage[]>('/images'), request<ManualEdit[]>('/manual-edits'), request<GPUStatus>('/gpu-status')])
      setStatus(nextStatus)
      setGpuStatus(nextGpuStatus)
      setJobs(nextJobs)
      setAerisImages(nextAerisImages)
      setManualEdits(nextManualEdits.map(item => ({ ...item, url: item.url.startsWith('http') ? item.url : API + item.url })))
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

  useEffect(() => {
    let alive = true
    request<Record<string, unknown>>('/session-settings').then((saved) => {
      if (!alive) return
      if (typeof saved.architecture === 'string') setArchitecture(saved.architecture)
      if (typeof saved.checkpoint === 'string') setCheckpoint(saved.checkpoint)
      if (typeof saved.unet_name === 'string') setUnetName(saved.unet_name)
      if (typeof saved.clip_name === 'string') setClipName(saved.clip_name)
      if (typeof saved.vae_name === 'string') setVaeName(saved.vae_name)
      if (typeof saved.lora_name === 'string') setLoraName(saved.lora_name)
      if (typeof saved.lora_strength === 'number') setLoraStrength(saved.lora_strength)
      if (typeof saved.prompt === 'string') setPrompt(saved.prompt)
      if (typeof saved.negative_prompt === 'string') setNegative(saved.negative_prompt)
      if (typeof saved.width === 'number') setWidth(saved.width)
      if (typeof saved.height === 'number') setHeight(saved.height)
      if (typeof saved.flux_steps === 'number') setFluxSteps(saved.flux_steps)
      if (typeof saved.checkpoint_steps === 'number') setCheckpointSteps(saved.checkpoint_steps)
      if (typeof saved.seed === 'number') setSeed(saved.seed)
      setRefinementModel(typeof saved.refinement_model === 'string' ? saved.refinement_model : ollamaModel)
      setRefinementThinking(saved.refinement_thinking === true)
    }).catch((reason) => {
      if (alive) setError(reason instanceof Error ? reason.message : 'Could not restore Image Studio settings.')
    }).finally(() => { if (alive) setSessionLoaded(true) })
    return () => { alive = false }
  }, [])

  useEffect(() => {
    if (!sessionLoaded) return
    const timer = window.setTimeout(() => {
      void request('/session-settings', { method: 'PATCH', body: JSON.stringify({
        architecture, checkpoint, unet_name: unetName, clip_name: clipName, vae_name: vaeName,
        lora_name: loraName, lora_strength: loraStrength, prompt, negative_prompt: negative,
        width, height, flux_steps: fluxSteps, checkpoint_steps: checkpointSteps, seed,
        refinement_model: refinementModel, refinement_thinking: refinementThinking,
      }) }).catch((reason) => setError(reason instanceof Error ? reason.message : 'Could not save Image Studio settings.'))
    }, 250)
    return () => window.clearTimeout(timer)
  }, [sessionLoaded, architecture, checkpoint, unetName, clipName, vaeName, loraName, loraStrength, prompt, negative, width, height, fluxSteps, checkpointSteps, seed, refinementModel, refinementThinking])
  const activeJob = jobs.find((job) => ['queued', 'running', 'submitting'].includes(job.status))
  const latestImages = aerisImages
  const galleryItems = [
    ...latestImages.map(item => ({ kind: 'aeris' as const, created_at: item.created_at, item })),
    ...manualEdits.map(item => ({ kind: 'manual' as const, created_at: item.created_at, item })),
  ].sort((left, right) => right.created_at - left.created_at)

  function deleteAerisImage(imageId: string) {
    setConfirmDialog({
      message: 'Delete this AERIS-managed copy from Launcher\\AERIS\\data\\images? The original ComfyUI file will be left untouched.',
      confirmLabel: 'Delete local copy',
      onConfirm: async () => {
        setDeletingAerisImageId(imageId)
        setError('')
        try {
          await request<{ deleted: string }>('/images/' + encodeURIComponent(imageId), { method: 'DELETE' })
          setAerisImages(current => current.filter(image => image.aeris_image_id !== imageId))
          setJobs(current => current.map(job => ({ ...job, outputs: (job.outputs ?? []).filter(output => output.aeris_image_id !== imageId) })))
          setNotice('Image deleted from the local AERIS library.')
        } catch (reason) {
          setError(reason instanceof Error ? reason.message : 'Could not delete the AERIS image.')
        } finally {
          setDeletingAerisImageId(null)
        }
      },
    })
  }

  function deleteManualEdit(item: ManualEdit) {
    setConfirmDialog({
      message: 'Permanently delete this manually edited image? This cannot be undone.',
      confirmLabel: 'Delete image',
      onConfirm: async () => {
        setDeletingManualEditId(item.id)
        setError('')
        try {
          await request<{ deleted: string }>('/manual-edits/' + encodeURIComponent(item.id), { method: 'DELETE' })
          setManualEdits(current => current.filter(image => image.id !== item.id))
          setNotice('Manual edit deleted from the local gallery.')
        } catch (reason) {
          setError(reason instanceof Error ? reason.message : 'Could not delete the manual edit.')
        } finally {
          setDeletingManualEditId(null)
        }
      },
    })
  }

  async function retryGPURelease() {
    setBusy(true); setError(''); setNotice('')
    try {
      const result = await request<GPUStatus>('/gpu/retry-release', { method: 'POST' })
      setGpuStatus(result)
      setNotice('GPU release recovery completed. Ollama can resume.')
      await refresh()
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'GPU release recovery failed.')
    } finally { setBusy(false) }
  }

  async function start() {
    setBusy(true); setError('')
    try { await request('/start', { method: 'POST' }); await refresh() }
    catch (reason) { setError(reason instanceof Error ? reason.message : 'Could not start ComfyUI.') }
    finally { setBusy(false) }
  }

  async function prepare() {
    if (!refinementModel || !prompt.trim()) return
    setPreparing(true); setError(''); setNotice(''); setPreparePhase('Checking GPU availability…')
    try {
      const gpu = await request<{ owner?: string }>('/gpu-status')
      if (gpu.owner === 'comfyui' || gpu.owner === 'ollama') {
        setPreparePhase('Waiting for GPU access…')
      } else {
        setPreparePhase('Sending prompt to Ollama…')
      }
      const result = await request<{ prompt: string }>('/prepare-prompt', { method: 'POST', body: JSON.stringify({ model: refinementModel, prompt, think: refinementThinking }) })
      setPrompt(result.prompt)
      setNotice('Prompt refined with ' + refinementModel + '.')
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
            negative_prompt: '',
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
      <header className="studio-header"><div><span>LOCAL MEDIA GENERATION</span><h2>Image Studio</h2></div><button onClick={onClose} aria-label="Close Image Studio" title="Close Image Studio">×</button></header>
      <div className="studio-status"><span className={'studio-dot ' + (status?.status === 'ready' || status?.status === 'busy' ? 'online' : '')}/><strong>{status?.status ?? 'Checking ComfyUI…'}</strong><span>{status?.owner ? (status.owner === 'aeris' ? 'Managed by AERIS' : 'External instance') : ''}</span><span className="studio-queue">Queue {status?.queue_running ?? 0} running · {status?.queue_pending ?? 0} pending</span><span className="studio-queue">GPU {gpuStatus?.owner ?? 'checking'} · {gpuStatus?.waiting_ollama ?? 0} Ollama / {gpuStatus?.waiting_comfyui ?? 0} image waiters</span>{gpuStatus?.owner === 'comfyui_release_error' && <button disabled={busy} onClick={() => void retryGPURelease()}>{busy ? 'Recovering…' : 'Retry GPU release'}</button>}{status?.status === 'not_running' && <button disabled={busy} onClick={() => void start()}>{busy ? 'Starting…' : 'Start ComfyUI'}</button>}</div>
      {gpuStatus?.last_error && <p className="studio-error">GPU recovery: {gpuStatus.last_error}</p>}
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
        <div className="studio-actions">
          <button className="studio-secondary" title="Use the selected Ollama model to refine the image prompt" onClick={() => void prepare()} disabled={preparing || !prompt.trim() || !refinementModel}>{preparing ? (preparePhase || 'Refining…') : '✧ Refine with Ollama'}</button>
          <label className="studio-refinement-model">REFINEMENT MODEL<select value={refinementModel} onChange={(event) => setRefinementModel(event.target.value)} disabled={preparing}><option value="">Choose an installed Ollama model</option>{ollamaModels.map((item) => <option key={item.name} value={item.name}>{item.name}</option>)}</select></label>
          <button type="button" className={'studio-thinking-toggle ' + (refinementThinking ? 'on' : '')} onClick={() => setRefinementThinking(value => !value)} disabled={preparing}>Thinking {refinementThinking ? 'On' : 'Off'}</button>
          <span>{preparing ? 'Ollama is refining the prompt before GPU handoff.' : 'Thinking is off by default for faster refinement.'}</span>
        </div>
        {!isFlux && <label>NEGATIVE PROMPT<textarea value={negative} onChange={(event) => setNegative(event.target.value)} rows={2}/></label>}
        {isFlux && <p className="studio-hint">FLUX.2 Klein preset: CFG 1.0 · Euler · Simple scheduler. This workflow uses a single positive prompt.</p>}
        <div className="studio-fields">
          <label>WIDTH<select value={isFlux ? width : Math.min(width, 768)} onChange={(event) => setWidth(Number(event.target.value))}>{(isFlux ? [512, 640, 768, 896, 1024] : [512, 576, 640, 704, 768]).map(value => <option key={value} value={value}>{value}px</option>)}</select></label>
          <label>HEIGHT<select value={isFlux ? height : Math.min(height, 768)} onChange={(event) => setHeight(Number(event.target.value))}>{(isFlux ? [512, 640, 768, 896, 1024] : [512, 576, 640, 704, 768]).map(value => <option key={value} value={value}>{value}px</option>)}</select></label>
          <label>STEPS<select value={isFlux ? fluxSteps : checkpointSteps} onChange={(event) => isFlux ? setFluxSteps(Number(event.target.value)) : setCheckpointSteps(Number(event.target.value))}>{(isFlux ? [4, 6, 8, 12, 16, 20] : [12, 16, 20, 24, 28, 32]).map(value => <option key={value} value={value}>{value}</option>)}</select></label>
          <label>SEED<input type="number" value={seed} onChange={(event) => setSeed(Number(event.target.value))}/></label>
        </div>
        <button className="studio-generate" title="Queue image generation with the selected workflow and settings" onClick={() => void generate()} disabled={generating || (isFlux ? !fluxReady : !selectedCheckpoint) || !prompt.trim() || !['ready', 'busy'].includes(status?.status ?? '')}>{generating ? 'Queueing…' : 'Generate image'}</button>
      </div>
      {notice && <p className="studio-notice">{notice}</p>}{error && <p className="studio-error">{error}</p>}
      {(galleryItems.length > 0) && <div className="studio-section studio-gallery-section">
        <button type="button" className="studio-section-toggle" onClick={() => setGalleryExpanded(value => !value)} aria-expanded={galleryExpanded}>
          <span>IMAGE GALLERY · {galleryItems.length}</span><span>{galleryExpanded ? 'Hide' : 'Show'}</span>
        </button>
        {galleryExpanded && <>
          <div className="studio-gallery">
            {galleryItems.slice(0, galleryVisibleCount).map(entry => entry.kind === 'aeris'
              ? <div className="studio-image-card" key={'aeris-' + entry.item.aeris_image_id}>
                  <a href={imageUrl(entry.item)} target="_blank" rel="noreferrer"><img src={imageUrl(entry.item)} alt={entry.item.category === 'ai-edits' ? 'AI-edited by AERIS' : 'Generated by AERIS'} loading="lazy"/></a>
                  <div className="studio-image-actions"><button title="Open the manual image editor" aria-label="Manually edit image" onClick={() => setEditorTarget({ src: imageUrl(entry.item), title: entry.item.filename })}>✎ Manual edit</button><button title="Describe changes and edit this image with AI" aria-label="AI edit image" onClick={() => { const sourceJob = jobs.find(job => job.id === entry.item.job_id); setAiEditTarget({ src: imageUrl(entry.item), title: entry.item.filename, originalPrompt: String(entry.item.original_prompt || entry.item.prompt || sourceJob?.metadata?.prompt || sourceJob?.metadata?.original_prompt || '') }) }}>✧ AI edit</button><a href={imageUrl(entry.item, true)} title="Save image">↓ Save</a><button className="studio-image-delete" title="Delete this image from the local gallery" aria-label="Delete image" onClick={() => void deleteAerisImage(entry.item.aeris_image_id)} disabled={deletingAerisImageId === entry.item.aeris_image_id}>{deletingAerisImageId === entry.item.aeris_image_id ? 'Deleting…' : 'Delete'}</button></div>
                </div>
              : <div className="studio-image-card" key={'manual-' + entry.item.id}>
                  <a href={entry.item.url} target="_blank" rel="noreferrer"><img src={entry.item.url} alt="Manually edited copy" loading="lazy"/></a>
                  <div className="studio-image-actions"><button title="Open this saved image in the manual editor" aria-label="Edit image again" onClick={() => setEditorTarget({ src: entry.item.url, title: entry.item.filename })}>✎ Edit again</button><button title="Describe changes and edit this image with AI" aria-label="AI edit image" onClick={() => setAiEditTarget({ src: entry.item.url, title: entry.item.filename, originalPrompt: '' })}>✧ AI edit</button><a href={entry.item.url + '?download=true'} title="Save image">↓ Save</a><button className="studio-image-delete" title="Delete this edited image from the local gallery" aria-label="Delete edited image" onClick={() => void deleteManualEdit(entry.item)} disabled={deletingManualEditId === entry.item.id}>{deletingManualEditId === entry.item.id ? 'Deleting…' : 'Delete'}</button></div>
                </div>
            )}
          </div>
          {galleryItems.length > galleryVisibleCount && <button className="studio-show-more" onClick={() => setGalleryVisibleCount(count => count + 8)}>Show more · {Math.min(8, galleryItems.length - galleryVisibleCount)} images</button>}
        </>}
      </div>}
      <div className="studio-section studio-history">
        <button type="button" className="studio-section-toggle" onClick={() => setJobHistoryExpanded(value => !value)} aria-expanded={jobHistoryExpanded}>
          <span>JOB HISTORY {activeJob ? '· GENERATING' : ''} · {jobs.length}</span><span>{jobHistoryExpanded ? 'Hide' : 'Show'}</span>
        </button>
        {jobHistoryExpanded && <>
          {jobs.length === 0 ? <p>No image jobs yet.</p> : jobs.slice(0, jobVisibleCount).map(job => <div className="studio-job" key={job.id}><div><strong>{job.status}</strong><small>{job.phase ?? 'Image operation'} · {job.progress ?? 0}%</small><small>{new Date(job.created_at * 1000).toLocaleString('en-IN')}</small>{job.error && <small className="studio-error">{job.error}</small>}{job.metadata?.kind === 'ai_edit' && <small>AI edit · {String(job.metadata.vision_model ?? 'Vision model')}</small>}</div><span>{job.outputs?.length ?? 0} image(s)</span></div>)}
          {jobs.length > jobVisibleCount && <button className="studio-show-more" onClick={() => setJobVisibleCount(count => count + 8)}>Show more · {Math.min(8, jobs.length - jobVisibleCount)} jobs</button>}
        </>}
      </div>
      {editorTarget && <ManualImageEditor src={editorTarget.src} title={editorTarget.title} onClose={() => setEditorTarget(null)} onSaved={image => { setManualEdits(current => [{ ...image, created_at: Date.now() / 1000 }, ...current]); setNotice('Edited copy saved to the local gallery.') }}/>}
      {aiEditTarget && <AIImageEditDialog src={aiEditTarget.src} title={aiEditTarget.title} originalPrompt={aiEditTarget.originalPrompt} chatContext={chatContext} models={ollamaModels} onClose={() => setAiEditTarget(null)} onQueued={(job, _preparedPrompt) => { setNotice('Qwen3.5 prepared the edit and FLUX.2 Klein job ' + job.id.slice(0, 8) + ' was queued.'); void refresh() }}/>}
      {confirmDialog && <div className="studio-confirm-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) setConfirmDialog(null) }}>
        <section className="studio-confirm-dialog" role="alertdialog" aria-modal="true" aria-label="Confirm image deletion">
          <span>!</span><h3>Delete image?</h3><p>{confirmDialog.message}</p>
          <div><button type="button" onClick={() => setConfirmDialog(null)}>Cancel</button><button type="button" className="studio-confirm-delete" onClick={() => { const action = confirmDialog.onConfirm; setConfirmDialog(null); void action() }}>{confirmDialog.confirmLabel}</button></div>
        </section>
      </div>}
    </section>
  </div>
}
