import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { api } from '../api/client'
import type { CurrentSituation, VehicleRow, VehicleSearchResponse } from '../api/types'
import { CurrentCarPicker } from '../components/CurrentCarPicker'
import { catalogueCar } from './fixtures'

const CATALOGUE = [
  catalogueCar({ id: 'CAR-13' }),
  catalogueCar({
    id: 'CAR-09',
    manufacturerName: 'טויוטה יפן',
    modelName: 'COROLLA CROSS',
    valueOfUse: 4070,
    companyCost: 4300,
    employeeParticipationDefault: 300,
    drive: 'היברידי',
  }),
]

function row(modelCode: string, overrides: Partial<VehicleRow> = {}): VehicleRow {
  return {
    regYear: '2025',
    vehicleTypeCode: '1',
    manufacturerCode: '00588',
    manufacturerName: 'מזדה יפן',
    modelCode,
    modelDescription: 'BP',
    commercialName: 'MAZDA 3',
    driveCode: '0',
    listPrice: 170000 + Number(modelCode),
    valueOfUse: 4000 + Number(modelCode),
    ...overrides,
  }
}

function renderPicker() {
  const onSave = vi.fn().mockResolvedValue(undefined)
  render(
    <CurrentCarPicker current={null} todayLabel={null} catalogue={CATALOGUE} disabled={false} onSave={onSave} />,
  )
  fireEvent.click(screen.getByRole('button', { name: 'שינוי' }))
  return onSave
}

function startSearch(response: VehicleSearchResponse) {
  const search = vi.spyOn(api, 'searchVehicles').mockResolvedValue(response)
  fireEvent.click(screen.getByLabelText('חיפוש במאגר רשות המסים'))
  fireEvent.change(screen.getByLabelText('דגם או יצרן (לדוגמה COROLLA CROSS)'), {
    target: { value: 'MAZDA 3' },
  })
  fireEvent.change(screen.getByLabelText('שנת רישום'), { target: { value: '2025' } })
  fireEvent.click(screen.getByRole('button', { name: 'חיפוש' }))
  return search
}

afterEach(() => vi.restoreAllMocks())

describe('CurrentCarPicker (DATA-11, UIE-05)', () => {
  it('saves a catalogue pick (CAR-13) only after the registration year is confirmed', async () => {
    const onSave = renderPicker()
    fireEvent.change(screen.getByLabelText('הרכב'), { target: { value: 'CAR-13' } })
    const save = screen.getByRole('button', { name: 'שמירת המצב היום' })
    expect(save).toBeDisabled()

    fireEvent.click(screen.getByLabelText('שנת הרישום של הרכב שלי היא 2025'))
    fireEvent.change(screen.getByLabelText(/ההשתתפות שלך היום ברכב/), { target: { value: '350' } })
    fireEvent.click(save)

    await waitFor(() =>
      expect(onSave).toHaveBeenCalledWith({
        kind: 'catalogue_car',
        carId: 'CAR-13',
        confirmedRegYear: '2025',
        participation: '350',
      }),
    )
  })

  it('an ambiguous search (6 candidates) shows the narrowing fields and saves nothing', async () => {
    const onSave = renderPicker()
    const search = startSearch({
      status: 'ambiguous',
      candidates: ['00446', '00447', '00448', '00449', '00450', '00451'].map((c) => row(c)),
      candidateCount: 6,
      distinguishingAttributes: ['listPrice', 'valueOfUse'],
    })

    expect(await screen.findByText(/נמצאו 6 רכבים תואמים/)).toBeInTheDocument()
    expect(screen.getByLabelText('מחיר מחירון (₪)')).toBeInTheDocument()
    expect(screen.getByLabelText('שווי שימוש חודשי מהתלוש (₪)')).toBeInTheDocument()
    expect(screen.queryByLabelText('תאור דגם')).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'שמירת המצב היום' })).toBeDisabled()

    fireEvent.change(screen.getByLabelText('מחיר מחירון (₪)'), { target: { value: '179900' } })
    fireEvent.click(screen.getByRole('button', { name: 'צמצום' }))
    await waitFor(() =>
      expect(search).toHaveBeenLastCalledWith({ q: 'MAZDA 3', regYear: '2025', listPrice: 179900 }),
    )
    expect(onSave).not.toHaveBeenCalled()
  })

  it('equivalent candidates are saved with every key and shown as "several matching vehicles"', async () => {
    const onSave = renderPicker()
    const candidates = ['00296', '00575', '00646'].map((c) =>
      row(c, { manufacturerCode: '00413', commercialName: 'COROLLA CROSS', valueOfUse: 4070, listPrice: 182990 }),
    )
    startSearch({ status: 'equivalent_candidates', candidates, candidateCount: 3, distinguishingAttributes: [] })

    expect(
      await screen.findByText('נמצאו 3 רכבים תואמים; החישוב זהה לכולם (אותו שווי שימוש ואותו סוג הנעה).'),
    ).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText(/ההשתתפות שלך היום ברכב/), { target: { value: '300' } })
    fireEvent.click(screen.getByRole('button', { name: 'שמירת המצב היום' }))

    await waitFor(() =>
      expect(onSave).toHaveBeenCalledWith({
        kind: 'resolved_vehicle',
        regYear: '2025',
        vehicleTypeCode: '1',
        manufacturerCode: '00413',
        modelCode: '00296',
        participation: '300',
        equivalentKeys: [
          { regYear: '2025', vehicleTypeCode: '1', manufacturerCode: '00413', modelCode: '00575' },
          { regYear: '2025', vehicleTypeCode: '1', manufacturerCode: '00413', modelCode: '00646' },
        ],
      }),
    )
  })

  it('a broad search shows the full match count and says the list is cut short', async () => {
    renderPicker()
    startSearch({
      status: 'ambiguous',
      candidates: ['00446', '00447'].map((c) => row(c)),
      candidateCount: 1234,
      distinguishingAttributes: ['listPrice'],
    })
    expect(await screen.findByText(/נמצאו 1234 רכבים תואמים/)).toBeInTheDocument()
    expect(screen.getByText(/מוצגים 2 הראשונים מתוך 1234/)).toBeInTheDocument()
  })

  it('a not-found search explains what to do and cannot be saved', async () => {
    renderPicker()
    startSearch({ status: 'not_found', candidates: [], candidateCount: 0, distinguishingAttributes: [] })
    expect(await screen.findByText(/לא נמצא רכב תואם במאגר/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'שמירת המצב היום' })).toBeDisabled()
  })

  it('saves a waiver with the stated maintenance amount', async () => {
    const onSave = renderPicker()
    fireEvent.click(screen.getByLabelText('ויתור (אחזקת רכב)'))
    fireEvent.change(screen.getByLabelText('אחזקת רכב חודשית שמקבלים היום (₪)'), {
      target: { value: '1500' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'שמירת המצב היום' }))
    await waitFor(() => expect(onSave).toHaveBeenCalledWith({ kind: 'waiver', maintenance: '1500' }))
  })

  it('rejects a negative participation before anything is sent', () => {
    const onSave = renderPicker()
    fireEvent.change(screen.getByLabelText('הרכב'), { target: { value: 'CAR-13' } })
    fireEvent.click(screen.getByLabelText('שנת הרישום של הרכב שלי היא 2025'))
    fireEvent.change(screen.getByLabelText(/ההשתתפות שלך היום ברכב/), { target: { value: '-5' } })
    expect(screen.getByRole('button', { name: 'שמירת המצב היום' })).toBeDisabled()
    expect(onSave).not.toHaveBeenCalled()
  })
})

describe('CurrentCarPicker: a settled car with no participation yet', () => {
  const REP_IDENTIFIED: CurrentSituation = {
    kind: 'resolved_vehicle',
    regYear: '2025',
    vehicleTypeCode: '1',
    manufacturerCode: '00588',
    modelCode: '00446',
    participation: null,
    equivalentKeys: [],
    identificationSource: 'rep_answer',
  }

  function renderSettled(current: CurrentSituation) {
    const onSave = vi.fn().mockResolvedValue(undefined)
    render(
      <CurrentCarPicker current={current} todayLabel={null} catalogue={CATALOGUE} disabled={false} onSave={onSave} />,
    )
    return onSave
  }

  it('asks only for the amount and keeps the rep-identified car as it is', async () => {
    const onSave = renderSettled(REP_IDENTIFIED)
    expect(screen.getByText('הרכב זוהה על ידי הנציג')).toBeInTheDocument()

    fireEvent.change(screen.getByLabelText(/ההשתתפות שלך היום ברכב/), { target: { value: '350' } })
    fireEvent.click(screen.getByRole('button', { name: 'שמירת ההשתתפות' }))

    await waitFor(() => expect(onSave).toHaveBeenCalledWith({ ...REP_IDENTIFIED, participation: '350' }))
  })

  it('blocks an empty or negative amount', () => {
    const onSave = renderSettled(REP_IDENTIFIED)
    const save = screen.getByRole('button', { name: 'שמירת ההשתתפות' })
    expect(save).toBeDisabled()
    fireEvent.change(screen.getByLabelText(/ההשתתפות שלך היום ברכב/), { target: { value: '-5' } })
    expect(save).toBeDisabled()
    expect(onSave).not.toHaveBeenCalled()
  })

  it('is not offered once the participation is known, or for a waiver', () => {
    const { unmount } = render(
      <CurrentCarPicker
        current={{ ...REP_IDENTIFIED, participation: '350' }}
        todayLabel={null}
        catalogue={CATALOGUE}
        disabled={false}
        onSave={vi.fn()}
      />,
    )
    expect(screen.queryByRole('button', { name: 'שמירת ההשתתפות' })).not.toBeInTheDocument()
    unmount()

    renderSettled({ kind: 'waiver', maintenance: '1500' })
    expect(screen.queryByRole('button', { name: 'שמירת ההשתתפות' })).not.toBeInTheDocument()
  })
})
