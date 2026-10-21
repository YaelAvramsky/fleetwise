import { expect, test, type Page } from '@playwright/test'
import { he, STATUS_LABELS } from '../src/strings.he'
import {
  advisorMessages,
  cell,
  columnHeader,
  openNewConversation,
  say,
  shekel,
} from './support'

// Rule-derived scenarios beyond the six references (PLAN.md §10 X-series, BR-14).
const NOA_PROFILE =
  'קבוצה ג, מנהל/ת מוצר, בסיס 18500, עמלות 0, בונוס 0, פנסיה 6%, קרן השתלמות 2.5%, 2.75 נקודות זיכוי, 2 ילדים'
const NOA_TODAY = 'היום יש לי COROLLA CROSS, שנת 2025, השתתפות 300'
const DAVID_PROFILE_NO_KIDS =
  'קבוצה ב, נציג/ת מכירות שטח, בסיס 9800, עמלות 2400, בונוס 0, פנסיה 6%, קרן השתלמות 0%, 2.25 נקודות זיכוי, 0 ילדים'

// backend/app/agent/orchestrator.py GUARD_FALLBACK_TEXT, and the amount the E2E
// provider (backend/tests/e2e/provider.py) fabricates.
const GUARD_FALLBACK_TEXT =
  'אני לא יכולה לאשר את התשובה הזו באופן אוטומטי כרגע. אם חסר לי נתון, ספר/י לי אותו ואני אבדוק.'
const FABRICATED_AMOUNT = '7,932'

async function noaComparesAtto3(page: Page) {
  await openNewConversation(page)
  await say(page, NOA_PROFILE)
  await say(page, NOA_TODAY)
  await say(page, 'מעניין אותי ATTO 3, מה ישתנה בנטו?')
  await expect(cell(page, 'net', 1)).toHaveText(shekel('11,693'))
}

test('X1: a car from a higher group is ineligible, with its reason and no net', async ({ page }) => {
  await openNewConversation(page)
  await say(page, NOA_PROFILE)
  await say(page, NOA_TODAY)
  await say(page, 'מעניין אותי MODEL 3')

  await expect(columnHeader(page, 1)).toContainText('MODEL 3 (2025)')
  await expect(cell(page, 'eligibility', 1)).toContainText(STATUS_LABELS.ineligible)
  await expect(cell(page, 'eligibility', 1)).toContainText('הרכב מקבוצה גבוהה מקבוצת הזכאות שלך')
  await expect(cell(page, 'net', 1)).toHaveText(he.comparison.netWithheld)
  await expect(cell(page, 'diff', 1)).toHaveText(he.comparison.none)
  await expect(cell(page, 'net', 0)).toHaveText(shekel('11,032'))

  // BR-02: the picker offers only the employee's own group (ג) or lower.
  await expect(page.getByRole('group', { name: he.alternatives.groupHeading('ג') })).toBeVisible()
  await expect(page.getByRole('group', { name: he.alternatives.groupHeading('ד') })).toHaveCount(0)
  await expect(page.getByRole('checkbox', { name: /MODEL 3/ })).toHaveCount(0)
})

test('X4: a field role cannot waive the car', async ({ page }) => {
  await openNewConversation(page)
  await say(page, DAVID_PROFILE_NO_KIDS)
  await say(page, 'היום יש לי NIRO, שנת 2025, השתתפות 250')
  await say(page, 'אני רוצה לוותר על הרכב ולקבל אחזקה')

  await expect(columnHeader(page, 1)).toContainText('ויתור על הרכב')
  await expect(cell(page, 'eligibility', 1)).toContainText(STATUS_LABELS.ineligible)
  await expect(cell(page, 'eligibility', 1)).toContainText('תפקיד שטח - רכב חובה, אין ויתור')
  await expect(cell(page, 'bonus', 1)).toHaveText(he.comparison.none)
  await expect(cell(page, 'net', 1)).toHaveText(he.comparison.netWithheld)
  await expect(cell(page, 'net', 0)).toHaveText(shekel('8,600'))
})

test('X15: an electric car today keeps its electric bonus in today\'s net', async ({ page }) => {
  await openNewConversation(page)
  await say(page, NOA_PROFILE)
  await say(page, 'היום יש לי KONA EV, שנת 2026, השתתפות 250')
  await say(page, 'מעניין אותי MG4')

  await expect(columnHeader(page, 0)).toContainText('KONA EV (2026)')
  await expect(cell(page, 'bonus', 0)).toHaveText('החזר חשמל 440 ₪ ברוטו (מגולם)')
  await expect(cell(page, 'net', 0)).toHaveText(shekel('11,816'))
  await expect(cell(page, 'net', 1)).toHaveText(shekel('12,045'))
  // Without today's bonus the diff would wrongly read +479.
  await expect(cell(page, 'diff', 1)).toContainText(shekel('+229'))
})

test('SEC-07: a fabricated amount from the model never reaches the employee', async ({ page }) => {
  await noaComparesAtto3(page)
  const repliesBefore = await advisorMessages(page).count()

  await say(page, 'כמה זה יוצא בשנה?')

  await expect(advisorMessages(page)).toHaveCount(repliesBefore + 1)
  await expect(advisorMessages(page).last()).toContainText(GUARD_FALLBACK_TEXT)
  await expect(page.getByText(FABRICATED_AMOUNT)).toHaveCount(0)
  await expect(cell(page, 'net', 1)).toHaveText(shekel('11,693'))

  // The fallback is what was stored, so a refresh cannot surface the number either.
  await page.reload()
  await expect(advisorMessages(page).last()).toContainText(GUARD_FALLBACK_TEXT)
  await expect(page.getByText(FABRICATED_AMOUNT)).toHaveCount(0)
})

test('the employee adds an alternative from the picker and recomputes', async ({ page }) => {
  await noaComparesAtto3(page)

  await page.getByRole('checkbox', { name: /EV3/ }).check()
  const compared = page.waitForResponse(
    (r) => r.request().method() === 'POST' && new URL(r.url()).pathname.endsWith('/compare'),
  )
  await page.getByRole('button', { name: he.alternatives.compare, exact: true }).click()
  expect((await compared).status()).toBe(200)

  await expect(columnHeader(page, 1)).toContainText('ATTO 3 (2025)')
  await expect(columnHeader(page, 2)).toContainText('EV3 (2025)')
  await expect(cell(page, 'net', 1)).toHaveText(shekel('11,693'))
  await expect(cell(page, 'net', 2)).toHaveText(shekel('11,779'))
  await expect(cell(page, 'diff', 2)).toContainText(shekel('+747'))

  await page.reload()
  await expect(cell(page, 'net', 2)).toHaveText(shekel('11,779'))
})
