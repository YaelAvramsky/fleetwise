import AxeBuilder from '@axe-core/playwright'
import { expect, test, type Page } from '@playwright/test'
import { he, rep, STATUS_LABELS } from '../src/strings.he'
import { cell, openNewConversation, repQuestionItems, say, shekel, signInAsRep } from './support'

// NFR-01: both screens, empty and populated, at phone and desktop width. Any
// serious or critical WCAG 2.1 A/AA violation fails, and so does a page that
// scrolls sideways (a wide table may scroll inside its own container).
// The stylesheet follows prefers-color-scheme, so the dark theme's contrast is checked too.
const VIEWPORTS = [
  { name: '375 px', width: 375, height: 812, colorScheme: 'light' },
  { name: '1440 px', width: 1440, height: 900, colorScheme: 'light' },
  { name: '1440 px, dark theme', width: 1440, height: 900, colorScheme: 'dark' },
] as const

const NOA_PROFILE =
  'קבוצה ג, מנהל/ת מוצר, בסיס 18500, עמלות 0, בונוס 0, פנסיה 6%, קרן השתלמות 2.5%, 2.75 נקודות זיכוי, 2 ילדים'
// EV3, not ATTO 3: rep-escalation.spec.ts finds its own question by its title in
// the shared database, so this spec disputes a different car.
const QUESTION_TEXT = 'העובד/ת מערער/ת על סכום ההשתתפות עבור EV3 (2025)'

async function expectAccessible(page: Page, state: string) {
  const results = await new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'])
    .analyze()
  const blocking = results.violations
    .filter((violation) => violation.impact === 'serious' || violation.impact === 'critical')
    .map((violation) => `${violation.id}: ${violation.nodes.map((n) => n.target.join(' ')).join(' | ')}`)
  expect(blocking, `axe on ${state}`).toEqual([])
}

async function expectNoSidewaysScroll(page: Page, state: string) {
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  )
  expect(overflow, `horizontal overflow on ${state}`).toBeLessThanOrEqual(0)
}

async function check(page: Page, state: string) {
  await expectAccessible(page, state)
  await expectNoSidewaysScroll(page, state)
}

for (const viewport of VIEWPORTS) {
  test.describe(`at ${viewport.name}`, () => {
    test.use({
      viewport: { width: viewport.width, height: viewport.height },
      colorScheme: viewport.colorScheme,
    })

    test('both screens pass axe and fit the width', async ({ page, browser }, testInfo) => {
      await openNewConversation(page)
      await check(page, 'the new employee conversation')

      await say(page, NOA_PROFILE)
      await say(page, 'היום יש לי COROLLA CROSS, שנת 2025, השתתפות 300')
      await say(page, 'מעניין אותי EV3, מה ישתנה בנטו?')
      await expect(cell(page, 'net', 1)).toHaveText(shekel('11,779'))
      await page.getByText(he.comparison.breakdown).first().click()
      await check(page, 'the employee comparison with a breakdown open')

      await say(page, 'ההשתתפות לא נכונה, זו טעות')
      await expect(cell(page, 'eligibility', 1)).toContainText(STATUS_LABELS.pending_rep)
      await check(page, 'the employee comparison waiting for the rep')

      const repContext = await browser.newContext({
        baseURL: testInfo.project.use.baseURL,
        locale: 'he-IL',
        viewport: { width: viewport.width, height: viewport.height },
        colorScheme: viewport.colorScheme,
      })
      const repPage = await repContext.newPage()
      await repPage.goto('/rep')
      await check(repPage, 'the rep token prompt')

      await signInAsRep(repPage)
      const item = repQuestionItems(repPage).filter({ hasText: QUESTION_TEXT })
      await expect(item).toHaveCount(1)
      await check(repPage, 'the rep question list')

      await item.click()
      await expect(repPage.getByRole('region', { name: rep.contextTitle })).toBeVisible()
      await check(repPage, 'the rep question with its answer form')

      // Answer it, so no open question is left for the other specs.
      await repPage.getByLabel(rep.answer.amount).fill('350')
      await repPage.getByRole('button', { name: rep.answer.submit, exact: true }).click()
      await expect(repPage.getByText(rep.answered.title)).toBeVisible()
      await check(repPage, 'the answered rep question')
      await repContext.close()
    })
  })
}
