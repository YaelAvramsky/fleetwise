import { useCallback, useEffect, useRef, useState } from 'react'
import { api, ApiError } from '../api/client'
import type {
  AlternativeChoiceInput,
  CatalogueCar,
  ConversationResponse,
  CurrentSituationInput,
  Occupation,
  ProfileInput,
} from '../api/types'
import { AlternativePicker } from '../components/AlternativePicker'
import { ChatPanel } from '../components/ChatPanel'
import { ComparisonTable } from '../components/ComparisonTable'
import { CurrentCarPicker } from '../components/CurrentCarPicker'
import { ProfileCard } from '../components/ProfileCard'
import { RepContactField } from '../components/RepContactField'
import { he } from '../strings.he'
import { hasOpenIdentifyingQuestion, isStale, POLL_INTERVAL_MS, shouldPoll } from '../viewModel'

const CONVERSATION_PARAM = 'c'

function readConversationId(): string | null {
  return new URLSearchParams(window.location.search).get(CONVERSATION_PARAM)
}

function writeConversationId(id: string) {
  const url = new URL(window.location.href)
  url.searchParams.set(CONVERSATION_PARAM, id)
  window.history.replaceState(null, '', url)
}

function errorMessage(err: unknown): string {
  return err instanceof ApiError ? err.message : he.loadFailed
}

export function EmployeeChatPage() {
  const [conversation, setConversation] = useState<ConversationResponse | null>(null)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)
  const [chatNotice, setChatNotice] = useState<string | null>(null)
  const [sending, setSending] = useState(false)
  const [pendingText, setPendingText] = useState<string | null>(null)
  const [repContactSaved, setRepContactSaved] = useState(false)
  const [catalogue, setCatalogue] = useState<CatalogueCar[]>([])
  const [occupations, setOccupations] = useState<Occupation[]>([])
  const started = useRef(false)

  const accept = useCallback((next: ConversationResponse) => {
    setConversation((prev) => (isStale(next, prev) ? prev : next))
  }, [])

  const start = useCallback(async () => {
    setLoadError(null)
    const existing = readConversationId()
    try {
      if (existing) {
        accept(await api.getConversation(existing))
      } else {
        const created = await api.createConversation()
        writeConversationId(created.id)
        accept(created)
      }
    } catch (err) {
      setLoadError(
        err instanceof ApiError && err.code === 'CONVERSATION_NOT_FOUND'
          ? he.conversationNotFound
          : errorMessage(err),
      )
    }
  }, [accept])

  useEffect(() => {
    if (started.current) return
    started.current = true
    void start()
    api.listCatalogue().then(setCatalogue).catch(() => undefined)
    api.listOccupations().then(setOccupations).catch(() => undefined)
  }, [start])

  const conversationId = conversation?.id ?? null
  const polling = shouldPoll(conversation)

  useEffect(() => {
    if (!conversationId || !polling) return
    const timer = window.setInterval(() => {
      api.getConversation(conversationId).then(accept).catch(() => undefined)
    }, POLL_INTERVAL_MS)
    return () => window.clearInterval(timer)
  }, [conversationId, polling, accept])

  async function startNewConversation() {
    setConversation(null)
    setActionError(null)
    setChatNotice(null)
    setRepContactSaved(false)
    try {
      const created = await api.createConversation()
      writeConversationId(created.id)
      setLoadError(null)
      setConversation(created)
    } catch (err) {
      setLoadError(errorMessage(err))
    }
  }

  async function sendMessage(text: string) {
    if (!conversationId) return
    setSending(true)
    setPendingText(text)
    setChatNotice(null)
    setRepContactSaved(false)
    try {
      accept(await api.postMessage(conversationId, text))
    } catch (err) {
      if (err instanceof ApiError && err.code === 'CONVERSATION_BUSY') {
        setChatNotice(he.chat.busyConflict)
      } else {
        setChatNotice(errorMessage(err))
      }
      api.getConversation(conversationId).then(accept).catch(() => undefined)
    } finally {
      setSending(false)
      setPendingText(null)
    }
  }

  async function mutate(run: (id: string) => Promise<ConversationResponse>) {
    if (!conversationId) return
    setActionError(null)
    try {
      accept(await run(conversationId))
    } catch (err) {
      setActionError(errorMessage(err))
      if (err instanceof ApiError && err.code === 'STATE_VERSION_CONFLICT') {
        api.getConversation(conversationId).then(accept).catch(() => undefined)
      }
      throw err
    }
  }

  const saveProfile = (profile: ProfileInput) => mutate((id) => api.patchProfile(id, { profile }))
  const saveCurrent = (current: CurrentSituationInput) =>
    mutate((id) => api.patchProfile(id, { current }))
  const runCompare = (alternatives: AlternativeChoiceInput[]) =>
    mutate((id) => api.compare(id, alternatives))

  async function saveRepContact(employeeNumber: string) {
    if (!conversationId) return
    await api.setRepContact(conversationId, employeeNumber)
    const refreshed = await api.getConversation(conversationId)
    accept(refreshed)
    // When the waiting question went out, the advisor says so in the chat.
    setRepContactSaved(!hasOpenIdentifyingQuestion(refreshed))
  }

  const header = (
    <header className="app-header">
      <div>
        <h1>{he.appTitle}</h1>
        <p className="subtitle">{he.appSubtitle}</p>
      </div>
      <button type="button" className="button-secondary" onClick={() => void startNewConversation()}>
        {he.newConversation}
      </button>
    </header>
  )

  if (!conversation) {
    return (
      <div className="app-shell">
        {header}
        {loadError ? (
          <div className="notice notice-warning" role="alert">
            <p>{loadError}</p>
            <button type="button" onClick={() => void start()}>
              {he.retry}
            </button>
          </div>
        ) : (
          <p role="status">{he.loading}</p>
        )}
      </div>
    )
  }

  const locked = conversation.busy || sending
  const blockingQuestions = conversation.openQuestions.filter((q) => q.kind !== 'free_text')
  const current = conversation.current
  const currentCarId = current?.kind === 'catalogue_car' ? current.carId : null

  return (
    <div className="app-shell">
      {header}
      {conversation.status === 'waiting_for_rep' && (
        <p className="notice notice-info" role="status">
          {he.waitingForRep(Math.max(blockingQuestions.length, 1))}
        </p>
      )}
      <main className="layout">
        <ChatPanel
          messages={conversation.messages ?? []}
          busy={conversation.busy}
          sending={sending}
          pendingText={pendingText}
          notice={chatNotice}
          onSend={(text) => void sendMessage(text)}
        />
        <div className="workspace">
          {actionError && (
            <p className="notice notice-warning" role="alert">
              {actionError}
            </p>
          )}
          {conversation.repContactRequired && <RepContactField onSave={saveRepContact} />}
          {repContactSaved && !conversation.repContactRequired && (
            <p className="notice notice-ok" role="status">
              {he.repContact.saved}
            </p>
          )}
          <ComparisonTable conversation={conversation} />
          <AlternativePicker
            group={conversation.profile.group ?? null}
            familyTrackEligible={conversation.familyTrackEligible}
            currentCarId={currentCarId}
            alternatives={conversation.alternatives}
            disabled={locked}
            onCompare={runCompare}
          />
          <div className="data-columns">
            <ProfileCard
              profile={conversation.profile}
              consistency={conversation.profileConsistency}
              occupations={occupations}
              disabled={locked}
              onSave={saveProfile}
            />
            <CurrentCarPicker
              current={current}
              todayLabel={conversation.today?.facts.label ?? null}
              catalogue={catalogue}
              disabled={locked}
              onSave={saveCurrent}
            />
          </div>
        </div>
      </main>
    </div>
  )
}
