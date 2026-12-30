import { useEffect, useState } from 'react'
import MemoryPanel from './MemoryPanel'
import './SettingsPanel.css'

const API = import.meta.env.VITE_AERIS_API_URL ?? 'http://127.0.0.1:8001'

type Capability = {
  id: string
  name: string
  description: string
  enabled: boolean
  default_enabled: boolean
}
type Model = { name: string }
type Profile = { id: string; name: string; description?: string; is_default?: boolean }
type ToolItem = { id: string; name: string; description: string; mode: string; implemented: boolean; enabled: boolean }
type SkillItem = { id: string; name: string; description: string; version: string; tags: string[]; enabled: boolean }
type AppearancePreferences = { theme: 'system' | 'dark' | 'dim' | 'light'; accent: 'violet' | 'blue' | 'teal' | 'rose'; density: 'comfortable' | 'compact'; chatSize: 'small' | 'medium' | 'large'; chatWidth: 'narrow' | 'comfortable' | 'wide'; codeFont: 'system' | 'consolas' | 'cascadia'; reducedMotion: boolean; shortcutsEnabled: boolean }

type Props = {
  conversationId: string | null
  models: Model[]
  profiles: Profile[]
  model: string
  profile: string
  contextLimit: number
  thinking: boolean
  sidebarOpen: boolean
  inspectorOpen: boolean
  toolItems: ToolItem[]
  skillItems: SkillItem[]
  toolBusy: boolean
  appearance: AppearancePreferences
  onAppearanceChange: (value: AppearancePreferences) => void
  onDefaultModelChange: (value: string) => void
  onDefaultProfileChange: (value: string) => void
  onContextChange: (value: number) => void
  onThinkingChange: (value: boolean) => void
  onSidebarChange: (value: boolean) => void
  onInspectorChange: (value: boolean) => void
  onToggleTool: (id: string, enabled: boolean) => void
  onToggleSkill: (id: string, enabled: boolean) => void
  onClose: () => void
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(API + '/api' + path, {
    ...init,
    headers: { 'Content-Type': 'application/json', ...init?.headers },
  })
  if (!response.ok) {
    let detail = 'Request failed (' + response.status + ')'
    try { detail = (await response.json()).detail ?? detail } catch { /* Non-JSON response. */ }
    throw new Error(detail)
  }
  return response.json() as Promise<T>
}

function Toggle({ checked, onChange, disabled = false, label }: {
  checked: boolean
  onChange: (value: boolean) => void
  disabled?: boolean
  label: string
}) {
  return <button type="button" role="switch" aria-checked={checked} aria-label={label} disabled={disabled} className={'settings-switch' + (checked ? ' enabled' : '')} onClick={() => onChange(!checked)}><span /></button>
}

export default function SettingsPanel(props: Props) {
  const [category, setCategory] = useState<'general' | 'appearance' | 'models' | 'capabilities' | 'memory'>('general')
  const [capabilities, setCapabilities] = useState<Capability[]>([])
  const [capabilityBusy, setCapabilityBusy] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    let alive = true
    request<Capability[]>('/capabilities')
      .then((items) => { if (alive) setCapabilities(items) })
      .catch((reason) => { if (alive) setError(reason instanceof Error ? reason.message : 'Could not load capabilities.') })
    return () => { alive = false }
  }, [])

  async function toggleCapability(id: string, enabled: boolean) {
    setCapabilityBusy(true)
    setError('')
    try {
      const updated = await request<Capability>('/capabilities/' + id + '/activation', {
        method: 'PUT',
        body: JSON.stringify({ enabled }),
      })
      setCapabilities((items) => items.map((item) => item.id === id ? updated : item))
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Could not update capability.')
    } finally {
      setCapabilityBusy(false)
    }
  }

  const capability = capabilities.find((item) => item.id === 'file_creation')
  const imageStudio = props.toolItems.find((item) => item.id === 'image_studio')

  return <div className="settings-backdrop">
    <section className="settings-window" role="dialog" aria-modal="true" aria-labelledby="settings-title">
      <header className="settings-window-header">
        <div><span className="settings-kicker">AERIS WORKSPACE</span><h2 id="settings-title">Settings</h2><p>Manage defaults, workspace behaviour and capabilities.</p></div>
        <button type="button" className="settings-close" aria-label="Close settings" title="Close settings" onClick={props.onClose}>×</button>
      </header>
      <div className="settings-window-body">
        <nav className="settings-navigation" aria-label="Settings categories">
          <span className="settings-nav-label">PREFERENCES</span>
          <button type="button" className={category === 'general' ? 'selected' : ''} onClick={() => setCategory('general')}><span>◈</span> General</button>
          <button type="button" className={category === 'appearance' ? 'selected' : ''} onClick={() => setCategory('appearance')}><span>◐</span> Appearance</button>
          <button type="button" className={category === 'models' ? 'selected' : ''} onClick={() => setCategory('models')}><span>✳</span> Models & Assistants</button>
          <span className="settings-nav-label">WORKSPACE</span>
          <button type="button" className={category === 'capabilities' ? 'selected' : ''} onClick={() => setCategory('capabilities')}><span>⌘</span> Capabilities</button>
          <button type="button" className={category === 'memory' ? 'selected' : ''} onClick={() => setCategory('memory')}><span>◉</span> Memory</button>
          <div className="settings-nav-footer"><span className="settings-status-dot" /> Local workspace settings</div>
        </nav>

        <main className="settings-content">
          {error && <div className="settings-error" role="alert">{error}</div>}

          {category === 'general' && <>
            <div className="settings-section-heading"><span>GENERAL</span><h3>Workspace preferences</h3><p>Choose which workspace panels are visible when AERIS opens.</p></div>
            <section className="settings-card">
              <div className="settings-card-heading"><strong>Workspace layout</strong><small>These preferences are shared across AERIS windows on this browser profile.</small></div>
              <div className="settings-setting-row"><div><strong>Conversation sidebar</strong><p>Show your conversations and Projects navigation.</p></div><Toggle checked={props.sidebarOpen} onChange={props.onSidebarChange} label="Show conversation sidebar" /></div>
              <div className="settings-setting-row"><div><strong>Inspector</strong><p>Show context, summaries and the active conversation's memory.</p></div><Toggle checked={props.inspectorOpen} onChange={props.onInspectorChange} label="Show Inspector" /></div>
            </section>
            <section className="settings-card">
              <div className="settings-card-heading"><strong>Response defaults</strong><small>Defaults are remembered for future conversations.</small></div>
              <div className="settings-setting-row"><div><strong>Thinking mode</strong><p>Allow supported models to spend additional reasoning effort.</p></div><Toggle checked={props.thinking} onChange={props.onThinkingChange} label="Default thinking mode" /></div>
            </section>
          </>}

          {category === 'appearance' && <>
            <div className="settings-section-heading"><span>LOOK & FEEL</span><h3>Appearance & accessibility</h3><p>Personalise the workspace presentation. These preferences are stored locally in this browser profile.</p></div>
            <section className="settings-card">
              <div className="settings-card-heading"><strong>Theme</strong><small>Choose the workspace surface and contrast.</small></div>
              <label className="settings-field"><span>Colour theme</span><select value={props.appearance.theme} onChange={(event) => props.onAppearanceChange({ ...props.appearance, theme: event.target.value as AppearancePreferences['theme'] })}><option value="system">System</option><option value="dark">Dark</option><option value="dim">Dim</option><option value="light">Light</option></select><small>System font rendering is retained; theme changes only the interface colours.</small></label>
              <label className="settings-field"><span>Accent colour</span><select value={props.appearance.accent} onChange={(event) => props.onAppearanceChange({ ...props.appearance, accent: event.target.value as AppearancePreferences['accent'] })}><option value="violet">Violet</option><option value="blue">Blue</option><option value="teal">Teal</option><option value="rose">Rose</option></select></label>
            </section>
            <section className="settings-card">
              <div className="settings-card-heading"><strong>Reading & workspace density</strong><small>Adjust message presentation without changing stored content.</small></div>
              <label className="settings-field"><span>Workspace density</span><select value={props.appearance.density} onChange={(event) => props.onAppearanceChange({ ...props.appearance, density: event.target.value as AppearancePreferences['density'] })}><option value="comfortable">Comfortable</option><option value="compact">Compact</option></select></label>
              <label className="settings-field"><span>Chat width</span><select value={props.appearance.chatWidth} onChange={(event) => props.onAppearanceChange({ ...props.appearance, chatWidth: event.target.value as AppearancePreferences['chatWidth'] })}><option value="narrow">Narrow</option><option value="comfortable">Comfortable</option><option value="wide">Wide</option></select></label>
              <label className="settings-field"><span>Chat text size</span><select value={props.appearance.chatSize} onChange={(event) => props.onAppearanceChange({ ...props.appearance, chatSize: event.target.value as AppearancePreferences['chatSize'] })}><option value="small">Small</option><option value="medium">Medium</option><option value="large">Large</option></select></label>
              <label className="settings-field"><span>Code font</span><select value={props.appearance.codeFont} onChange={(event) => props.onAppearanceChange({ ...props.appearance, codeFont: event.target.value as AppearancePreferences['codeFont'] })}><option value="system">System monospace</option><option value="consolas">Consolas</option><option value="cascadia">Cascadia Code</option></select></label>
            </section>
            <section className="settings-card">
              <div className="settings-card-heading"><strong>Accessibility & keyboard</strong><small>Control motion and workspace shortcuts.</small></div>
              <div className="settings-setting-row"><div><strong>Reduce motion</strong><p>Minimise interface animations and smooth scrolling.</p></div><Toggle checked={props.appearance.reducedMotion} onChange={(value) => props.onAppearanceChange({ ...props.appearance, reducedMotion: value })} label="Reduce motion" /></div>
              <div className="settings-setting-row"><div><strong>Keyboard shortcuts</strong><p>Enable Ctrl/⌘ + K for the command palette, Ctrl/⌘ + F for conversation search and Ctrl/⌘ + , for Settings.</p></div><Toggle checked={props.appearance.shortcutsEnabled} onChange={(value) => props.onAppearanceChange({ ...props.appearance, shortcutsEnabled: value })} label="Enable keyboard shortcuts" /></div>
            </section>
          </>}
          {category === 'models' && <>
            <div className="settings-section-heading"><span>MODEL CONFIGURATION</span><h3>Models & assistants</h3><p>Set the defaults used when starting a new conversation. Existing conversations keep their own selections.</p></div>
            <section className="settings-card">
              <label className="settings-field"><span>Default model</span><select value={props.model} onChange={(event) => props.onDefaultModelChange(event.target.value)}><option value="">Choose a model</option>{props.models.map((item) => <option key={item.name} value={item.name}>{item.name}</option>)}</select><small>Only models currently detected by the configured provider are listed.</small></label>
              <label className="settings-field"><span>Default assistant</span><select value={props.profile} onChange={(event) => props.onDefaultProfileChange(event.target.value)}><option value="">Provider default</option>{props.profiles.map((item) => <option key={item.id} value={item.id}>{item.name}{item.is_default ? ' · System default' : ''}</option>)}</select><small>Assistant profiles define the system instructions and behaviour for new chats.</small></label>
              <label className="settings-field"><span>Context window default</span><select value={props.contextLimit} onChange={(event) => props.onContextChange(Number(event.target.value))}>{[2048, 4096, 8192, 16384, 32768, 65536].map((value) => <option key={value} value={value}>{value.toLocaleString()} tokens</option>)}</select><small>Stored per selected model. AERIS clamps the effective context to the model's supported maximum.</small></label>
            </section>
          </>}

          {category === 'capabilities' && <>
            <div className="settings-section-heading"><span>PERMISSIONS</span><h3>Capabilities</h3><p>Control which integrations and optional features AERIS is allowed to use. Backend services retain the authoritative setting.</p></div>
            <section className="settings-card">
              <div className="settings-card-heading"><strong>Document capabilities</strong><small>Optional features that can create or transform workspace content.</small></div>
              <div className="settings-setting-row"><div><strong>File Creation</strong><p>{capability?.description ?? 'Allow AERIS to create downloadable documents using its deterministic renderer.'}</p><small className="settings-note">Creates downloadable documents through AERIS’s local document renderer.</small></div><Toggle checked={capability?.enabled ?? false} disabled={!capability || capabilityBusy} onChange={(value) => void toggleCapability('file_creation', value)} label="Allow File Creation" /></div>
            </section>
            <section className="settings-card">
              <div className="settings-card-heading"><strong>Image Studio</strong><small>One switch controls the entire image-generation subsystem.</small></div>
              <div className="settings-setting-row"><div><strong>Enable Image Studio</strong><p>{imageStudio?.description ?? 'Allow AERIS to access its ComfyUI-backed image-generation subsystem.'}</p><small className="settings-note">{imageStudio?.enabled ? 'AERIS may access ComfyUI while Image Studio is enabled.' : 'When disabled, Image Studio disappears and AERIS does not probe, start or call ComfyUI.'}</small></div><Toggle checked={imageStudio?.enabled ?? false} disabled={!imageStudio || !imageStudio.implemented || props.toolBusy} onChange={(value) => props.onToggleTool('image_studio', value)} label="Enable Image Studio" /></div>
            </section>
            <section className="settings-card">
              <div className="settings-card-heading"><strong>Tools</strong><small>Tools are callable integrations. Turning one off prevents its protected operations.</small></div>
              {props.toolItems.filter((item) => item.id !== 'image_studio').map((item) => <div className="settings-setting-row" key={item.id}><div><strong>{item.name}</strong><p>{item.description}</p><small className="settings-note">{item.implemented ? 'Available' : 'Not available in this build'}</small></div><Toggle checked={item.enabled} disabled={!item.implemented || props.toolBusy} onChange={(value) => props.onToggleTool(item.id, value)} label={'Enable ' + item.name} /></div>)}
            </section>
            <section className="settings-card">
              <div className="settings-card-heading"><strong>Local skills</strong><small>Skills provide reusable instructions and workflows to the assistant.</small></div>
              {props.skillItems.length ? props.skillItems.map((item) => <div className="settings-setting-row" key={item.id}><div><strong>{item.name}</strong><p>{item.description}</p><small className="settings-note">v{item.version} · {item.tags.join(' · ')}</small></div><Toggle checked={item.enabled} disabled={props.toolBusy} onChange={(value) => props.onToggleSkill(item.id, value)} label={'Enable skill ' + item.name} /></div>) : <div className="settings-empty">No local skills were discovered.</div>}
            </section>
          </>}

          {category === 'memory' && <>
            <div className="settings-section-heading"><span>PERSONAL CONTEXT</span><h3>Memory library</h3><p>Review stored memories, inspect their evidence and manage pending suggestions for the active conversation.</p></div>
            <MemoryPanel key={props.conversationId ?? 'none'} conversationId={props.conversationId} />
          </>}
        </main>
      </div>
    </section>
  </div>
}
