import { useCallback, useEffect, useState } from 'react'
import { ApiError, repApi } from '../api/client'
import type { Group, Occupation, RepAnswerRequest, RepQuestionDetail, VehicleKey } from '../api/types'
import { formatDateTime, formatShekel } from '../format'
import { he, rep, REP_KIND_LABELS } from '../strings.he'
import { AnswerForm } from './AnswerForm'
import { vehicleKeyText } from '../viewModel'
import { QuestionContext } from './QuestionContext'

interface RepQuestionPanelProps {
  token: string
  questionId: string
  groups: Group[]
  occupations: Occupation[]
  onAnswered: () => void
  onUnauthorized: () => void
}

function AnsweredSummary({ question }: { question: RepQuestionDetail }) {
  const answer = (question.answer ?? {}) as Record<string, unknown>
  const rows: [string, string][] = []
  if (question.kind === 'participation_amount' && answer.amount != null) {
    rows.push([rep.answered.amount, formatShekel(Number(answer.amount))])
  }
  if (question.kind === 'vehicle_identification' && answer.modelCode != null) {
    rows.push([rep.answered.vehicle, vehicleKeyText(answer as unknown as VehicleKey)])
  }
  if (question.kind === 'profile_consistency') {
    if (answer.group != null) rows.push([rep.answered.group, String(answer.group)])
    if (answer.occupation != null) rows.push([rep.answered.occupation, String(answer.occupation)])
  }
  if (question.answerNote) rows.push([rep.answered.note, question.answerNote])

  return (
    <section className="notice notice-ok answered-summary" aria-labelledby="answered-title">
      <h3 id="answered-title">{rep.answered.title}</h3>
      {question.answeredAt && <p className="cell-note">{rep.answeredAt(formatDateTime(question.answeredAt))}</p>}
      <dl className="profile-values">
        {rows.map(([label, value]) => (
          <div key={label} className="profile-row">
            <dt>{label}</dt>
            <dd>
              <bdi>{value}</bdi>
            </dd>
          </div>
        ))}
      </dl>
      <p>{rep.answered.sentToEmployee}</p>
    </section>
  )
}

export function RepQuestionPanel({
  token,
  questionId,
  groups,
  occupations,
  onAnswered,
  onUnauthorized,
}: RepQuestionPanelProps) {
  const [question, setQuestion] = useState<RepQuestionDetail | null>(null)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  const load = useCallback(async () => {
    try {
      setQuestion(await repApi.getQuestion(token, questionId))
      setLoadError(null)
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        onUnauthorized()
        return
      }
      setLoadError(err instanceof ApiError && err.status === 404 ? rep.detailNotFound : rep.loadFailed)
    }
  }, [token, questionId, onUnauthorized])

  useEffect(() => {
    setQuestion(null)
    setNotice(null)
    void load()
  }, [load])

  async function submit(body: RepAnswerRequest) {
    try {
      setQuestion(await repApi.answerQuestion(token, questionId, body))
      onAnswered()
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        onUnauthorized()
        return
      }
      if (err instanceof ApiError && err.status === 409) {
        setNotice(rep.answer.alreadyAnswered)
        onAnswered()
        await load()
        return
      }
      throw err
    }
  }

  if (loadError) {
    return (
      <p className="notice notice-warning" role="alert">
        {loadError}
      </p>
    )
  }
  if (!question) return <p role="status">{he.loading}</p>

  const context = (question.context ?? {}) as Record<string, unknown>
  const kindLabel = REP_KIND_LABELS[question.kind as keyof typeof REP_KIND_LABELS] ?? question.kind

  return (
    <article className="question-detail" aria-labelledby="question-title">
      <header className="question-header">
        <span className="badge badge-info">{kindLabel}</span>
        <h2 id="question-title">{question.questionText}</h2>
        <p className="cell-note">{rep.createdAt(formatDateTime(question.createdAt))}</p>
      </header>
      {notice && (
        <p className="notice notice-warning" role="alert">
          {notice}
        </p>
      )}
      <QuestionContext
        context={context}
        repContact={(question.repContact ?? null) as Record<string, unknown> | null}
      />
      {question.status === 'open' ? (
        <AnswerForm
          key={question.id}
          kind={question.kind as keyof typeof REP_KIND_LABELS}
          context={context}
          groups={groups}
          occupations={occupations}
          onSubmit={submit}
        />
      ) : (
        <AnsweredSummary question={question} />
      )}
    </article>
  )
}
