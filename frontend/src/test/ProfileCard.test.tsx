import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import type { Occupation, ProfileState } from '../api/types'
import { ProfileCard } from '../components/ProfileCard'
import { groupsFrom } from '../viewModel'
import { fixture } from './fixtures'

const OCCUPATIONS: Occupation[] = [
  { name: 'מנהל/ת מוצר', group: 'ג', carMandatory: false, waiverAllowed: true, maintenanceAmount: 2000 },
  { name: 'מפתח/ת תוכנה', group: 'ב', carMandatory: false, waiverAllowed: true, maintenanceAmount: 1500 },
  { name: 'מנהל/ת מחלקה', group: 'ד', carMandatory: false, waiverAllowed: true, maintenanceAmount: 2600 },
  { name: 'נהג/ת הפצה', group: 'א', carMandatory: true, waiverAllowed: false, maintenanceAmount: null },
]

// The decimal strings the chat path stores (the advisor parses "18500" as 18500.0).
const CHAT_PROFILE: ProfileState = {
  ...fixture('E-001').profile,
  baseSalary: '18500.0',
  commissions: '0.0',
  bonus: '0',
  pensionRatePercent: '6.0',
  studyFundRatePercent: '2.5',
  creditPoints: '2.75',
  childrenUpToMaxAge: 2,
}

function renderCard(
  consistency = fixture('E-001').profileConsistency,
  profile: ProfileState = fixture('E-001').profile,
) {
  const onSave = vi.fn().mockResolvedValue(undefined)
  render(
    <ProfileCard
      profile={profile}
      consistency={consistency}
      occupations={OCCUPATIONS}
      disabled={false}
      onSave={onSave}
    />,
  )
  return onSave
}

describe('ProfileCard (UIE-05, AGENT-10)', () => {
  it('shows every amount, rate and count in display format, never as a raw decimal', () => {
    renderCard(undefined, CHAT_PROFILE)
    const value = (label: string) =>
      screen.getByText(label, { selector: 'dt' }).parentElement?.querySelector('dd')?.textContent
    expect(value('שכר בסיס חודשי (₪)')).toBe('18,500')
    expect(value('עמלות (₪)')).toBe('0')
    expect(value('בונוס (₪)')).toBe('0')
    expect(value('פנסיה עובד (%)')).toBe('6')
    expect(value('קרן השתלמות עובד (%)')).toBe('2.5')
    expect(value('נקודות זיכוי')).toBe('2.75')
    expect(value('ילדים עד גיל 23')).toBe('2')
    expect(screen.getByText('מנהל/ת מוצר')).toBeInTheDocument()
    expect(document.body.textContent).not.toMatch(/\d\.0\b/)
  })

  it('opens the editor with plain numbers, not "18500.0"', () => {
    renderCard(undefined, CHAT_PROFILE)
    fireEvent.click(screen.getByRole('button', { name: 'עריכה' }))
    expect(screen.getByLabelText('שכר בסיס חודשי (₪)')).toHaveValue('18500')
    expect(screen.getByLabelText('פנסיה עובד (%)')).toHaveValue('6')
    expect(screen.getByLabelText('נקודות זיכוי')).toHaveValue('2.75')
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
