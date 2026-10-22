import { useState, type FormEvent } from 'react'
import { ApiError } from '../api/client'
import type {
  Group,
  Occupation,
  RepAnswerRequest,
  RepQuestionKind,
  VehicleKey,
  VehicleRow,
} from '../api/types'
import { rep } from '../strings.he'
import { VehicleKeyPicker } from './VehicleKeyPicker'

// UIR-02's bound on a rep-entered participation amount (mirrors the backend's
// 422); the server stays the authority, this only blocks an obvious typo early.
const MAX_AMOUNT = 99999
const AMOUNT_PATTERN = /^\d+(\.\d{1,2})?$/

interface AnswerFormProps {
  kind: RepQuestionKind
  context: Record<string, unknown>
  groups: Group[]
  occupations: Occupation[]
  // Rejects with an ApiError the form shows next to the answer field (422).
  onSubmit: (body: RepAnswerRequest) => Promise<void>
}

function asString(value: unknown): string | null {
  return typeof value === 'string' && value !== '' ? value : null
}

function asRows(value: unknown): VehicleRow[] {
  return Array.isArray(value) ? (value as VehicleRow[]) : []
}

function validAmount(text: string): boolean {
  return AMOUNT_PATTERN.test(text) && Number(text) <= MAX_AMOUNT
}

export function AnswerForm({ kind, context, groups, occupations, onSubmit }: AnswerFormProps) {
  const [amount, setAmount] = useState('')
  const [vehicle, setVehicle] = useState<VehicleKey | null>(null)
  const [group, setGroup] = useState('')
  const [occupation, setOccupation] = useState('')
  const [freeText, setFreeText] = useState('')
  const [note, setNote] = useState('')
  const [touched, setTouched] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [serverError, setServerError] = useState<string | null>(null)
  const statedOccupationInTable = occupations.some((o) => o.name === context.statedOccupation)

  function clientError(): string | null {
    switch (kind) {
      case 'participation_amount':
        return validAmount(amount.trim()) ? null : rep.answer.amountInvalid
      case 'vehicle_identification':
        return vehicle ? null : rep.answer.vehicleRequired
      case 'profile_consistency':
        if (!group) return rep.answer.groupRequired
        // BR-13: an occupation outside the table can only be settled by a table one.
        return occupation || statedOccupationInTable ? null : rep.answer.occupationRequired
      case 'free_text':
        return freeText.trim() ? null : rep.answer.freeTextRequired
    }
  }

  function buildBody(): RepAnswerRequest {
    const optionalNote = note.trim() || null
    switch (kind) {
      case 'participation_amount':
        return { kind, answer: { amount: amount.trim() }, note: optionalNote }
      case 'vehicle_identification':
        return { kind, answer: { ...vehicle }, note: optionalNote }
      case 'profile_consistency':
        return { kind, answer: { group, occupation: occupation || null }, note: optionalNote }
      case 'free_text':
        return { kind, answer: {}, note: freeText.trim() }
    }
  }

  const error = clientError()

  async function handleSubmit(event: FormEvent) {
    event.preventDefault()
    setTouched(true)
    if (error) return
    setSubmitting(true)
    setServerError(null)
    try {
      await onSubmit(buildBody())
    } catch (err) {
      setServerError(err instanceof ApiError ? err.message : rep.answer.failed)
    } finally {
      setSubmitting(false)
    }
  }

  const fieldError = (touched ? error : null) ?? serverError

  return (
    <form className="answer-form" onSubmit={handleSubmit} noValidate aria-labelledby="answer-title">
      <h3 id="answer-title">{rep.answer.title}</h3>

      {kind === 'participation_amount' && (
        <label>
          {rep.answer.amount}
          <input
            type="text"
            inputMode="decimal"
            dir="ltr"
            value={amount}
            disabled={submitting}
            aria-invalid={fieldError !== null}
            aria-describedby={fieldError ? 'answer-error' : undefined}
            onChange={(event) => setAmount(event.target.value)}
          />
        </label>
      )}

      {kind === 'vehicle_identification' && (
        <VehicleKeyPicker
          candidates={asRows(context.candidates)}
          candidateCount={typeof context.candidateCount === 'number' ? context.candidateCount : 0}
          statedName={asString(context.statedName)}
          statedRegYear={asString(context.statedRegYear)}
          selected={vehicle}
          disabled={submitting}
          onChange={setVehicle}
        />
      )}

      {kind === 'profile_consistency' && (
        <div className="inline-fields">
          <label>
            {rep.answer.group}
            <select
              value={group}
              disabled={submitting}
              aria-invalid={fieldError !== null}
              onChange={(event) => setGroup(event.target.value)}
            >
              <option value="">{rep.answer.chooseGroup}</option>
              {groups.map((g) => (
                <option key={g.name} value={g.name}>
                  {g.name}
                </option>
              ))}
            </select>
          </label>
          <label>
            {rep.answer.occupation}
            <select
              value={occupation}
              disabled={submitting}
              onChange={(event) => setOccupation(event.target.value)}
            >
              <option value="">{rep.answer.occupationUnchanged}</option>
              {occupations.map((o) => (
                <option key={o.name} value={o.name}>
                  {o.name} ({o.group})
                </option>
              ))}
            </select>
          </label>
        </div>
      )}

      {kind === 'free_text' && (
        <label>
          {rep.answer.freeText}
          <textarea
            rows={3}
            value={freeText}
            disabled={submitting}
            aria-invalid={fieldError !== null}
            onChange={(event) => setFreeText(event.target.value)}
          />
        </label>
      )}

      {fieldError && (
        <p id="answer-error" className="field-error" role="alert">
          {fieldError}
        </p>
      )}

      {kind !== 'free_text' && (
        <label>
          {rep.answer.note}
          <textarea
            rows={2}
            value={note}
            disabled={submitting}
            onChange={(event) => setNote(event.target.value)}
          />
        </label>
      )}

      <div className="form-actions">
        <button type="submit" disabled={submitting || (touched && error !== null)}>
          {submitting ? rep.answer.submitting : rep.answer.submit}
        </button>
      </div>
    </form>
  )
}
