import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { api } from '../api/client'
import type { Group, Occupation, RepQuestionStatus } from '../api/types'
import { QuestionList } from '../components/QuestionList'
import { RepQuestionPanel } from '../components/RepQuestionPanel'
import { rep } from '../strings.he'

export const REP_TOKEN_KEY = 'fleetwise.repToken'
const QUESTION_PARAM = 'q'

// The token lives for the browser tab only (sessionStorage), never in the URL.
// Storage can be unavailable (private mode, blocked site data) - then the rep
// simply re-enters it.
function readToken(): string | null {
  try {
    return window.sessionStorage.getItem(REP_TOKEN_KEY)
  } catch {
    return null
  }
}

function writeToken(token: string | null) {
  try {
    if (token === null) window.sessionStorage.removeItem(REP_TOKEN_KEY)
    else window.sessionStorage.setItem(REP_TOKEN_KEY, token)
  } catch {
    // Not persisted; the in-memory token still works for this page view.
  }
}

// UIR-04: the selected question survives a refresh through the URL.
function readQuestionId(): string | null {
  return new URLSearchParams(window.location.search).get(QUESTION_PARAM)
}

function writeQuestionId(id: string | null) {
  const url = new URL(window.location.href)
  if (id === null) url.searchParams.delete(QUESTION_PARAM)
  else url.searchParams.set(QUESTION_PARAM, id)
  window.history.replaceState(null, '', url)
}

function TokenPrompt({ invalid, onSubmit }: { invalid: boolean; onSubmit: (token: string) => void }) {
  const [value, setValue] = useState('')
  const [empty, setEmpty] = useState(false)

  function handleSubmit(event: FormEvent) {
    event.preventDefault()
    const token = value.trim()
    if (!token) {
      setEmpty(true)
      return
    }
    onSubmit(token)
  }

  return (
    <section className="panel token-prompt" aria-labelledby="token-title">
      <h2 id="token-title">{rep.token.title}</h2>
      {invalid && (
        <p className="notice notice-warning" role="alert">
          {rep.token.invalid}
        </p>
      )}
      <form onSubmit={handleSubmit} noValidate>
        <label>
          {rep.token.label}
          <input
            type="password"
            autoComplete="off"
            dir="ltr"
            value={value}
            onChange={(event) => setValue(event.target.value)}
          />
        </label>
        {empty && (
          <p className="field-error" role="alert">
            {rep.token.required}
          </p>
        )}
        <div className="form-actions">
          <button type="submit">{rep.token.submit}</button>
        </div>
      </form>
    </section>
  )
}

export function RepDashboardPage() {
  const [token, setToken] = useState<string | null>(readToken)
  const [tokenInvalid, setTokenInvalid] = useState(false)
  const [status, setStatus] = useState<RepQuestionStatus>('open')
  const [selectedId, setSelectedId] = useState<string | null>(readQuestionId)
  const [refreshSignal, setRefreshSignal] = useState(0)
  const [groups, setGroups] = useState<Group[]>([])
  const [occupations, setOccupations] = useState<Occupation[]>([])

  useEffect(() => {
    api.listGroups().then(setGroups).catch(() => undefined)
    api.listOccupations().then(setOccupations).catch(() => undefined)
  }, [])

  const signIn = (value: string) => {
    writeToken(value)
    setTokenInvalid(false)
    setToken(value)
  }

  // SEC-03: a 401 anywhere means the stored token is wrong - drop it and ask again.
  const handleUnauthorized = useCallback(() => {
    writeToken(null)
    setToken(null)
    setTokenInvalid(true)
  }, [])

  const signOut = () => {
    writeToken(null)
    setToken(null)
    setTokenInvalid(false)
  }

  const select = (id: string) => {
    writeQuestionId(id)
    setSelectedId(id)
  }

  const handleAnswered = useCallback(() => setRefreshSignal((n) => n + 1), [])

  return (
    <div className="app-shell rep-shell">
      <header className="app-header">
        <div>
          <h1>{rep.title}</h1>
          <p className="subtitle">{rep.subtitle}</p>
        </div>
        {token && (
          <button type="button" className="button-secondary" onClick={signOut}>
            {rep.signOut}
          </button>
        )}
      </header>

      {!token ? (
        <TokenPrompt invalid={tokenInvalid} onSubmit={signIn} />
      ) : (
        <main className="layout rep-layout">
          <section className="panel" aria-labelledby="questions-title">
            <div className="panel-header">
              <h2 id="questions-title">{rep.listTitle}</h2>
              <button type="button" className="button-secondary" onClick={handleAnswered}>
                {rep.refresh}
              </button>
            </div>
            <div className="tabs" role="group" aria-label={rep.listTitle}>
              {(['open', 'answered'] as const).map((tab) => (
                <button
                  key={tab}
                  type="button"
                  className={tab === status ? 'tab tab-active' : 'tab button-secondary'}
                  aria-pressed={tab === status}
                  onClick={() => setStatus(tab)}
                >
                  {rep.tabs[tab]}
                </button>
              ))}
            </div>
            <QuestionList
              token={token}
              status={status}
              selectedId={selectedId}
              refreshSignal={refreshSignal}
              onSelect={select}
              onUnauthorized={handleUnauthorized}
            />
          </section>
          <section className="panel" aria-live="polite">
            {selectedId ? (
              <RepQuestionPanel
                key={selectedId}
                token={token}
                questionId={selectedId}
                groups={groups}
                occupations={occupations}
                onAnswered={handleAnswered}
                onUnauthorized={handleUnauthorized}
              />
            ) : (
              <p className="muted">{rep.selectPrompt}</p>
            )}
          </section>
        </main>
      )}
    </div>
  )
}
