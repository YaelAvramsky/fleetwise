import { useState, type FormEvent } from 'react'
import { api, ApiError, type VehicleSearchParams } from '../api/client'
import type {
  CatalogueCar,
  CurrentSituation,
  CurrentSituationInput,
  VehicleRow,
  VehicleSearchResponse,
} from '../api/types'
import { formatShekel } from '../format'
import { he, PARTICIPATION_SOURCE_LABELS } from '../strings.he'

type Mode = 'catalogue' | 'search' | 'waiver' | 'noCar'

const MODES: Mode[] = ['catalogue', 'search', 'waiver', 'noCar']

type NarrowField = 'modelDescription' | 'listPrice' | 'valueOfUse'

const NARROW_FIELDS: NarrowField[] = ['modelDescription', 'listPrice', 'valueOfUse']

interface CurrentCarPickerProps {
  current: CurrentSituation | null
  todayLabel: string | null
  catalogue: CatalogueCar[]
  disabled: boolean
  onSave: (current: CurrentSituationInput) => Promise<void>
}

function amountOrNull(raw: string): string | null {
  const text = raw.trim()
  return text === '' ? null : text
}

function isValidAmount(raw: string): boolean {
  const text = raw.trim()
  if (text === '') return true
  const number = Number(text)
  return Number.isFinite(number) && number >= 0
}

function keyOf(row: VehicleRow) {
  return {
    regYear: row.regYear,
    vehicleTypeCode: row.vehicleTypeCode,
    manufacturerCode: row.manufacturerCode,
    modelCode: row.modelCode,
  }
}

function Summary({
  current,
  todayLabel,
  catalogue,
}: {
  current: CurrentSituation | null
  todayLabel: string | null
  catalogue: CatalogueCar[]
}) {
  if (!current) return <p className="muted">{he.current.notSet}</p>
  switch (current.kind) {
    case 'catalogue_car': {
      const car = catalogue.find((c) => c.id === current.carId)
      return (
        <p>
          {car ? `${car.modelName} (${current.confirmedRegYear})` : current.carId}
          {current.participation != null && (
            <span className="cell-note">
              {he.current.participation}: <bdi>{formatShekel(Number(current.participation))}</bdi>
              {current.participationSource === 'rep_answer' &&
                ` · ${PARTICIPATION_SOURCE_LABELS.rep_answer}`}
            </span>
          )}
        </p>
      )
    }
    case 'resolved_vehicle': {
      const equivalents = current.equivalentKeys?.length ?? 0
      return (
        <p>
          {todayLabel ?? `${current.manufacturerCode}/${current.modelCode} (${current.regYear})`}
          {current.identificationSource === 'rep_answer' && (
            <span className="cell-note">{he.current.identifiedByRep}</span>
          )}
          {equivalents > 0 && (
            <span className="cell-note">{he.current.equivalentStored(equivalents + 1)}</span>
          )}
          {current.participation != null && (
            <span className="cell-note">
              {he.current.participation}: <bdi>{formatShekel(Number(current.participation))}</bdi>
              {current.participationSource === 'rep_answer' &&
                ` · ${PARTICIPATION_SOURCE_LABELS.rep_answer}`}
            </span>
          )}
        </p>
      )
    }
    case 'waiver':
      return (
        <p>
          {he.current.waiverSummary} <bdi>{formatShekel(Number(current.maintenance))}</bdi>
        </p>
      )
    case 'no_car':
      return <p>{he.current.noCarSummary}</p>
  }
}

type CarSituation = Extract<CurrentSituation, { kind: 'catalogue_car' | 'resolved_vehicle' }>

function needsParticipation(current: CurrentSituation | null): current is CarSituation {
  return (
    (current?.kind === 'catalogue_car' || current?.kind === 'resolved_vehicle') &&
    current.participation == null
  )
}

// The car is already settled (possibly by the rep), so only the missing amount is
// asked for: re-identifying it through "change" would discard that identification.
function MissingParticipation({
  current,
  disabled,
  onSave,
}: {
  current: CarSituation
  disabled: boolean
  onSave: (current: CurrentSituationInput) => Promise<void>
}) {
  const [value, setValue] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const amount = amountOrNull(value)
  const valid = amount !== null && isValidAmount(value)

  async function handleSubmit(event: FormEvent) {
    event.preventDefault()
    if (!valid) return
    setBusy(true)
    setError(null)
    try {
      await onSave({ ...current, participation: amount })
    } catch (err) {
      setError(err instanceof ApiError ? err.message : String(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <form className="inline-fields" onSubmit={handleSubmit} noValidate>
      <label>
        {he.current.participation}
        <input
          type="text"
          inputMode="decimal"
          dir="ltr"
          value={value}
          aria-invalid={isValidAmount(value) ? undefined : true}
          onChange={(event) => setValue(event.target.value)}
        />
      </label>
      <button type="submit" disabled={!valid || busy || disabled}>
        {busy ? he.current.saving : he.current.saveParticipation}
      </button>
      {error && (
        <p className="field-error" role="alert">
          {error}
        </p>
      )}
    </form>
  )
}

function CandidateList({ rows }: { rows: VehicleRow[] }) {
  return (
    <ul className="candidate-list">
      {rows.map((row) => (
        <li key={`${row.manufacturerCode}/${row.modelCode}/${row.vehicleTypeCode}/${row.regYear}`}>
          <strong>{row.commercialName}</strong> {row.modelDescription} · {row.manufacturerName} ·{' '}
          {row.regYear} · {he.current.listPrice} <bdi>{formatShekel(row.listPrice)}</bdi> ·{' '}
          {he.current.valueOfUse} <bdi>{formatShekel(row.valueOfUse)}</bdi>
        </li>
      ))}
    </ul>
  )
}

export function CurrentCarPicker({ current, todayLabel, catalogue, disabled, onSave }: CurrentCarPickerProps) {
  const [editing, setEditing] = useState(false)
  const [mode, setMode] = useState<Mode>('catalogue')
  const [carId, setCarId] = useState('')
  const [yearConfirmed, setYearConfirmed] = useState(false)
  const [participation, setParticipation] = useState('')
  const [maintenance, setMaintenance] = useState('')
  const [searchText, setSearchText] = useState('')
  const [searchYear, setSearchYear] = useState('')
  const [narrow, setNarrow] = useState<Record<NarrowField, string>>({
    modelDescription: '',
    listPrice: '',
    valueOfUse: '',
  })
  const [result, setResult] = useState<VehicleSearchResponse | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const selectedCar = catalogue.find((c) => c.id === carId) ?? null
  const groups = [...new Set(catalogue.map((c) => c.group))]

  function reset() {
    setCarId('')
    setYearConfirmed(false)
    setParticipation('')
    setMaintenance('')
    setResult(null)
    setNarrow({ modelDescription: '', listPrice: '', valueOfUse: '' })
    setError(null)
  }

  async function runSearch(withNarrowing: boolean) {
    if (searchText.trim() === '') return
    const params: VehicleSearchParams = { q: searchText.trim(), regYear: searchYear.trim() || undefined }
    if (withNarrowing) {
      if (narrow.modelDescription) params.modelDescription = narrow.modelDescription
      if (narrow.listPrice.trim()) params.listPrice = Number(narrow.listPrice)
      if (narrow.valueOfUse.trim()) params.valueOfUse = Number(narrow.valueOfUse)
    } else {
      setNarrow({ modelDescription: '', listPrice: '', valueOfUse: '' })
    }
    setBusy(true)
    setError(null)
    try {
      setResult(await api.searchVehicles(params))
    } catch (err) {
      setError(err instanceof ApiError ? err.message : String(err))
    } finally {
      setBusy(false)
    }
  }

  function buildPayload(): CurrentSituationInput | null {
    const amount = amountOrNull(participation)
    switch (mode) {
      case 'catalogue':
        if (!selectedCar || !yearConfirmed) return null
        return {
          kind: 'catalogue_car',
          carId: selectedCar.id,
          confirmedRegYear: selectedCar.regYear,
          participation: amount,
        }
      case 'search': {
        if (!result || (result.status !== 'resolved' && result.status !== 'equivalent_candidates')) {
          return null
        }
        const [primary, ...others] = result.candidates
        if (!primary) return null
        return {
          kind: 'resolved_vehicle',
          ...keyOf(primary),
          participation: amount,
          equivalentKeys: result.status === 'equivalent_candidates' ? others.map(keyOf) : [],
        }
      }
      case 'waiver': {
        const value = amountOrNull(maintenance)
        return value === null ? null : { kind: 'waiver', maintenance: value }
      }
      case 'noCar':
        return { kind: 'no_car' }
    }
  }

  const amountsValid = isValidAmount(participation) && isValidAmount(maintenance)
  const payload = amountsValid ? buildPayload() : null

  async function handleSave(event: FormEvent) {
    event.preventDefault()
    if (!payload) return
    setBusy(true)
    setError(null)
    try {
      await onSave(payload)
      setEditing(false)
      reset()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : String(err))
    } finally {
      setBusy(false)
    }
  }

  const narrowFields: NarrowField[] =
    result?.status === 'ambiguous' && result.distinguishingAttributes.length > 0
      ? NARROW_FIELDS.filter((f) => result.distinguishingAttributes.includes(f))
      : NARROW_FIELDS
  const descriptions = [...new Set(result?.candidates.map((c) => c.modelDescription) ?? [])]
  const showParticipation =
    mode === 'catalogue' ||
    (mode === 'search' && (result?.status === 'resolved' || result?.status === 'equivalent_candidates'))

  return (
    <section className="panel current-car" aria-labelledby="current-title">
      <div className="panel-header">
        <h2 id="current-title">{he.current.title}</h2>
        {!editing && (
          <button
            type="button"
            className="button-secondary"
            disabled={disabled}
            onClick={() => {
              reset()
              setEditing(true)
            }}
          >
            {he.current.change}
          </button>
        )}
      </div>

      {!editing ? (
        <>
          <Summary current={current} todayLabel={todayLabel} catalogue={catalogue} />
          {needsParticipation(current) && (
            <MissingParticipation current={current} disabled={disabled} onSave={onSave} />
          )}
        </>
      ) : (
        <form className="current-form" onSubmit={handleSave}>
          <fieldset className="mode-select">
            <legend className="visually-hidden">{he.current.title}</legend>
            {MODES.map((m) => (
              <label key={m} className="radio">
                <input
                  type="radio"
                  name="current-mode"
                  value={m}
                  checked={mode === m}
                  onChange={() => {
                    setMode(m)
                    setError(null)
                  }}
                />
                {he.current.modes[m]}
              </label>
            ))}
          </fieldset>

          {mode === 'catalogue' && (
            <>
              <label>
                {he.current.catalogueCar}
                <select
                  value={carId}
                  onChange={(event) => {
                    setCarId(event.target.value)
                    setYearConfirmed(false)
                  }}
                >
                  <option value="">{he.current.chooseCar}</option>
                  {groups.map((group) => (
                    <optgroup key={group} label={group}>
                      {catalogue
                        .filter((c) => c.group === group)
                        .map((c) => (
                          <option key={c.id} value={c.id}>
                            {c.modelName} ({c.regYear}) - {c.manufacturerName}
                          </option>
                        ))}
                    </optgroup>
                  ))}
                </select>
              </label>
              {selectedCar && (
                <>
                  <label className="checkbox">
                    <input
                      type="checkbox"
                      checked={yearConfirmed}
                      onChange={(event) => setYearConfirmed(event.target.checked)}
                    />
                    {he.current.confirmYear(selectedCar.regYear)}
                  </label>
                  <p className="field-hint">{he.current.yearMismatchHint}</p>
                </>
              )}
            </>
          )}

          {mode === 'search' && (
            <>
              <div className="inline-fields">
                <label>
                  {he.current.searchText}
                  <input
                    type="text"
                    dir="ltr"
                    value={searchText}
                    onChange={(event) => setSearchText(event.target.value)}
                  />
                </label>
                <label>
                  {he.current.searchYear}
                  <input
                    type="text"
                    inputMode="numeric"
                    dir="ltr"
                    value={searchYear}
                    onChange={(event) => setSearchYear(event.target.value)}
                  />
                </label>
                <button
                  type="button"
                  className="button-secondary"
                  disabled={busy || searchText.trim() === ''}
                  onClick={() => void runSearch(false)}
                >
                  {busy ? he.current.searching : he.current.search}
                </button>
              </div>

              {result?.status === 'not_found' && <p className="notice">{he.current.notFound}</p>}
              {result?.status === 'resolved' && (
                <div className="notice notice-ok">
                  <p>{he.current.resolved}</p>
                  <CandidateList rows={result.candidates} />
                </div>
              )}
              {result?.status === 'equivalent_candidates' && (
                <div className="notice notice-ok">
                  <p>{he.current.equivalent(result.candidateCount)}</p>
                  <CandidateList rows={result.candidates} />
                  {result.candidateCount > result.candidates.length && (
                    <p className="field-hint">
                      {he.current.truncated(result.candidates.length, result.candidateCount)}
                    </p>
                  )}
                </div>
              )}
              {result?.status === 'ambiguous' && (
                <div className="notice notice-warning">
                  <p>{he.current.narrowTitle(result.candidateCount)}</p>
                  {result.candidateCount > result.candidates.length && (
                    <p className="field-hint">
                      {he.current.truncated(result.candidates.length, result.candidateCount)}
                    </p>
                  )}
                  <CandidateList rows={result.candidates.slice(0, 10)} />
                  <div className="inline-fields">
                    {narrowFields.includes('modelDescription') && (
                      <label>
                        {he.current.narrowModelDescription}
                        <select
                          value={narrow.modelDescription}
                          onChange={(event) =>
                            setNarrow({ ...narrow, modelDescription: event.target.value })
                          }
                        >
                          <option value="">{he.current.anyOption}</option>
                          {descriptions.map((d) => (
                            <option key={d} value={d}>
                              {d}
                            </option>
                          ))}
                        </select>
                      </label>
                    )}
                    {narrowFields.includes('listPrice') && (
                      <label>
                        {he.current.narrowListPrice}
                        <input
                          type="text"
                          inputMode="numeric"
                          dir="ltr"
                          value={narrow.listPrice}
                          onChange={(event) => setNarrow({ ...narrow, listPrice: event.target.value })}
                        />
                      </label>
                    )}
                    {narrowFields.includes('valueOfUse') && (
                      <label>
                        {he.current.narrowValueOfUse}
                        <input
                          type="text"
                          inputMode="numeric"
                          dir="ltr"
                          value={narrow.valueOfUse}
                          onChange={(event) => setNarrow({ ...narrow, valueOfUse: event.target.value })}
                        />
                      </label>
                    )}
                    <button
                      type="button"
                      className="button-secondary"
                      disabled={busy}
                      onClick={() => void runSearch(true)}
                    >
                      {he.current.narrow}
                    </button>
                  </div>
                </div>
              )}
            </>
          )}

          {showParticipation && (
            <label>
              {he.current.participation}
              <input
                type="text"
                inputMode="decimal"
                dir="ltr"
                value={participation}
                aria-invalid={isValidAmount(participation) ? undefined : true}
                onChange={(event) => setParticipation(event.target.value)}
              />
              <span className="field-hint">{he.current.participationHint}</span>
            </label>
          )}

          {mode === 'waiver' && (
            <label>
              {he.current.maintenance}
              <input
                type="text"
                inputMode="decimal"
                dir="ltr"
                value={maintenance}
                aria-invalid={isValidAmount(maintenance) ? undefined : true}
                onChange={(event) => setMaintenance(event.target.value)}
              />
            </label>
          )}

          {error && (
            <p className="field-error" role="alert">
              {error}
            </p>
          )}

          <div className="form-actions">
            <button type="submit" disabled={!payload || busy || disabled}>
              {busy ? he.current.saving : he.current.save}
            </button>
            <button
              type="button"
              className="button-secondary"
              onClick={() => {
                setEditing(false)
                reset()
              }}
            >
              {he.current.cancel}
            </button>
          </div>
        </form>
      )}
    </section>
  )
}
