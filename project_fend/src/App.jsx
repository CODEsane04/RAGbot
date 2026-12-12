import { useEffect, useRef, useState } from 'react'
import './App.css'

const API_BASE = import.meta.env.VITE_API_BASE_URL || '/api'

export default function App() {
  const [url, setUrl] = useState('')
  const [status, setStatus] = useState('idle') // 'idle' | 'indexing' | 'ready'
  const [videoId, setVideoId] = useState(null)
  const [indexError, setIndexError] = useState(null)

  const [question, setQuestion] = useState('')
  const [asking, setAsking] = useState(false)
  const [messages, setMessages] = useState([])

  const messagesEndRef = useRef(null)

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, asking])

  async function handleIndex(e) {
    e.preventDefault()
    const trimmed = url.trim()
    if (!trimmed || status === 'indexing') return

    setIndexError(null)
    setStatus('indexing')

    try {
      const res = await fetch(`${API_BASE}/send_url`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ url: trimmed }),
      })

      const data = await res.json().catch(() => ({}))
      if (!res.ok) {
        throw new Error(data.detail || 'Failed to index this video')
      }

      setVideoId(data.video_id || null)
      setMessages([])
      setStatus('ready')
    } catch (err) {
      setIndexError(err.message || 'Unable to reach indexing service')
      setStatus('idle')
    }
  }

  async function handleAsk(e) {
    e.preventDefault()
    const trimmed = question.trim()
    if (!trimmed || asking || status !== 'ready') return

    const userMsg = { id: `${Date.now()}-u`, role: 'user', text: trimmed }
    setMessages((prev) => [...prev, userMsg])
    setQuestion('')
    setAsking(true)

    try {
      const res = await fetch(`${API_BASE}/ask_ques`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ query: trimmed }),
      })

      const data = await res.json().catch(() => ({}))
      if (!res.ok) {
        throw new Error(data.detail || 'Failed to get a response')
      }

      const assistantMsg = {
        id: `${Date.now()}-a`,
        role: 'assistant',
        text: data.response || 'No response returned.',
      }
      setMessages((prev) => [...prev, assistantMsg])
    } catch (err) {
      const errorMsg = {
        id: `${Date.now()}-e`,
        role: 'error',
        text: err.message || 'Request failed',
      }
      setMessages((prev) => [...prev, errorMsg])
    } finally {
      setAsking(false)
    }
  }

  function handleReset() {
    setStatus('idle')
    setUrl('')
    setVideoId(null)
    setIndexError(null)
    setQuestion('')
    setMessages([])
    setAsking(false)
  }

  const isIndexing = status === 'indexing'

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand">
          <span className="brand-dot" aria-hidden="true" />
          <span className="brand-name">yt·rag</span>
        </div>

        {status === 'ready' && (
          <div className="topbar-meta">
            {videoId && (
              <span className="video-pill" title={`Indexed video: ${videoId}`}>
                <span className="video-pill-dot" aria-hidden="true" />
                {videoId}
              </span>
            )}
            <button type="button" className="reset-btn" onClick={handleReset}>
              New video
            </button>
          </div>
        )}
      </header>

      {status !== 'ready' ? (
        <main className="landing-stage">
          <section className="landing-card">
            <div>
              <div className="landing-eyebrow">Hybrid RAG · Cross-Encoder</div>
              <h1 className="landing-title">Ask any YouTube video.</h1>
              <p className="landing-subtitle">
                Paste a video URL below to index its transcript into hybrid dense + sparse vectors.
              </p>
            </div>

            <form className={`input-bar ${isIndexing ? 'is-disabled' : ''}`} onSubmit={handleIndex}>
              <input
                type="url"
                className="matte-input"
                placeholder="https://www.youtube.com/watch?v=..."
                value={url}
                onChange={(e) => setUrl(e.target.value)}
                disabled={isIndexing}
                required
                aria-label="YouTube video URL"
              />
              <button
                type="submit"
                className="primary-btn"
                disabled={isIndexing || !url.trim()}
              >
                Index this
              </button>
            </form>

            {isIndexing && (
              <div className="static-loader" role="status" aria-live="polite">
                <div className="static-loader-row">
                  <span className="static-loader-dot" aria-hidden="true" />
                  <span className="static-loader-text">
                    Indexing transcript &amp; building hybrid vectors...
                  </span>
                </div>
                <div className="static-loader-track" aria-hidden="true">
                  <div className="static-loader-fill" />
                </div>
                <div className="static-loader-sub">
                  Fetching transcript, chunking, and storing embeddings in Qdrant.
                </div>
              </div>
            )}

            {indexError && (
              <div className="error-banner" role="alert">
                {indexError}
              </div>
            )}
          </section>
        </main>
      ) : (
        <main className="chat-workspace">
          <div className="messages-scroll">
            {messages.length === 0 && !asking ? (
              <div className="empty-chat">
                <p className="empty-chat-title">Video indexed and ready.</p>
                <p className="empty-chat-sub">
                  Ask a single question or keep asking as many follow-ups as you want below.
                </p>
              </div>
            ) : (
              messages.map((msg) => (
                <div key={msg.id} className={`msg-row ${msg.role}`}>
                  <span className="msg-label">
                    {msg.role === 'user' ? 'You' : msg.role === 'error' ? 'Error' : 'YT·RAG'}
                  </span>
                  <div className="msg-bubble">{msg.text}</div>
                </div>
              ))
            )}

            {asking && (
              <div className="chat-pending" role="status" aria-live="polite">
                <span className="static-loader-dot" aria-hidden="true" />
                <span>Retrieving &amp; reranking context...</span>
              </div>
            )}

            <div ref={messagesEndRef} />
          </div>

          <form className="chat-composer" onSubmit={handleAsk}>
            <div className={`input-bar ${asking ? 'is-disabled' : ''}`}>
              <input
                type="text"
                className="matte-input"
                placeholder="Ask a question about this video..."
                value={question}
                onChange={(e) => setQuestion(e.target.value)}
                disabled={asking}
                autoFocus
                aria-label="Ask a question"
              />
              <button
                type="submit"
                className="primary-btn"
                disabled={asking || !question.trim()}
              >
                Ask
              </button>
            </div>
            <div className="composer-hint">
              Press Enter to ask · Answers are grounded strictly in the indexed transcript
            </div>
          </form>
        </main>
      )}
    </div>
  )
}
