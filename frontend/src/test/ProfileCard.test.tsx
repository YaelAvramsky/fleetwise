import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import type { Occupation } from '../api/types'
import { ProfileCard } from '../components/ProfileCard'
import { groupsFrom } from '../viewModel'
import { fixture } from './fixtures'

const OCCUPATIONS: Occupation[] = [
  { name: 'מנהל/ת מוצר', group: 'ג', carMandatory: false, waiverAllowed: true, maintenanceAmount: 2000 },
  { name: 'מפתח/ת תוכנה', group: 'ב', carMandatory: false, waiverAllowed: true, maintenanceAmount: 1500 },
  { name: 'מנהל/ת מחלקה', group: 'ד', carMandatory: false, waiverAllowed: true, maintenanceAmount: 2600 },
  { name: 'נהג/ת הפצה', group: 'א', carMandatory: true, waiverAllowed: false, maintenanceAmount: null },
]

function renderCard(consistency = fixture('E-001').profileConsistency) {
  const onSave = vi.fn().mockResolvedValue(undefined)
  render(
    <ProfileCard
      profile={fixture('E-001').profile}
      consistency={consistency}
      occupations={OCCUPATIONS}
      disabled={false}
      onSave={onSave}
    />,
  )
  return onSave
}

describe('ProfileCard (UIE-05, AGENT-10)', () => {
  it('shows the stored values', () => {
    renderCard()
    expect(screen.getByText('18500')).toBeInTheDocument()
    expect(screen.getByText('מנהל/ת מוצר')).toBeInTheDocument()
  })

  it('correcting the salary sends the full corrected profile', async () => {
    const onSave = renderCard()
    fireEvent.click(screen.getByRole('button', { name: 'עריכה' }))
    fireEvent.change(screen.getByLabelText('שכר בסיס חודשי (₪)'), { target: { value: '19000' } })
    fireEvent.click(screen.getByRole('button', { name: 'שמירה' }))
    await waitFor(() =>
      expect(onSave).toHaveBeenCalledWith(
        expect.objectContaining({ baseSalary: '19000', group: 'ג', occupation: 'מנהל/ת מוצר' }),
      ),
    )
  })

  it('blocks a percentage above 100 and a negative amount', () => {
    const onSave = renderCard()
    fireEvent.click(screen.getByRole('button', { name: 'עריכה' }))
    fireEvent.change(screen.getByLabelText('פנסיה עובד (%)'), { target: { value: '160' } })
    fireEvent.change(screen.getByLabelText('בונוס (₪)'), { target: { value: '-1' } })
    fireEvent.click(screen.getByRole('button', { name: 'שמירה' }))
    expect(screen.getByText('יש להזין אחוז בין 0 ל-100')).toBeInTheDocument()
    expect(screen.getByText('יש להזין מספר אי-שלילי')).toBeInTheDocument()
    expect(onSave).not.toHaveBeenCalled()
  })

  it('on a group/occupation conflict, offers the table group as a one-click correction (BR-13)', async () => {
    const onSave = renderCard({ status: 'mismatch', tableGroup: 'ג' })
    expect(screen.getByRole('alert')).toHaveTextContent('שייך/ת לקבוצה ג')
    fireEvent.click(screen.getByRole('button', { name: 'תיקון לקבוצה ג' }))
    await waitFor(() => expect(onSave).toHaveBeenCalledWith({ group: 'ג' }))
  })

  it('derives the selectable groups from the loaded occupation table, in Hebrew order', () => {
    expect(groupsFrom(OCCUPATIONS)).toEqual(['א', 'ב', 'ג', 'ד'])
  })
})
