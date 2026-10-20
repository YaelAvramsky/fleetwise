import { useEffect, useState, type FormEvent } from 'react'
import { api } from '../api/client'
import type { AlternativeChoice, AlternativeChoiceInput, CatalogueCar } from '../api/types'
import { formatShekel } from '../format'
import { he } from '../strings.he'
import { buildAlternatives } from '../viewModel'

const WAIVER = 'waiver'

interface AlternativePickerProps {
  group: string | null
  familyTrackEligible: boolean | null
  currentCarId: string | null
  alternatives: AlternativeChoice[]
  disabled: boolean
  onCompare: (alternatives: AlternativeChoiceInput[]) => Promise<void>
}

export function AlternativePicker({
  group,
  familyTrackEligible,
  currentCarId,
  alternatives,
  disabled,
  onCompare,
}: AlternativePickerProps) {
  const [cars, setCars] = useState<CatalogueCar[]>([])
  const [loadFailed, setLoadFailed] = useState(false)
  const [selected, setSelected] = useState<string[]>(() => alternatives.map((a) => a.choice))
  const [submitting, setSubmitting] = useState(false)
  const familyEligible = familyTrackEligible === true
  const alternativesKey = alternatives.map((a) => a.choice).join('|')

  useEffect(() => {
    setSelected(alternativesKey === '' ? [] : alternativesKey.split('|'))
  }, [alternativesKey])

  useEffect(() => {
    if (!group) return
    let cancelled = false
    api
      .listCatalogue({ group, familyEligible })
      .then((list) => {
        if (!cancelled) {
          setCars(list)
          setLoadFailed(false)
        }
      })
      .catch(() => {
        if (!cancelled) setLoadFailed(true)
      })
    return () => {
      cancelled = true
    }
  }, [group, familyEligible])

  if (!group) {
    return (
      <section className="panel alternative-picker" aria-labelledby="alternatives-title">
        <h2 id="alternatives-title">{he.alternatives.title}</h2>
        <p className="muted">{he.alternatives.needGroup}</p>
      </section>
    )
  }

  const offered = cars.filter((c) => c.id !== currentCarId)
  const groups = [...new Set(offered.map((c) => c.group))]

  function toggle(choice: string, checked: boolean) {
    setSelected((prev) => (checked ? [...prev, choice] : prev.filter((c) => c !== choice)))
  }

  async function handleSubmit(event: FormEvent) {
    event.preventDefault()
    setSubmitting(true)
    try {
      await onCompare(buildAlternatives(selected, alternatives))
    } catch {
      // The page shows the server error.
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <section className="panel alternative-picker" aria-labelledby="alternatives-title">
      <h2 id="alternatives-title">{he.alternatives.title}</h2>
      <p className="muted">{he.alternatives.hint}</p>
      {loadFailed && (
        <p className="field-error" role="alert">
          {he.alternatives.loadFailed}
        </p>
      )}
      <form onSubmit={handleSubmit}>
        {groups.map((g) => {
          const groupCars = offered.filter((c) => c.group === g)
          const heading = groupCars[0]?.isFamilyCar
            ? he.alternatives.familyGroup
            : he.alternatives.groupHeading(g)
          return (
            <fieldset key={g} className="choice-group">
              <legend>{heading}</legend>
              {groupCars.map((car) => (
                <label key={car.id} className="checkbox choice">
                  <input
                    type="checkbox"
                    checked={selected.includes(car.id)}
                    onChange={(event) => toggle(car.id, event.target.checked)}
                  />
                  <span>
                    <strong>{car.modelName}</strong> ({car.regYear}) - {car.manufacturerName}
                    <span className="cell-note">
                      {he.alternatives.carMeta(
                        car.drive,
                        formatShekel(car.companyCost),
                        formatShekel(car.employeeParticipationDefault),
                      )}
                    </span>
                  </span>
                </label>
              ))}
            </fieldset>
          )
        })}
        <label className="checkbox choice">
          <input
            type="checkbox"
            checked={selected.includes(WAIVER)}
            onChange={(event) => toggle(WAIVER, event.target.checked)}
          />
          <span>{he.alternatives.waiver}</span>
        </label>
        <div className="form-actions">
          <button type="submit" disabled={disabled || submitting}>
            {submitting ? he.alternatives.comparing : he.alternatives.compare}
          </button>
        </div>
      </form>
    </section>
  )
}
