import { expect, test } from '@playwright/test'
import { he, STATUS_LABELS } from '../src/strings.he'
import { cell, chatLog, columnHeader, openNewConversation, say, shekel } from './support'

// The six reference employees of SPEC.md ("נטו ייחוס"), driven through the chat
// exactly as an employee types them. Expected values are SPEC.md's own numbers and
// "למה" lines; covers car -> EV, family track, waiver -> car and car -> waiver.
interface Reference {
  id: string
  messages: [profile: string, today: string, ask: string]
  todayLabel: string
  altLabel: string
  todayNet: string
  altNet: string
  diff: string
  reason: string
  explanation: string
  todayBonus: string
  altBonus: string
  todayValueOfUse: string
  altValueOfUse: string
  altCost: string
  altParticipation: string
  altFamilyShare: string
}

const NONE = he.comparison.none

const REFERENCES: Reference[] = [
  {
    id: 'E-001 נועה לוי: COROLLA CROSS → ATTO 3',
    messages: [
      'קבוצה ג, מנהל/ת מוצר, בסיס 18500, עמלות 0, בונוס 0, פנסיה 6%, קרן השתלמות 2.5%, 2.75 נקודות זיכוי, 2 ילדים',
      'היום יש לי COROLLA CROSS, שנת 2025, השתתפות 300',
      'מעניין אותי ATTO 3, מה ישתנה בנטו?',
    ],
    todayLabel: 'COROLLA CROSS (2025)',
    altLabel: 'ATTO 3 (2025)',
    todayNet: '11,032',
    altNet: '11,693',
    diff: '+661',
    reason: 'הרכב מהקבוצה שלך או נמוכה ממנה',
    explanation: 'שווי שימוש 4,070 → 3,130 ₪ · +250 ₪ נטו החזר חשמל (מגולם)',
    todayBonus: NONE,
    altBonus: 'החזר חשמל 440 ₪ ברוטו (מגולם)',
    todayValueOfUse: '4,070 ₪',
    altValueOfUse: '3,130 ₪',
    altCost: '4,100 ₪ מתוך 4,500 ₪',
    altParticipation: '300 ₪',
    altFamilyShare: NONE,
  },
  {
    id: 'E-002 דוד כהן: NIRO → CARNIVAL (מסלול ברוכת ילדים)',
    messages: [
      'קבוצה ב, נציג/ת מכירות שטח, בסיס 9800, עמלות 2400, בונוס 0, פנסיה 6%, קרן השתלמות 0%, 2.25 נקודות זיכוי, 5 ילדים',
      'היום יש לי NIRO, שנת 2025, השתתפות 250',
      'אני רוצה לבדוק CARNIVAL במסלול ברוכת ילדים',
    ],
    todayLabel: 'NIRO (2025)',
    altLabel: 'CARNIVAL (2025)',
    todayNet: '8,600',
    altNet: '5,078',
    diff: '-3,522',
    reason: 'מסלול ברוכת ילדים (5 ילדים); על הפער מעל התקציב - 50% עובד',
    explanation:
      'שווי שימוש 2,950 → 8,120 ₪ · השתתפות 250 → 500 ₪ · חלק העובד בפער המסלול המשפחתי 1,150 ₪',
    todayBonus: NONE,
    altBonus: NONE,
    todayValueOfUse: '2,950 ₪',
    altValueOfUse: '8,120 ₪',
    altCost: '6,000 ₪ מתוך 3,700 ₪',
    altParticipation: '500 ₪',
    altFamilyShare: '1,150 ₪',
  },
  {
    id: 'E-003 רחל פרידמן: ויתור → MG4',
    messages: [
      'קבוצה ב, מפתח/ת תוכנה, בסיס 21000, עמלות 0, בונוס 0, פנסיה 6.5%, קרן השתלמות 2.5%, 2.75 נקודות זיכוי, 0 ילדים',
      'היום אני בויתור, אחזקת רכב 1500',
      'מעניין אותי MG4 החשמלי',
    ],
    todayLabel: 'ויתור - אחזקת רכב 1,500 ₪',
    altLabel: 'MG4 (2025)',
    todayNet: '15,047',
    altNet: '13,109',
    diff: '-1,938',
    reason: 'הרכב מהקבוצה שלך או נמוכה ממנה',
    explanation:
      'נוסף שווי שימוש 2,430 ₪ ובוטלה אחזקה 1,500 ₪ · +250 ₪ נטו החזר חשמל (מגולם) · השתתפות 0 → 250 ₪',
    todayBonus: 'אחזקת רכב 1,500 ₪ (חייבת במס)',
    altBonus: 'החזר חשמל 473 ₪ ברוטו (מגולם)',
    todayValueOfUse: NONE,
    altValueOfUse: '2,430 ₪',
    altCost: '3,550 ₪ מתוך 3,700 ₪',
    altParticipation: '250 ₪',
    altFamilyShare: NONE,
  },
  {
    id: 'E-004 יוסי מזרחי: TUCSON → EV3',
    messages: [
      'קבוצה ג, מנהל/ת אזור מכירות, בסיס 16000, עמלות 3000, בונוס 0, פנסיה 6%, קרן השתלמות 2.5%, 2.25 נקודות זיכוי, 3 ילדים',
      'היום יש לי TUCSON, שנת 2025, השתתפות 400',
      'מעניין אותי EV3 החשמלי',
    ],
    todayLabel: 'TUCSON (2025)',
    altLabel: 'EV3 (2025)',
    todayNet: '10,693',
    altNet: '11,900',
    diff: '+1,207',
    reason: 'הרכב מהקבוצה שלך או נמוכה ממנה',
    explanation: 'שווי שימוש 4,790 → 2,930 ₪ · +250 ₪ נטו החזר חשמל (מגולם) · השתתפות 400 → 300 ₪',
    todayBonus: NONE,
    altBonus: 'החזר חשמל 440 ₪ ברוטו (מגולם)',
    todayValueOfUse: '4,790 ₪',
    altValueOfUse: '2,930 ₪',
    altCost: '4,350 ₪ מתוך 4,500 ₪',
    altParticipation: '300 ₪',
    altFamilyShare: NONE,
  },
  {
    id: 'E-005 מיכל אברהם: MAZDA 3 → ויתור',
    messages: [
      'קבוצה ג, מנהל/ת פיתוח, בסיס 27000, עמלות 0, בונוס 0, פנסיה 7%, קרן השתלמות 2.5%, 2.75 נקודות זיכוי, 1 ילדים',
      'היום יש לי MAZDA 3, שנת 2025, השתתפות 350',
      'אני רוצה לוותר על הרכב ולקבל אחזקה',
    ],
    todayLabel: 'MAZDA 3 (2025)',
    altLabel: 'ויתור - אחזקת רכב 2,000 ₪',
    todayNet: '14,244',
    altNet: '17,806',
    diff: '+3,562',
    reason: 'העיסוק מאפשר ויתור',
    explanation: 'בוטל שווי שימוש 4,570 ₪, נוספה אחזקה 2,000 ₪ (חייבת במס) · השתתפות 350 → 0 ₪',
    todayBonus: NONE,
    altBonus: 'אחזקת רכב 2,000 ₪ (חייבת במס)',
    todayValueOfUse: '4,570 ₪',
    altValueOfUse: NONE,
    altCost: he.comparison.noCost,
    altParticipation: NONE,
    altFamilyShare: NONE,
  },
  {
    id: 'E-006 אלי שמעון: OCTAVIA → MODEL 3',
    messages: [
      'קבוצה ד, מנהל/ת מחלקה, בסיס 32000, עמלות 0, בונוס 2000, פנסיה 6%, קרן השתלמות 2.5%, 2.25 נקודות זיכוי, 4 ילדים',
      'היום יש לי OCTAVIA, שנת 2025, השתתפות 500',
      'מעניין אותי MODEL 3 של טסלה',
    ],
    todayLabel: 'OCTAVIA (2025)',
    altLabel: 'MODEL 3 (2025)',
    todayNet: '17,073',
    altNet: '17,794',
    diff: '+721',
    reason: 'הרכב מהקבוצה שלך או נמוכה ממנה',
    explanation: 'שווי שימוש 5,150 → 4,150 ₪ · +250 ₪ נטו החזר חשמל (מגולם)',
    todayBonus: NONE,
    altBonus: 'החזר חשמל 473 ₪ ברוטו (מגולם)',
    todayValueOfUse: '5,150 ₪',
    altValueOfUse: '4,150 ₪',
    altCost: '5,100 ₪ מתוך 5,200 ₪',
    altParticipation: '500 ₪',
    altFamilyShare: NONE,
  },
]

for (const ref of REFERENCES) {
  test(ref.id, async ({ page }) => {
    await openNewConversation(page)
    for (const message of ref.messages) await say(page, message)

    const assertComparison = async () => {
      await expect(columnHeader(page, 0)).toContainText(ref.todayLabel)
      await expect(columnHeader(page, 1)).toContainText(ref.altLabel)

      await expect(cell(page, 'eligibility', 1)).toContainText(STATUS_LABELS.ok)
      await expect(cell(page, 'eligibility', 1)).toContainText(ref.reason)
      await expect(cell(page, 'cost', 1)).toHaveText(ref.altCost)
      await expect(cell(page, 'participation', 1)).toContainText(ref.altParticipation)
      await expect(cell(page, 'valueOfUse', 0)).toHaveText(ref.todayValueOfUse)
      await expect(cell(page, 'valueOfUse', 1)).toHaveText(ref.altValueOfUse)
      await expect(cell(page, 'bonus', 0)).toHaveText(ref.todayBonus)
      await expect(cell(page, 'bonus', 1)).toHaveText(ref.altBonus)
      await expect(cell(page, 'familyShare', 1)).toHaveText(ref.altFamilyShare)

      await expect(cell(page, 'net', 0)).toHaveText(shekel(ref.todayNet))
      await expect(cell(page, 'net', 1)).toHaveText(shekel(ref.altNet))
      await expect(cell(page, 'diff', 1)).toContainText(shekel(ref.diff))

      // UIE-02: the two-line plain-language explanation.
      const explanation = cell(page, 'explanation', 1).locator('.explanation-line')
      await expect(explanation).toHaveCount(2)
      await expect(explanation.nth(0)).toHaveText(
        `נטו היום ${shekel(ref.todayNet)} → עם ${ref.altLabel} ${shekel(ref.altNet)} · הפרש ${shekel(ref.diff)} בחודש`,
      )
      await expect(explanation.nth(1)).toHaveText(`${ref.reason} · ${ref.explanation}`)
    }

    await assertComparison()

    // UIE-06/UIR-04: a refresh restores the same conversation and comparison.
    await page.reload()
    await assertComparison()
    for (const message of ref.messages) {
      await expect(chatLog(page).filter({ hasText: message })).toHaveCount(1)
    }
  })
}
