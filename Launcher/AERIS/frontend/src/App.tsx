import { useCallback, useEffect, useMemo, useRef, useState, type DragEvent } from 'react'
import './App.css'
import MessageRenderer from './MessageRenderer'
import ComfyUIPanel from './ComfyUIPanel'
import MemoryPanel from './MemoryPanel'
import SettingsPanel from './SettingsPanel'

const API = import.meta.env.VITE_AERIS_API_URL ?? 'http://127.0.0.1:8001'
const MAX_PENDING_ATTACHMENTS = 8
const MAX_PENDING_IMAGES = 4
const IMAGE_ATTACHMENT_EXTENSIONS = new Set(['.png', '.jpg', '.jpeg', '.webp'])
const VIDEO_ATTACHMENT_EXTENSIONS = new Set(['.mp4', '.mov', '.mkv', '.webm'])
const AUDIO_ATTACHMENT_EXTENSIONS = new Set(['.wav', '.mp3', '.m4a', '.flac', '.ogg', '.opus', '.aac'])
const MAX_ATTACHMENT_BYTES = 25 * 1024 * 1024
const WORKSPACE_LAYOUT_STORAGE_KEY = 'aeris.workspace.sidebar-layout.v1'

function readWorkspaceLayoutPreference(key: 'sidebarOpen' | 'inspectorOpen') {
  try {
    const saved = JSON.parse(window.localStorage.getItem(WORKSPACE_LAYOUT_STORAGE_KEY) ?? '{}') as Record<string, unknown>
    return typeof saved[key] === 'boolean' ? saved[key] as boolean : true
  } catch { return true }
}
const ACCEPTED_ATTACHMENT_EXTENSIONS = new Set([
  '.pdf', '.docx', '.pptx', '.xlsx', '.txt', '.md', '.csv', '.json',
  '.xml', '.html', '.png', '.jpg', '.jpeg', '.webp',
  '.mp4', '.mov', '.mkv', '.webm', '.wav', '.mp3', '.m4a', '.flac', '.ogg', '.opus', '.aac',
])
const ACCEPTED_ATTACHMENT_INPUT = [...ACCEPTED_ATTACHMENT_EXTENSIONS].join(',')
type Model = { name: string; size?: number; details?: { family?: string; parameter_size?: string }; metadata?: { architecture?: Record<string, string | number>; capabilities?: string[] } | null }
type Profile = { id: string; name: string; description: string; system_prompt: string; settings: Record<string, unknown>; is_default: boolean }
type Conversation = { id: string; title: string; assistant_profile_id: string | null; project_id: string | null; model: string | null; is_pinned: boolean; created_at: string; updated_at: string }
type Project = { id: string; name: string; description: string; metadata: Record<string, unknown>; conversation_count: number; last_activity_at: string | null; created_at: string; updated_at: string }
type ProjectSummary = { project_id: string; layer: 'quick' | 'deep'; content: string; metadata: Record<string, unknown>; updated_at: string }
type Message = { id: string; role: 'user' | 'assistant' | 'system' | 'tool'; content: string; created_at: string; metadata: Record<string, unknown>; parts?: unknown[] }
type PendingAttachment = { file: File; id?: string; uploadProgress?: number; uploadStatus?: 'uploading' | 'uploaded' | 'failed' }
type ExistingAttachment = { id: string; original_name: string; mime_type?: string | null; size_bytes: number; created_at?: string; metadata?: Record<string, unknown>; kind?: 'upload' | 'generated' }
type DocumentPreview = { item: ExistingAttachment; kind: 'text' | 'image' | 'pdf' | 'video' | 'audio'; text?: string; src?: string }
type WorkspaceDialog = { title: string; message: string; input?: boolean; confirmLabel: string; destructive?: boolean; onConfirm: (value: string) => Promise<void> }
type Usage = { prompt_eval_count?: number; eval_count?: number; total_duration?: number; load_duration?: number }
type ToolItem = { id: string; name: string; description: string; mode: string; implemented: boolean; enabled: boolean }
type WebSource = { title: string; url: string; snippet?: string }
type SkillItem = { id: string; name: string; description: string; version: string; tags: string[]; enabled: boolean }
type WorkspacePreferences = { model: string | null; assistant_profile_id: string | null; thinking: boolean; context_by_model: Record<string, number> }
type ChatImageJob = { id: string; status: string; phase?: string; progress?: number; error?: string | null; metadata?: Record<string, unknown>; outputs?: { filename: string; subfolder?: string; type?: string; aeris_url?: string }[] }
function chatImageUrl(image: { filename: string; subfolder?: string; type?: string; aeris_url?: string }) {
  if (image.aeris_url) return API + image.aeris_url
  return API + '/api/tools/comfyui/image?filename=' + encodeURIComponent(image.filename) + '&subfolder=' + encodeURIComponent(image.subfolder ?? '') + '&type=' + encodeURIComponent(image.type ?? 'output')
}

async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(API + '/api' + path, { ...init, headers: { 'Content-Type': 'application/json', ...init?.headers } })
  if (!response.ok) {
    let detail = 'Request failed (' + response.status + ')'
    try { const body = await response.json(); detail = body.detail ?? body.message ?? detail } catch { /* non-JSON error */ }
    throw new Error(detail)
  }
  if (response.status === 204) return undefined as T
  return response.json() as Promise<T>
}
function uploadAttachmentWithProgress(
  url: string,
  file: File,
  signal: AbortSignal,
  onProgress: (percent: number) => void,
): Promise<{ id: string }> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    const abortUpload = () => xhr.abort()
    const cleanup = () => signal.removeEventListener('abort', abortUpload)
    xhr.open('POST', url)
    xhr.setRequestHeader('Content-Type', file.type || 'application/octet-stream')
    xhr.setRequestHeader('X-File-Name', encodeURIComponent(file.name))
    xhr.upload.addEventListener('progress', (event) => {
      if (event.lengthComputable && event.total > 0) {
        onProgress(Math.min(100, Math.round(event.loaded / event.total * 100)))
      }
    })
    xhr.addEventListener('load', () => {
      cleanup()
      let payload: { id?: string; detail?: string } = {}
      try { payload = JSON.parse(xhr.responseText) as { id?: string; detail?: string } } catch { /* handled below */ }
      if (xhr.status < 200 || xhr.status >= 300) {
        reject(new Error(payload.detail ?? 'Could not upload ' + file.name + ' (' + xhr.status + ').'))
        return
      }
      if (!payload.id) {
        reject(new Error('The upload did not return a file ID for ' + file.name + '.'))
        return
      }
      onProgress(100)
      resolve({ id: payload.id })
    })
    xhr.addEventListener('error', () => {
      cleanup()
      reject(new Error('Network error while uploading ' + file.name + '.'))
    })
    xhr.addEventListener('abort', () => {
      cleanup()
      reject(new DOMException('The upload was cancelled.', 'AbortError'))
    })
    signal.addEventListener('abort', abortUpload, { once: true })
    if (signal.aborted) {
      abortUpload()
      return
    }
    xhr.send(file)
  })
}

function duration(ns?: number) { if (!ns) return '—'; return ns >= 1e9 ? (ns / 1e9).toFixed(1) + ' s' : (ns / 1e6).toFixed(0) + ' ms' }
function formatFileSize(bytes: number) {
  if (bytes < 1024) return bytes + ' B'
  if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(0) + ' KB'
  return (bytes / (1024 * 1024)).toFixed(1) + ' MB'
}
function fileExtension(filename: string) {
  const dot = filename.lastIndexOf('.')
  return dot >= 0 ? filename.slice(dot).toLowerCase() : ''
}

function isExplicitDocumentCreationRequest(prompt: string) {
  const value = prompt.trim().toLowerCase()
  if (!value || /^(how|what|why|when|where)\b/.test(value)) return false
  if (/\b(?:don't|do not|never|stop)\b.{0,50}\b(?:create|make|generate)\b/.test(value)) return false
  return /\b(?:create|make|generate|produce|export|save|prepare)\b.{0,100}\b(?:file|document|docx|pdf|txt|text file|markdown|\bmd\b|csv|html|spreadsheet|workbook|xlsx|presentation)\b/.test(value)
}

function documentFormatsFromPrompt(prompt: string) {
  const value = prompt.toLowerCase()
  const formats = [
    { format: 'txt', pattern: /\b(?:txt|text file|plain text)\b|\.txt\b/ },
    { format: 'md', pattern: /\b(?:markdown|md file)\b|\.md\b/ },
    { format: 'pdf', pattern: /\bpdf\b|\.pdf\b/ },
    { format: 'docx', pattern: /\b(?:docx|word document)\b|\.docx\b/ },
    { format: 'xlsx', pattern: /\b(?:xlsx|excel workbook|spreadsheet)\b|\.xlsx\b/ },
    { format: 'csv', pattern: /\bcsv\b|\.csv\b/ },
    { format: 'html', pattern: /\bhtml\b|\.html\b/ },
  ].filter((item) => item.pattern.test(value)).map((item) => item.format)
  return formats.length ? formats : ['docx']
}
function documentBlueprintSupportsCsv(blueprint: Record<string, unknown> | null) {
  if (!blueprint || !Array.isArray(blueprint.blocks)) return false
  const blocks = blueprint.blocks.filter((value): value is Record<string, unknown> => Boolean(value) && typeof value === 'object')
  return blocks.length === blueprint.blocks.length
    && blocks.filter((block) => block.type === 'table').length === 1
    && blocks.every((block) => block.type === 'table' || block.type === 'heading')
}

function documentBlueprintPreview(blueprint: Record<string, unknown> | null) {
  if (!blueprint) return ''
  const blocks = Array.isArray(blueprint.blocks) ? blueprint.blocks : []
  const parts = blocks.map((value) => {
    if (!value || typeof value !== 'object') return ''
    const block = value as Record<string, unknown>
    const kind = String(block.type ?? '')
    if (kind === 'heading' || kind === 'paragraph' || kind === 'quote' || kind === 'code') {
      return typeof block.text === 'string' ? block.text : ''
    }
    if (kind === 'list') {
      return Array.isArray(block.items) ? block.items.filter((item): item is string => typeof item === 'string').map((item) => '• ' + item).join('\n') : ''
    }
    if (kind === 'table') {
      const headers = Array.isArray(block.headers) ? block.headers.map(String) : []
      const rows = Array.isArray(block.rows) ? block.rows.map((row) => Array.isArray(row) ? row.map(String).join(' | ') : '') : []
      return [headers.join(' | '), ...rows].join('\n')
    }
    if (kind === 'chart') {
      const title = typeof block.title === 'string' && block.title ? block.title : 'Chart'
      const categories = Array.isArray(block.categories) ? block.categories.map(String) : []
      return '[Chart: ' + title + ']\n' + categories.join(' · ')
    }
    if (kind === 'divider') return '────────────────────────'
    if (kind === 'page_break') return '[Page break]'
    return ''
  }).filter(Boolean)
  return parts.join('\n\n').slice(0, 12000)
}

function PendingAttachmentChip({ item, disabled, onRemove }: {
  item: PendingAttachment
  disabled: boolean
  onRemove: () => void
}) {
  const previewRef = useRef<HTMLImageElement | null>(null)
  const isImage = IMAGE_ATTACHMENT_EXTENSIONS.has(fileExtension(item.file.name))
  const isPdf = fileExtension(item.file.name) === '.pdf'
  const isVideo = VIDEO_ATTACHMENT_EXTENSIONS.has(fileExtension(item.file.name))
  const isAudio = AUDIO_ATTACHMENT_EXTENSIONS.has(fileExtension(item.file.name))
  const pdfPreviewRef = useRef<HTMLIFrameElement | null>(null)
  const videoPreviewRef = useRef<HTMLVideoElement | null>(null)
  const audioPreviewRef = useRef<HTMLAudioElement | null>(null)
  const [previewOpen, setPreviewOpen] = useState(false)
  useEffect(() => {
    if (!isImage) return
    const url = URL.createObjectURL(item.file)
    if (previewRef.current) previewRef.current.src = url
    return () => {
      if (previewRef.current) previewRef.current.removeAttribute('src')
      URL.revokeObjectURL(url)
    }
  }, [item.file, isImage])
  useEffect(() => {
    if (!isPdf && !isVideo && !isAudio) return
    const url = URL.createObjectURL(item.file)
    const previewElement = isPdf ? pdfPreviewRef.current : isVideo ? videoPreviewRef.current : audioPreviewRef.current
    if (previewElement) previewElement.src = url
    return () => {
      if (previewElement) {
        previewElement.removeAttribute('src')
        if (previewElement instanceof HTMLMediaElement) previewElement.load()
      }
      URL.revokeObjectURL(url)
    }
  }, [item.file, isPdf, isVideo, isAudio])

  return (
    <div className="pending-attachment" title={item.file.name}>
      {isImage
        ? <img ref={previewRef} className="pending-attachment-preview" alt={item.file.name} />
        : <span className="pending-attachment-type">{fileExtension(item.file.name).slice(1).toUpperCase()}</span>}
      <span className="pending-attachment-name">
        {item.file.name}
        <small>{item.uploadStatus === 'uploading'
          ? 'Uploading · ' + (item.uploadProgress ?? 0) + '%'
          : item.uploadStatus === 'uploaded' ? 'Uploaded · ' + formatFileSize(item.file.size)
            : item.uploadStatus === 'failed' ? 'Upload failed · retry Send' : formatFileSize(item.file.size)}</small>
        {item.uploadStatus === 'uploading' && <span
          className="attachment-upload-progress"
          role="progressbar"
          aria-label={'Uploading ' + item.file.name}
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={item.uploadProgress ?? 0}
        ><span style={{ width: (item.uploadProgress ?? 0) + '%' }} /></span>}
      </span>
      {(isPdf || isVideo || isAudio) && <button
        type="button"
        className="attachment-preview-toggle"
        onClick={() => setPreviewOpen((open) => !open)}
        aria-expanded={previewOpen}
      >{previewOpen ? 'Hide' : 'Preview'}</button>}
      <button type="button" aria-label={'Remove ' + item.file.name} onClick={onRemove} disabled={disabled}>×</button>
      {(isPdf || isVideo || isAudio) && <div className="pending-attachment-preview-panel" hidden={!previewOpen}>
        {isPdf
          ? <iframe ref={pdfPreviewRef} title={'PDF preview: ' + item.file.name} />
          : isVideo
            ? <video ref={videoPreviewRef} controls preload="metadata">Your browser cannot preview this video.</video>
            : <audio ref={audioPreviewRef} controls preload="metadata">Your browser cannot preview this audio.</audio>}
      </div>}
    </div>
  )
}

function App() {
  const [models, setModels] = useState<Model[]>([])
  const [profiles, setProfiles] = useState<Profile[]>([])
  const [conversations, setConversations] = useState<Conversation[]>([])
  const [projects, setProjects] = useState<Project[]>([])
  const [selectedProjectId, setSelectedProjectId] = useState<string | null>(null)
  const [projectMenu, setProjectMenu] = useState<{ id: string; left: number; top: number } | null>(null)
  const [projectPicker, setProjectPicker] = useState<{ conversationId: string; value: string } | null>(null)
  const [active, setActive] = useState<Conversation | null>(null)
  const [messages, setMessages] = useState<Message[]>([])
  const [model, setModel] = useState('')
  const [profile, setProfile] = useState('')
  const [contextLimit, setContextLimit] = useState(4096)
  const [thinking, setThinking] = useState(false)
  const [workspacePreferences, setWorkspacePreferences] = useState<WorkspacePreferences>({ model: null, assistant_profile_id: null, thinking: false, context_by_model: {} })
  const [draft, setDraft] = useState('')
  const [pendingAttachments, setPendingAttachments] = useState<PendingAttachment[]>([])
  const [availableAttachments, setAvailableAttachments] = useState<ExistingAttachment[]>([])
  const [generatedFiles, setGeneratedFiles] = useState<ExistingAttachment[]>([])
  const [documentCreatorOpen, setDocumentCreatorOpen] = useState(false)
  const [documentPrompt, setDocumentPrompt] = useState('')
  const [documentBlueprint, setDocumentBlueprint] = useState<Record<string, unknown> | null>(null)
  const [documentFormats, setDocumentFormats] = useState<string[]>(['docx'])
  const [documentCreatorBusy, setDocumentCreatorBusy] = useState(false)
  const [documentCreatorError, setDocumentCreatorError] = useState('')
  const [selectedExistingAttachmentIds, setSelectedExistingAttachmentIds] = useState<string[]>([])
  const [attachmentsLoading, setAttachmentsLoading] = useState(false)
  const [processingStage, setProcessingStage] = useState('')
  const [documentsOpen, setDocumentsOpen] = useState(false)
  const [uploadedExpanded, setUploadedExpanded] = useState(true)
  const [generatedExpanded, setGeneratedExpanded] = useState(true)
  const [uploadedVisibleCount, setUploadedVisibleCount] = useState(4)
  const [documentPreview, setDocumentPreview] = useState<DocumentPreview | null>(null)
  const [documentPreviewLoading, setDocumentPreviewLoading] = useState(false)
  const [sidebarOpen, setSidebarOpen] = useState(() => readWorkspaceLayoutPreference('sidebarOpen'))
  const [inspectorOpen, setInspectorOpen] = useState(() => readWorkspaceLayoutPreference('inspectorOpen'))
  const [topbarHidden, setTopbarHidden] = useState(false)
  const [workspaceDialog, setWorkspaceDialog] = useState<WorkspaceDialog | null>(null)
  const [workspaceDialogValue, setWorkspaceDialogValue] = useState('')
  const [isDraggingFiles, setIsDraggingFiles] = useState(false)
  const dragDepthRef = useRef(0)
  const attachmentInputRef = useRef<HTMLInputElement | null>(null)
  const [editingMessageId, setEditingMessageId] = useState<string | null>(null)
  const [editDraft, setEditDraft] = useState('')
  const [search, setSearch] = useState('')
  const [conversationMenu, setConversationMenu] = useState<{ id: string; left: number; top: number } | null>(null)
  const conversationMenuRef = useRef<HTMLDivElement | null>(null)
  const projectMenuRef = useRef<HTMLDivElement | null>(null)
  const [connection, setConnection] = useState('checking')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [usage, setUsage] = useState<Usage | null>(null)
  const [toolsOpen, setToolsOpen] = useState(false)
  const [settingsOpen, setSettingsOpen] = useState(false)
  const [imageStudioOpen, setImageStudioOpen] = useState(false)
  const [chatImageJobs, setChatImageJobs] = useState<ChatImageJob[]>([])
  const [imageMode, setImageMode] = useState(false)
  const [toolItems, setToolItems] = useState<ToolItem[]>([])
  const [skillItems, setSkillItems] = useState<SkillItem[]>([])
  const [toolBusy, setToolBusy] = useState(false)
  const webSearch = toolItems.find((item) => item.id === 'web_search')?.enabled ?? false
  const imageStudioEnabled = toolItems.find((item) => item.id === 'image_studio')?.enabled ?? false
  const enabledCapabilityCount = toolItems.filter((item) => item.enabled && item.id !== 'image_studio').length + skillItems.filter((item) => item.enabled).length
  const documentCount = availableAttachments.length + generatedFiles.length
  const [tab, setTab] = useState<'context' | 'summary' | 'memory'>('context')
  const [summary, setSummary] = useState<unknown>(null)
  const [projectSummaries, setProjectSummaries] = useState<ProjectSummary[]>([])
  const [loading, setLoading] = useState(false)
  const abortRef = useRef<AbortController | null>(null)
  const messageScrollRef = useRef<HTMLElement | null>(null)
  const shouldAutoScrollRef = useRef(true)
  const textareaRef = useRef<HTMLTextAreaElement | null>(null)
  const toolsPopoverRef = useRef<HTMLDivElement | null>(null)
  const toolsTriggerRef = useRef<HTMLButtonElement | null>(null)
  const [showScrollLatest, setShowScrollLatest] = useState(false)
  const lastMessageScrollTopRef = useRef(0)
  const programmaticScrollTargetRef = useRef<number | null>(null)

  useEffect(() => {
    try { window.localStorage.setItem(WORKSPACE_LAYOUT_STORAGE_KEY, JSON.stringify({ sidebarOpen, inspectorOpen })) } catch { /* Storage may be unavailable in restricted browser contexts. */ }
  }, [sidebarOpen, inspectorOpen])

  useEffect(() => {
    if (!imageStudioEnabled) {
      setImageMode(false)
      setImageStudioOpen(false)
    }
  }, [imageStudioEnabled])

  useEffect(() => {
    function syncWorkspaceLayout(event: StorageEvent) {
      if (event.key !== WORKSPACE_LAYOUT_STORAGE_KEY || !event.newValue) return
      try {
        const saved = JSON.parse(event.newValue) as Record<string, unknown>
        if (typeof saved.sidebarOpen === 'boolean') setSidebarOpen(saved.sidebarOpen)
        if (typeof saved.inspectorOpen === 'boolean') setInspectorOpen(saved.inspectorOpen)
      } catch { /* Ignore malformed cross-window preference updates. */ }
    }
    window.addEventListener('storage', syncWorkspaceLayout)
    return () => window.removeEventListener('storage', syncWorkspaceLayout)
  }, [])

  const selected = models.find((item) => item.name === model)
  const selectedSupportsVision = selected?.metadata?.capabilities?.includes('vision') ?? false
  const pendingImageCount = pendingAttachments.filter((item) =>
    IMAGE_ATTACHMENT_EXTENSIONS.has(fileExtension(item.file.name)),
  ).length
  const pendingPdfCount = pendingAttachments.filter((item) => fileExtension(item.file.name) === '.pdf').length
  const pendingVideoCount = pendingAttachments.filter((item) => VIDEO_ATTACHMENT_EXTENSIONS.has(fileExtension(item.file.name))).length
  const pendingAudioCount = pendingAttachments.filter((item) => AUDIO_ATTACHMENT_EXTENSIONS.has(fileExtension(item.file.name))).length
  const architecture = selected?.metadata?.architecture ?? {}
  const modelMax = useMemo(() => {
    const entry = Object.entries(architecture).find(([key]) => key.endsWith('.context_length'))
    return entry ? Number(entry[1]) : undefined
  }, [architecture])
  const effectiveContext = modelMax ? Math.min(contextLimit, modelMax) : contextLimit
  const percent = usage?.prompt_eval_count ? Math.min(100, usage.prompt_eval_count / effectiveContext * 100) : 0
  const activeProfileName = profiles.find((item) => item.id === profile)?.name ?? 'Default'
  const filtered = [...conversations]
    .filter((item) => (!selectedProjectId || item.project_id === selectedProjectId) && item.title.toLowerCase().includes(search.toLowerCase()))
    .sort((a, b) => Number(b.is_pinned) - Number(a.is_pinned) || b.updated_at.localeCompare(a.updated_at))

  const refreshConversations = useCallback(async () => {
    const result = await api<Conversation[]>('/conversations?limit=100')
    setConversations(result)
    return result
  }, [])
  const refreshProjects = useCallback(async () => {
    const result = await api<Project[]>('/projects')
    setProjects(result)
    return result
  }, [])
  const loadMessages = useCallback(async (id: string) => {
    setLoading(true)
    try {
      const result = await api<Message[]>('/conversations/' + id + '/messages')
      setMessages(result.filter((item) => item.role === 'user' || item.role === 'assistant'))
      const last = [...result].reverse().find((item) => item.role === 'assistant')
      setUsage((last?.metadata?.usage as Usage | undefined) ?? null)
    } finally { setLoading(false) }
  }, [])
  const refreshChatImageJobs = useCallback(async () => {
    if (!imageStudioEnabled) {
      setChatImageJobs([])
      return
    }
    try {
      const allJobs = await api<ChatImageJob[]>('/tools/comfyui/jobs')
      setChatImageJobs(allJobs.filter((job) => job.metadata?.kind === 'chat_image').slice(0, 50))
    } catch { /* Image Studio may be offline; chat itself remains available. */ }
  }, [imageStudioEnabled])

  useEffect(() => {
    if (!toolsOpen) return
    function closeOnOutsidePointer(event: PointerEvent) {
      const target = event.target
      if (!(target instanceof Node)) return
      if (toolsPopoverRef.current?.contains(target) || toolsTriggerRef.current?.contains(target)) return
      setToolsOpen(false)
    }
    function closeOnEscape(event: KeyboardEvent) {
      if (event.key === 'Escape') setToolsOpen(false)
    }
    document.addEventListener('pointerdown', closeOnOutsidePointer)
    document.addEventListener('keydown', closeOnEscape)
    return () => {
      document.removeEventListener('pointerdown', closeOnOutsidePointer)
      document.removeEventListener('keydown', closeOnEscape)
    }
  }, [toolsOpen])

  useEffect(() => {
    if (!projectMenu) return
    function closeProjectMenu(event: PointerEvent) {
      const target = event.target
      if (target instanceof Node && !projectMenuRef.current?.contains(target)) setProjectMenu(null)
    }
    function closeProjectMenuOnEscape(event: KeyboardEvent) {
      if (event.key === 'Escape') setProjectMenu(null)
    }
    document.addEventListener('pointerdown', closeProjectMenu)
    document.addEventListener('keydown', closeProjectMenuOnEscape)
    return () => {
      document.removeEventListener('pointerdown', closeProjectMenu)
      document.removeEventListener('keydown', closeProjectMenuOnEscape)
    }
  }, [projectMenu])

  useEffect(() => {
    if (!conversationMenu) return
    function closeConversationMenu(event: PointerEvent) {
      const target = event.target
      if (target instanceof Node && !conversationMenuRef.current?.contains(target)) setConversationMenu(null)
    }
    function closeConversationMenuOnEscape(event: KeyboardEvent) {
      if (event.key === 'Escape') setConversationMenu(null)
    }
    document.addEventListener('pointerdown', closeConversationMenu)
    document.addEventListener('keydown', closeConversationMenuOnEscape)
    return () => {
      document.removeEventListener('pointerdown', closeConversationMenu)
      document.removeEventListener('keydown', closeConversationMenuOnEscape)
    }
  }, [conversationMenu])

  useEffect(() => {
    if (!documentsOpen && !workspaceDialog && !documentCreatorOpen) return
    function closeWorkspaceOverlays(event: KeyboardEvent) {
      if (event.key !== 'Escape') return
      if (documentPreview) setDocumentPreview(null)
      else if (documentCreatorOpen) setDocumentCreatorOpen(false)
      else if (workspaceDialog) setWorkspaceDialog(null)
      else setDocumentsOpen(false)
    }
    document.addEventListener('keydown', closeWorkspaceOverlays)
    return () => document.removeEventListener('keydown', closeWorkspaceOverlays)
  }, [documentsOpen, workspaceDialog, documentPreview, documentCreatorOpen])

  useEffect(() => {
    if (!imageStudioEnabled) {
      setChatImageJobs([])
      return
    }
    void refreshChatImageJobs()
    const timer = window.setInterval(() => void refreshChatImageJobs(), 3000)
    return () => window.clearInterval(timer)
  }, [refreshChatImageJobs, imageStudioEnabled])

  const refreshInspector = useCallback(async (id: string, projectId: string | null = null) => {
    try {
      const results = await Promise.all([
        api<{ summary?: unknown }>('/inspect/' + id + '/summary'),
        projectId
          ? api<{ summaries: ProjectSummary[] }>('/projects/' + projectId + '/summary').catch(() => ({ summaries: [] as ProjectSummary[] }))
          : Promise.resolve({ summaries: [] as ProjectSummary[] }),
      ])
      setSummary(results[0].summary ?? null)
      setProjectSummaries(results[1].summaries ?? [])
    } catch { setSummary(null); setProjectSummaries([]) }
  }, [])

  useEffect(() => {
    if (tab !== 'summary' || !active?.id) return
    void refreshInspector(active.id, active.project_id)
  }, [tab, active?.id, active?.project_id, refreshInspector])

  useEffect(() => {
    let alive = true
    async function init() {
      try {
        const results = await Promise.all([
          fetch(API).then((response) => response.ok),
          api<{ models: Model[] }>('/models'),
          api<Profile[]>('/profiles'),
          api<Conversation[]>('/conversations?limit=100'),
          api<ToolItem[]>('/tools'),
          api<SkillItem[]>('/skills'),
          api<WorkspacePreferences>('/preferences'),
          api<Project[]>('/projects'),
        ])
        if (!alive) return
        setConnection(results[0] ? 'online' : 'offline')
        setModels(results[1].models ?? [])
        setProfiles(results[2])
        setConversations(results[3])
        setToolItems(results[4])
        setSkillItems(results[5])
        setWorkspacePreferences(results[6])
        setProjects(results[7])
        setThinking(results[6].thinking ?? false)
        const availableModels = results[1].models ?? []
        const firstModel = availableModels.some((item) => item.name === results[6].model)
          ? (results[6].model ?? '') : (availableModels[0]?.name ?? '')
        const preferredProfile = results[2].some((item) => item.id === results[6].assistant_profile_id)
          ? (results[6].assistant_profile_id ?? '') : (results[2].find((item) => item.is_default)?.id ?? '')
        setModel(firstModel)
        setProfile(preferredProfile)
        setContextLimit(results[6].context_by_model?.[firstModel] ?? 4096)
        if (results[3].length) {
          const requestedId = new URLSearchParams(window.location.search).get('conversation')
          const first = results[3].find((item) => item.id === requestedId) ?? results[3][0]
          setActive(first)
          setModel(first.model ?? firstModel)
          setProfile(first.assistant_profile_id ?? results[2].find((item) => item.is_default)?.id ?? preferredProfile)
          setContextLimit(results[6].context_by_model?.[first.model ?? firstModel] ?? 4096)
          await loadMessages(first.id)
          await refreshInspector(first.id, first.project_id)
        }
      } catch (reason) {
        if (alive) { setConnection('offline'); setError(reason instanceof Error ? reason.message : 'Could not connect to AERIS.') }
      }
    }
    void init()
    return () => { alive = false }
  }, [loadMessages, refreshInspector])
  useEffect(() => {
    setDocumentPreview(null)
    setUploadedVisibleCount(4)
    setUploadedExpanded(true)
    setSelectedExistingAttachmentIds([])
    let alive = true
    if (!active?.id) {
      setAvailableAttachments([])
      setGeneratedFiles([])
      setDocumentCreatorOpen(false)
      setSelectedExistingAttachmentIds([])
      return () => { alive = false }
    }
    setAttachmentsLoading(true)
    Promise.all([
      api<ExistingAttachment[]>('/files/' + active.id),
      api<ExistingAttachment[]>('/files/' + active.id + '/generated').catch(() => [] as ExistingAttachment[]),
    ])
      .then(([uploaded, generated]) => {
        if (!alive) return
        setAvailableAttachments(uploaded)
        setGeneratedFiles(generated.map((item) => ({ ...item, kind: 'generated' as const })))
      })
      .catch(() => {
        if (!alive) return
        setAvailableAttachments([])
        setGeneratedFiles([])
      })
      .finally(() => { if (alive) setAttachmentsLoading(false) })
    return () => { alive = false }
  }, [active?.id])

  useEffect(() => {
    const container = messageScrollRef.current
    if (!container || !shouldAutoScrollRef.current) return
    const target = Math.max(0, container.scrollHeight - container.clientHeight)
    programmaticScrollTargetRef.current = target
    container.scrollTop = target
    lastMessageScrollTopRef.current = container.scrollTop
    if (Math.abs(container.scrollTop - target) <= 2) programmaticScrollTargetRef.current = null
    setTopbarHidden(false)
    setShowScrollLatest(false)
  }, [messages, busy])

  useEffect(() => {
    lastMessageScrollTopRef.current = 0
    programmaticScrollTargetRef.current = null
    setTopbarHidden(false)
    setShowScrollLatest(false)
    shouldAutoScrollRef.current = true
  }, [active?.id])
  function addPendingAttachments(incoming: File[]) {
    if (!incoming.length) return
    if (imageMode) {
      setError('Turn Image mode off before attaching chat files.')
      return
    }
    const accepted: File[] = []
    const rejected: string[] = []
    let imageCount = pendingAttachments.filter((item) =>
      IMAGE_ATTACHMENT_EXTENSIONS.has(fileExtension(item.file.name)),
    ).length
    const existingKeys = new Set(pendingAttachments.map((item) =>
      [item.file.name, item.file.size, item.file.lastModified].join(':'),
    ))
    for (const file of incoming) {
      const extension = fileExtension(file.name)
      if (!ACCEPTED_ATTACHMENT_EXTENSIONS.has(extension)) {
        rejected.push(file.name + ': unsupported file type.')
        continue
      }
      if (file.size === 0) {
        rejected.push(file.name + ': file is empty.')
        continue
      }
      if (file.size > MAX_ATTACHMENT_BYTES) {
        rejected.push(file.name + ': exceeds the 25 MB per-file limit.')
        continue
      }
      const key = [file.name, file.size, file.lastModified].join(':')
      if (existingKeys.has(key)) continue
      if (IMAGE_ATTACHMENT_EXTENSIONS.has(extension)) {
        if (imageCount >= MAX_PENDING_IMAGES) {
          rejected.push(file.name + ': up to ' + MAX_PENDING_IMAGES + ' images can be attached per message.')
          continue
        }
        imageCount += 1
      }
      existingKeys.add(key)
      accepted.push(file)
    }
    const availableSlots = Math.max(0, MAX_PENDING_ATTACHMENTS - pendingAttachments.length - selectedExistingAttachmentIds.length)
    if (accepted.length > availableSlots) {
      rejected.push('You can attach up to ' + MAX_PENDING_ATTACHMENTS + ' files per message.')
    }
    const additions = accepted.slice(0, availableSlots)
    if (additions.length) {
      setPendingAttachments((items) => [...items, ...additions.map((file) => ({ file }))])
    }
    setError(rejected.length ? rejected.join(' ') : '')
  }

  function handleFileDragEnter(event: DragEvent<HTMLElement>) {
    if (!Array.from(event.dataTransfer.types).includes('Files')) return
    event.preventDefault()
    dragDepthRef.current += 1
    setIsDraggingFiles(true)
  }
  function handleFileDragOver(event: DragEvent<HTMLElement>) {
    if (!Array.from(event.dataTransfer.types).includes('Files')) return
    event.preventDefault()
    event.dataTransfer.dropEffect = imageMode ? 'none' : 'copy'
  }
  function handleFileDragLeave(event: DragEvent<HTMLElement>) {
    if (!Array.from(event.dataTransfer.types).includes('Files')) return
    event.preventDefault()
    dragDepthRef.current = Math.max(0, dragDepthRef.current - 1)
    if (dragDepthRef.current === 0) setIsDraggingFiles(false)
  }
  function handleFileDrop(event: DragEvent<HTMLElement>) {
    if (!Array.from(event.dataTransfer.types).includes('Files')) return
    event.preventDefault()
    dragDepthRef.current = 0
    setIsDraggingFiles(false)
    addPendingAttachments(Array.from(event.dataTransfer.files))
  }

  function handleMessageScroll() {
    const container = messageScrollRef.current
    if (!container) return
    const nearBottom = container.scrollHeight - container.scrollTop - container.clientHeight < 90
    const currentTop = container.scrollTop
    const previousTop = lastMessageScrollTopRef.current
    const programmaticTarget = programmaticScrollTargetRef.current

    // Initial positioning and the jump-to-latest control must not be mistaken
    // for the user's scroll direction (which used to make the bar flicker).
    if (programmaticTarget !== null) {
      lastMessageScrollTopRef.current = currentTop
      if (Math.abs(currentTop - programmaticTarget) <= 3) programmaticScrollTargetRef.current = null
    } else if (nearBottom || currentTop < 12 || currentTop < previousTop - 6) {
      setTopbarHidden(false)
    } else if (currentTop > previousTop + 8) {
      setTopbarHidden(true)
    }

    lastMessageScrollTopRef.current = currentTop
    shouldAutoScrollRef.current = nearBottom
    setShowScrollLatest(!nearBottom)
  }
  function scrollToLatest() {
    const container = messageScrollRef.current
    if (!container) return
    shouldAutoScrollRef.current = true
    const target = Math.max(0, container.scrollHeight - container.clientHeight)
    programmaticScrollTargetRef.current = target
    container.scrollTop = target
    lastMessageScrollTopRef.current = container.scrollTop
    if (Math.abs(container.scrollTop - target) <= 2) programmaticScrollTargetRef.current = null
    setTopbarHidden(false)
    setShowScrollLatest(false)
  }
  useEffect(() => { if (modelMax && contextLimit > modelMax) setContextLimit(modelMax) }, [modelMax, contextLimit])

  async function saveWorkspacePreferences(patch: Partial<WorkspacePreferences>) {
    try {
      const updated = await api<WorkspacePreferences>('/preferences', { method: 'PATCH', body: JSON.stringify(patch) })
      setWorkspacePreferences(updated)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Could not save workspace preferences.')
    }
  }

  function changeContextLimit(value: number) {
    setContextLimit(value)
    if (model) {
      void saveWorkspacePreferences({
        context_by_model: { ...workspacePreferences.context_by_model, [model]: value },
      })
    }
  }

  function changeDefaultModel(value: string) {
    void saveWorkspacePreferences({ model: value || null })
  }

  function changeDefaultProfile(value: string) {
    void saveWorkspacePreferences({ assistant_profile_id: value || null })
  }

  function changeDefaultContextLimit(value: number) {
    const defaultModel = workspacePreferences.model ?? model
    if (!defaultModel) return
    void saveWorkspacePreferences({
      context_by_model: { ...workspacePreferences.context_by_model, [defaultModel]: value },
    })
    if (model === defaultModel) setContextLimit(value)
  }

  async function toggleTool(toolId: string, enabled: boolean) {
    setToolBusy(true)
    try {
      const updated = await api<ToolItem>('/tools/' + toolId + '/activation', { method: 'PUT', body: JSON.stringify({ enabled }) })
      setToolItems((items) => items.map((item) => item.id === toolId ? updated : item))
    } catch (reason) { setError(reason instanceof Error ? reason.message : 'Could not update tool.') }
    finally { setToolBusy(false) }
  }

  async function toggleSkill(skillId: string, enabled: boolean) {
    setToolBusy(true)
    try {
      const updated = await api<SkillItem>('/skills/' + skillId + '/activation', { method: 'PUT', body: JSON.stringify({ enabled }) })
      setSkillItems((items) => items.map((item) => item.id === skillId ? updated : item))
    } catch (reason) { setError(reason instanceof Error ? reason.message : 'Could not update skill.') }
    finally { setToolBusy(false) }
  }

  async function newChat() {
    setTopbarHidden(false)
    lastMessageScrollTopRef.current = 0
    programmaticScrollTargetRef.current = null
    const url = new URL(window.location.href)
    url.searchParams.delete('conversation')
    window.history.replaceState({}, '', url.toString())
    setConversationMenu(null)
    abortRef.current?.abort()
    shouldAutoScrollRef.current = true
    setShowScrollLatest(false)
    setActive(null); setMessages([]); setUsage(null); setDraft(''); setPendingAttachments([]); setAvailableAttachments([]); setSelectedExistingAttachmentIds([]); setError(''); setBusy(false)
    const defaultModel = workspacePreferences.model ?? models[0]?.name ?? ''
    setModel(defaultModel)
    setContextLimit(workspacePreferences.context_by_model[defaultModel] ?? 4096)
    setProfile(workspacePreferences.assistant_profile_id ?? profiles.find((item) => item.is_default)?.id ?? '')
    setSummary(null); setProjectSummaries([]); setTab('context'); setToolsOpen(false)
    textareaRef.current?.focus()
  }
  async function openChat(item: Conversation) {
    if (busy) return
    setTopbarHidden(false)
    lastMessageScrollTopRef.current = 0
    programmaticScrollTargetRef.current = null
    setConversationMenu(null)
    const url = new URL(window.location.href)
    url.searchParams.set('conversation', item.id)
    window.history.replaceState({}, '', url.toString())
    shouldAutoScrollRef.current = true
    setShowScrollLatest(false)
    setError(''); setPendingAttachments([]); setSelectedExistingAttachmentIds([]); setActive(item); setModel(item.model ?? models[0]?.name ?? '')
    setProfile(item.assistant_profile_id ?? profiles.find((entry) => entry.is_default)?.id ?? '')
    setUsage(null)
    const selectedModel = item.model ?? models[0]?.name ?? ''
    setContextLimit(workspacePreferences.context_by_model[selectedModel] ?? 4096)
    // Opening an older conversation must not overwrite the remembered
    // assistant preference used when starting the next new chat.
    void saveWorkspacePreferences({ model: selectedModel })
    try { await loadMessages(item.id); await refreshInspector(item.id, item.project_id) }
    catch (reason) { setError(reason instanceof Error ? reason.message : 'Could not load conversation.') }
  }
  async function changeSetting(kind: 'model' | 'assistant', value: string) {
    if (kind === 'model') {
      setModel(value)
      setContextLimit(workspacePreferences.context_by_model[value] ?? 4096)
      void saveWorkspacePreferences({ model: value })
    } else {
      setProfile(value)
      void saveWorkspacePreferences({ assistant_profile_id: value || null })
    }
    if (!active) return
    try {
      const payload = kind === 'model' ? { model: value } : { assistant_profile_id: value || null }
      const updated = await api<Conversation>('/conversations/' + active.id, { method: 'PATCH', body: JSON.stringify(payload) })
      setActive(updated); setConversations((items) => items.map((item) => item.id === updated.id ? updated : item))
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Could not update conversation settings.')
      if (kind === 'model') setModel(active.model ?? ''); else setProfile(active.assistant_profile_id ?? '')
    }
  }
  function renameChat(item: Conversation) {
    setWorkspaceDialogValue(item.title)
    setWorkspaceDialog({
      title: 'Rename conversation',
      message: 'Choose a clear name for this conversation.',
      input: true,
      confirmLabel: 'Save name',
      onConfirm: async (value) => {
        if (!value.trim()) return
        try {
          const updated = await api<Conversation>('/conversations/' + item.id + '/title', { method: 'PATCH', body: JSON.stringify({ title: value.trim() }) })
          setConversations((items) => items.map((entry) => entry.id === updated.id ? updated : entry))
          if (active?.id === updated.id) setActive(updated)
        } catch (reason) { setError(reason instanceof Error ? reason.message : 'Could not rename conversation.') }
      },
    })
  }
  function deleteChat(item: Conversation) {
    setWorkspaceDialog({
      title: 'Delete conversation?',
      message: 'Permanently delete "' + item.title + '" and its conversation data? This cannot be undone.',
      confirmLabel: 'Delete conversation',
      destructive: true,
      onConfirm: async () => {
        try {
          await api<void>('/conversations/' + item.id, { method: 'DELETE' })
          setConversations((items) => items.filter((entry) => entry.id !== item.id))
          await refreshProjects()
          if (active?.id === item.id) await newChat()
        } catch (reason) { setError(reason instanceof Error ? reason.message : 'Could not delete conversation.') }
      },
    })
  }


  function createProject() {
    setProjectMenu(null)
    setWorkspaceDialogValue('')
    setWorkspaceDialog({ title: 'Create project', message: 'Give this project a name. You can add a description later.', input: true, confirmLabel: 'Create project', onConfirm: async (value) => {
      const name = value.trim()
      if (!name) return
      try {
        const created = await api<Project>('/projects', { method: 'POST', body: JSON.stringify({ name, description: '' }) })
        setProjects((items) => [created, ...items])
        setSelectedProjectId(created.id)
      } catch (reason) { setError(reason instanceof Error ? reason.message : 'Could not create project.') }
    } })
  }

  function renameProject(project: Project) {
    setProjectMenu(null)
    setWorkspaceDialogValue(project.name)
    setWorkspaceDialog({ title: 'Rename project', message: 'Choose a name for this project.', input: true, confirmLabel: 'Save name', onConfirm: async (value) => {
      const name = value.trim()
      if (!name) return
      try {
        const updated = await api<Project>('/projects/' + project.id, { method: 'PATCH', body: JSON.stringify({ name }) })
        setProjects((items) => items.map((item) => item.id === updated.id ? updated : item))
      } catch (reason) { setError(reason instanceof Error ? reason.message : 'Could not rename project.') }
    } })
  }

  function deleteProject(project: Project) {
    setProjectMenu(null)
    setWorkspaceDialog({ title: 'Delete project?', message: 'Delete "' + project.name + '"? Its conversations will remain in All chats, but project-scoped memories will be deleted.', confirmLabel: 'Delete project', destructive: true, onConfirm: async () => {
      try {
        await api<void>('/projects/' + project.id, { method: 'DELETE' })
        setProjects((items) => items.filter((item) => item.id !== project.id))
        setConversations((items) => items.map((item) => item.project_id === project.id ? { ...item, project_id: null } : item))
        if (selectedProjectId === project.id) setSelectedProjectId(null)
        if (active?.project_id === project.id) { setActive({ ...active, project_id: null }); setProjectSummaries([]) }
      } catch (reason) { setError(reason instanceof Error ? reason.message : 'Could not delete project.') }
    } })
  }

  async function assignConversationToProject(conversationId: string, projectId: string | null) {
    try {
      const updated = await api<Conversation>('/conversations/' + conversationId, { method: 'PATCH', body: JSON.stringify({ project_id: projectId }) })
      setConversations((items) => items.map((item) => item.id === updated.id ? updated : item))
      if (active?.id === updated.id) {
        setActive(updated)
        await refreshInspector(updated.id, updated.project_id)
      }
      await refreshProjects()
      setProjectPicker(null)
    } catch (reason) { setError(reason instanceof Error ? reason.message : 'Could not update project membership.') }
  }

  function showProjectMenu(project: Project, left: number, top: number) {
    setProjectMenu({ id: project.id, left: Math.max(8, Math.min(left, window.innerWidth - 224)), top: Math.max(8, Math.min(top, window.innerHeight - 150)) })
  }

  async function toggleConversationPin(item: Conversation) {
    const nextPinned = !item.is_pinned
    try {
      await api<Conversation>('/conversations/' + item.id + '/pin', {
        method: 'PATCH', body: JSON.stringify({ is_pinned: nextPinned }),
      })
      await refreshConversations()
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Could not update pinned conversation.')
    }
  }
  function showConversationMenu(item: Conversation, left: number, top: number) {
    setConversationMenu({
      id: item.id,
      left: Math.max(8, Math.min(left, window.innerWidth - 224)),
      top: Math.max(8, Math.min(top, window.innerHeight - 300)),
    })
  }
  function openChatInNewWindow(item: Conversation) {
    const url = new URL(window.location.href)
    url.searchParams.set('conversation', item.id)
    window.open(url.toString(), '_blank', 'noopener,noreferrer')
    setConversationMenu(null)
  }

  async function send(contentOverride?: string, persistUserMessage = true) {
    const queuedAttachments = persistUserMessage ? pendingAttachments : []
    const typedContent = (contentOverride ?? draft).trim()
    const chosenExistingIds = persistUserMessage ? selectedExistingAttachmentIds : []
    const content = typedContent || (queuedAttachments.length || chosenExistingIds.length ? 'Please review the attached file(s).' : '')
    if ((!content && !queuedAttachments.length && !chosenExistingIds.length) || busy || !model) return
    if (
      persistUserMessage
      && typedContent
      && !queuedAttachments.length
      && !chosenExistingIds.length
      && !imageMode
      && isExplicitDocumentCreationRequest(typedContent)
    ) {
      await startDocumentCreationFromPrompt(typedContent)
      return
    }
    if (persistUserMessage && imageMode && !imageStudioEnabled) {
      setError('Image Studio is disabled. Enable it in Settings → Capabilities first.')
      return
    }
    if (queuedAttachments.length + chosenExistingIds.length > MAX_PENDING_ATTACHMENTS) {
      setError('Select up to ' + MAX_PENDING_ATTACHMENTS + ' files in total per message.')
      return
    }
    if (chosenExistingIds.some((id) => !availableAttachments.some((item) => item.id === id))) {
      setError('One of the previously uploaded files is no longer available. Refresh the conversation and try again.')
      return
    }
    const chosenExistingAttachments = availableAttachments.filter((item) => chosenExistingIds.includes(item.id))
    if (persistUserMessage && imageMode && (queuedAttachments.length || chosenExistingIds.length)) { setError('Please turn Image mode off before attaching files.'); return }
    const includesVisualMedia = queuedAttachments.some((item) =>
      IMAGE_ATTACHMENT_EXTENSIONS.has(fileExtension(item.file.name))
      || VIDEO_ATTACHMENT_EXTENSIONS.has(fileExtension(item.file.name)),
    ) || chosenExistingAttachments.some((item) => {
      const extension = fileExtension(item.original_name)
      return IMAGE_ATTACHMENT_EXTENSIONS.has(extension) || VIDEO_ATTACHMENT_EXTENSIONS.has(extension)
    })
    if (persistUserMessage && includesVisualMedia && !selectedSupportsVision) {
      setError(selected
        ? 'The selected Ollama model does not advertise vision support. Choose a vision-capable model before sending image attachments.'
        : 'AERIS could not verify vision support for the selected model. Refresh the model list or choose a vision-capable model.')
      return
    }
    const imageRefinementModel = persistUserMessage && imageMode ? models.find((item) => /qwen3\.5/i.test(item.name))?.name : undefined
    if (persistUserMessage && imageMode && !imageRefinementModel) { setError('Image mode needs an installed Qwen3.5 model. Install or select one in Ollama, then try again.'); return }
    const localUserId = 'local-' + Date.now()
    shouldAutoScrollRef.current = true
    setShowScrollLatest(false)
    setDraft(''); setError(''); setBusy(true); setUsage(null); setProcessingStage('')
    if (persistUserMessage) setMessages((items) => [...items, { id: localUserId, role: 'user', content, created_at: new Date().toISOString(), metadata: { attachments: [
      ...queuedAttachments.map((item) => ({ name: item.file.name })),
      ...availableAttachments.filter((item) => chosenExistingIds.includes(item.id)).map((item) => ({ id: item.id, name: item.original_name })),
    ] } }])
    const controller = new AbortController()
    abortRef.current = controller
    let conversation: Conversation | null = active
    try {
      if (!conversation) {
        conversation = await api<Conversation>('/conversations', {
          method: 'POST',
          body: JSON.stringify({ title: 'New conversation', model, assistant_profile_id: profile || null, project_id: selectedProjectId }),
        })
        setActive(conversation)
        const conversationUrl = new URL(window.location.href)
        conversationUrl.searchParams.set('conversation', conversation.id)
        window.history.replaceState({}, '', conversationUrl.toString())
        setConversations((items) => [conversation as Conversation, ...items.filter((item) => item.id !== conversation?.id)])
        void refreshProjects()
      }
      const uploadedAttachmentIds: string[] = [...chosenExistingIds]
      if (persistUserMessage && queuedAttachments.length) {
        for (const attachment of queuedAttachments) {
          let fileId = attachment.id
          if (!fileId) {
            setPendingAttachments((items) => items.map((entry) => entry.file === attachment.file
              ? { ...entry, uploadProgress: 0, uploadStatus: 'uploading' } : entry))
            try {
              const saved = await uploadAttachmentWithProgress(
                API + '/api/files/' + conversation.id,
                attachment.file,
                controller.signal,
                (uploadProgress) => setPendingAttachments((items) => items.map((entry) =>
                  entry.file === attachment.file ? { ...entry, uploadProgress, uploadStatus: 'uploading' } : entry,
                )),
              )
              fileId = saved.id
              setPendingAttachments((items) => items.map((entry) => entry.file === attachment.file
                ? { ...entry, id: saved.id, uploadProgress: 100, uploadStatus: 'uploaded' } : entry))
            } catch (reason) {
              setPendingAttachments((items) => items.map((entry) => entry.file === attachment.file
                ? { ...entry, uploadStatus: 'failed' } : entry))
              throw reason
            }
          }
          if (!fileId) throw new Error('The upload did not return a file ID.')
          uploadedAttachmentIds.push(fileId)
        }
        const refreshedAttachments = await api<ExistingAttachment[]>('/files/' + conversation.id)
        setAvailableAttachments(refreshedAttachments)
      }
      if (imageMode && imageRefinementModel) {
        const imageResult = await api<{ intent: 'image' | 'chat'; messages?: Message[] }>('/tools/comfyui/chat-generate', {
          method: 'POST',
          body: JSON.stringify({
            conversation_id: conversation.id,
            prompt: content,
            refinement_model: imageRefinementModel,
            conversation_context: messages.slice(-10).map((item) => (item.role === 'user' ? 'User: ' : 'Assistant: ') + item.content).join('\n').slice(-12000),
            width: 768, height: 768, steps: 4, seed: 0,
          }),
          signal: controller.signal,
        })
        if (imageResult.intent === 'image') {
          const history = await refreshConversations()
          const latest = history.find((item) => item.id === conversation?.id) ?? conversation
          setActive(latest)
          await loadMessages(latest.id)
          await refreshChatImageJobs()
          await refreshInspector(latest.id)
          return
        }
      }
      const response = await fetch(API + '/api/chat/' + conversation.id, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ content, think: thinking, web_search: webSearch, persist_user_message: persistUserMessage, attachment_ids: uploadedAttachmentIds, options: { num_ctx: effectiveContext }, keep_alive: '5m' }),
        signal: controller.signal,
      })
      if (!response.ok || !response.body) {
        let detail = 'Chat request failed (' + response.status + ')'
        try { detail = (await response.json()).detail ?? detail } catch { /* ignore */ }
        throw new Error(detail)
      }
      // The request has been accepted. Clear the composer now rather than
      // keeping the sent files visible throughout the model's generation.
      if (persistUserMessage && queuedAttachments.length) setPendingAttachments([])
      if (persistUserMessage && chosenExistingIds.length) setSelectedExistingAttachmentIds([])
      const reader = response.body.getReader()
      const decoder = new TextDecoder()
      let buffer = ''
      let answer = ''
      let thoughts = ''
      const tempId = 'assistant-' + Date.now()
      function processBlock(block: string) {
        const event = block.split('\n').find((line) => line.startsWith('event:'))?.slice(6).trim()
        const dataLine = block.split('\n').find((line) => line.startsWith('data:'))?.slice(5).trim()
        if (!event || !dataLine) return
        const data = JSON.parse(dataLine) as Record<string, unknown>
        if (event === 'chunk') {
          const raw = data.raw && typeof data.raw === 'object' ? data.raw as Record<string, unknown> : {}
          if (typeof raw.processing_stage === 'string') setProcessingStage(raw.processing_stage)
          const incomingContent = String(data.content ?? '')
          const incomingThinking = String(data.thinking ?? '')
          if (incomingContent || incomingThinking) setProcessingStage('')
          answer += incomingContent
          thoughts += incomingThinking
          if (data.usage && typeof data.usage === 'object') setUsage(data.usage as Usage)
          if (answer || thoughts) {
            setMessages((items) => [...items.filter((item) => item.id !== tempId), {
              id: tempId, role: 'assistant', content: answer, created_at: new Date().toISOString(), metadata: { thinking: thoughts },
            }])
          }
        } else if (event === 'error') throw new Error(String(data.message ?? 'Generation failed.'))
      }
      while (true) {
        const result = await reader.read()
        if (result.done) break
        buffer += decoder.decode(result.value, { stream: true })
        const blocks = buffer.split('\n\n')
        buffer = blocks.pop() ?? ''
        for (const block of blocks) processBlock(block)
      }
      if (buffer.trim()) processBlock(buffer)
      const history = await refreshConversations()
      const latest = history.find((item) => item.id === conversation?.id) ?? conversation
      setActive(latest)
      await loadMessages(latest.id)
      await refreshInspector(latest.id)
    } catch (reason) {
      if (!(reason instanceof DOMException && reason.name === 'AbortError')) setError(reason instanceof Error ? reason.message : 'Generation failed.')
      setDraft(content)
      if (conversation) { try { await loadMessages(conversation.id) } catch { /* keep current display */ } }
      else setMessages((items) => items.filter((item) => item.id !== localUserId))
    } finally { abortRef.current = null; setBusy(false); setProcessingStage('') }
  }
  function stop() { abortRef.current?.abort(); setBusy(false) }

  async function openDocumentPreview(item: ExistingAttachment) {
    if (!active) return
    const extension = fileExtension(item.original_name)
    const previewUrl = item.kind === 'generated'
      ? API + '/api/files/' + active.id + '/generated/' + item.id + '/preview'
      : API + '/api/files/' + active.id + '/' + item.id + '/preview'
    const kind: DocumentPreview['kind'] =
      IMAGE_ATTACHMENT_EXTENSIONS.has(extension) ? 'image'
        : extension === '.pdf' ? 'pdf'
          : VIDEO_ATTACHMENT_EXTENSIONS.has(extension) ? 'video'
            : AUDIO_ATTACHMENT_EXTENSIONS.has(extension) ? 'audio' : 'text'
    if (item.kind === 'generated' && !['.pdf', '.html', '.md', '.txt', '.csv', '.docx', '.xlsx'].includes(extension)) {
      setError('Preview is not available for this generated format. Use Download instead.')
      return
    }
    setDocumentPreviewLoading(true)
    setDocumentPreview(null)
    try {
      if (kind === 'text') {
        const response = await fetch(previewUrl)
        if (!response.ok) {
          let detail = 'Could not preview this document.'
          try { const body = await response.json(); detail = body.detail ?? detail } catch { /* non-JSON response */ }
          throw new Error(detail)
        }
        const generatedOffice = item.kind === 'generated' && ['.docx', '.xlsx'].includes(extension)
        const text = item.kind === 'generated' && !generatedOffice
          ? await response.text()
          : ((await response.json()) as { filename: string; text: string }).text
        setDocumentPreview({ item, kind, text })
      } else {
        setDocumentPreview({ item, kind, src: previewUrl })
      }
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Could not preview this document.')
    } finally { setDocumentPreviewLoading(false) }
  }

  function renameDocument(item: ExistingAttachment) {
    if (!active) return
    const conversationId = active.id
    const currentName = item.original_name
    const extension = fileExtension(currentName)
    const stem = currentName.slice(0, currentName.length - extension.length)
    setWorkspaceDialogValue(stem)
    setWorkspaceDialog({
      title: 'Rename document',
      message: 'The file extension is kept unchanged so the document type cannot accidentally change.',
      input: true,
      confirmLabel: 'Save name',
      onConfirm: async (value) => {
        const nextName = value.trim() + extension
        if (!value.trim() || nextName === currentName) return
        try {
          const endpoint = item.kind === 'generated'
            ? '/files/' + conversationId + '/generated/' + item.id
            : '/files/' + conversationId + '/' + item.id
          const updated = await api<ExistingAttachment>(endpoint, {
            method: 'PATCH',
            body: JSON.stringify({ name: nextName }),
          })
          const update = (entry: ExistingAttachment) => entry.id === item.id ? { ...updated, kind: item.kind } : entry
          if (item.kind === 'generated') setGeneratedFiles((items) => items.map(update))
          else setAvailableAttachments((items) => items.map(update))
          setDocumentPreview((preview) => preview?.item.id === item.id ? { ...preview, item: updated } : preview)
        } catch (reason) {
          setError(reason instanceof Error ? reason.message : 'Could not rename this document.')
        }
      },
    })
  }

  function deleteDocument(item: ExistingAttachment) {
    if (!active) return
    const conversationId = active.id
    const generated = item.kind === 'generated'
    setWorkspaceDialog({
      title: generated ? 'Delete generated document?' : 'Delete uploaded document?',
      message: 'Delete "' + item.original_name + '" from this conversation? This cannot be undone.',
      confirmLabel: 'Delete document',
      destructive: true,
      onConfirm: async () => {
        try {
          const endpoint = generated
            ? '/files/' + conversationId + '/generated/' + item.id
            : '/files/' + conversationId + '/' + item.id
          await api<void>(endpoint, { method: 'DELETE' })
          if (generated) setGeneratedFiles((items) => items.filter((entry) => entry.id !== item.id))
          else {
            setAvailableAttachments((items) => items.filter((entry) => entry.id !== item.id))
            setSelectedExistingAttachmentIds((ids) => ids.filter((id) => id !== item.id))
          }
          setDocumentPreview((preview) => preview?.item.id === item.id ? null : preview)
        } catch (reason) {
          setError(reason instanceof Error ? reason.message : 'Could not delete this document.')
        }
      },
    })
  }

  async function startDocumentCreationFromPrompt(prompt: string) {
    try {
      const capabilities = await api<{ id: string; enabled: boolean }[]>('/capabilities')
      if (!capabilities.some((item) => item.id === 'file_creation' && item.enabled)) {
        setError('File Creation is disabled. Enable it in Settings → Capabilities to create documents.')
        setSettingsOpen(true)
        return
      }

      let conversation = active
      if (!conversation) {
        conversation = await api<Conversation>('/conversations', {
          method: 'POST',
          body: JSON.stringify({
            title: 'Document · ' + prompt.trim().slice(0, 54),
            model,
            assistant_profile_id: profile || null,
            project_id: selectedProjectId,
          }),
        })
        setActive(conversation)
        setMessages([])
        setUsage(null)
        setSummary(null)
        setProjectSummaries([])
        setTab('context')
        const url = new URL(window.location.href)
        url.searchParams.set('conversation', conversation.id)
        window.history.replaceState({}, '', url.toString())
        setConversations((items) => [conversation as Conversation, ...items.filter((item) => item.id !== conversation?.id)])
        void refreshProjects()
      }

      setDraft('')
      setError('')
      const localDocumentMessageId = 'local-document-' + Date.now()
      shouldAutoScrollRef.current = true
      setMessages((items) => [...items, {
        id: localDocumentMessageId,
        role: 'user',
        content: prompt,
        created_at: new Date().toISOString(),
        metadata: { document_request: true },
      }])
      setBusy(true)
      setProcessingStage('Preparing document content…')
      setDocumentPrompt(prompt)
      setDocumentBlueprint(null)
      setDocumentFormats(documentFormatsFromPrompt(prompt))
      setDocumentCreatorError('')
      setDocumentCreatorBusy(true)
      setDocumentCreatorOpen(true)
      try {
        const result = await api<{ blueprint: Record<string, unknown> }>('/files/' + conversation.id + '/generated/blueprint', {
          method: 'POST',
          body: JSON.stringify({ prompt }),
        })
        setDocumentBlueprint(result.blueprint)
        setProcessingStage('Document content prepared. Choose export formats to continue.')
      } catch (reason) {
        const message = reason instanceof Error ? reason.message : 'Could not prepare the document.'
        setDocumentCreatorError(message)
        setProcessingStage('Document preparation failed: ' + message)
      } finally {
        setDocumentCreatorBusy(false)
        setBusy(false)
      }
    } catch (reason) {
      setBusy(false)
      setProcessingStage('')
      setError(reason instanceof Error ? reason.message : 'Could not start document creation.')
    }
  }

  async function openDocumentCreator() {
    if (!active) return
    try {
      const capabilities = await api<{ id: string; enabled: boolean }[]>('/capabilities')
      if (!capabilities.some((item) => item.id === 'file_creation' && item.enabled)) {
        setError('File Creation is disabled. Enable it in Settings → Capabilities to create documents.')
        setSettingsOpen(true)
        return
      }
      setDocumentPrompt('')
      setDocumentBlueprint(null)
      setDocumentFormats(['docx'])
      setDocumentCreatorError('')
      setDocumentCreatorOpen(true)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Could not check File Creation permission.')
    }
  }

  async function prepareDocumentBlueprint() {
    if (!active || !documentPrompt.trim()) return
    setDocumentCreatorBusy(true)
    setDocumentCreatorError('')
    try {
      const result = await api<{ blueprint: Record<string, unknown> }>('/files/' + active.id + '/generated/blueprint', {
        method: 'POST',
        body: JSON.stringify({ prompt: documentPrompt.trim() }),
      })
      setDocumentBlueprint(result.blueprint)
    } catch (reason) {
      setDocumentCreatorError(reason instanceof Error ? reason.message : 'Could not prepare the document.')
    } finally {
      setDocumentCreatorBusy(false)
      setProcessingStage('')
    }
  }

  async function renderGeneratedDocuments() {
    if (!active || !documentBlueprint || !documentFormats.length) return
    setDocumentCreatorBusy(true)
    setDocumentCreatorError('')
    const created: ExistingAttachment[] = []
    const completedFormats: string[] = []
    try {
      for (const format of documentFormats) {
        const item = await api<ExistingAttachment>('/files/' + active.id + '/generated', {
          method: 'POST',
          body: JSON.stringify({ blueprint: documentBlueprint, format }),
        })
        created.push({ ...item, kind: 'generated' })
        completedFormats.push(format)
      }
      setGeneratedFiles((items) => [...created, ...items])
      setDocumentCreatorOpen(false)
      setGeneratedExpanded(true)
    } catch (reason) {
      if (created.length) {
        setGeneratedFiles((items) => [...created, ...items])
        setDocumentFormats((items) => items.filter((format) => !completedFormats.includes(format)))
        setGeneratedExpanded(true)
        setDocumentCreatorError(completedFormats.length + ' format(s) were created successfully. The remaining export failed: ' + (reason instanceof Error ? reason.message : 'Unknown rendering error') + ' You can retry the remaining format(s).')
      } else {
        setDocumentCreatorError(reason instanceof Error ? reason.message : 'Could not render the selected document formats.')
      }
    } finally { setDocumentCreatorBusy(false) }
  }


  async function copyMessage(content: string) {
    try {
      await navigator.clipboard.writeText(content)
      setError('')
    } catch {
      setError('Could not copy this message. Check clipboard permissions.')
    }
  }

  async function saveEditedMessage(item: Message) {
    if (!active || !editDraft.trim() || busy) return
    try {
      const updated = await api<Message>('/conversations/' + active.id + '/messages/' + item.id, {
        method: 'PATCH', body: JSON.stringify({ content: editDraft.trim() }),
      })
      setEditingMessageId(null)
      setEditDraft('')
      await loadMessages(active.id)
      await send(updated.content, false)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Could not edit this message.')
    }
  }

  function deleteUserMessage(item: Message) {
    if (!active) return
    const conversationId = active.id
    setWorkspaceDialog({
      title: 'Delete message?',
      message: 'Delete this user message and its assistant response? Later conversation turns will remain.',
      confirmLabel: 'Delete message',
      destructive: true,
      onConfirm: async () => {
        try {
          await api<void>('/conversations/' + conversationId + '/messages/' + item.id, { method: 'DELETE' })
          await loadMessages(conversationId)
          await refreshConversations()
          await refreshInspector(conversationId)
        } catch (reason) {
          setError(reason instanceof Error ? reason.message : 'Could not delete this message.')
        }
      },
    })
  }

  async function retryAssistantMessage(item: Message) {
    if (!active || busy) return
    try {
      const result = await api<{ user_message: Message }>('/conversations/' + active.id + '/messages/' + item.id + '/retry', { method: 'POST' })
      await loadMessages(active.id)
      await send(result.user_message.content, false)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Could not retry this response.')
    }
  }

  return (
    <div className={'aeris-shell' + (!sidebarOpen ? ' sidebar-collapsed' : '') + (!inspectorOpen ? ' inspector-collapsed' : '') + (sidebarOpen && inspectorOpen ? ' both-sidebars-open' : '') + (topbarHidden ? ' topbar-hidden' : '')}>
      <div className="sidebar-edge-zone left"><button type="button" className="edge-layout-toggle" title={sidebarOpen ? 'Collapse conversations' : 'Expand conversations'} aria-label={sidebarOpen ? 'Collapse conversations sidebar' : 'Expand conversations sidebar'} onClick={() => setSidebarOpen((value) => !value)}>{sidebarOpen ? '‹' : '›'}</button></div>
      <div className="sidebar-edge-zone right"><button type="button" className="edge-layout-toggle" title={inspectorOpen ? 'Collapse inspector' : 'Expand inspector'} aria-label={inspectorOpen ? 'Collapse inspector' : 'Expand inspector'} onClick={() => setInspectorOpen((value) => !value)}>{inspectorOpen ? '›' : '‹'}</button></div>
      <aside className="sidebar">
        <div className="brand-row"><div className="brand-mark">A</div><div className="brand-copy"><strong>AERIS</strong><span>LOCAL AI WORKSPACE</span></div><span className={'connection-pill ' + connection}><i />{connection === 'online' ? 'Online' : connection === 'checking' ? 'Connecting' : 'Offline'}</span></div>
        <button className="new-chat-button" onClick={() => void newChat()}><span>＋</span> New chat{selectedProjectId ? ' in project' : ''}</button>
        <div className="project-navigation">
          <div className="project-navigation-heading"><span>PROJECTS</span><button type="button" title="Create project" aria-label="Create project" onClick={createProject}>＋</button></div>
          {projects.map((project) => <div className={'project-navigation-row' + (selectedProjectId === project.id ? ' selected' : '')} key={project.id} onContextMenu={(event) => { event.preventDefault(); showProjectMenu(project, event.clientX, event.clientY) }}>
            <button type="button" className="project-navigation-item" onClick={() => setSelectedProjectId(project.id)} title={project.description || project.name}><span>▰</span><strong>{project.name}</strong><small>{project.conversation_count}</small></button>
            <button type="button" className="project-navigation-menu" title={'Project options for ' + project.name} aria-label={'Project options for ' + project.name} onClick={(event) => { const rect = event.currentTarget.getBoundingClientRect(); showProjectMenu(project, rect.right - 190, rect.bottom + 4) }}>···</button>
          </div>)}
        </div>
        <div className="sidebar-label">{selectedProjectId ? projects.find((item) => item.id === selectedProjectId)?.name ?? 'PROJECT CHATS' : 'YOUR CONVERSATIONS'}</div>
        <div className="history-search"><span>⌕</span><input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search conversations" /></div>
        <div className="conversation-list">
          {!filtered.length ? <div className="history-empty">{search ? 'No matching conversations.' : 'Your conversations will appear here.'}</div> : filtered.map((item) => (
            <div
              className={'conversation-item ' + (active?.id === item.id ? 'selected' : '') + (item.is_pinned ? ' pinned' : '')}
              key={item.id}
              onContextMenu={(event) => { event.preventDefault(); showConversationMenu(item, event.clientX, event.clientY) }}
            >
              <button className="conversation-open" onClick={() => void openChat(item)} title={item.title}>
                <span className="conversation-glyph">◷</span><span>{item.title}</span>
              </button>
              <div className="conversation-actions">
                <button className={'conversation-pin' + (item.is_pinned ? ' active' : '')} title={item.is_pinned ? 'Unpin conversation' : 'Pin conversation'} aria-label={item.is_pinned ? 'Unpin conversation' : 'Pin conversation'} onClick={() => void toggleConversationPin(item)}>{item.is_pinned ? '★' : '☆'}</button>
                <button title="Conversation menu" aria-label={'Menu for ' + item.title} onClick={(event) => { const rect = event.currentTarget.getBoundingClientRect(); showConversationMenu(item, rect.right - 210, rect.bottom + 5) }}>···</button>
              </div>
            </div>
          ))}
        </div>
        {conversationMenu && (() => {
          const item = conversations.find((entry) => entry.id === conversationMenu.id)
          if (!item) return null
          return <div className="conversation-context-menu" ref={conversationMenuRef} style={{ left: conversationMenu.left, top: conversationMenu.top }} role="menu">
            <div className="conversation-menu-heading">{item.title}</div>
            <button role="menuitem" onClick={() => { setConversationMenu(null); renameChat(item) }}>Rename</button>
            <button role="menuitem" onClick={() => openChatInNewWindow(item)}>Open in new window</button>
            <div className="conversation-menu-divider" />
            <button role="menuitem" onClick={() => { setConversationMenu(null); setProjectPicker({ conversationId: item.id, value: item.project_id ?? '' }) }}>Move to project</button>
            {item.project_id && <button role="menuitem" onClick={() => { setConversationMenu(null); void assignConversationToProject(item.id, null) }}>Remove from project</button>}
            <button role="menuitem" disabled title="A secure lock requires a separate access-control design">Lock chat <small>Planned</small></button>
            <div className="conversation-menu-divider" />
            <button role="menuitem" className="danger" onClick={() => { setConversationMenu(null); deleteChat(item) }}>Delete conversation</button>
          </div>
        })()}
        {projectMenu && (() => {
          const project = projects.find((item) => item.id === projectMenu.id)
          if (!project) return null
          return <div className="conversation-context-menu project-context-menu" ref={projectMenuRef} style={{ left: projectMenu.left, top: projectMenu.top }} role="menu">
            <div className="conversation-menu-heading">{project.name}</div>
            <button role="menuitem" onClick={() => renameProject(project)}>Rename project</button>
            <button role="menuitem" className="danger" onClick={() => deleteProject(project)}>Delete project</button>
          </div>
        })()}
        <div className="sidebar-bottom"><div className="local-note"><span className="shield-icon">◈</span><div><strong>Local by default</strong><small>Your chats stay on this machine.</small></div></div><div className="sidebar-footer"><span className="avatar-small">G</span><span>Personal workspace</span><button type="button" title="Settings" aria-label="Open settings" onClick={() => setSettingsOpen(true)}>⚙</button></div></div>

      </aside>
        {projectPicker && <div className="project-picker-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) setProjectPicker(null) }}>
          <div className="project-picker-dialog" role="dialog" aria-modal="true" aria-labelledby="project-picker-title">
            <h2 id="project-picker-title">Move conversation to project</h2>
            <p>Choose where this conversation belongs. Selecting All chats removes it from its current project.</p>
            <select value={projectPicker.value} onChange={(event) => setProjectPicker((current) => current ? { ...current, value: event.target.value } : null)}>
              <option value="">All chats · no project</option>
              {projects.map((project) => <option key={project.id} value={project.id}>{project.name}</option>)}
            </select>
            <div className="project-picker-actions"><button type="button" onClick={() => setProjectPicker(null)}>Cancel</button><button type="button" className="confirm" onClick={() => void assignConversationToProject(projectPicker.conversationId, projectPicker.value || null)}>Move conversation</button></div>
          </div>
        </div>}

      <main
        className={'chat-workspace' + (isDraggingFiles ? ' file-drag-active' : '')}
        onDragEnter={handleFileDragEnter}
        onDragOver={handleFileDragOver}
        onDragLeave={handleFileDragLeave}
        onDrop={handleFileDrop}
      >
        {isDraggingFiles && <div className="file-drop-overlay" aria-live="polite"><div><strong>{imageMode ? 'File attachments unavailable in Image mode' : 'Drop files to attach'}</strong><span>PDF, Office documents, text files and images · up to 8 files, 4 images · 25 MB each</span></div></div>}
        <div className="workspace-topbar"><div className="workspace-topbar-inner">
        <header className="chat-header"><div className="title-stack"><div className="eyebrow">WORKSPACE <span>/</span> CHAT</div><h1>{active?.title ?? 'New chat'}</h1></div><div className="header-meta"><span className="assistant-chip"><span className="assistant-orb">✳</span>{activeProfileName}</span><span className="header-divider" /><span className="model-caption">{model || 'No model selected'}</span></div></header>
        <section className="config-strip">
          <div className="config-group config-selectors"><div className="config-control model-control"><label htmlFor="model-select">MODEL</label><select id="model-select" value={model} onChange={(event) => void changeSetting('model', event.target.value)} disabled={busy || !models.length}><option value="">Choose a model</option>{models.map((item) => <option value={item.name} key={item.name}>{item.name}</option>)}</select></div>
          <div className="config-control assistant-control"><label htmlFor="assistant-select">ASSISTANT</label><select id="assistant-select" value={profile} onChange={(event) => void changeSetting('assistant', event.target.value)} disabled={busy}>{profiles.map((item) => <option value={item.id} key={item.id}>{item.name}</option>)}</select></div>
          <div className="config-control context-control"><label htmlFor="context-select">CONTEXT WINDOW</label><select id="context-select" value={contextLimit} onChange={(event) => changeContextLimit(Number(event.target.value))} disabled={busy}>{[2048, 4096, 8192, 16384, 32768, 65536].filter((value) => !modelMax || value <= modelMax).map((value) => <option value={value} key={value}>{value.toLocaleString()} tokens</option>)}</select></div></div><div className="config-group config-toggles">
          <button className={'thinking-toggle ' + (thinking ? 'on' : '')} onClick={() => { const next = !thinking; setThinking(next); void saveWorkspacePreferences({ thinking: next }) }} disabled={busy}><span className="toggle-dot" /> Thinking {thinking ? 'On' : 'Off'}</button><button className={'thinking-toggle ' + (webSearch ? 'on' : '')} onClick={() => void toggleTool('web_search', !webSearch)} disabled={busy || toolBusy}><span className="toggle-dot" /> Web Search {webSearch ? 'On' : 'Off'}</button></div><div className="config-group config-actions"><button type="button" className={'tools-button documents-button ' + (documentCount > 0 ? 'active' : '')} onClick={() => setDocumentsOpen(true)} disabled={!active}><span>▤</span> Documents <span className="tool-count">{documentCount}</span></button>{imageStudioEnabled && <button className="tools-button" onClick={() => { setToolsOpen(false); setImageStudioOpen(true) }}>✧ Image Studio</button>}<button ref={toolsTriggerRef} className={'tools-button ' + (enabledCapabilityCount > 0 ? 'active' : '')} onClick={() => setToolsOpen((value) => !value)}>⌘ Tools <span className="tool-count">{enabledCapabilityCount}</span></button></div>
        </section></div></div>
        {imageStudioOpen && imageStudioEnabled && <ComfyUIPanel ollamaModel={model} ollamaModels={models} chatContext={messages.slice(-10).map(item => (item.role === 'user' ? 'User: ' : 'Assistant: ') + item.content).join('\n').slice(-12000)} onClose={() => setImageStudioOpen(false)} />}
        {toolsOpen && <div ref={toolsPopoverRef} className="tools-popover"><div className="popover-title">Tools & skills <button onClick={() => setToolsOpen(false)}>×</button></div><p className="tools-intro">Capabilities are managed separately from assistant skills.</p><div className="registry-section-label">TOOLS</div>{toolItems.filter((item) => item.id !== 'image_studio').map((item) => <div className="tool-registry-row" key={item.id}><div><strong>{item.name}</strong><small>{item.description}</small><span>{item.mode === 'quick_toggle' ? 'QUICK TOGGLE' : item.implemented ? 'AVAILABLE' : 'COMING SOON'}</span></div><button className={'tool-switch ' + (item.enabled ? 'enabled' : '')} disabled={!item.implemented || toolBusy} onClick={() => void toggleTool(item.id, !item.enabled)}>{item.enabled ? 'On' : item.implemented ? 'Off' : 'Soon'}</button></div>)}<div className="registry-section-label skills-label">LOCAL SKILLS</div>{skillItems.map((skill) => <div className="tool-registry-row" key={skill.id}><div><strong>{skill.name}</strong><small>{skill.description}</small><span>v{skill.version} · {skill.tags.join(' · ')}</span></div><button className={'tool-switch ' + (skill.enabled ? 'enabled' : '')} disabled={toolBusy} onClick={() => void toggleSkill(skill.id, !skill.enabled)}>{skill.enabled ? 'On' : 'Off'}</button></div>)}</div>}

        <section className="message-scroll" ref={messageScrollRef} onScroll={handleMessageScroll}>
          {!messages.length && !busy ? <div className="welcome-panel"><div className="welcome-emblem"><span>✳</span></div><div className="welcome-kicker">YOUR LOCAL AI, ONE WORKSPACE</div><h2>What would you like<br />to work on?</h2><p>Choose a model, bring an assistant into the conversation,<br className="desktop-break" /> and pick up right where you left off.</p><div className="suggestion-grid">
            <button onClick={() => setDraft('Help me understand a complex topic step by step.')}><span>✧</span><strong>Learn something</strong><small>Break down a difficult concept</small></button>
            <button onClick={() => setDraft('Help me plan and structure a project.')}><span>⌘</span><strong>Plan a project</strong><small>Turn an idea into clear next steps</small></button>
            <button onClick={() => setDraft('Review this code and help me improve it.')}><span>{'{ }'}</span><strong>Write or debug code</strong><small>Build, inspect and troubleshoot</small></button>
          </div></div> : <div className="message-column">
            {loading && <div className="loading-label">Loading conversation…</div>}
            {messages.map((item) => {
              const imageJobId = typeof item.metadata?.image_job_id === 'string' ? item.metadata.image_job_id : ''
              const imageJob = imageJobId ? chatImageJobs.find((job) => job.id === imageJobId) : undefined
              const sources = Array.isArray(item.metadata?.sources) ? item.metadata.sources as WebSource[] : []
              const attachments = Array.isArray(item.metadata?.attachments) ? item.metadata.attachments as { name?: string }[] : []
              return <article className={'message-row ' + item.role} key={item.id}>
                <div className={'message-avatar ' + item.role}>{item.role === 'user' ? 'G' : '✳'}</div>
                <div className="message-body">
                  <div className="message-author">{item.role === 'user' ? 'You' : activeProfileName}<span>{new Date(item.created_at).toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit', hour12: true })}</span></div>
                  {attachments.length > 0 && <div className="message-attachment-list">{attachments.map((attachment, index) => <span className="message-attachment-chip" key={(attachment.name ?? 'file') + index}>⌁ {attachment.name ?? 'Attachment'}</span>)}</div>}
                  {editingMessageId === item.id ? <div className="message-edit">{attachments.length > 0 && <div className="message-attachment-list"><span className="message-attachment-chip">Attachments retained for regeneration: {attachments.map((attachment) => attachment.name ?? 'Attachment').join(', ')}</span></div>}<textarea value={editDraft} onChange={(event) => setEditDraft(event.target.value)} rows={Math.min(8, Math.max(3, editDraft.split('\n').length))} autoFocus /><div><button onClick={() => void saveEditedMessage(item)} disabled={!editDraft.trim() || busy}>Save & regenerate</button><button onClick={() => { setEditingMessageId(null); setEditDraft('') }}>Cancel</button></div></div> : <div className="message-content">{item.content ? <MessageRenderer content={item.content} /> : busy ? <span className="typing-caret">▋</span> : null}</div>}
                  {item.role === 'assistant' && sources.length > 0 && <details className="message-sources"><summary>Sources</summary><ol>{sources.map((source, index) => <li key={source.url + index}><a href={source.url} target="_blank" rel="noreferrer noopener">[{index + 1}] {source.title}</a></li>)}</ol></details>}
                  {!item.id.startsWith('local-') && !item.id.startsWith('assistant-') && <div className="message-actions">
                    {item.role === 'user' ? <>
                      <button onClick={() => { setEditingMessageId(item.id); setEditDraft(item.content) }} disabled={busy || editingMessageId === item.id}>Edit</button>
                      <button onClick={() => void copyMessage(item.content)}>Copy</button>
                      <button onClick={() => void deleteUserMessage(item)} disabled={busy}>Delete</button>
                    </> : <>
                      <button onClick={() => void copyMessage(item.content)}>Copy</button>
                      {item.metadata?.kind !== 'generated_image' && <button onClick={() => void retryAssistantMessage(item)} disabled={busy}>Retry</button>}
                    </>}
                  </div>}
                  {imageJobId && <div className="message-generated-media">
                    {!imageJob && <span className="message-generated-status">Image job queued…</span>}
                    {imageJob && !['completed', 'failed', 'interrupted'].includes(imageJob.status) && <span className="message-generated-status">{imageJob.phase ?? imageJob.status} · {imageJob.progress ?? 0}%</span>}
                    {imageJob?.error && <span className="message-generated-error">{imageJob.error}</span>}
                    {imageJob?.outputs?.map((output, index) => <a className="message-generated-image" key={imageJob.id + output.filename + index} href={chatImageUrl(output)} target="_blank" rel="noreferrer"><img src={chatImageUrl(output)} alt={String(item.metadata?.prompt ?? 'Image generated by AERIS')} loading="lazy"/></a>)}
                  </div>}
                </div>
              </article>
            })}
            {busy && !messages.some((item) => item.id.startsWith('assistant-')) && <div className="generation-indicator"><span /><span /><span /> {processingStage || 'Thinking…'}</div>}
            {showScrollLatest && <button type="button" className="scroll-latest-button" onClick={scrollToLatest}>↓ Latest message</button>}
          </div>}
        </section>
        {error && <div className="error-banner"><span>!</span>{error}<button onClick={() => setError('')}>Dismiss</button></div>}
        <footer className="composer-zone"><div className="composer-box"><input ref={attachmentInputRef} className="attachment-file-input" type="file" multiple accept={ACCEPTED_ATTACHMENT_INPUT} onChange={(event) => { addPendingAttachments(Array.from(event.target.files ?? [])); event.target.value = '' }} /><textarea ref={textareaRef} value={draft} onChange={(event) => setDraft(event.target.value)} onKeyDown={(event) => { if (event.key === 'Enter' && !event.shiftKey) { event.preventDefault(); void send() } }} placeholder={connection === 'online' ? (imageMode ? 'Describe an image to create, or ask AERIS anything…' : 'Message AERIS…') : 'Connect to the AERIS backend to start chatting…'} rows={2} disabled={connection !== 'online' || busy || !model} />{pendingAttachments.length > 0 && <div className="pending-attachments"><div className="pending-attachments-heading"><strong>{pendingAttachments.length + selectedExistingAttachmentIds.length} of {MAX_PENDING_ATTACHMENTS} files selected</strong><span>25 MB maximum per file</span></div><div className="pending-attachments-list">{pendingAttachments.map((item, index) => <PendingAttachmentChip key={item.file.name + item.file.lastModified + index} item={item} disabled={busy} onRemove={() => setPendingAttachments((items) => items.filter((_, itemIndex) => itemIndex !== index))} />)}</div></div>}{(pendingImageCount > 0 || pendingVideoCount > 0) && <div className={'attachment-capability-notice ' + (selectedSupportsVision ? 'supported' : 'unsupported')}>{selectedSupportsVision ? '✓ ' + model + ' advertises vision support for images and sampled video frames.' : 'Image and video attachments need a vision-capable Ollama model. ' + (model || 'The selected model') + ' is not confirmed as vision-capable.'}</div>}{pendingPdfCount > 0 && !selectedSupportsVision && <div className="attachment-capability-notice">Text-based PDFs can be read by this model. If AERIS detects scanned pages, visual page reading will require a vision-capable model.</div>}{pendingPdfCount > 0 && selectedSupportsVision && <div className="attachment-capability-notice supported">This model supports vision, so scanned PDF pages can also be examined.</div>}{pendingVideoCount > 0 && <div className="attachment-capability-notice">Videos are sampled into up to 4 representative frames with timestamps. If an audio track is present, AERIS also attempts local transcription when Whisper is configured.</div>}{pendingAudioCount > 0 && <div className="attachment-capability-notice">Audio files are transcribed locally with faster-whisper. Configure AERIS_WHISPER_MODEL in the backend .env; the model is not downloaded automatically.</div>}<div className="composer-toolbar"><div className="composer-hints"><span>↵ Send</span><span>⇧ ↵ New line</span><span className="composer-model">{model || 'Select a model'}</span></div><div className="composer-actions">{imageStudioEnabled && <button type="button" className={'chat-image-button ' + (imageMode ? 'active' : '')} onClick={() => setImageMode((value) => !value)} disabled={busy || connection !== 'online'} aria-pressed={imageMode} title={imageMode ? 'Image tool enabled for this message' : 'Enable image generation for this message'}>✧ Image{imageMode ? ' · On' : ''}</button>}<button type="button" className="attach-button" title="Attach documents, images, audio or video (up to 8; 25 MB each)" aria-label="Attach files" onClick={() => attachmentInputRef.current?.click()} disabled={busy || connection !== 'online' || imageMode || pendingAttachments.length + selectedExistingAttachmentIds.length >= MAX_PENDING_ATTACHMENTS}>＋</button>{busy ? <button className="stop-button" onClick={stop}>■ Stop</button> : <button className="send-button" onClick={() => void send()} disabled={(!draft.trim() && pendingAttachments.length === 0 && selectedExistingAttachmentIds.length === 0) || !model || connection !== 'online' || ((pendingImageCount > 0 || pendingVideoCount > 0) && !selectedSupportsVision)}>Send <span>↑</span></button>}</div></div></div><div className="composer-disclaimer">AERIS can make mistakes. Check important information. <span>·</span> Running locally</div></footer>
      </main>

      {documentsOpen && <div className="documents-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) { setDocumentsOpen(false); setDocumentPreview(null); setDocumentCreatorOpen(false) } }}>
        <section className="documents-panel" role="dialog" aria-modal="true" aria-label="Conversation documents" onMouseDown={(event) => event.stopPropagation()}>
          <header className="documents-header"><div><span className="documents-eyebrow">ACTIVE CONVERSATION</span><h2>Documents</h2><p>{active?.title ?? 'No active conversation'}</p>{selectedExistingAttachmentIds.length > 0 && <span className="documents-selection-note">{selectedExistingAttachmentIds.length} selected for the next message</span>}</div><button type="button" className="documents-close" aria-label="Close Documents" onClick={() => { setDocumentsOpen(false); setDocumentPreview(null); setDocumentCreatorOpen(false) }}>×</button></header>
          <div className="documents-scroll">
            <section className="documents-group">
              <button type="button" className="documents-group-toggle" onClick={() => setUploadedExpanded((value) => !value)} aria-expanded={uploadedExpanded}>
                <span><strong>Uploaded</strong><small>{availableAttachments.length} files received by AERIS</small></span><span className="documents-group-count">{availableAttachments.length}</span><span className="documents-chevron">{uploadedExpanded ? '−' : '+'}</span>
              </button>
              {uploadedExpanded && <div className="documents-items">
                {!active ? <div className="documents-empty">Start or open a conversation to manage its files.</div>
                  : attachmentsLoading ? <div className="documents-empty">Loading uploaded files…</div>
                    : !availableAttachments.length ? <div className="documents-empty"><span>▤</span><strong>No uploaded documents yet</strong><p>Files you attach to this conversation will appear here.</p></div>
                      : availableAttachments.slice(0, uploadedVisibleCount).map((item) => <article className="document-item" key={item.id}>
                        <button type="button" className="document-item-main" onClick={() => void openDocumentPreview(item)} title={'Preview ' + item.original_name}>
                          <span className="document-type-icon">{fileExtension(item.original_name).slice(1).toUpperCase() || 'FILE'}</span>
                          <span className="document-item-copy"><strong>{item.original_name}</strong><small>{formatFileSize(item.size_bytes)} · {item.created_at ? new Date(item.created_at).toLocaleDateString() : 'Uploaded'}</small></span>
                        </button>
                        <div className="document-item-actions"><button type="button" className={'document-use-button' + (selectedExistingAttachmentIds.includes(item.id) ? ' selected' : '')} aria-pressed={selectedExistingAttachmentIds.includes(item.id)} disabled={busy || (!selectedExistingAttachmentIds.includes(item.id) && pendingAttachments.length + selectedExistingAttachmentIds.length >= MAX_PENDING_ATTACHMENTS)} onClick={() => setSelectedExistingAttachmentIds((ids) => ids.includes(item.id) ? ids.filter((id) => id !== item.id) : [...ids, item.id])}>{selectedExistingAttachmentIds.includes(item.id) ? 'Selected' : 'Use'}</button><button type="button" onClick={() => void openDocumentPreview(item)}>Preview</button><a href={active ? API + '/api/files/' + active.id + '/' + item.id + '/download' : '#'} download={item.original_name}>Download</a><button type="button" onClick={() => renameDocument(item)}>Rename</button><button type="button" className="document-delete" onClick={() => deleteDocument(item)}>Delete</button></div>
                      </article>)}
                {availableAttachments.length > uploadedVisibleCount && <button type="button" className="documents-show-more" onClick={() => setUploadedVisibleCount((count) => count + 8)}>Show 8 more · {availableAttachments.length - uploadedVisibleCount} remaining</button>}
              </div>}
            </section>
            <section className="documents-group">
              <button type="button" className="documents-group-toggle" onClick={() => setGeneratedExpanded((value) => !value)} aria-expanded={generatedExpanded}>
                <span><strong>Generated</strong><small>Files created by AERIS</small></span><span className="documents-group-count">{generatedFiles.length}</span><span className="documents-chevron">{generatedExpanded ? '−' : '+'}</span>
              </button>
              {generatedExpanded && <div className="documents-items">
                {!active ? <div className="documents-empty">Start or open a conversation to create documents.</div>
                  : !generatedFiles.length ? <div className="documents-empty"><span>✧</span><strong>No generated files yet</strong><p>Ask AERIS to prepare a document, then choose an export format.</p><button type="button" className="documents-show-more" onClick={() => void openDocumentCreator()}>＋ Create document</button></div>
                    : generatedFiles.map((item) => <article className="document-item" key={item.id}>
                      <button type="button" className="document-item-main" onClick={() => void openDocumentPreview(item)} title={'Preview ' + item.original_name}>
                        <span className="document-type-icon">{fileExtension(item.original_name).slice(1).toUpperCase() || 'FILE'}</span>
                        <span className="document-item-copy"><strong>{item.original_name}</strong><small>{formatFileSize(item.size_bytes)} · {item.created_at ? new Date(item.created_at).toLocaleDateString() : 'Generated'}</small></span>
                      </button>
                      <div className="document-item-actions">
                        {['.pdf', '.html', '.md', '.txt', '.csv', '.docx', '.xlsx'].includes(fileExtension(item.original_name)) && <button type="button" onClick={() => void openDocumentPreview(item)}>Preview</button>}
                        <a href={active ? API + '/api/files/' + active.id + '/generated/' + item.id + '/download' : '#'} download={item.original_name}>Download</a>
                        <button type="button" onClick={() => renameDocument(item)}>Rename</button>
                        <button type="button" className="document-delete" onClick={() => deleteDocument(item)}>Delete</button>
                      </div>
                    </article>)}
                {generatedFiles.length > 0 && <button type="button" className="documents-show-more" onClick={() => void openDocumentCreator()}>＋ Create another document</button>}
              </div>}
            </section>
          </div>
          {documentCreatorOpen && <div className="document-creator-overlay">
            <section className="document-creator-dialog" role="dialog" aria-modal="true" aria-label="Create document">
              <header><div><strong>Create a document</strong><small>Selected model: {model || 'No model selected'}</small></div><button type="button" onClick={() => setDocumentCreatorOpen(false)} aria-label="Close document creator">×</button></header>
              <div className="document-creator-body">
                <label htmlFor="document-creator-prompt">What should AERIS create?</label>
                <textarea id="document-creator-prompt" value={documentPrompt} onChange={(event) => { setDocumentPrompt(event.target.value); setDocumentBlueprint(null); setDocumentFormats(['docx']) }} placeholder="Describe the document, its purpose, audience, sections, and any details it should include…" rows={5} />
                {documentBlueprint && <>
                  <div className="document-blueprint-ready">
                    <strong>Document content prepared</strong>
                    <span>{String(documentBlueprint.title ?? 'Untitled document')} · {Array.isArray(documentBlueprint.blocks) ? documentBlueprint.blocks.length : 0} content blocks</span>
                    <small>Choose one or more export formats. The same content blueprint will be used for every format.</small>
                  </div>
                  <pre className="document-blueprint-preview">{documentBlueprintPreview(documentBlueprint)}</pre>
                </>}
                {documentBlueprint && <div className="document-format-picker">
                  <strong>Export formats</strong>
                  <div>
                    {(['pdf', 'docx', 'xlsx', 'md', 'txt', 'html', 'csv'] as const).map((format) => <label key={format}>
                      <input type="checkbox" checked={documentFormats.includes(format)} disabled={format === 'csv' && !documentBlueprintSupportsCsv(documentBlueprint)} onChange={(event) => setDocumentFormats((items) => event.target.checked ? [...items, format] : items.filter((item) => item !== format))} />
                      {format.toUpperCase()}
                    </label>)}
                  </div>
                  <small>{documentBlueprintSupportsCsv(documentBlueprint) ? 'CSV export is available for this blueprint.' : 'CSV requires exactly one table and optional heading blocks; it is disabled for this blueprint.'}</small>
                </div>}
                {documentCreatorError && <div className="document-creator-error">{documentCreatorError}</div>}
              </div>
              <footer>
                <button type="button" onClick={() => setDocumentCreatorOpen(false)} disabled={documentCreatorBusy}>Cancel</button>
                {!documentBlueprint
                  ? <button type="button" className="primary" onClick={() => void prepareDocumentBlueprint()} disabled={documentCreatorBusy || !documentPrompt.trim()}>{documentCreatorBusy ? 'Preparing…' : 'Prepare content'}</button>
                  : <><button type="button" onClick={() => void prepareDocumentBlueprint()} disabled={documentCreatorBusy || !documentPrompt.trim()}>Regenerate</button><button type="button" className="primary" onClick={() => void renderGeneratedDocuments()} disabled={documentCreatorBusy || !documentFormats.length}>{documentCreatorBusy ? 'Creating…' : 'Create ' + documentFormats.length + ' file' + (documentFormats.length === 1 ? '' : 's')}</button></>}
              </footer>
            </section>
          </div>}
          {documentPreviewLoading && <div className="document-preview-loading">Preparing preview…</div>}
          {documentPreview && <div className="document-preview-overlay">
            <div className="document-preview-dialog" role="dialog" aria-modal="true" aria-label={'Preview ' + documentPreview.item.original_name}>
              <header><div><strong>{documentPreview.item.original_name}</strong><small>{formatFileSize(documentPreview.item.size_bytes)}</small></div><button type="button" onClick={() => setDocumentPreview(null)} aria-label="Close preview">×</button></header>
              <div className="document-preview-content">
                {documentPreview.kind === 'text' && <pre>{documentPreview.text || 'This document contains no readable text.'}</pre>}
                {documentPreview.kind === 'image' && <img src={documentPreview.src} alt={documentPreview.item.original_name}/>}
                {documentPreview.kind === 'pdf' && <iframe src={documentPreview.src} title={'PDF preview: ' + documentPreview.item.original_name}/>}
                {documentPreview.kind === 'video' && <video src={documentPreview.src} controls preload="metadata"/>}
                {documentPreview.kind === 'audio' && <audio src={documentPreview.src} controls preload="metadata"/>}
              </div>
            </div>
          </div>}
        </section>
      </div>}
      {workspaceDialog && <div className="workspace-dialog-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) setWorkspaceDialog(null) }}>
        <section className="workspace-dialog" role="alertdialog" aria-modal="true" aria-labelledby="workspace-dialog-title" aria-describedby="workspace-dialog-message">
          <div className="workspace-dialog-icon">{workspaceDialog.destructive ? '!' : '✎'}</div>
          <h2 id="workspace-dialog-title">{workspaceDialog.title}</h2>
          <p id="workspace-dialog-message">{workspaceDialog.message}</p>
          {workspaceDialog.input && <input autoFocus value={workspaceDialogValue} onChange={(event) => setWorkspaceDialogValue(event.target.value)} onKeyDown={(event) => { if (event.key === 'Enter') { const dialog = workspaceDialog; setWorkspaceDialog(null); void dialog.onConfirm(workspaceDialogValue) } }} />}
          <div className="workspace-dialog-actions"><button type="button" className="dialog-cancel" onClick={() => setWorkspaceDialog(null)}>Cancel</button><button type="button" className={workspaceDialog.destructive ? 'dialog-confirm destructive' : 'dialog-confirm'} onClick={() => { const dialog = workspaceDialog; setWorkspaceDialog(null); void dialog.onConfirm(workspaceDialogValue) }}>{workspaceDialog.confirmLabel}</button></div>
        </section>
      </div>}
      {settingsOpen && <SettingsPanel
        conversationId={active?.id ?? null}
        models={models}
        profiles={profiles}
        model={workspacePreferences.model ?? model}
        profile={workspacePreferences.assistant_profile_id ?? profile}
        contextLimit={workspacePreferences.context_by_model[workspacePreferences.model ?? model] ?? 4096}
        thinking={workspacePreferences.thinking}
        sidebarOpen={sidebarOpen}
        inspectorOpen={inspectorOpen}
        toolItems={toolItems}
        skillItems={skillItems}
        toolBusy={toolBusy}
        onDefaultModelChange={changeDefaultModel}
        onDefaultProfileChange={changeDefaultProfile}
        onContextChange={changeDefaultContextLimit}
        onThinkingChange={(value) => { setThinking(value); void saveWorkspacePreferences({ thinking: value }) }}
        onSidebarChange={setSidebarOpen}
        onInspectorChange={setInspectorOpen}
        onToggleTool={toggleTool}
        onToggleSkill={toggleSkill}
        onClose={() => setSettingsOpen(false)}
      />}
      <aside className="inspector-panel">
        <div className="inspector-top"><div><span className="inspector-eyebrow">SESSION DETAILS</span><h2>Inspector</h2></div><span className="live-badge"><i /> LIVE</span></div>
        <div className="context-card"><div className="card-heading"><div><span className="card-icon">◔</span><strong>Context window</strong></div><span className="approx-label">LAST REQUEST</span></div><div className="context-numbers"><strong>{usage?.prompt_eval_count ? usage.prompt_eval_count.toLocaleString() : '—'}</strong><span>/ {effectiveContext.toLocaleString()} tokens</span></div><div className="context-track"><div className="context-fill" style={{ width: percent + '%' }} /></div><div className="context-foot"><span>{usage?.prompt_eval_count ? percent.toFixed(1) + '% used' : 'Waiting for token usage'}</span><span>{effectiveContext.toLocaleString()} limit</span></div><p className="context-caption">Ollama reports prompt tokens after generation. AERIS assembles each prompt from recent messages, summaries and relevant memories.</p></div>
        <div className="inspector-tabs"><button className={tab === 'context' ? 'active' : ''} onClick={() => setTab('context')}>Context</button><button className={tab === 'summary' ? 'active' : ''} onClick={() => setTab('summary')}>Summary</button><button className={tab === 'memory' ? 'active' : ''} onClick={() => setTab('memory')}>Memory</button></div>
        <div className="inspector-content">
          {tab === 'context' && <><div className="inspector-section-title">ACTIVE CONFIGURATION</div><div className="detail-row"><span>Assistant</span><strong>{activeProfileName}</strong></div><div className="detail-row"><span>Model</span><strong title={model}>{model || '—'}</strong></div><div className="detail-row"><span>Thinking</span><strong>{thinking ? 'Enabled' : 'Disabled'}</strong></div><div className="detail-row"><span>Context limit</span><strong>{effectiveContext.toLocaleString()} tokens</strong></div><div className="inspector-divider" /><div className="inspector-section-title">LAST GENERATION</div><div className="detail-row"><span>Prompt tokens</span><strong>{usage?.prompt_eval_count?.toLocaleString() ?? '—'}</strong></div><div className="detail-row"><span>Output tokens</span><strong>{usage?.eval_count?.toLocaleString() ?? '—'}</strong></div><div className="detail-row"><span>Model load</span><strong>{duration(usage?.load_duration)}</strong></div><div className="detail-row"><span>Total time</span><strong>{duration(usage?.total_duration)}</strong></div></>}
          {tab === 'summary' && <><div className="inspector-section-title">CONVERSATION SUMMARY</div>{summary ? <pre className="inspector-pre">{typeof summary === 'string' ? summary : JSON.stringify(summary, null, 2)}</pre> : <div className="inspector-empty"><span>◫</span><strong>No summary available yet</strong><p>As the conversation grows, AERIS creates and consolidates summaries in the background.</p></div>}{active?.project_id && <><div className="inspector-divider" /><div className="inspector-section-title">PROJECT CONTEXT</div>{projectSummaries.length ? projectSummaries.map((item) => <section className="project-summary-card" key={item.layer}><div><strong>{item.layer === 'quick' ? 'Quick summary' : 'Deep summary'}</strong><small>{item.updated_at ? new Date(item.updated_at).toLocaleString() : 'Project context'}</small></div><pre className="inspector-pre">{item.content}</pre></section>) : <div className="inspector-empty"><span>▰</span><strong>Project summary is building</strong><p>As conversations in this project are summarised, AERIS will consolidate their shared context here.</p></div>}</>}</>}
          {tab === 'memory' && <MemoryPanel key={active?.id ?? 'none'} conversationId={active?.id ?? null} />}
        </div>
        <div className="inspector-footer"><div className="footer-status"><i className={connection === 'online' ? 'online' : ''} /><span>Backend {connection === 'online' ? 'connected' : connection}</span></div><span>AERIS · V1</span></div>
      </aside>
    </div>
  )
}
export default App
