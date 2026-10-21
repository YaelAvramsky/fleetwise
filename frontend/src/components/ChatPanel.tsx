import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from 'react'
import type { MessageResponse } from '../api/types'
import { he } from '../strings.he'
import { visibleMessages, type VisibleMessage } from '../viewModel'

const MAX_MESSAGE_LENGTH = 4000

const AUTHOR_LABELS: Record<VisibleMessage['role'], string> = {
  user: he.chat.youLabel,
  assistant: he.chat.botLabel,
  rep: he.chat.repLabel,
}

interface ChatPanelProps {
  messages: MessageResponse[]
  busy: boolean
  sending: boolean
  pendingText: string | null
  notice: string | null
  onSend: (text: string) => void
}

export function ChatPanel({ messages, busy, sending, pendingText, notice, onSend }: ChatPanelProps) {
  const [draft, setDraft] = useState('')
  const listRef = useRef<HTMLOListElement>(null)
  const shown = visibleMessages(messages)
  const disabled = busy || sending

  useEffect(() => {
    const list = listRef.current
    if (list) list.scrollTop = list.scrollHeight
  }, [shown.length, pendingText])

  function submit() {
    const text = draft.trim()
    if (!text || disabled) return
    onSend(text)
    setDraft('')
  }

  function handleSubmit(event: FormEvent) {
    event.preventDefault()
    submit()
  }

  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault()
      submit()
    }
  }

  return (
    <section className="panel chat-panel" aria-labelledby="chat-title">
      <h2 id="chat-title">{he.chat.title}</h2>
      {/* Focusable so keyboard users can scroll the history (NFR-01). */}
      <ol
        className="chat-log"
        ref={listRef}
        aria-live="polite"
        aria-label={he.chat.logLabel}
        tabIndex={0}
      >
        <li className="chat-message chat-assistant chat-intro">
          <span className="chat-author">{he.chat.botLabel}</span>
          <p>{he.chat.intro}</p>
        </li>
        {shown.map((message) => (
          <li key={message.id} className={`chat-message chat-${message.role}`}>
            <span className="chat-author">
              {AUTHOR_LABELS[message.role]}
              {message.afterRepAnswer && (
                <span className="badge badge-info">{he.chat.afterRepAnswer}</span>
              )}
            </span>
            <p>{message.text}</p>
          </li>
        ))}
        {pendingText !== null && (
          <li className="chat-message chat-user chat-pending">
            <span className="chat-author">{he.chat.youLabel}</span>
            <p>{pendingText}</p>
          </li>
        )}
      </ol>

      {(busy || sending) && (
        <p className="chat-status" role="status">
          {he.chat.busy}
        </p>
      )}
      {notice && (
        <p className="notice notice-warning" role="alert">
          {notice}
        </p>
      )}

      <form className="chat-form" onSubmit={handleSubmit}>
        <label htmlFor="chat-input" className="visually-hidden">
          {he.chat.inputLabel}
        </label>
        <textarea
          id="chat-input"
          value={draft}
          maxLength={MAX_MESSAGE_LENGTH}
          rows={2}
          placeholder={he.chat.inputPlaceholder}
          disabled={disabled}
          onChange={(event) => setDraft(event.target.value)}
          onKeyDown={handleKeyDown}
        />
        <button type="submit" disabled={disabled || draft.trim() === ''}>
          {sending ? he.chat.sending : he.chat.send}
        </button>
      </form>
      <p className="privacy-notice">{he.privacyNotice}</p>
    </section>
  )
}
