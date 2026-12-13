import { useState } from 'react'
import './App.css'

type InspectorTab = 'messages' | 'summary' | 'memory'

function App() {
  const [activeTab, setActiveTab] = useState<InspectorTab>('messages')
  const [thinking, setThinking] = useState(false)
  const [message, setMessage] = useState('')

  return (
    <div className="aeris-app">

      {/* LEFT SIDEBAR */}
      <aside className="sidebar">

        <div className="brand">
          <div className="brand-icon">A</div>
          <div>
            <h1>AERIS</h1>
            <span>Developer Console</span>
          </div>
        </div>

        <button className="new-chat-button">
          <span>＋</span> New conversation
        </button>

        <div className="sidebar-section">
          <div className="section-label">WORKSPACE</div>

          <div className="empty-history">
            <span className="empty-icon">◷</span>
            <p>No conversations loaded</p>
            <small>Connect to the AERIS API to view history.</small>
          </div>
        </div>

        <div className="sidebar-footer">
          <div className="connection-indicator">
            <span className="status-dot offline" />
            Backend connection pending
          </div>
          <div className="version-label">AERIS UI · v0.1.0</div>
        </div>

      </aside>


      {/* CENTRAL WORKSPACE */}
      <main className="workspace">

        {/* TOP BAR */}
        <header className="workspace-header">

          <div className="breadcrumb">
            <span>Workspace</span>
            <span className="breadcrumb-divider">/</span>
            <strong>New conversation</strong>
          </div>

          <div className="header-actions">
            <span className="mode-badge">DEVELOPER MODE</span>
          </div>

        </header>


        {/* GENERATION CONTROLS */}
        <section className="control-panel">

          <div className="control-group">
            <label>MODEL</label>
            <select defaultValue="qwen3.5:4b-q8_0">
              <option value="qwen3.5:4b-q8_0">
                qwen3.5:4b-q8_0
              </option>
            </select>
          </div>

          <div className="control-group">
            <label>ASSISTANT PROFILE</label>
            <select defaultValue="">
              <option value="">No profile selected</option>
            </select>
          </div>

          <div className="control-group thinking-control">
            <label>THINKING</label>

            <button
              className={`toggle ${thinking ? 'enabled' : ''}`}
              onClick={() => setThinking(!thinking)}
              type="button"
            >
              <span />
              {thinking ? 'ON' : 'OFF'}
            </button>
          </div>

          <div className="control-group">
            <label>STREAMING</label>
            <div className="setting-value">
              <span className="status-dot online" />
              ON
            </div>
          </div>

        </section>


        {/* CHAT AREA */}
        <section className="chat-area">

          <div className="welcome-state">
            <div className="welcome-symbol">A</div>

            <h2>Welcome to AERIS</h2>

            <p>
              Your local AI workspace.
              <br />
              Start a conversation to begin testing.
            </p>

            <div className="welcome-info">
              <div>
                <span>MODEL</span>
                <strong>qwen3.5:4b-q8_0</strong>
              </div>

              <div>
                <span>THINKING</span>
                <strong>{thinking ? 'Enabled' : 'Disabled'}</strong>
              </div>

              <div>
                <span>STREAMING</span>
                <strong>Enabled</strong>
              </div>
            </div>
          </div>

        </section>


        {/* COMPOSER */}
        <footer className="composer-area">

          <div className="composer">

            <textarea
              value={message}
              onChange={(event) => setMessage(event.target.value)}
              placeholder="Message AERIS..."
              rows={3}
            />

            <div className="composer-bottom">

              <div className="composer-settings">
                <span>Keep alive: 5m</span>
                <span>Options: Default</span>
              </div>

              <button
                className="send-button"
                type="button"
                disabled={!message.trim()}
                title="Backend connection will be added next"
              >
                ↑
              </button>

            </div>

          </div>

          <div className="composer-note">
            Generation is not connected yet. API integration comes next.
          </div>

        </footer>

      </main>


      {/* RIGHT INSPECTOR */}
      <aside className="inspector">

        <div className="inspector-header">
          <h2>Inspector</h2>
          <span className="inspector-indicator">DEV</span>
        </div>


        {/* INSPECTOR TABS */}
        <div className="inspector-tabs">

          <button
            className={activeTab === 'messages' ? 'active' : ''}
            onClick={() => setActiveTab('messages')}
          >
            Messages
          </button>

          <button
            className={activeTab === 'summary' ? 'active' : ''}
            onClick={() => setActiveTab('summary')}
          >
            Summary
          </button>

          <button
            className={activeTab === 'memory' ? 'active' : ''}
            onClick={() => setActiveTab('memory')}
          >
            Memory
          </button>

        </div>


        {/* INSPECTOR CONTENT */}
        <div className="inspector-content">

          {activeTab === 'messages' && (
            <div className="inspector-empty">
              <span>▤</span>
              <h3>Message history</h3>
              <p>
                Messages and metadata will appear here after loading a conversation.
              </p>
            </div>
          )}

          {activeTab === 'summary' && (
            <div className="inspector-empty">
              <span>◫</span>
              <h3>Conversation summary</h3>
              <p>
                Active summary, checkpoint and consolidation metadata will appear here.
              </p>
            </div>
          )}

          {activeTab === 'memory' && (
            <div className="inspector-empty">
              <span>◈</span>
              <h3>Memory inspector</h3>
              <p>
                Stored memories and retrieved memories will be displayed separately here.
              </p>
            </div>
          )}

        </div>


        {/* DIAGNOSTICS */}
        <div className="diagnostics">

          <div className="diagnostics-heading">
            <span>DIAGNOSTICS</span>
            <span className="status-dot offline" />
          </div>

          <div className="diagnostic-row">
            <span>Context length</span>
            <strong>—</strong>
          </div>

          <div className="diagnostic-row">
            <span>Prompt tokens</span>
            <strong>—</strong>
          </div>

          <div className="diagnostic-row">
            <span>Output tokens</span>
            <strong>—</strong>
          </div>

          <div className="diagnostic-row">
            <span>Generation time</span>
            <strong>—</strong>
          </div>

          <div className="diagnostic-row">
            <span>Finish reason</span>
            <strong>—</strong>
          </div>

        </div>

      </aside>

    </div>
  )
}

export default App