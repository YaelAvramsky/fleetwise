import { useState, type FormEvent } from 'react'
import { ApiError } from '../api/client'
import { he } from '../strings.he'

interface RepContactFieldProps {
  onSave: (employeeNumber: string) => Promise<void>
}

// Q2/SEC-08: the employee number goes only to PUT .../rep-contact. It is never
// placed in the chat, never echoed back, and never sent to the LLM.
export function RepContactField({ onSave }: RepContactFieldProps) {
  const [value, setValue] = useState('')
  const [consent, setConsent] = useState(false)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function handleSubmit(event: FormEvent) {
    event.preventDefault()
    const employeeNumber = value.trim()
    if (employeeNumber === '') {
      setError(he.repContact.invalid)
      return
    }
    setSaving(true)
    setError(null)
    try {
      await onSave(employeeNumber)
      setValue('')
    } catch (err) {
      setError(err instanceof ApiError ? err.message : String(err))
    } finally {
      setSaving(false)
    }
  }

  return (
    <section className="panel rep-contact" aria-labelledby="rep-contact-title">
      <h2 id="rep-contact-title">{he.repContact.title}</h2>
      <p>{he.repContact.explanation}</p>
      <form onSubmit={handleSubmit} noValidate>
        <label>
          {he.repContact.label}
          <input
            type="text"
            inputMode="numeric"
            dir="ltr"
            autoComplete="off"
            maxLength={64}
            value={value}
            onChange={(event) => setValue(event.target.value)}
          />
        </label>
        <label className="checkbox">
          <input
            type="checkbox"
            checked={consent}
            onChange={(event) => setConsent(event.target.checked)}
          />
          {he.repContact.consent}
        </label>
        {error && (
          <p className="field-error" role="alert">
            {error}
          </p>
        )}
        <button type="submit" disabled={!consent || saving}>
          {saving ? he.repContact.saving : he.repContact.save}
        </button>
      </form>
    </section>
  )
}
