import { useState, type FormEvent } from 'react'
import type { ConversationResponse, Occupation, ProfileInput, ProfileState } from '../api/types'
import { formatDecimal, plainDecimal } from '../format'
import { he } from '../strings.he'
import { groupsFrom } from '../viewModel'

type NumericField =
  | 'baseSalary'
  | 'commissions'
  | 'bonus'
  | 'pensionRatePercent'
  | 'studyFundRatePercent'
  | 'creditPoints'
  | 'childrenUpToMaxAge'

const NUMERIC_FIELDS: NumericField[] = [
  'baseSalary',
  'commissions',
  'bonus',
  'pensionRatePercent',
  'studyFundRatePercent',
  'creditPoints',
  'childrenUpToMaxAge',
]

const PERCENT_FIELDS = new Set<NumericField>(['pensionRatePercent', 'studyFundRatePercent'])

type FormValues = Record<'group' | 'occupation' | NumericField, string>

interface ProfileCardProps {
  profile: ProfileState
  consistency: ConversationResponse['profileConsistency']
  occupations: Occupation[]
  disabled: boolean
  onSave: (profile: ProfileInput) => Promise<void>
}

function toForm(profile: ProfileState): FormValues {
  const number = (value: string | null | undefined) => (value == null ? '' : plainDecimal(value))
  return {
    group: profile.group ?? '',
    occupation: profile.occupation ?? '',
    baseSalary: number(profile.baseSalary),
    commissions: number(profile.commissions),
    bonus: number(profile.bonus),
    pensionRatePercent: number(profile.pensionRatePercent),
    studyFundRatePercent: number(profile.studyFundRatePercent),
    creditPoints: number(profile.creditPoints),
    childrenUpToMaxAge: profile.childrenUpToMaxAge == null ? '' : String(profile.childrenUpToMaxAge),
  }
}

const NUMERIC_FIELD_SET = new Set<string>(NUMERIC_FIELDS)

function displayValue(field: keyof FormValues, value: string): string {
  return NUMERIC_FIELD_SET.has(field) ? formatDecimal(value) : value
}

function validate(values: FormValues): Partial<Record<NumericField, string>> {
  const errors: Partial<Record<NumericField, string>> = {}
  for (const field of NUMERIC_FIELDS) {
    const raw = values[field].trim()
    if (raw === '') continue
    const number = Number(raw)
    if (!Number.isFinite(number) || number < 0) {
      errors[field] = he.profile.invalidNumber
    } else if (PERCENT_FIELDS.has(field) && number > 100) {
      errors[field] = he.profile.invalidPercent
    } else if (field === 'childrenUpToMaxAge' && !Number.isInteger(number)) {
      errors[field] = he.profile.invalidInteger
    }
  }
  return errors
}

function toPatch(values: FormValues): ProfileInput {
  const text = (value: string) => (value.trim() === '' ? null : value.trim())
  const children = text(values.childrenUpToMaxAge)
  return {
    group: text(values.group),
    occupation: text(values.occupation),
    baseSalary: text(values.baseSalary),
    commissions: text(values.commissions),
    bonus: text(values.bonus),
    pensionRatePercent: text(values.pensionRatePercent),
    studyFundRatePercent: text(values.studyFundRatePercent),
    creditPoints: text(values.creditPoints),
    childrenUpToMaxAge: children === null ? null : Number(children),
  }
}

export function ProfileCard({ profile, consistency, occupations, disabled, onSave }: ProfileCardProps) {
  const [editing, setEditing] = useState(false)
  const [values, setValues] = useState<FormValues>(() => toForm(profile))
  const [errors, setErrors] = useState<Partial<Record<NumericField, string>>>({})
  const [saving, setSaving] = useState(false)

  function startEditing() {
    setValues(toForm(profile))
    setErrors({})
    setEditing(true)
  }

  async function handleSubmit(event: FormEvent) {
    event.preventDefault()
    const found = validate(values)
    setErrors(found)
    if (Object.keys(found).length > 0) return
    setSaving(true)
    try {
      await onSave(toPatch(values))
      setEditing(false)
    } catch {
      // The page shows the server error; keep the form open for correction.
    } finally {
      setSaving(false)
    }
  }

  const fieldValue = (field: keyof FormValues) => toForm(profile)[field]
  const tableGroup = consistency.tableGroup

  return (
    <section className="panel profile-card" aria-labelledby="profile-title">
      <div className="panel-header">
        <h2 id="profile-title">{he.profile.title}</h2>
        {!editing && (
          <button type="button" className="button-secondary" onClick={startEditing} disabled={disabled}>
            {he.profile.edit}
          </button>
        )}
      </div>

      {consistency.status === 'mismatch' && profile.occupation && tableGroup && (
        <div className="notice notice-warning" role="alert">
          <p>{he.profile.mismatch(profile.occupation, tableGroup)}</p>
          <button
            type="button"
            className="button-secondary"
            disabled={disabled}
            onClick={() => void onSave({ group: tableGroup }).catch(() => undefined)}
          >
            {he.profile.fixGroup(tableGroup)}
          </button>
        </div>
      )}
      {consistency.status === 'not_in_table' && (
        <p className="notice notice-warning" role="alert">
          {he.profile.notInTable}
        </p>
      )}

      {profile.groupSource === 'rep_answer' && (
        <p className="notice notice-ok">{he.profile.confirmedByRep}</p>
      )}

      {!editing ? (
        <dl className="profile-values">
          {(['group', 'occupation', ...NUMERIC_FIELDS] as const).map((field) => (
            <div key={field} className="profile-row">
              <dt>{he.profile.fields[field]}</dt>
              <dd>
                {fieldValue(field) === '' ? (
                  <span className="muted">{he.profile.missing}</span>
                ) : (
                  <bdi>{displayValue(field, fieldValue(field))}</bdi>
                )}
              </dd>
            </div>
          ))}
        </dl>
      ) : (
        <form className="profile-form" onSubmit={handleSubmit} noValidate>
          <label>
            {he.profile.fields.group}
            <select
              value={values.group}
              onChange={(event) => setValues({ ...values, group: event.target.value })}
            >
              <option value="">{he.profile.none}</option>
              {groupsFrom(occupations).map((group) => (
                <option key={group} value={group}>
                  {group}
                </option>
              ))}
            </select>
          </label>
          <label>
            {he.profile.fields.occupation}
            <select
              value={values.occupation}
              onChange={(event) => setValues({ ...values, occupation: event.target.value })}
            >
              <option value="">{he.profile.none}</option>
              {occupations.map((occupation) => (
                <option key={occupation.name} value={occupation.name}>
                  {occupation.name}
                </option>
              ))}
            </select>
          </label>
          {NUMERIC_FIELDS.map((field) => (
            <label key={field}>
              {he.profile.fields[field]}
              <input
                type="text"
                inputMode="decimal"
                dir="ltr"
                value={values[field]}
                aria-invalid={errors[field] ? true : undefined}
                aria-describedby={errors[field] ? `${field}-error` : undefined}
                onChange={(event) => setValues({ ...values, [field]: event.target.value })}
              />
              {errors[field] && (
                <span id={`${field}-error`} className="field-error">
                  {errors[field]}
                </span>
              )}
            </label>
          ))}
          <div className="form-actions">
            <button type="submit" disabled={saving || disabled}>
              {saving ? he.profile.saving : he.profile.save}
            </button>
            <button type="button" className="button-secondary" onClick={() => setEditing(false)}>
              {he.profile.cancel}
            </button>
          </div>
        </form>
      )}
    </section>
  )
}
