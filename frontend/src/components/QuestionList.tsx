import { useCallback, useEffect, useState } from 'react'
import { ApiError, repApi } from '../api/client'
import type { RepQuestionStatus, RepQuestionSummary } from '../api/types'
import { formatDateTime } from '../format'
import { rep, REP_KIND_LABELS } from '../strings.he'

export const REP_POLL_INTERVAL_MS = 5000

interface QuestionListProps {
  token: string
  status: RepQuestionStatus
  selectedId: string | null
  // Bumped by the page after an answer, so the list reloads immediately.
  refreshSignal: number
  onSelect: (id: string) => void
  onUnauthorized: () => void
}

// UIR-01: open questions oldest first (the longest-waiting employee on top);
// answered ones most recently answered first.
function ordered(questions: RepQuestionSummary[], status: RepQuestionStatus): RepQuestionSummary[] {
  const by = (q: RepQuestionSummary) =>
    status === 'open' ? q.createdAt : (q.answeredAt ?? q.createdAt)
  const sorted = [...questions].sort((a, b) => by(a).localeCompare(by(b)))
  return status === 'open' ? sorted : sorted.reverse()
}

export function QuestionList({
  token,
  status,
  selectedId,
  refreshSignal,
  onSelect,
  onUnauthorized,
}: QuestionListProps) {
  const [questions, setQuestions] = useState<RepQuestionSummary[] | null>(null)
  const [failed, setFailed] = useState(false)

  const load = useCallback(async () => {
    try {
      const list = await repApi.listQuestions(token, status)
      setQuestions(ordered(list.filter((q) => q.status === status), status))
      setFailed(false)
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        onUnauthorized()
        return
      }
      setFailed(true)
    }
  }, [token, status, onUnauthorized])

  useEffect(() => {
    void load()
    const timer = window.setInterval(() => void load(), REP_POLL_INTERVAL_MS)
    return () => window.clearInterval(timer)
  }, [load, refreshSignal])

  return (
    <div className="question-list">
      {failed && (
        <p className="notice notice-warning" role="alert">
          {rep.loadFailed}
        </p>
      )}
      {questions !== null && questions.length === 0 && (
        <p className="muted">{status === 'open' ? rep.emptyOpen : rep.emptyAnswered}</p>
      )}
      {questions !== null && questions.length > 0 && (
        <ol className="question-items">
          {questions.map((q) => (
            <li key={q.id}>
              <button
                type="button"
                className={`question-item${q.id === selectedId ? ' question-item-selected' : ''}`}
                aria-current={q.id === selectedId ? 'true' : undefined}
                onClick={() => onSelect(q.id)}
              >
                <span className="badge badge-info">{REP_KIND_LABELS[q.kind as keyof typeof REP_KIND_LABELS] ?? q.kind}</span>
                <span className="question-text">{q.questionText}</span>
                <span className="cell-note">
                  {status === 'answered' && q.answeredAt
                    ? rep.answeredAt(formatDateTime(q.answeredAt))
                    : rep.createdAt(formatDateTime(q.createdAt))}
                </span>
              </button>
            </li>
          ))}
        </ol>
      )}
    </div>
  )
}
