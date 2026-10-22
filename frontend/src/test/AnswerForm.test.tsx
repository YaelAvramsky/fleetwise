import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { api, ApiError } from '../api/client'
import type { Group, Occupation, RepQuestionKind, VehicleRow } from '../api/types'
import { AnswerForm } from '../components/AnswerForm'

const GROUPS: Group[] = [
  { name: 'א', budget: 3500 },
  { name: 'ב', budget: 3700 },
  { name: 'ג', budget: 4500 },
  { name: 'ד', budget: 5200 },
]
const OCCUPATIONS: Occupation[] = [
  { name: 'מנהל/ת מוצר', group: 'ג', carMandatory: false, waiverAllowed: true, maintenanceAmount: 2000 },
  { name: 'נהג/ת הפצה', group: 'א', carMandatory: true, waiverAllowed: false, maintenanceAmount: null },
]

function row(modelCode: string, valueOfUse: number): VehicleRow {
  return {
    regYear: '2025',
    vehicleTypeCode: '1',
    manufacturerCode: '00588',
    manufacturerName: 'מזדה יפן',
    modelCode,
    modelDescription: 'BP',
    commercialName: 'MAZDA 3',
    driveCode: '0',
    listPrice: 179900,
    valueOfUse,
  }
}

function renderForm(kind: RepQuestionKind, context: Record<string, unknown> = {}) {
  const onSubmit = vi.fn().mockResolvedValue(undefined)
  render(
    <AnswerForm kind={kind} context={context} groups={GROUPS} occupations={OCCUPATIONS} onSubmit={onSubmit} />,
  )
  return onSubmit
}

const submit = () => fireEvent.click(screen.getByRole('button', { name: 'שליחת תשובה' }))

afterEach(() => vi.restoreAllMocks())

describe('AnswerForm', () => {
  describe('participation_amount', () => {
    it('blocks an empty or negative amount', () => {
      const onSubmit = renderForm('participation_amount')
      submit()
      expect(screen.getByRole('alert')).toHaveTextContent('יש להזין סכום אי-שלילי')
      fireEvent.change(screen.getByLabelText('סכום ההשתתפות החודשי (₪)'), { target: { value: '-5' } })
      submit()
      expect(onSubmit).not.toHaveBeenCalled()
    })

    it('sends the amount as an exact string with the optional note', async () => {
      const onSubmit = renderForm('participation_amount')
      fireEvent.change(screen.getByLabelText('סכום ההשתתפות החודשי (₪)'), { target: { value: '350' } })
      fireEvent.change(screen.getByLabelText(/הערה לעובד/), { target: { value: 'בתוקף מ-1/1' } })
      submit()
      await waitFor(() =>
        expect(onSubmit).toHaveBeenCalledWith({
          kind: 'participation_amount',
          answer: { amount: '350' },
          note: 'בתוקף מ-1/1',
        }),
      )
    })

    it('shows a server 422 in Hebrew next to the field', async () => {
      const onSubmit = renderForm('participation_amount')
      onSubmit.mockRejectedValue(new ApiError(422, 'INVALID_ANSWER', 'התשובה אינה תקינה עבור סוג השאלה'))
      const input = screen.getByLabelText('סכום ההשתתפות החודשי (₪)')
      fireEvent.change(input, { target: { value: '350' } })
      submit()
      expect(await screen.findByRole('alert')).toHaveTextContent('התשובה אינה תקינה עבור סוג השאלה')
      expect(input).toHaveAttribute('aria-invalid', 'true')
      expect(input).toHaveAttribute('aria-describedby', 'answer-error')
    })
  })

  describe('vehicle_identification', () => {
    const context = {
      statedName: 'MAZDA',
      statedRegYear: '2025',
      candidateCount: 2,
      candidates: [row('00446', 4570), row('00447', 4610)],
    }

    it('lists the candidates and blocks submitting with no vehicle picked', () => {
      const onSubmit = renderForm('vehicle_identification', context)
      expect(screen.getAllByRole('radio')).toHaveLength(2)
      submit()
      expect(screen.getByRole('alert')).toHaveTextContent('יש לבחור רכב מהרשימה')
      expect(onSubmit).not.toHaveBeenCalled()
    })

    it('sends the exact CSV key of the picked row', async () => {
      const onSubmit = renderForm('vehicle_identification', context)
      fireEvent.click(screen.getByRole('radio', { name: /00446/ }))
      submit()
      await waitFor(() =>
        expect(onSubmit).toHaveBeenCalledWith({
          kind: 'vehicle_identification',
          answer: { regYear: '2025', vehicleTypeCode: '1', manufacturerCode: '00588', modelCode: '00446' },
          note: null,
        }),
      )
    })

    it('can pick a row from a fresh CSV search', async () => {
      const search = vi
        .spyOn(api, 'searchVehicles')
        .mockResolvedValue({
          status: 'resolved',
          candidates: [row('00999', 5000)],
          candidateCount: 1,
          distinguishingAttributes: [],
        })
      const onSubmit = renderForm('vehicle_identification', { ...context, candidates: [], candidateCount: 0 })
      expect(screen.getByLabelText('דגם או יצרן')).toHaveValue('MAZDA')
      fireEvent.click(screen.getByRole('button', { name: 'חיפוש במאגר' }))
      fireEvent.click(await screen.findByRole('radio', { name: /00999/ }))
      submit()
      expect(search).toHaveBeenCalledWith({ q: 'MAZDA', regYear: '2025' })
      await waitFor(() => expect(onSubmit).toHaveBeenCalled())
      expect(onSubmit.mock.calls[0][0].answer.modelCode).toBe('00999')
    })
  })

  describe('profile_consistency', () => {
    it('offers only the configured groups and the occupation table', () => {
      renderForm('profile_consistency')
      const group = within(screen.getByLabelText('קבוצת זכאות'))
      expect(group.getAllByRole('option').map((o) => o.textContent)).toEqual(['בחירת קבוצה…', 'א', 'ב', 'ג', 'ד'])
      const occupation = within(screen.getByLabelText('עיסוק'))
      expect(occupation.getAllByRole('option')).toHaveLength(OCCUPATIONS.length + 1)
    })

    const tableConflict = { statedGroup: 'א', statedOccupation: 'מנהל/ת מוצר', tableGroup: 'ג' }

    it('requires a group and sends a null occupation when it is unchanged', async () => {
      const onSubmit = renderForm('profile_consistency', tableConflict)
      submit()
      expect(screen.getByRole('alert')).toHaveTextContent('יש לבחור קבוצה')
      fireEvent.change(screen.getByLabelText('קבוצת זכאות'), { target: { value: 'ג' } })
      submit()
      await waitFor(() =>
        expect(onSubmit).toHaveBeenCalledWith({
          kind: 'profile_consistency',
          answer: { group: 'ג', occupation: null },
          note: null,
        }),
      )
    })
  })

  describe('profile_consistency with an occupation outside the table', () => {
    it('requires a table occupation, since only one can settle the conflict (BR-13)', async () => {
      const onSubmit = renderForm('profile_consistency', {
        statedGroup: 'ג',
        statedOccupation: 'שף/ית',
        tableGroup: null,
      })
      fireEvent.change(screen.getByLabelText('קבוצת זכאות'), { target: { value: 'ג' } })
      submit()
      expect(screen.getByRole('alert')).toHaveTextContent('יש לבחור עיסוק מהטבלה')
      expect(onSubmit).not.toHaveBeenCalled()

      fireEvent.change(screen.getByLabelText('עיסוק'), { target: { value: 'מנהל/ת מוצר' } })
      submit()
      await waitFor(() =>
        expect(onSubmit).toHaveBeenCalledWith({
          kind: 'profile_consistency',
          answer: { group: 'ג', occupation: 'מנהל/ת מוצר' },
          note: null,
        }),
      )
    })
  })

  describe('free_text', () => {
    it('requires a non-empty note and has no separate note field', async () => {
      const onSubmit = renderForm('free_text')
      expect(screen.queryByLabelText(/הערה לעובד/)).not.toBeInTheDocument()
      fireEvent.change(screen.getByLabelText('התשובה לעובד/ת'), { target: { value: '   ' } })
      submit()
      expect(screen.getByRole('alert')).toHaveTextContent('יש לכתוב תשובה')
      expect(onSubmit).not.toHaveBeenCalled()

      fireEvent.change(screen.getByLabelText('התשובה לעובד/ת'), { target: { value: 'הרכב יגיע בעוד חודש' } })
      submit()
      await waitFor(() =>
        expect(onSubmit).toHaveBeenCalledWith({ kind: 'free_text', answer: {}, note: 'הרכב יגיע בעוד חודש' }),
      )
    })
  })
})
