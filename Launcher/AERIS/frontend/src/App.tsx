import { useCallback, useEffect, useMemo, useRef, useState, type CSSProperties, type DragEvent } from 'react'
import './App.css'
import MessageRenderer, { CodePreview } from './MessageRenderer'
import { MathExpression } from './RichContent'
import StructuredTablePreview from './StructuredTablePreview'
import type { InteractiveTableSelection } from './InteractiveTable'
import ComfyUIPanel from './ComfyUIPanel'
import MemoryPanel from './MemoryPanel'
import SettingsPanel from './SettingsPanel'

const API = import.meta.env.VITE_AERIS_API_URL ?? 'http://127.0.0.1:8001'
const MAX_PENDING_ATTACHMENTS = 8
const MAX_PENDING_IMAGES = 4
const IMAGE_ATTACHMENT_EXTENSIONS = new Set(['.png', '.jpg', '.jpeg', '.webp'])
const TABLE_ATTACHMENT_EXTENSIONS = new Set(['.csv', '.tsv'])
const CODE_ATTACHMENT_EXTENSIONS = new Set(['.py', '.js', '.jsx', '.ts', '.tsx', '.mjs', '.c', '.h', '.cc', '.cpp', '.hpp', '.cs', '.java', '.go', '.rs', '.rb', '.php', '.swift', '.kt', '.kts', '.sh', '.bash', '.ps1', '.bat', '.sql', '.r', '.lua', '.pl', '.vue', '.svelte', '.yaml', '.yml', '.toml', '.ini'])
const VIDEO_ATTACHMENT_EXTENSIONS = new Set(['.mp4', '.mov', '.mkv', '.webm'])
const AUDIO_ATTACHMENT_EXTENSIONS = new Set(['.wav', '.mp3', '.m4a', '.flac', '.ogg', '.opus', '.aac'])
const MAX_ATTACHMENT_BYTES = 25 * 1024 * 1024
const WORKSPACE_LAYOUT_STORAGE_KEY = 'aeris.workspace.sidebar-layout.v1'
const APPEARANCE_STORAGE_KEY = 'aeris.workspace.appearance.v1'
type AppearancePreferences = { theme: 'system' | 'dark' | 'light'; accent: 'violet' | 'blue' | 'teal' | 'rose'; density: 'comfortable' | 'compact'; chatSize: 'small' | 'medium' | 'large'; chatWidth: 'narrow' | 'comfortable' | 'wide'; codeFont: 'system' | 'consolas' | 'cascadia'; reducedMotion: boolean; shortcutsEnabled: boolean }
const DEFAULT_APPEARANCE: AppearancePreferences = { theme: 'dark', accent: 'violet', density: 'comfortable', chatSize: 'medium', chatWidth: 'comfortable', codeFont: 'system', reducedMotion: false, shortcutsEnabled: true }
function readAppearancePreference(): AppearancePreferences {
  try {
    const saved = JSON.parse(window.localStorage.getItem(APPEARANCE_STORAGE_KEY) ?? '{}') as Partial<AppearancePreferences>
    return { ...DEFAULT_APPEARANCE, ...saved, theme: (saved.theme as string) === 'dim' ? 'dark' : saved.theme ?? DEFAULT_APPEARANCE.theme }
  } catch { return DEFAULT_APPEARANCE }
}

function readWorkspaceLayoutPreference(key: 'sidebarOpen' | 'inspectorOpen') {
  try {
    const saved = JSON.parse(window.localStorage.getItem(WORKSPACE_LAYOUT_STORAGE_KEY) ?? '{}') as Record<string, unknown>
    return typeof saved[key] === 'boolean' ? saved[key] as boolean : true
  } catch { return true }
}
const ACCEPTED_ATTACHMENT_EXTENSIONS = new Set([
  '.pdf', '.docx', '.pptx', '.xlsx', '.txt', '.md', '.csv', '.json',
  '.xml', '.html', '.tsv', ...CODE_ATTACHMENT_EXTENSIONS, '.png', '.jpg', '.jpeg', '.webp',
  '.mp4', '.mov', '.mkv', '.webm', '.wav', '.mp3', '.m4a', '.flac', '.ogg', '.opus', '.aac',
])
const ACCEPTED_ATTACHMENT_INPUT = [...ACCEPTED_ATTACHMENT_EXTENSIONS].join(',')
type Model = { name: string; size?: number; details?: { family?: string; parameter_size?: string }; metadata?: { architecture?: Record<string, string | number>; capabilities?: string[] } | null }
type Profile = { id: string; name: string; description: string; system_prompt: string; settings: Record<string, unknown>; is_default: boolean }
type Conversation = { id: string; title: string; assistant_profile_id: string | null; project_id: string | null; model: string | null; is_pinned: boolean; created_at: string; updated_at: string; last_message_preview?: string | null; matched_message_preview?: string | null }
type Project = { id: string; name: string; description: string; metadata: Record<string, unknown>; conversation_count: number; last_activity_at: string | null; created_at: string; updated_at: string }
type ProjectSummary = { project_id: string; layer: 'quick' | 'deep'; content: string; metadata: Record<string, unknown>; updated_at: string }
type Message = { id: string; role: 'user' | 'assistant' | 'system' | 'tool'; content: string; created_at: string; metadata: Record<string, unknown>; parts?: unknown[] }
type PendingAttachment = { file: File; id?: string; uploadProgress?: number; uploadStatus?: 'uploading' | 'uploaded' | 'failed'; tableSelection?: string }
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

type ComposerFence = { language: string; source: string; raw: string; before: string; after: string }
function findComposerFence(value: string): ComposerFence | null {
  const match = /(^|\n)(`{3,})([\w+-]*)[^\S\r\n]*\r?\n([\s\S]*?)\r?\n\2(?=\s*(?:\n|$))/m.exec(value)
  if (!match) return null
  const start = match.index + match[1].length
  const end = match.index + match[0].length
  return {
    language: (match[3] || 'text').toLowerCase(),
    source: match[4] ?? '',
    raw: match[0].slice(match[1].length),
    before: value.slice(0, start),
    after: value.slice(end).replace(/^\r?\n/, ''),
  }
}
function replaceComposerFenceSuffix(block: ComposerFence, suffix: string) {
  return block.before + block.raw + (suffix ? '\n' + suffix : '')
}
function replaceComposerFenceSource(block: ComposerFence, source: string) {
  const raw = block.raw.replace(/^(`{3,}[\\w+-]*[^\\S\\r\\n]*\\r?\\n)[\\s\\S]*?(\\r?\\n`{3,})$/, (_match, opening: string, closing: string) => opening + source + closing)
  return block.before + raw + (block.after ? '\\n' + block.after : '')
}
function ComposerBlockPreview({ block, onCodeChange }: { block: ComposerFence; onCodeChange: (source: string) => void }) {
  const [expanded, setExpanded] = useState(false)
  const language = block.language
  const isTable = ['tsv', 'csv', 'tab-separated', 'tab-separated-values'].includes(language)
  const isVisual = ['mermaid', 'chart', 'aeris-chart', 'geometry', 'aeris-geometry'].includes(language)
  if (isTable) return <div className="composer-structured-card composer-table-card"><MessageRenderer content={block.raw} /></div>
  if (isVisual) return <div contentEditable={false} suppressContentEditableWarning className={'composer-structured-card composer-visual-card' + (expanded ? ' expanded' : '')}>
    <button type="button" className="composer-visual-toggle" onClick={() => setExpanded((value) => !value)}>
      <span><strong>{language === 'mermaid' ? 'Diagram' : language.includes('geometry') ? 'Geometry' : 'Chart'}</strong><small>Read-only preview</small></span>
      <span>{expanded ? 'Collapse' : 'Expand preview'} ▾</span>
    </button>
    <div className="composer-visual-content"><MessageRenderer content={block.raw} /></div>
  </div>
  return <div className="composer-structured-card composer-code-card">
    <div className="composer-code-heading"><span>{language === 'text' ? 'Code' : language.toUpperCase()}</span><small>Editable code</small></div>
    <textarea
      className="composer-code-editor"
      aria-label={language + ' code editor'}
      value={block.source}
      onChange={(event) => onCodeChange(event.target.value)}
      onKeyDown={(event) => {
        if (event.key === 'Tab') {
          event.preventDefault()
          const field = event.currentTarget
          const start = field.selectionStart
          const end = field.selectionEnd
          const next = block.source.slice(0, start) + '  ' + block.source.slice(end)
          onCodeChange(next)
          requestAnimationFrame(() => field.setSelectionRange(start + 2, start + 2))
        }
        if (event.key === 'Enter' && event.shiftKey) event.stopPropagation()
      }}
      spellCheck={false}
      autoCapitalize="off"
      autoCorrect="off"
      wrap="off"
      rows={Math.min(12, Math.max(3, block.source.split('\\n').length))}
    />
  </div>
}

function findDraftEquation(value: string): { expression: string; display: boolean } | null {
  const patterns: { pattern: RegExp; display: boolean }[] = [
    { pattern: /\\\[([\s\S]{1,8000}?)\\\]/, display: true },
    { pattern: /\$\$([\s\S]{1,8000}?)\$\$/, display: true },
    { pattern: /\\\(([\s\S]{1,8000}?)\\\)/, display: false },
    { pattern: /(?<!\\)\$(?!\$)([^$\n]{1,8000})\$(?!\$)/, display: false },
  ]
  for (const item of patterns) {
    const match = item.pattern.exec(value)
    const expression = match?.[1]?.trim()
    if (expression && (item.display || /[\\_^{}=]/.test(expression))) return { expression, display: item.display }
  }
  return null
}

function isExplicitDocumentCreationRequest(prompt: string) {
  const value = prompt.trim().toLowerCase()
  if (!value || /^(how|what|why|when|where)\b/.test(value)) return false
  if (/\b(?:don't|do not|never|stop)\b.{0,50}\b(?:create|make|generate)\b/.test(value)) return false
  return /\b(?:create|make|generate|produce|export|save|prepare)\b.{0,100}\b(?:file|document|docx|pdf|txt|text file|markdown|\bmd\b|csv|html|spreadsheet|workbook|xlsx|presentation)\b/.test(value)
}

function PendingAttachmentChip({ item, disabled, onRemove, onTableSelection }: {
  item: PendingAttachment
  disabled: boolean
  onRemove: () => void
  onTableSelection: (selection: InteractiveTableSelection | null) => void
}) {
  const previewRef = useRef<HTMLImageElement | null>(null)
  const isImage = IMAGE_ATTACHMENT_EXTENSIONS.has(fileExtension(item.file.name))
  const isPdf = fileExtension(item.file.name) === '.pdf'
  const isVideo = VIDEO_ATTACHMENT_EXTENSIONS.has(fileExtension(item.file.name))
  const isAudio = AUDIO_ATTACHMENT_EXTENSIONS.has(fileExtension(item.file.name))
  const isCode = CODE_ATTACHMENT_EXTENSIONS.has(fileExtension(item.file.name))
  const isTable = TABLE_ATTACHMENT_EXTENSIONS.has(fileExtension(item.file.name))
  const pdfPreviewRef = useRef<HTMLIFrameElement | null>(null)
  const videoPreviewRef = useRef<HTMLVideoElement | null>(null)
  const audioPreviewRef = useRef<HTMLAudioElement | null>(null)
  const [previewOpen, setPreviewOpen] = useState(false)
  const [codeText, setCodeText] = useState('')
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
    if (!isCode) return
    let active = true
    void item.file.text().then((value) => { if (active) setCodeText(value) }).catch(() => { if (active) setCodeText('Unable to read this source file as UTF-8 text.') })
    return () => { active = false }
  }, [item.file, isCode])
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
      {(isPdf || isVideo || isAudio || isCode || isTable) && <button
        type="button"
        className="attachment-preview-toggle"
        onClick={() => setPreviewOpen((open) => !open)}
        aria-expanded={previewOpen}
      >{previewOpen ? 'Hide' : 'Preview'}</button>}
      <button type="button" aria-label={'Remove ' + item.file.name} onClick={onRemove} disabled={disabled}>×</button>
      {(isPdf || isVideo || isAudio || isCode || isTable) && <div className="pending-attachment-preview-panel" hidden={!previewOpen}>
        {isTable
          ? <StructuredTablePreview file={item.file} onSelectionChange={onTableSelection} />
          : isCode
          ? <CodePreview code={codeText} language={fileExtension(item.file.name).slice(1)} />
          : isPdf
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
  const [expandedExportOptions, setExpandedExportOptions] = useState<string | null>(null)
  const [exportingDocumentId, setExportingDocumentId] = useState<string | null>(null)
  const [selectedExistingAttachmentIds, setSelectedExistingAttachmentIds] = useState<string[]>([])
  const [attachmentsLoading, setAttachmentsLoading] = useState(false)
  const [processingStage, setProcessingStage] = useState('')
  const [documentsOpen, setDocumentsOpen] = useState(false)
  const [uploadedExpanded, setUploadedExpanded] = useState(true)
  const [generatedExpanded, setGeneratedExpanded] = useState(true)
  const [uploadedVisibleCount, setUploadedVisibleCount] = useState(4)
  const [documentPreview, setDocumentPreview] = useState<DocumentPreview | null>(null)
  const [lightboxImage, setLightboxImage] = useState<{ src: string; alt: string } | null>(null)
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
  const [searchOpen, setSearchOpen] = useState(false)
  const [commandPaletteOpen, setCommandPaletteOpen] = useState(false)
  const [commandQuery, setCommandQuery] = useState('')
  const [commandSelection, setCommandSelection] = useState(0)
  const [commandResults, setCommandResults] = useState<Conversation[]>([])
  const [commandSearchLoading, setCommandSearchLoading] = useState(false)
  const commandInputRef = useRef<HTMLInputElement | null>(null)
  const [landmarksOpen, setLandmarksOpen] = useState(false)
  const [chatSearchOpen, setChatSearchOpen] = useState(false)
  const [chatSearchQuery, setChatSearchQuery] = useState('')
  const [chatSearchIndex, setChatSearchIndex] = useState(0)
  const chatSearchInputRef = useRef<HTMLInputElement | null>(null)
  const [projectsOpen, setProjectsOpen] = useState(false)
  const [expandedProjectIds, setExpandedProjectIds] = useState<Record<string, boolean>>({})
  const [projectVisibleCounts, setProjectVisibleCounts] = useState<Record<string, number>>({})
  const [recentVisibleCount, setRecentVisibleCount] = useState(8)
  const [conversationMenu, setConversationMenu] = useState<{ id: string; left: number; top: number } | null>(null)
  const conversationMenuRef = useRef<HTMLDivElement | null>(null)
  const projectMenuRef = useRef<HTMLDivElement | null>(null)
  const [connection, setConnection] = useState('checking')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [usage, setUsage] = useState<Usage | null>(null)
  const [toolsOpen, setToolsOpen] = useState(false)
  const [settingsOpen, setSettingsOpen] = useState(false)
  const [appearance, setAppearance] = useState<AppearancePreferences>(readAppearancePreference)
  const [systemTheme, setSystemTheme] = useState<'dark' | 'light'>(() => window.matchMedia?.('(prefers-color-scheme: light)').matches ? 'light' : 'dark')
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
    try { window.localStorage.setItem(APPEARANCE_STORAGE_KEY, JSON.stringify(appearance)) } catch { /* Appearance preferences are optional when storage is unavailable. */ }
  }, [appearance])
  useEffect(() => {
    const media = window.matchMedia('(prefers-color-scheme: light)')
    const update = () => setSystemTheme(media.matches ? 'light' : 'dark')
    update()
    media.addEventListener('change', update)
    return () => media.removeEventListener('change', update)
  }, [])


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
  const draftEquation = findDraftEquation(draft)
  const draftHasStructuredPreview = /\x60{3,}(?:tsv|tab-separated|tab-separated-values|mermaid|chart|aeris-chart|geometry|aeris-geometry|json|yaml|yml)\b/i.test(draft) || /(?:^|\n)\s*(?:[-+*]\s+|\d+[.)]\s+|[a-zA-Z][.)]\s+)/m.test(draft) || /(?:^|\n)\s*\|?.+\|.+(?:\n)\s*\|?[-:| ]+\|/m.test(draft)
  const architecture = selected?.metadata?.architecture ?? {}
  const modelMax = useMemo(() => {
    const entry = Object.entries(architecture).find(([key]) => key.endsWith('.context_length'))
    return entry ? Number(entry[1]) : undefined
  }, [architecture])
  const effectiveContext = modelMax ? Math.min(contextLimit, modelMax) : contextLimit
  const percent = usage?.prompt_eval_count ? Math.min(100, usage.prompt_eval_count / effectiveContext * 100) : 0
  const activeProfileName = profiles.find((item) => item.id === profile)?.name ?? 'Default'
  const filtered = [...conversations]
    .filter((item) => item.title.toLowerCase().includes(search.toLowerCase()))
    .sort((a, b) => Number(b.is_pinned) - Number(a.is_pinned) || b.updated_at.localeCompare(a.updated_at))

  const paletteCommands = useMemo(() => [
    { id: 'new-chat', label: 'New conversation', detail: 'Start a fresh chat', key: '' },
    { id: 'search-chat', label: 'Find in current conversation', detail: 'Search messages in the open chat', key: 'F' },
    { id: 'documents', label: 'Open Documents', detail: 'Browse uploaded and generated files', key: '' },
    ...(imageStudioEnabled ? [{ id: 'image-studio', label: 'Open Image Studio', detail: 'Generate and edit images', key: '' }] : []),
    { id: 'settings', label: 'Open Settings', detail: 'Appearance, models and capabilities', key: ',' },
    { id: 'switch-model', label: 'Choose model', detail: 'Focus the current conversation model selector', key: '' },
    { id: 'switch-assistant', label: 'Choose assistant', detail: 'Focus the assistant profile selector', key: '' },
    { id: 'context-window', label: 'Change context window', detail: 'Focus the context token limit selector', key: '' },
    { id: 'create-project', label: 'Create project', detail: 'Create a new project workspace', key: '' },
    ...projects.map((project) => ({ id: 'project:' + project.id, label: 'Open project: ' + project.name, detail: project.description || (project.conversation_count + ' conversations'), key: '' })),
    { id: 'toggle-sidebar', label: sidebarOpen ? 'Collapse conversation sidebar' : 'Expand conversation sidebar', detail: 'Toggle left workspace navigation', key: '' },
    { id: 'toggle-inspector', label: inspectorOpen ? 'Hide Inspector' : 'Show Inspector', detail: 'Toggle session details', key: '' },
    { id: 'landmarks', label: 'Conversation landmarks', detail: 'Jump to a date or section heading', key: '' },
  ], [imageStudioEnabled, sidebarOpen, inspectorOpen, projects])
  const filteredPaletteCommands = useMemo(() => paletteCommands.filter((item) =>
    !commandQuery.trim() || item.label.toLowerCase().includes(commandQuery.toLowerCase()) || item.detail.toLowerCase().includes(commandQuery.toLowerCase()),
  ), [paletteCommands, commandQuery])

  const conversationLandmarks = useMemo(() => {
    const entries: { id: string; label: string; kind: 'date' | 'heading' }[] = []
    let lastDate = ''
    messages.forEach((item) => {
      const date = new Date(item.created_at)
      const dateKey = Number.isNaN(date.getTime()) ? '' : date.toLocaleDateString('en-CA')
      if (dateKey && dateKey !== lastDate) {
        entries.push({ id: item.id, label: date.toLocaleDateString('en-IN', { weekday: 'short', day: 'numeric', month: 'short', year: date.getFullYear() !== new Date().getFullYear() ? 'numeric' : undefined }), kind: 'date' })
        lastDate = dateKey
      }
      if (item.role === 'assistant') {
        const heading = item.content.match(/^#{1,3}\s+(.+)$/m)?.[1]?.trim()
        if (heading) entries.push({ id: item.id, label: heading.slice(0, 64), kind: 'heading' })
      }
    })
    return entries
  }, [messages])

  const chatSearchMatches = useMemo(() => {
    const query = chatSearchQuery.trim().toLocaleLowerCase()
    if (!query) return []
    return messages.filter((item) =>
      item.content.toLocaleLowerCase().includes(query),
    ).map((item) => item.id)
  }, [messages, chatSearchQuery])
  const chatSearchMatchId = chatSearchMatches.length
    ? chatSearchMatches[Math.min(chatSearchIndex, chatSearchMatches.length - 1)]
    : null

  useEffect(() => {
    setChatSearchIndex(0)
  }, [active?.id, chatSearchQuery])

  useEffect(() => {
    if (!chatSearchOpen || !chatSearchMatchId) return
    const target = document.getElementById('chat-message-' + encodeURIComponent(chatSearchMatchId))
    target?.scrollIntoView({ behavior: 'smooth', block: 'center' })
  }, [chatSearchMatchId, chatSearchQuery, chatSearchOpen])

  function moveChatSearch(direction: -1 | 1) {
    if (!chatSearchMatches.length) return
    setChatSearchIndex((index) =>
      (index + direction + chatSearchMatches.length) % chatSearchMatches.length,
    )
  }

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
    function handleWorkspaceShortcuts(event: KeyboardEvent) {
      const target = event.target
      const isTyping = target instanceof HTMLElement
        && (target.isContentEditable || ['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName))
      if (event.key === 'Escape') {
        if (commandPaletteOpen) { setCommandPaletteOpen(false); setCommandQuery('') }
        else if (chatSearchOpen) { setChatSearchOpen(false); setChatSearchQuery('') }
        else if (landmarksOpen) setLandmarksOpen(false)
        return
      }
      if (!appearance.shortcutsEnabled) return
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'f') {
        event.preventDefault()
        setChatSearchOpen(true)
        window.setTimeout(() => chatSearchInputRef.current?.focus(), 0)
      } else if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault()
        setCommandPaletteOpen(true)
        setCommandQuery('')
        window.setTimeout(() => commandInputRef.current?.focus(), 0)
      } else if ((event.ctrlKey || event.metaKey) && event.key === ',') {
        event.preventDefault()
        setSettingsOpen(true)
      } else if (!isTyping && (event.ctrlKey || event.metaKey) && event.key === 'Enter' && busy) {
        event.preventDefault()
        stop()
      }
    }
    document.addEventListener('keydown', handleWorkspaceShortcuts)
    return () => document.removeEventListener('keydown', handleWorkspaceShortcuts)
  }, [chatSearchOpen, commandPaletteOpen, landmarksOpen, appearance.shortcutsEnabled, busy])

  useEffect(() => { setCommandSelection(0) }, [commandQuery, commandPaletteOpen])

  useEffect(() => {
    if (!commandPaletteOpen) return
    const query = commandQuery.trim()
    if (query.length < 2) { setCommandResults([]); setCommandSearchLoading(false); return }
    let alive = true
    setCommandResults([])
    setCommandSearchLoading(true)
    const timer = window.setTimeout(() => {
      api<Conversation[]>('/conversations/search?q=' + encodeURIComponent(query) + '&limit=30')
        .then((items) => { if (alive) setCommandResults(items) })
        .catch((reason) => { if (alive) setError(reason instanceof Error ? reason.message : 'Conversation search failed.') })
        .finally(() => { if (alive) setCommandSearchLoading(false) })
    }, 180)
    return () => { alive = false; window.clearTimeout(timer) }
  }, [commandPaletteOpen, commandQuery])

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
    if (!lightboxImage) return
    function closeLightbox(event: KeyboardEvent) {
      if (event.key === 'Escape') setLightboxImage(null)
    }
    document.addEventListener('keydown', closeLightbox)
    return () => document.removeEventListener('keydown', closeLightbox)
  }, [lightboxImage])

  useEffect(() => {
    if (!documentsOpen && !workspaceDialog) return
    function closeWorkspaceOverlays(event: KeyboardEvent) {
      if (event.key !== 'Escape') return
      if (documentPreview) setDocumentPreview(null)
      else if (workspaceDialog) setWorkspaceDialog(null)
      else setDocumentsOpen(false)
    }
    document.addEventListener('keydown', closeWorkspaceOverlays)
    return () => document.removeEventListener('keydown', closeWorkspaceOverlays)
  }, [documentsOpen, workspaceDialog, documentPreview])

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
        const mostRecentProject = [...results[7]].sort((a, b) => (b.last_activity_at ?? b.updated_at).localeCompare(a.last_activity_at ?? a.updated_at))[0]
        if (mostRecentProject) setExpandedProjectIds({ [mostRecentProject.id]: true })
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
    const closeTransientHeaderPanels = (event: PointerEvent) => {
      if ((event.target as Element | null)?.closest('.chat-search-toggle, .landmarks-toggle, .chat-search-bar, .conversation-landmarks')) return
      setChatSearchOpen(false)
      setChatSearchQuery('')
      setLandmarksOpen(false)
    }
    document.addEventListener('pointerdown', closeTransientHeaderPanels)
    return () => document.removeEventListener('pointerdown', closeTransientHeaderPanels)
  }, [])

  useEffect(() => {
    if (active?.project_id) {
      setProjectsOpen(true)
      setExpandedProjectIds({ [active.project_id]: true })
    } else {
      setProjectsOpen(false)
    }
  }, [active?.id, active?.project_id])

  useEffect(() => {
    const container = messageScrollRef.current
    if (!container || !shouldAutoScrollRef.current) return
    const target = Math.max(0, container.scrollHeight - container.clientHeight)
    programmaticScrollTargetRef.current = target
    container.scrollTop = target
    lastMessageScrollTopRef.current = container.scrollTop
    if (Math.abs(container.scrollTop - target) <= 2) programmaticScrollTargetRef.current = null
    setTopbarHidden(true)
    setShowScrollLatest(false)
  }, [messages, busy])

  useEffect(() => {
    lastMessageScrollTopRef.current = 0
    programmaticScrollTargetRef.current = null
    setTopbarHidden(true)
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

    // Keep model/context controls available until the message pane genuinely
    // overflows. Once it is scrollable, hide the top bar only while the user
    // scrolls down; scrolling up reveals it again, even near the latest message.
    const isScrollable = container.scrollHeight > container.clientHeight + 8
    if (!isScrollable) {
      setTopbarHidden(false)
    } else if (programmaticTarget !== null) {
      lastMessageScrollTopRef.current = currentTop
      if (Math.abs(currentTop - programmaticTarget) <= 3) programmaticScrollTargetRef.current = null
    } else if (currentTop < previousTop - 6) {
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
    setTopbarHidden(container.scrollHeight > container.clientHeight + 8)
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

  function handleComposerPaste(event: React.ClipboardEvent<HTMLTextAreaElement>) {
    const pastedImages = Array.from(event.clipboardData.items)
      .filter((item) => item.kind === 'file' && /^image\/(?:png|jpeg|webp)$/i.test(item.type))
      .map((item) => item.getAsFile())
      .filter((file): file is File => file !== null)
    if (pastedImages.length > 0) {
      event.preventDefault()
      const stamp = Date.now()
      addPendingAttachments(pastedImages.map((file, index) => {
        const extension = file.type === 'image/jpeg' ? 'jpg' : file.type.split('/')[1]
        return new File([file], 'pasted-image-' + stamp + '-' + (index + 1) + '.' + extension, {
          type: file.type, lastModified: stamp,
        })
      }))
      return
    }
    const html = event.clipboardData.getData('text/html')
    const plain = event.clipboardData.getData('text/plain')
    // Preserve fenced source as structured content; the composer presents a
    // rendered block and a separate continuation field instead of raw fences.
    if (/^\s*`{3,}[\w+-]*\s*\n[\s\S]*?\n`{3,}\s*$/.test(plain.trim())) {
      event.preventDefault()
      const field = event.currentTarget
      field.focus()
      document.execCommand('insertText', false, plain.trim())
      return
    }
    let rows: string[][] | null = null
    if (html && /<table[\s>]/i.test(html)) {
      try {
        const parsed = new DOMParser().parseFromString(html, 'text/html')
        const table = parsed.querySelector('table')
        const extracted = table ? Array.from(table.querySelectorAll('tr')).map((row) =>
          Array.from(row.querySelectorAll('th,td')).map((cell) => (cell.textContent ?? '').replace(/[\t\r\n]+/g, ' ').trim()),
        ).filter((row) => row.length > 0) : []
        if (extracted.length > 0 && extracted.some((row) => row.length > 1)) rows = extracted
      } catch { /* Fall back to the plain-text clipboard representation. */ }
    }
    if (!rows && plain.includes('\t')) {
      rows = plain.replace(/\r\n?/g, '\n').trimEnd().split('\n').map((line) => line.split('\t'))
    }
    const field = event.currentTarget
    if (rows) {
      event.preventDefault()
      const tsv = rows.map((row) => row.map((cell) => cell.replace(/[\t\r\n]+/g, ' ')).join('\t')).join('\n')
      field.focus()
      // Keep the source explicit for the model; the renderer turns TSV fences into a table.
      // Native insertion preserves the textarea's undo stack (Ctrl+Z).
      document.execCommand('insertText', false, '```tsv\n' + tsv + '\n```')
      return
    }
    const trimmed = plain.trim()
    const looksLikeMermaid = /^(?:flowchart|graph|sequenceDiagram|classDiagram|stateDiagram|erDiagram|journey|gantt|pie)\b/im.test(trimmed)
    const codeLines = trimmed.split(/\r?\n/)
    const looksLikeCode = codeLines.length >= 2 && !/^(?:[-*+] |\d+[.)] |[a-zA-Z][.)] )/m.test(trimmed) && (
      /^(?:import |export |from |def |class |function |const |let |var |interface |type |SELECT |CREATE |INSERT |UPDATE |async |#include|using )/m.test(trimmed)
      || /[{};]\s*$/m.test(trimmed) && codeLines.some((line) => /^\s{2,}\S/.test(line))
    )
    if (!looksLikeMermaid && !looksLikeCode) return
    event.preventDefault()
    const language = looksLikeMermaid ? 'mermaid' : /^(?:from |import |def |class )/m.test(trimmed) ? 'python' : /^(?:SELECT |CREATE |INSERT |UPDATE )/im.test(trimmed) ? 'sql' : /^(?:#!.*(?:bash|sh)|echo |cd |npm |git )/m.test(trimmed) ? 'bash' : /^(?:const |let |var |function |export |import |interface |type )/m.test(trimmed) ? 'typescript' : 'text'
    field.focus()
    document.execCommand('insertText', false, '```' + language + '\n' + trimmed + '\n```')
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
      const attachmentSelections: { file_id: string; selected_table_data: string }[] = []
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
          if (attachment.tableSelection) attachmentSelections.push({ file_id: fileId, selected_table_data: attachment.tableSelection })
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
        body: JSON.stringify({ content, think: thinking, web_search: webSearch, persist_user_message: persistUserMessage, attachment_ids: uploadedAttachmentIds, attachment_selections: attachmentSelections, options: { num_ctx: effectiveContext }, keep_alive: '5m' }),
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
    if (item.kind === 'generated' && !['.pdf', '.html', '.md', '.txt', '.csv', '.docx', '.xlsx', '.json'].includes(extension)) {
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
          body: JSON.stringify({ title: 'Document · ' + prompt.trim().slice(0, 54), model, assistant_profile_id: profile || null, project_id: selectedProjectId }),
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
      shouldAutoScrollRef.current = true
      setMessages((items) => [...items, { id: 'local-document-' + Date.now(), role: 'user', content: prompt, created_at: new Date().toISOString(), metadata: { document_request: true } }])
      setBusy(true)
      setProcessingStage('Preparing your document…')
      const result = await api<{ blueprint: Record<string, unknown> }>('/files/' + conversation.id + '/generated/blueprint', { method: 'POST', body: JSON.stringify({ prompt }) })
      setProcessingStage('Saving your document…')
      const saved = await api<ExistingAttachment>('/files/' + conversation.id + '/generated', { method: 'POST', body: JSON.stringify({ blueprint: result.blueprint, format: 'json' }) })
      const refreshedGenerated = await api<ExistingAttachment[]>('/files/' + conversation.id + '/generated')
      setGeneratedFiles(refreshedGenerated.map((item) => ({ ...item, kind: 'generated' })))
      setGeneratedExpanded(true)
      setMessages((items) => [...items, { id: 'assistant-document-' + saved.id, role: 'assistant', content: 'Your document has been created. Would you like to open Documents?', created_at: new Date().toISOString(), metadata: { document_created: true, document_file_name: saved.original_name } }])
      setProcessingStage('')
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Could not create the document.')
      setProcessingStage('')
    } finally {
      setBusy(false)
    }
  }

  async function exportGeneratedDocument(item: ExistingAttachment, format: string) {
    if (!active || fileExtension(item.original_name) !== '.json') return
    setExportingDocumentId(item.id)
    try {
      const result = await api<{ blueprint: Record<string, unknown> }>('/files/' + active.id + '/generated/' + item.id + '/blueprint')
      const saved = await api<ExistingAttachment>('/files/' + active.id + '/generated', { method: 'POST', body: JSON.stringify({ blueprint: result.blueprint, format }) })
      setGeneratedFiles((items) => [{ ...saved, kind: 'generated' }, ...items.filter((entry) => entry.id !== saved.id)])
      setGeneratedExpanded(true)
      setExpandedExportOptions(null)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Could not export this document.')
    } finally {
      setExportingDocumentId(null)
    }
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

  function runPaletteCommand(command: string) {
    setCommandPaletteOpen(false)
    setCommandQuery('')
    if (command === 'new-chat') void newChat()
    else if (command === 'search-chat') {
      setChatSearchOpen(true)
      window.setTimeout(() => chatSearchInputRef.current?.focus(), 0)
    } else if (command === 'documents') setDocumentsOpen(true)
    else if (command === 'image-studio' && imageStudioEnabled) setImageStudioOpen(true)
    else if (command === 'settings') setSettingsOpen(true)
    else if (command === 'toggle-sidebar') setSidebarOpen((value) => !value)
    else if (command === 'toggle-inspector') setInspectorOpen((value) => !value)
    else if (command === 'landmarks') setLandmarksOpen((value) => !value)
    else if (command === 'switch-model') window.setTimeout(() => document.querySelector<HTMLSelectElement>('#model-select')?.focus(), 0)
    else if (command === 'switch-assistant') window.setTimeout(() => document.querySelector<HTMLSelectElement>('#assistant-select')?.focus(), 0)
    else if (command === 'context-window') window.setTimeout(() => document.querySelector<HTMLSelectElement>('#context-select')?.focus(), 0)
    else if (command === 'create-project') createProject()
    else if (command.startsWith('project:')) {
      const projectId = command.slice('project:'.length)
      setSelectedProjectId(projectId)
      setExpandedProjectIds((items) => ({ ...items, [projectId]: true }))
      setSidebarOpen(true)
    }
  }

  async function openCommandSearchResult(item: Conversation) {
    const query = commandQuery.trim()
    setCommandPaletteOpen(false)
    setCommandQuery('')
    await openChat(item)
    if (item.matched_message_preview && query) {
      setChatSearchOpen(true)
      setChatSearchQuery(query)
      setChatSearchIndex(0)
    }
  }

  function jumpToLandmark(messageId: string) {
    setLandmarksOpen(false)
    const target = document.getElementById('chat-message-' + encodeURIComponent(messageId))
    target?.scrollIntoView({ behavior: appearance.reducedMotion ? 'auto' : 'smooth', block: 'start' })
  }

  return (
    <div className={'aeris-shell' + (!sidebarOpen ? ' sidebar-collapsed' : '') + (!inspectorOpen ? ' inspector-collapsed' : '') + (sidebarOpen && inspectorOpen ? ' both-sidebars-open' : '') + (topbarHidden ? ' topbar-hidden' : '')} data-theme={appearance.theme === 'system' ? systemTheme : appearance.theme} data-accent={appearance.accent} data-chat-width={appearance.chatWidth} data-density={appearance.density} data-chat-size={appearance.chatSize} data-code-font={appearance.codeFont} data-reduced-motion={appearance.reducedMotion} style={{ '--aeris-accent': ({ violet: '#8b7cff', blue: '#68a8ff', teal: '#58cbb5', rose: '#e58bb2' } as Record<AppearancePreferences['accent'], string>)[appearance.accent] } as CSSProperties}>
      <div className="sidebar-edge-zone left"><button type="button" className="edge-layout-toggle" title={sidebarOpen ? 'Collapse conversations' : 'Expand conversations'} aria-label={sidebarOpen ? 'Collapse conversations sidebar' : 'Expand conversations sidebar'} onClick={() => setSidebarOpen((value) => !value)}>{sidebarOpen ? '‹' : '›'}</button></div>
      <div className="sidebar-edge-zone right"><button type="button" className="edge-layout-toggle" title={inspectorOpen ? 'Collapse inspector' : 'Expand inspector'} aria-label={inspectorOpen ? 'Collapse inspector' : 'Expand inspector'} onClick={() => setInspectorOpen((value) => !value)}>{inspectorOpen ? '›' : '‹'}</button></div>
      <aside className="sidebar">
        <div className="brand-row"><div className="brand-mark">A</div><div className="brand-copy"><strong>AERIS</strong><span>LOCAL AI WORKSPACE</span></div></div>
        <div className="sidebar-utility-row"><button type="button" className="sidebar-search-toggle" title="Filter conversation titles" aria-label="Filter conversation titles" aria-expanded={searchOpen} onClick={() => { setSearchOpen((open) => !open); setSearch('') }}>⌕ Search</button><button type="button" className="sidebar-command-toggle" title="Open command palette (Ctrl+K)" aria-label="Open command palette" onClick={() => { setCommandPaletteOpen(true); setCommandQuery(''); window.setTimeout(() => commandInputRef.current?.focus(), 0) }}>⌘</button><span className={'connection-pill ' + connection}><i />{connection === 'online' ? 'Online' : connection === 'checking' ? 'Connecting' : 'Offline'}</span></div>
        <button className="new-chat-button" onClick={() => void newChat()}><span>＋</span> New chat{selectedProjectId ? ' in project' : ''}</button>
        {searchOpen && <div className="history-search"><span>⌕</span><input autoFocus value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Filter conversation titles…" /><button type="button" aria-label="Close search" onClick={() => { setSearchOpen(false); setSearch('') }}>×</button></div>}
        <div className="project-navigation">
          <div className="project-navigation-heading"><button type="button" className="project-section-toggle" onClick={() => setProjectsOpen((open) => !open)} aria-expanded={projectsOpen}><span>{projectsOpen ? '▾' : '▸'}</span>Projects</button><button type="button" title="Create project" aria-label="Create project" onClick={createProject}>＋</button></div>
          {projectsOpen && <div className="project-navigation-list">
            {!projects.length ? <div className="history-empty">No projects yet.</div> : [...projects].sort((a, b) => (b.last_activity_at ?? b.updated_at).localeCompare(a.last_activity_at ?? a.updated_at)).map((project) => {
              const projectChats = [...conversations].filter((item) => item.project_id === project.id && item.title.toLowerCase().includes(search.toLowerCase())).sort((a, b) => b.updated_at.localeCompare(a.updated_at))
              const visibleCount = projectVisibleCounts[project.id] ?? 4
              const expanded = Boolean(expandedProjectIds[project.id])
              return <div className="project-navigation-group" key={project.id} onContextMenu={(event) => { event.preventDefault(); showProjectMenu(project, event.clientX, event.clientY) }}>
                <div className={'project-navigation-row' + (selectedProjectId === project.id ? ' selected' : '')}>
                  <button type="button" className="project-navigation-item" onClick={() => { setSelectedProjectId(project.id); setExpandedProjectIds((items) => ({ ...items, [project.id]: !items[project.id] })) }} title={project.description || project.name}><span>{expanded ? '▾' : '▸'}</span><strong>{project.name}</strong><small>{project.conversation_count}</small></button>
                  <button type="button" className="project-navigation-menu" title={'Project options for ' + project.name} aria-label={'Project options for ' + project.name} onClick={(event) => { const rect = event.currentTarget.getBoundingClientRect(); showProjectMenu(project, rect.right - 190, rect.bottom + 4) }}>···</button>
                </div>
                {expanded && <div className="project-chat-list">
                  {projectChats.slice(0, visibleCount).map((item) => <button type="button" className={'project-chat-item' + (active?.id === item.id ? ' selected' : '')} key={item.id} title={item.title} onClick={() => void openChat(item)}><span>◷</span><span>{item.title}</span></button>)}
                  {projectChats.length > visibleCount && <button type="button" className="project-show-more" onClick={() => setProjectVisibleCounts((counts) => ({ ...counts, [project.id]: visibleCount + 4 }))}>Show 4 more</button>}
                  {!projectChats.length && <div className="project-empty">No conversations yet</div>}
                </div>}
              </div>
            })}
          </div>}
        </div>
        <div className="sidebar-label">RECENTS</div>
        <div className="conversation-list">
          {!filtered.length ? <div className="history-empty">{search ? 'No matching conversations.' : 'Your conversations will appear here.'}</div> : filtered.slice(0, recentVisibleCount).map((item) => (
            <div className={'conversation-item ' + (active?.id === item.id ? 'selected' : '') + (item.is_pinned ? ' pinned' : '')} key={item.id} onContextMenu={(event) => { event.preventDefault(); showConversationMenu(item, event.clientX, event.clientY) }}>
              <button className="conversation-open" onClick={() => void openChat(item)} title={item.title}><span className="conversation-glyph">◷</span><span className="conversation-open-copy"><strong>{item.title}</strong></span></button>
              <div className="conversation-actions">
                <button className={'conversation-pin' + (item.is_pinned ? ' active' : '')} title={item.is_pinned ? 'Unpin conversation' : 'Pin conversation'} aria-label={item.is_pinned ? 'Unpin conversation' : 'Pin conversation'} onClick={() => void toggleConversationPin(item)}>{item.is_pinned ? '★' : '☆'}</button>
                <button title="Conversation menu" aria-label={'Menu for ' + item.title} onClick={(event) => { const rect = event.currentTarget.getBoundingClientRect(); showConversationMenu(item, rect.right - 210, rect.bottom + 5) }}>···</button>
              </div>
            </div>
          ))}
          {filtered.length > recentVisibleCount && <button type="button" className="project-show-more recent-show-more" onClick={() => setRecentVisibleCount((count) => count + 8)}>Show 8 more</button>}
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
        <header className="chat-header"><div className="title-stack"><div className="eyebrow">WORKSPACE <span>/</span> CHAT</div><h1>{active?.title ?? 'New chat'}</h1></div><div className="header-meta"><span className="assistant-chip"><span className="assistant-orb">✳</span>{activeProfileName}</span><span className="header-divider" /><span className="model-caption">{model || 'No model selected'}</span><button type="button" className={'chat-search-toggle' + (chatSearchOpen ? ' active' : '')} title="Search this conversation (Ctrl+F)" aria-label="Search this conversation" aria-expanded={chatSearchOpen} onClick={() => { setChatSearchOpen((open) => !open); setChatSearchQuery(''); setChatSearchIndex(0) }}>⌕</button><button type="button" className={'landmarks-toggle' + (landmarksOpen ? ' active' : '')} title="Jump to a date or heading in this conversation" aria-label="Conversation landmarks" aria-expanded={landmarksOpen} onClick={() => setLandmarksOpen((value) => !value)}>☷</button></div></header>
        {chatSearchOpen && <div className="chat-search-bar" role="search">
          <span className="chat-search-icon" aria-hidden="true">⌕</span>
          <input ref={chatSearchInputRef} autoFocus value={chatSearchQuery} onChange={(event) => setChatSearchQuery(event.target.value)} placeholder="Find in this conversation…" aria-label="Search messages in this conversation" onKeyDown={(event) => { if (event.key === 'Enter') { event.preventDefault(); moveChatSearch(event.shiftKey ? -1 : 1) } if (event.key === 'Escape') { setChatSearchOpen(false); setChatSearchQuery('') } }} />
          <span className="chat-search-count" aria-live="polite">{chatSearchQuery.trim() ? (chatSearchMatches.length ? (Math.min(chatSearchIndex + 1, chatSearchMatches.length) + ' of ' + chatSearchMatches.length) : 'No matches') : 'Search messages'}</span>
          <button type="button" title="Previous match (Shift+Enter)" aria-label="Previous match" disabled={!chatSearchMatches.length} onClick={() => moveChatSearch(-1)}>↑</button>
          <button type="button" title="Next match (Enter)" aria-label="Next match" disabled={!chatSearchMatches.length} onClick={() => moveChatSearch(1)}>↓</button>
          <button type="button" title="Close search" aria-label="Close chat search" onClick={() => { setChatSearchOpen(false); setChatSearchQuery('') }}>×</button>
        </div>}
        <section className="config-strip">
          <div className="config-group config-selectors"><div className="config-control model-control"><label htmlFor="model-select">MODEL</label><select id="model-select" title="Choose the Ollama model used for this conversation" value={model} onChange={(event) => void changeSetting('model', event.target.value)} disabled={busy || !models.length}><option value="">Choose a model</option>{models.map((item) => <option value={item.name} key={item.name}>{item.name}</option>)}</select></div>
          <div className="config-control assistant-control"><label htmlFor="assistant-select">ASSISTANT</label><select id="assistant-select" title="Choose the assistant instructions and behaviour" value={profile} onChange={(event) => void changeSetting('assistant', event.target.value)} disabled={busy}>{profiles.map((item) => <option value={item.id} key={item.id}>{item.name}</option>)}</select></div>
          <div className="config-control context-control"><label htmlFor="context-select">CONTEXT WINDOW</label><select id="context-select" title="Maximum context tokens available to each request" value={contextLimit} onChange={(event) => changeContextLimit(Number(event.target.value))} disabled={busy}>{[2048, 4096, 8192, 16384, 32768, 65536].filter((value) => !modelMax || value <= modelMax).map((value) => <option value={value} key={value}>{value.toLocaleString()} tokens</option>)}</select></div></div><div className="config-group config-toggles">
          <button title="Toggle extended reasoning for the selected model" aria-pressed={thinking} className={'thinking-toggle ' + (thinking ? 'on' : '')} onClick={() => { const next = !thinking; setThinking(next); void saveWorkspacePreferences({ thinking: next }) }} disabled={busy}><span className="toggle-dot" /> Thinking {thinking ? 'On' : 'Off'}</button><button title="Allow AERIS to search the web for this conversation" aria-pressed={webSearch} className={'thinking-toggle ' + (webSearch ? 'on' : '')} onClick={() => void toggleTool('web_search', !webSearch)} disabled={busy || toolBusy}><span className="toggle-dot" /> Web Search {webSearch ? 'On' : 'Off'}</button></div><div className="config-group config-actions"><button type="button" title="View uploaded and generated files for this conversation" className={'tools-button documents-button ' + (documentCount > 0 ? 'active' : '')} onClick={() => setDocumentsOpen(true)} disabled={!active}><span>▤</span> Documents <span className="tool-count">{documentCount}</span></button>{imageStudioEnabled && <button className="tools-button" title="Open the image generation workspace" onClick={() => { setToolsOpen(false); setImageStudioOpen(true) }}>✧ Image Studio</button>}<button ref={toolsTriggerRef} title="Manage tools and local skills" aria-expanded={toolsOpen} className={'tools-button ' + (enabledCapabilityCount > 0 ? 'active' : '')} onClick={() => setToolsOpen((value) => !value)}>⌘ Tools <span className="tool-count">{enabledCapabilityCount}</span></button></div>
        </section></div>        {landmarksOpen && <div className="conversation-landmarks" role="navigation" aria-label="Conversation landmarks">
          <div className="conversation-landmarks-heading"><strong>In this conversation</strong><span>{conversationLandmarks.length} landmarks</span></div>
          {!conversationLandmarks.length ? <p>Dates and section headings will appear here as the conversation grows.</p> : conversationLandmarks.map((entry, index) => <button type="button" key={entry.id + '-' + index} className={entry.kind === 'date' ? 'date-landmark' : 'heading-landmark'} onClick={() => jumpToLandmark(entry.id)}><span>{entry.kind === 'date' ? '◷' : '↳'}</span>{entry.label}</button>)}
        </div>}
</div>
        {imageStudioOpen && imageStudioEnabled && <ComfyUIPanel ollamaModel={model} ollamaModels={models} chatContext={messages.slice(-10).map(item => (item.role === 'user' ? 'User: ' : 'Assistant: ') + item.content).join('\n').slice(-12000)} onClose={() => setImageStudioOpen(false)} />}
        {toolsOpen && <div ref={toolsPopoverRef} className="tools-popover"><div className="popover-title">Tools & skills <button onClick={() => setToolsOpen(false)}>×</button></div><p className="tools-intro">Capabilities are managed separately from assistant skills.</p><div className="registry-section-label">TOOLS</div>{toolItems.filter((item) => item.id !== 'image_studio').map((item) => <div className="tool-registry-row" key={item.id}><div><strong>{item.name}</strong><small>{item.description}</small><span>{item.mode === 'quick_toggle' ? 'QUICK TOGGLE' : item.implemented ? 'AVAILABLE' : 'COMING SOON'}</span></div><button className={'tool-switch ' + (item.enabled ? 'enabled' : '')} disabled={!item.implemented || toolBusy} onClick={() => void toggleTool(item.id, !item.enabled)}>{item.enabled ? 'On' : item.implemented ? 'Off' : 'Soon'}</button></div>)}<div className="registry-section-label skills-label">LOCAL SKILLS</div>{skillItems.map((skill) => <div className="tool-registry-row" key={skill.id}><div><strong>{skill.name}</strong><small>{skill.description}</small><span>v{skill.version} · {skill.tags.join(' · ')}</span></div><button className={'tool-switch ' + (skill.enabled ? 'enabled' : '')} disabled={toolBusy} onClick={() => void toggleSkill(skill.id, !skill.enabled)}>{skill.enabled ? 'On' : 'Off'}</button></div>)}</div>}

        <section className="message-scroll" ref={messageScrollRef} onScroll={handleMessageScroll}>
          {!messages.length && !busy ? <div className="welcome-panel"><div className="welcome-emblem"><span>✳</span></div><div className="welcome-kicker">YOUR LOCAL AI, ONE WORKSPACE</div><h2>What would you like<br />to work on?</h2><p>Choose a model, bring an assistant into the conversation,<br className="desktop-break" /> and pick up right where you left off.</p><div className="suggestion-grid">
            <button onClick={() => setDraft('Help me understand a complex topic step by step.')}><span>✧</span><strong>Learn something</strong><small>Break down a difficult concept</small></button>
            <button onClick={() => setDraft('Help me plan and structure a project.')}><span>⌘</span><strong>Plan a project</strong><small>Turn an idea into clear next steps</small></button>
            <button onClick={() => setDraft('Review this code and help me improve it.')}><span>{'{ }'}</span><strong>Write or debug code</strong><small>Build, inspect and troubleshoot</small></button>
          </div></div> : <div className="message-column">
            {loading && <div className="loading-label">Loading conversation…</div>}
            {messages.map((item, messageIndex) => {
              const messageDate = new Date(item.created_at)
              const previousDate = messageIndex > 0 ? new Date(messages[messageIndex - 1].created_at) : null
              const dateKey = Number.isNaN(messageDate.getTime()) ? '' : messageDate.toLocaleDateString('en-CA')
              const previousDateKey = previousDate && !Number.isNaN(previousDate.getTime()) ? previousDate.toLocaleDateString('en-CA') : ''
              const showDateSeparator = Boolean(dateKey && dateKey !== previousDateKey)
              const imageJobId = typeof item.metadata?.image_job_id === 'string' ? item.metadata.image_job_id : ''
              const imageJob = imageJobId ? chatImageJobs.find((job) => job.id === imageJobId) : undefined
              const sources = Array.isArray(item.metadata?.sources) ? item.metadata.sources as WebSource[] : []
              const attachments = Array.isArray(item.metadata?.attachments) ? item.metadata.attachments as { name?: string }[] : []
              return <div className="message-group" key={item.id}>{showDateSeparator && <div className="message-date-separator"><span>{messageDate.toLocaleDateString('en-IN', { weekday: 'long', day: 'numeric', month: 'long', year: messageDate.getFullYear() !== new Date().getFullYear() ? 'numeric' : undefined })}</span></div>}<article id={'chat-message-' + encodeURIComponent(item.id)} data-message-id={item.id} className={'message-row ' + item.role + (chatSearchMatchId === item.id ? ' search-match' : '')}>
                <div className={'message-avatar ' + item.role}>{item.role === 'user' ? 'G' : '✳'}</div>
                <div className="message-body">
                  <div className="message-author">{item.role === 'user' ? 'You' : activeProfileName}<time dateTime={item.created_at} title={messageDate.toLocaleString('en-IN', { dateStyle: 'full', timeStyle: 'medium' })}>{messageDate.toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit', hour12: true })}</time></div>
                  {attachments.length > 0 && <div className="message-attachment-list">{attachments.map((attachment, index) => <span className="message-attachment-chip" key={(attachment.name ?? 'file') + index}>⌁ {attachment.name ?? 'Attachment'}</span>)}</div>}
                  {editingMessageId === item.id ? <div className="message-edit">{attachments.length > 0 && <div className="message-attachment-list"><span className="message-attachment-chip">Attachments retained for regeneration: {attachments.map((attachment) => attachment.name ?? 'Attachment').join(', ')}</span></div>}<textarea value={editDraft} onChange={(event) => setEditDraft(event.target.value)} rows={Math.min(8, Math.max(3, editDraft.split('\n').length))} autoFocus /><div><button onClick={() => void saveEditedMessage(item)} disabled={!editDraft.trim() || busy}>Save & regenerate</button><button onClick={() => { setEditingMessageId(null); setEditDraft('') }}>Cancel</button></div></div> : <div className="message-content">{item.content ? <MessageRenderer content={item.content} searchQuery={chatSearchOpen ? chatSearchQuery : ''} /> : busy ? <span className="typing-caret">▋</span> : null}</div>}
                  {item.role === 'assistant' && item.metadata?.document_created === true && <div className="document-completion-action"><button type="button" onClick={() => setDocumentsOpen(true)}>Open documents</button></div>}
                  {item.role === 'assistant' && sources.length > 0 && <details className="message-sources"><summary>Sources</summary><ol>{sources.map((source, index) => <li key={source.url + index}><a href={source.url} target="_blank" rel="noreferrer noopener">[{index + 1}] {source.title}</a></li>)}</ol></details>}
                  {!item.id.startsWith('local-') && !item.id.startsWith('assistant-') && <div className="message-actions">
                    {item.role === 'user' ? <>
                      <button title="Edit this message and regenerate the response" onClick={() => { setEditingMessageId(item.id); setEditDraft(item.content) }} disabled={busy || editingMessageId === item.id}>Edit</button>
                      <button title="Copy message text" onClick={() => void copyMessage(item.content)}>Copy</button>
                      <button title="Delete this message and its response" onClick={() => void deleteUserMessage(item)} disabled={busy}>Delete</button>
                    </> : <>
                      <button onClick={() => void copyMessage(item.content)}>Copy</button>
                      {item.metadata?.kind !== 'generated_image' && <button title="Generate a new response to the previous user message" onClick={() => void retryAssistantMessage(item)} disabled={busy}>Retry</button>}
                      {item.metadata?.kind !== 'generated_image' && messages.filter((message) => message.role === 'assistant').at(-1)?.id === item.id && <button title="Ask AERIS to continue this response" onClick={() => void send('Continue your previous response from exactly where it stopped. Do not repeat earlier content.', false)} disabled={busy}>Continue</button>}
                    </>}
                  </div>}
                  {imageJobId && <div className="message-generated-media">
                    {!imageJob && <span className="message-generated-status">Image job queued…</span>}
                    {imageJob && !['completed', 'failed', 'interrupted'].includes(imageJob.status) && <span className="message-generated-status">{imageJob.phase ?? imageJob.status} · {imageJob.progress ?? 0}%</span>}
                    {imageJob?.error && <span className="message-generated-error">{imageJob.error}</span>}
                    {imageJob?.outputs?.map((output, index) => <button type="button" className="message-generated-image" key={imageJob.id + output.filename + index} onClick={() => setLightboxImage({ src: chatImageUrl(output), alt: String(item.metadata?.prompt ?? 'Image generated by AERIS') })} aria-label="Enlarge generated image"><img src={chatImageUrl(output)} alt={String(item.metadata?.prompt ?? 'Image generated by AERIS')} loading="lazy"/></button>)}
                  </div>}
                </div>
              </article></div>
            })}
            {busy && (Boolean(processingStage) || !messages.some((item) => item.id.startsWith('assistant-'))) && <div className="generation-indicator" role="status" aria-live="polite" data-stage={processingStage.toLowerCase().includes('search') ? 'search' : processingStage ? 'work' : 'thinking'}><span /><span /><span /><strong>{processingStage || 'Thinking…'}</strong></div>}
            {showScrollLatest && <button type="button" className="scroll-latest-button" onClick={scrollToLatest}>↓ Latest message</button>}
          </div>}
        </section>
        {error && <div className="error-banner"><span>!</span>{error}<button onClick={() => setError('')}>Dismiss</button></div>}
        <footer className="composer-zone"><div className="composer-box"><input ref={attachmentInputRef} className="attachment-file-input" type="file" multiple accept={ACCEPTED_ATTACHMENT_INPUT} onChange={(event) => { addPendingAttachments(Array.from(event.target.files ?? [])); event.target.value = '' }} />{(() => {
                  const block = findComposerFence(draft)
                  const continuation = block ? block.after : draft
                  return <>
                    {block && block.before.trim() && <div className="composer-prefix-preview"><MessageRenderer content={block.before} /></div>}
                    {block && <ComposerBlockPreview block={block} onCodeChange={(source) => setDraft(replaceComposerFenceSource(block, source))} />}
                    <textarea ref={textareaRef} value={continuation} onChange={(event) => setDraft(block ? replaceComposerFenceSuffix(block, event.target.value) : event.target.value)} onPaste={handleComposerPaste} onKeyDown={(event) => { if (event.key === 'Enter' && !event.shiftKey) { event.preventDefault(); void send() } }} placeholder={connection === 'online' ? (block ? 'Shift + Enter to continue below…' : imageMode ? 'Describe an image to create, or ask AERIS anything…' : 'Message AERIS…') : 'Connect to the AERIS backend to start chatting…'} rows={block ? 1 : 2} disabled={connection !== 'online' || busy || !model} />
                  </>
                })()}{draftEquation && <div className="composer-equation-preview"><span>Equation preview · original LaTeX will be sent</span><MathExpression expression={draftEquation.expression} display={draftEquation.display} /></div>}{draftHasStructuredPreview && !findComposerFence(draft) && <div className="composer-live-preview" aria-label="Formatted message preview"><span className="composer-preview-label">Formatted preview</span><MessageRenderer content={draft} /></div>}{pendingAttachments.length > 0 && <div className="pending-attachments"><div className="pending-attachments-heading"><strong>{pendingAttachments.length + selectedExistingAttachmentIds.length} of {MAX_PENDING_ATTACHMENTS} files selected</strong><span>25 MB maximum per file</span></div><div className="pending-attachments-list">{pendingAttachments.map((item, index) => <PendingAttachmentChip key={item.file.name + item.file.lastModified + index} item={item} disabled={busy} onRemove={() => setPendingAttachments((items) => items.filter((_, itemIndex) => itemIndex !== index))} onTableSelection={(selection) => setPendingAttachments((items) => items.map((entry) => entry.file === item.file ? { ...entry, tableSelection: selection?.json } : entry))} />)}</div></div>}{(pendingImageCount > 0 || pendingVideoCount > 0) && <div className={'attachment-capability-notice ' + (selectedSupportsVision ? 'supported' : 'unsupported')}>{selectedSupportsVision ? '✓ ' + model + ' advertises vision support for images and sampled video frames.' : 'Image and video attachments need a vision-capable Ollama model. ' + (model || 'The selected model') + ' is not confirmed as vision-capable.'}</div>}{pendingPdfCount > 0 && !selectedSupportsVision && <div className="attachment-capability-notice">Text-based PDFs can be read by this model. If AERIS detects scanned pages, visual page reading will require a vision-capable model.</div>}{pendingPdfCount > 0 && selectedSupportsVision && <div className="attachment-capability-notice supported">This model supports vision, so scanned PDF pages can also be examined.</div>}{pendingVideoCount > 0 && <div className="attachment-capability-notice">Videos are sampled into up to 4 representative frames with timestamps. If an audio track is present, AERIS also attempts local transcription when Whisper is configured.</div>}{pendingAudioCount > 0 && <div className="attachment-capability-notice">Audio files are transcribed locally with faster-whisper. Configure AERIS_WHISPER_MODEL in the backend .env; the model is not downloaded automatically.</div>}<div className="composer-toolbar"><div className="composer-hints"><span>↵ Send</span><span>⇧ ↵ New line</span><span className="composer-model">{model || 'Select a model'}</span></div><div className="composer-actions">{imageStudioEnabled && <button type="button" className={'chat-image-button ' + (imageMode ? 'active' : '')} onClick={() => setImageMode((value) => !value)} disabled={busy || connection !== 'online'} aria-pressed={imageMode} title={imageMode ? 'Image tool enabled for this message' : 'Enable image generation for this message'}>✧ Image{imageMode ? ' · On' : ''}</button>}<button type="button" className="attach-button" title="Attach documents, images, audio or video (up to 8; 25 MB each)" aria-label="Attach files" onClick={() => attachmentInputRef.current?.click()} disabled={busy || connection !== 'online' || imageMode || pendingAttachments.length + selectedExistingAttachmentIds.length >= MAX_PENDING_ATTACHMENTS}>＋</button>{busy ? <button className="stop-button" onClick={stop}>■ Stop</button> : <button className="send-button" onClick={() => void send()} disabled={(!draft.trim() && pendingAttachments.length === 0 && selectedExistingAttachmentIds.length === 0) || !model || connection !== 'online' || ((pendingImageCount > 0 || pendingVideoCount > 0) && !selectedSupportsVision)}>Send <span>↑</span></button>}</div></div></div><div className="composer-disclaimer">AERIS can make mistakes. Check important information. <span>·</span> Running locally</div></footer>
      </main>

      {documentsOpen && <div className="documents-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) { setDocumentsOpen(false); setDocumentPreview(null) } }}>
        <section className="documents-panel" role="dialog" aria-modal="true" aria-label="Conversation documents" onMouseDown={(event) => event.stopPropagation()}>
          <header className="documents-header"><div><span className="documents-eyebrow">ACTIVE CONVERSATION</span><h2>Documents</h2><p>{active?.title ?? 'No active conversation'}</p>{selectedExistingAttachmentIds.length > 0 && <span className="documents-selection-note">{selectedExistingAttachmentIds.length} selected for the next message</span>}</div><button type="button" className="documents-close" aria-label="Close Documents" onClick={() => { setDocumentsOpen(false); setDocumentPreview(null) }}>×</button></header>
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
                  : !generatedFiles.length ? <div className="documents-empty"><span>✧</span><strong>No generated files yet</strong><p>Ask AERIS to create a document in chat.</p></div>
                    : generatedFiles.map((item) => <article className="document-item" key={item.id}>
                      <button type="button" className="document-item-main" onClick={() => void openDocumentPreview(item)} title={'Preview ' + item.original_name}>
                        <span className="document-type-icon">{fileExtension(item.original_name).slice(1).toUpperCase() || 'FILE'}</span>
                        <span className="document-item-copy"><strong>{item.original_name}</strong><small>{formatFileSize(item.size_bytes)} · {item.created_at ? new Date(item.created_at).toLocaleDateString() : 'Generated'}</small></span>
                      </button>
                      <div className="document-item-actions">
                        {fileExtension(item.original_name) === '.json' && <><button type="button" title="Export this document as PDF" aria-label="Export as PDF" disabled={exportingDocumentId === item.id} onClick={() => void exportGeneratedDocument(item, 'pdf')}>PDF</button><button type="button" title="Export this document as Word DOCX" aria-label="Export as DOCX" disabled={exportingDocumentId === item.id} onClick={() => void exportGeneratedDocument(item, 'docx')}>DOCX</button><button type="button" title="Show more downloadable formats" aria-expanded={expandedExportOptions === item.id} onClick={() => setExpandedExportOptions((current) => current === item.id ? null : item.id)}>{expandedExportOptions === item.id ? 'Less' : 'More'}</button>{expandedExportOptions === item.id && <span className="document-more-formats">{(['md', 'txt', 'html', 'xlsx', 'csv'] as const).map((format) => <button type="button" key={format} disabled={exportingDocumentId === item.id} onClick={() => void exportGeneratedDocument(item, format)} title={'Export this document as ' + format.toUpperCase()}>{format.toUpperCase()}</button>)}</span>}</>}
                        {['.pdf', '.html', '.md', '.txt', '.csv', '.docx', '.xlsx'].includes(fileExtension(item.original_name)) && <button type="button" onClick={() => void openDocumentPreview(item)}>Preview</button>}
                        <a href={active ? API + '/api/files/' + active.id + '/generated/' + item.id + '/download' : '#'} download={item.original_name}>Download</a>
                        <button type="button" onClick={() => renameDocument(item)}>Rename</button>
                        <button type="button" className="document-delete" onClick={() => deleteDocument(item)}>Delete</button>
                      </div>
                    </article>)}
              </div>}
            </section>
          </div>
          {documentPreviewLoading && <div className="document-preview-loading">Preparing preview…</div>}
          {documentPreview && <div className="document-preview-overlay">
            <div className="document-preview-dialog" role="dialog" aria-modal="true" aria-label={'Preview ' + documentPreview.item.original_name}>
              <header><div><strong>{documentPreview.item.original_name}</strong><small>{formatFileSize(documentPreview.item.size_bytes)}</small></div><button type="button" onClick={() => setDocumentPreview(null)} aria-label="Close preview">×</button></header>
              <div className="document-preview-content">
                {documentPreview.kind === 'text' && <pre>{documentPreview.text || 'This document contains no readable text.'}</pre>}
                {documentPreview.kind === 'image' && <button type="button" className="document-preview-image-button" onClick={() => documentPreview.src && setLightboxImage({ src: documentPreview.src, alt: documentPreview.item.original_name })} aria-label="Enlarge image"><img src={documentPreview.src} alt={documentPreview.item.original_name}/></button>}
                {documentPreview.kind === 'pdf' && <iframe src={documentPreview.src} title={'PDF preview: ' + documentPreview.item.original_name}/>}
                {documentPreview.kind === 'video' && <video src={documentPreview.src} controls preload="metadata"/>}
                {documentPreview.kind === 'audio' && <audio src={documentPreview.src} controls preload="metadata"/>}
              </div>
            </div>
          </div>}
          {lightboxImage && <div className="image-lightbox-overlay" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) setLightboxImage(null) }}>
            <div className="image-lightbox-dialog" role="dialog" aria-modal="true" aria-label="Image preview">
              <button type="button" className="image-lightbox-close" onClick={() => setLightboxImage(null)} aria-label="Close image preview">×</button>
              <img src={lightboxImage.src} alt={lightboxImage.alt} />
              <span>{lightboxImage.alt}</span>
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
      {commandPaletteOpen && <div className="command-palette-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) { setCommandPaletteOpen(false); setCommandQuery('') } }}>
        <section className="command-palette" role="dialog" aria-modal="true" aria-label="AERIS command palette">
          <div className="command-palette-input"><span>⌕</span><input ref={commandInputRef} autoFocus value={commandQuery} onChange={(event) => setCommandQuery(event.target.value)} placeholder="Search conversations or run a command…" onKeyDown={(event) => { const searching = commandQuery.trim().length >= 2; const count = filteredPaletteCommands.length + (searching ? commandResults.length : 0); if (event.key === 'Escape') { setCommandPaletteOpen(false); setCommandQuery('') } else if (event.key === 'ArrowDown' && count) { event.preventDefault(); setCommandSelection((index) => (index + 1) % count) } else if (event.key === 'ArrowUp' && count) { event.preventDefault(); setCommandSelection((index) => (index - 1 + count) % count) } else if (event.key === 'Enter' && count) { event.preventDefault(); if (commandSelection < filteredPaletteCommands.length) runPaletteCommand(filteredPaletteCommands[commandSelection].id); else void openCommandSearchResult(commandResults[commandSelection - filteredPaletteCommands.length]) } }}/><kbd>ESC</kbd></div>
          <div className="command-palette-content">
            <div className="command-palette-label">{commandQuery.trim().length >= 2 ? 'MATCHING COMMANDS & CONVERSATIONS' : 'QUICK ACTIONS'}</div>
            {filteredPaletteCommands.length > 0 && <div className="command-action-list">
              {filteredPaletteCommands.map((item, index) => <button type="button" key={item.id} className={commandSelection === index ? 'selected' : ''} onMouseEnter={() => setCommandSelection(index)} onClick={() => runPaletteCommand(item.id)}><span className="command-action-icon">⌘</span><span><strong>{item.label}</strong><small>{item.detail}</small></span>{item.key && <kbd>Ctrl {item.key}</kbd>}</button>)}
            </div>}
            {commandQuery.trim().length >= 2 && <div className="command-search-results">
              {commandSearchLoading && <p className="command-search-status">Searching local conversations…</p>}
              {!commandSearchLoading && !commandResults.length && <p className="command-search-status">No matching conversations found.</p>}
              {commandResults.map((item, index) => <button type="button" key={item.id} className={commandSelection === filteredPaletteCommands.length + index ? 'selected' : ''} onMouseEnter={() => setCommandSelection(filteredPaletteCommands.length + index)} onClick={() => void openCommandSearchResult(item)}><span className="command-result-icon">◷</span><span><strong>{item.title}</strong><small>{item.matched_message_preview || item.last_message_preview || 'No messages yet'}</small></span><time>{new Date(item.updated_at).toLocaleDateString('en-IN')}</time></button>)}
            </div>}
          </div>
          <footer><span>↑ ↓ Navigate · Enter to select</span><span>Ctrl+K to open · Esc to close</span></footer>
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
        appearance={appearance}
        onAppearanceChange={setAppearance}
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
