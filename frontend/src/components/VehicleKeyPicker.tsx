import { useState } from 'react'
import { api } from '../api/client'
import type { VehicleKey, VehicleRow } from '../api/types'
import { formatShekel } from '../format'
import { he, rep } from '../strings.he'
import { vehicleKeyOf, vehicleKeyText } from '../viewModel'

interface VehicleKeyPickerProps {
  candidates: VehicleRow[]
  candidateCount: number
  statedName: string | null
  statedRegYear: string | null
  selected: VehicleKey | null
  disabled: boolean
  onChange: (key: VehicleKey) => void
}

// UIR-02 vehicle_identification: the rep picks one exact CSV row - from the
// candidates the employee's description matched, or from a fresh CSV search.
// Only real rows can be picked, so the answer is a key that exists in the CSV.
export function VehicleKeyPicker({
  candidates,
  candidateCount,
  statedName,
  statedRegYear,
  selected,
  disabled,
  onChange,
}: VehicleKeyPickerProps) {
  const [searchText, setSearchText] = useState(statedName ?? '')
  const [searchYear, setSearchYear] = useState(statedRegYear ?? '')
  const [results, setResults] = useState<VehicleRow[] | null>(null)
  const [resultCount, setResultCount] = useState(0)
  const [searching, setSearching] = useState(false)
  const [searchError, setSearchError] = useState<string | null>(null)

  async function runSearch() {
    if (searchText.trim() === '') return
    setSearching(true)
    setSearchError(null)
    try {
      const response = await api.searchVehicles({
        q: searchText.trim(),
        regYear: searchYear.trim() || undefined,
      })
      setResults(response.candidates)
      setResultCount(response.candidateCount)
    } catch {
      setSearchError(rep.answer.searchFailed)
    } finally {
      setSearching(false)
    }
  }

  const selectedText = selected ? vehicleKeyText(selected) : null

  function options(rows: VehicleRow[], legend: string) {
    return (
      <fieldset className="vehicle-options">
        <legend>{legend}</legend>
        {rows.map((row) => {
          const key = vehicleKeyOf(row)
          const text = vehicleKeyText(key)
          return (
            <label key={text} className="radio">
              <input
                type="radio"
                name="vehicle-key"
                value={text}
                checked={selectedText === text}
                disabled={disabled}
                onChange={() => onChange(key)}
              />
              <span>
                <strong>{row.commercialName}</strong> {row.modelDescription} · {row.manufacturerName} ·{' '}
                {row.regYear} · {rep.answer.vehicleKey(text)} · {he.current.listPrice}{' '}
                <bdi>{formatShekel(row.listPrice)}</bdi> · {he.current.valueOfUse}{' '}
                <bdi>{formatShekel(row.valueOfUse)}</bdi>
              </span>
            </label>
          )
        })}
      </fieldset>
    )
  }

  return (
    <div className="vehicle-key-picker">
      <p className="field-label">{rep.answer.vehicleTitle}</p>
      {candidates.length > 0 ? (
        <>
          {options(candidates, rep.answer.candidatesTitle)}
          {candidateCount > candidates.length && (
            <p className="field-hint">{rep.answer.candidatesMore(candidates.length, candidateCount)}</p>
          )}
        </>
      ) : (
        <p className="field-hint">{rep.answer.noCandidates}</p>
      )}

      <div className="inline-fields">
        <label>
          {rep.answer.searchText}
          <input
            type="text"
            dir="ltr"
            value={searchText}
            disabled={disabled}
            onChange={(event) => setSearchText(event.target.value)}
          />
        </label>
        <label>
          {rep.answer.searchYear}
          <input
            type="text"
            inputMode="numeric"
            dir="ltr"
            size={6}
            value={searchYear}
            disabled={disabled}
            onChange={(event) => setSearchYear(event.target.value)}
          />
        </label>
        <button
          type="button"
          className="button-secondary"
          disabled={disabled || searching || searchText.trim() === ''}
          onClick={() => void runSearch()}
        >
          {searching ? rep.answer.searching : rep.answer.search}
        </button>
      </div>
      {searchError && (
        <p className="field-error" role="alert">
          {searchError}
        </p>
      )}
      {results !== null &&
        (results.length > 0 ? (
          <>
            {options(results, rep.answer.search)}
            {resultCount > results.length && (
              <p className="field-hint">{rep.answer.candidatesMore(results.length, resultCount)}</p>
            )}
          </>
        ) : (
          <p className="field-hint">{rep.answer.searchEmpty}</p>
        ))}
    </div>
  )
}
