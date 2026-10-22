import { render, screen, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { ComparisonTable } from '../components/ComparisonTable'
import { fixture, type FixtureKey } from './fixtures'

function row(name: string): HTMLElement {
  return screen.getByRole('rowheader', { name }).closest('tr') as HTMLElement
}

function cells(name: string): string[] {
  return within(row(name))
    .getAllByRole('cell')
    .map((cell) => cell.textContent ?? '')
}

interface Reference {
  key: FixtureKey
  todayLabel: string
  altLabel: string
  today: string
  alt: string
  diff: string
  reason: string
  explanation: string
  cost: [string, string]
  participation: [string, string]
  valueOfUse: [string, string]
  bonus: [string, string]
  familyShare: string
}

// PLAN.md §10: every display value must equal the `חישובים` sheet.
const REFERENCES: Reference[] = [
  {
    key: 'E-001',
    todayLabel: 'COROLLA CROSS (2025)',
    altLabel: 'ATTO 3 (2025)',
    today: '11,032 ₪',
    alt: '11,693 ₪',
    diff: '+661 ₪',
    reason: 'הרכב מהקבוצה שלך או נמוכה ממנה',
    explanation: 'שווי שימוש 4,070 → 3,130 ₪ · +250 ₪ נטו החזר חשמל (מגולם)',
    cost: ['4,300 ₪ מתוך 4,500 ₪', '4,100 ₪ מתוך 4,500 ₪'],
    participation: ['300 ₪לפי מה שמסרת', '300 ₪ברירת מחדל מהקטלוג'],
    valueOfUse: ['4,070 ₪', '3,130 ₪'],
    bonus: ['—', 'החזר חשמל 440 ₪ ברוטו'],
    familyShare: '—',
  },
  {
    key: 'E-002',
    todayLabel: 'NIRO (2025)',
    altLabel: 'CARNIVAL (2025)',
    today: '8,600 ₪',
    alt: '5,078 ₪',
    diff: '-3,522 ₪',
    reason: 'מסלול ברוכת ילדים (5 ילדים); על הפער מעל התקציב - 50% עובד',
    explanation: 'שווי שימוש 2,950 → 8,120 ₪ · השתתפות 250 → 500 ₪ · חלק העובד בפער המסלול המשפחתי 1,150 ₪',
    cost: ['3,600 ₪ מתוך 3,700 ₪', '6,000 ₪ מתוך 3,700 ₪'],
    participation: ['250 ₪לפי מה שמסרת', '500 ₪ברירת מחדל מהקטלוג'],
    valueOfUse: ['2,950 ₪', '8,120 ₪'],
    bonus: ['—', '—'],
    familyShare: '1,150 ₪',
  },
  {
    key: 'E-003',
    todayLabel: 'ויתור - אחזקת רכב 1,500 ₪',
    altLabel: 'MG4 (2025)',
    today: '15,047 ₪',
    alt: '13,109 ₪',
    diff: '-1,938 ₪',
    reason: 'הרכב מהקבוצה שלך או נמוכה ממנה',
    explanation: 'נוסף שווי שימוש 2,430 ₪ ובוטלה אחזקה 1,500 ₪ · +250 ₪ נטו החזר חשמל (מגולם) · השתתפות 0 → 250 ₪',
    cost: ['—', '3,550 ₪ מתוך 3,700 ₪'],
    participation: ['—', '250 ₪ברירת מחדל מהקטלוג'],
    valueOfUse: ['—', '2,430 ₪'],
    bonus: ['אחזקת רכב 1,500 ₪', 'החזר חשמל 473 ₪ ברוטו'],
    familyShare: '—',
  },
  {
    key: 'E-004',
    todayLabel: 'TUCSON (2025)',
    altLabel: 'EV3 (2025)',
    today: '10,693 ₪',
    alt: '11,900 ₪',
    diff: '+1,207 ₪',
    reason: 'הרכב מהקבוצה שלך או נמוכה ממנה',
    explanation: 'שווי שימוש 4,790 → 2,930 ₪ · +250 ₪ נטו החזר חשמל (מגולם) · השתתפות 400 → 300 ₪',
    cost: ['4,450 ₪ מתוך 4,500 ₪', '4,350 ₪ מתוך 4,500 ₪'],
    participation: ['400 ₪לפי מה שמסרת', '300 ₪ברירת מחדל מהקטלוג'],
    valueOfUse: ['4,790 ₪', '2,930 ₪'],
    bonus: ['—', 'החזר חשמל 440 ₪ ברוטו'],
    familyShare: '—',
  },
  {
    key: 'E-005',
    todayLabel: 'MAZDA 3 (2025)',
    altLabel: 'ויתור - אחזקת רכב 2,000 ₪',
    today: '14,244 ₪',
    alt: '17,806 ₪',
    diff: '+3,562 ₪',
    reason: 'העיסוק מאפשר ויתור',
    explanation: 'בוטל שווי שימוש 4,570 ₪, נוספה אחזקה 2,000 ₪ (חייבת במס) · השתתפות 350 → 0 ₪',
    cost: ['4,200 ₪ מתוך 4,500 ₪', '—'],
    participation: ['350 ₪לפי מה שמסרת', '—'],
    valueOfUse: ['4,570 ₪', '—'],
    bonus: ['—', 'אחזקת רכב 2,000 ₪'],
    familyShare: '—',
  },
  {
    key: 'E-006',
    todayLabel: 'OCTAVIA (2025)',
    altLabel: 'MODEL 3 (2025)',
    today: '17,073 ₪',
    alt: '17,794 ₪',
    diff: '+721 ₪',
    reason: 'הרכב מהקבוצה שלך או נמוכה ממנה',
    explanation: 'שווי שימוש 5,150 → 4,150 ₪ · +250 ₪ נטו החזר חשמל (מגולם)',
    cost: ['5,000 ₪ מתוך 5,200 ₪', '5,100 ₪ מתוך 5,200 ₪'],
    participation: ['500 ₪לפי מה שמסרת', '500 ₪ברירת מחדל מהקטלוג'],
    valueOfUse: ['5,150 ₪', '4,150 ₪'],
    bonus: ['—', 'החזר חשמל 473 ₪ ברוטו'],
    familyShare: '—',
  },
]

describe('ComparisonTable - the six reference employees (UIE-02)', () => {
  it.each(REFERENCES)('$key renders every comparison field', (ref) => {
    render(<ComparisonTable conversation={fixture(ref.key)} />)

    const headers = screen.getAllByRole('columnheader').map((h) => h.textContent)
    expect(headers[0]).toContain(ref.todayLabel)
    expect(headers[1]).toContain(ref.altLabel)

    expect(cells('זכאות')[1]).toContain('זכאי/ת')
    expect(cells('זכאות')[1]).toContain(ref.reason)
    expect(cells('עלות לחברה מול תקציב')).toEqual(ref.cost)
    expect(cells('השתתפות עובד')).toEqual(ref.participation)
    expect(cells('שווי שימוש')).toEqual(ref.valueOfUse)
    expect(cells('החזר חשמל / אחזקה')).toEqual(ref.bonus)
    expect(cells('חלק העובד בפער המסלול')[1]).toBe(ref.familyShare)
    expect(cells('נטו משוער')).toEqual([ref.today, ref.alt])
    expect(cells('הפרש מול היום')[1]).toContain(ref.diff)

    const explanation = cells('הסבר')[1]
    expect(explanation).toContain(
      `נטו היום ${ref.today} → עם ${ref.altLabel} ${ref.alt} · הפרש ${ref.diff} בחודש`,
    )
    expect(explanation).toContain(`${ref.reason} · ${ref.explanation}`)
  })

  it('shows the diff direction in words, not only by colour (UIE-03)', () => {
    render(<ComparisonTable conversation={fixture('E-002')} />)
    expect(cells('הפרש מול היום')[1]).toContain('ירידה בנטו')
  })

  it('offers an expandable breakdown for today and each alternative (CALC-12)', () => {
    render(<ComparisonTable conversation={fixture('E-001')} />)
    expect(screen.getAllByText('פירוט החישוב')).toHaveLength(2)
    expect(screen.getAllByText('מס הכנסה')).toHaveLength(2)
  })
})

describe('ComparisonTable - states beyond the references', () => {
  it("X15: today's own electric bonus is visible and the diff is +229", () => {
    render(<ComparisonTable conversation={fixture('X15')} />)
    expect(cells('החזר חשמל / אחזקה')).toEqual([
      'החזר חשמל 440 ₪ ברוטו',
      'החזר חשמל 440 ₪ ברוטו',
    ])
    expect(cells('נטו משוער')).toEqual(['11,816 ₪', '12,045 ₪'])
    expect(cells('הפרש מול היום')[1]).toContain('+229 ₪')
  })

  it('an ineligible alternative shows its reason and no net', () => {
    render(<ComparisonTable conversation={fixture('ineligible')} />)
    const eligibility = cells('זכאות')[1]
    expect(eligibility).toContain('לא זכאי/ת')
    expect(eligibility).toContain('הרכב מקבוצה גבוהה מקבוצת הזכאות שלך')
    expect(cells('נטו משוער')[1]).toBe('לא מוצג')
    expect(cells('הפרש מול היום')[1]).toBe('—')
    expect(cells('עלות לחברה מול תקציב')[1]).toBe('5,100 ₪ מתוך 4,500 ₪')
  })

  it('a refused waiver shows the exact field-role reason and no maintenance amount', () => {
    render(<ComparisonTable conversation={fixture('waiverRefused')} />)
    expect(cells('זכאות')[1]).toContain('תפקיד שטח - רכב חובה, אין ויתור')
    expect(cells('החזר חשמל / אחזקה')[1]).toBe('—')
    expect(cells('נטו משוער')[1]).toBe('לא מוצג')
  })

  it('a pending alternative shows the pending badge, today, and no alternative net', () => {
    render(<ComparisonTable conversation={fixture('pending')} />)
    expect(cells('זכאות')[1]).toContain('ממתין לתשובת הנציג')
    expect(cells('נטו משוער')).toEqual(['11,032 ₪', 'לא מוצג'])
    expect(screen.queryByText(/11,693/)).not.toBeInTheDocument()
  })

  it('renders several alternatives side by side', () => {
    render(<ComparisonTable conversation={fixture('multi')} />)
    expect(screen.getAllByRole('columnheader')).toHaveLength(5)
  })

  it('lists the missing fields in Hebrew before today can be computed', () => {
    render(<ComparisonTable conversation={fixture('empty')} />)
    expect(screen.getByText('כדי לחשב את המצב היום חסרים:')).toBeInTheDocument()
    expect(screen.getByText('שכר בסיס')).toBeInTheDocument()
    expect(screen.getByText('המצב היום (רכב / ויתור / אין רכב)')).toBeInTheDocument()
    expect(screen.queryByRole('table')).not.toBeInTheDocument()
  })

  it('explains why today waits when a family car depends on an unconfirmed group (BR-13)', () => {
    const conversation = fixture('empty')
    conversation.missingFields = []
    conversation.profileConsistency = { status: 'mismatch', tableGroup: 'ג' }
    render(<ComparisonTable conversation={conversation} />)
    expect(screen.getByText(/החישוב יופיע אחרי שהקבוצה תאושר/)).toBeInTheDocument()
    expect(screen.queryByRole('table')).not.toBeInTheDocument()
  })

  it('shows "several matching vehicles" for a calculation-resolved current car (Q5(i))', () => {
    const conversation = fixture('E-001')
    conversation.current = {
      kind: 'resolved_vehicle',
      regYear: '2025',
      vehicleTypeCode: '1',
      manufacturerCode: '00413',
      modelCode: '00296',
      participation: '300',
      equivalentKeys: [
        { regYear: '2025', vehicleTypeCode: '1', manufacturerCode: '00413', modelCode: '00575' },
      ],
    }
    render(<ComparisonTable conversation={conversation} />)
    expect(screen.getAllByRole('columnheader')[0]).toHaveTextContent(
      'כמה רכבים תואמים במאגר; החישוב זהה לכולם',
    )
  })
})
