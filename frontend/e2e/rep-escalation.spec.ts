import { expect, test, type Page } from '@playwright/test'
import { he, PARTICIPATION_SOURCE_LABELS, rep, STATUS_LABELS } from '../src/strings.he'
import { POLL_INTERVAL_MS } from '../src/viewModel'
import {
  advisorMessages,
  cell,
  chatLog,
  contextValue,
  conversationIdOf,
  followUps,
  getConversation,
  openNewConversation,
  repQuestionItems,
  say,
  shekel,
  signInAsRep,
} from './support'

// The SPEC script's escalation, end to end in the browser: the employee disputes
// the participation of the car they asked about, the rep answers in their own
// screen, and the employee's comparison resumes from the same point - in two
// employee tabs at once, with exactly one follow-up message, across refreshes.
const QUESTION_TEXT = 'העובד/ת מערער/ת על סכום ההשתתפות עבור ATTO 3 (2025)'
const REP_ANSWER_TEXT = 'סכום ההשתתפות: 350 ₪ · הערה: בתוקף מ-1/1'

async function expectPending(page: Page) {
  await expect(page.getByText(he.waitingForRep(1))).toBeVisible()
  await expect(cell(page, 'eligibility', 1)).toContainText(STATUS_LABELS.pending_rep)
  await expect(cell(page, 'net', 1)).toHaveText(he.comparison.netWithheld)
  await expect(cell(page, 'diff', 1)).toHaveText(he.comparison.none)
  // AGENT-06: today's comparison stays visible while the alternative waits.
  await expect(cell(page, 'net', 0)).toHaveText(shekel('11,032'))
}

async function expectResumed(page: Page) {
  await expect(cell(page, 'net', 1)).toHaveText(shekel('11,643'))
  await expect(cell(page, 'diff', 1)).toContainText(shekel('+611'))
  await expect(cell(page, 'eligibility', 1)).toContainText(STATUS_LABELS.ok)
  await expect(cell(page, 'participation', 1)).toContainText('350 ₪')
  await expect(cell(page, 'participation', 1)).toContainText(PARTICIPATION_SOURCE_LABELS.rep_answer)
  await expect(cell(page, 'net', 0)).toHaveText(shekel('11,032'))
  await expect(chatLog(page).filter({ hasText: REP_ANSWER_TEXT })).toHaveCount(1)
  await expect(followUps(page)).toHaveCount(1)
  await expect(page.getByText(he.waitingForRep(1))).toHaveCount(0)
}

test('employee disputes the participation, the rep answers, the employee resumes once', async ({
  page,
  context,
  browser,
  request,
}, testInfo) => {
  await openNewConversation(page)
  await say(
    page,
    'קבוצה ג, מנהל/ת מוצר, בסיס 18500, עמלות 0, בונוס 0, פנסיה 6%, קרן השתלמות 2.5%, 2.75 נקודות זיכוי, 2 ילדים',
  )
  await say(page, 'היום יש לי COROLLA CROSS, שנת 2025, השתתפות 300')
  await say(page, 'מעניין אותי ATTO 3, מה ישתנה בנטו?')
  await expect(cell(page, 'net', 1)).toHaveText(shekel('11,693'))
  await expect(cell(page, 'participation', 1)).toContainText(
    PARTICIPATION_SOURCE_LABELS.catalogue_default,
  )
  await page.reload()
  await expect(cell(page, 'net', 1)).toHaveText(shekel('11,693'))

  // 1. The employee disputes the catalogue participation -> a rep question.
  await say(page, 'ההשתתפות לא נכונה, זו טעות')
  // SPEC: "חסר לי X, שאלתי את הנציג" - and X9: the disputed net is not repeated.
  await expect(advisorMessages(page).last()).toContainText('שאלתי את הנציג')
  await expect(advisorMessages(page).last()).not.toContainText('11693')
  await expect(advisorMessages(page).last()).not.toContainText('11,693')
  await expectPending(page)
  await page.reload()
  await expectPending(page)

  const conversationId = conversationIdOf(page)
  const before = await getConversation(request, conversationId)
  expect(before.openQuestions).toHaveLength(1)
  const questionId = before.openQuestions[0].id

  // A second employee tab on the same conversation, both polling.
  const secondTab = await context.newPage()
  await secondTab.goto(page.url())
  await expectPending(secondTab)

  // 2. The rep, in a separate browser session, opens and answers the question.
  const repContext = await browser.newContext({ baseURL: testInfo.project.use.baseURL, locale: 'he-IL' })
  const repPage = await repContext.newPage()
  await signInAsRep(repPage)
  const item = repQuestionItems(repPage).filter({ hasText: QUESTION_TEXT })
  await expect(item).toHaveCount(1)
  await item.click()
  await expect(repPage).toHaveURL(new RegExp(`[?&]q=${questionId}`))

  const questionContext = repPage.getByRole('region', { name: rep.contextTitle })
  await expect(contextValue(repPage, rep.contextFields.scenario)).toHaveText(rep.scenarioAlt('ATTO 3 (2025)'))
  await expect(contextValue(repPage, rep.contextFields.carLabel)).toHaveText('ATTO 3 (2025)')
  await expect(contextValue(repPage, rep.contextFields.group)).toHaveText('ג')
  // The rep reads car names, never the internal catalogue id.
  await expect(repPage.getByText(/CAR-\d/)).toHaveCount(0)
  // UIR-05/SEC-02: no salary data reaches the rep screen.
  await expect(repPage.getByText(/18,?500/)).toHaveCount(0)
  await expect(questionContext).not.toContainText(rep.employeeNumber)

  // UIR-04: the selected question survives a rep-side refresh.
  await repPage.reload()
  await expect(repPage.getByRole('heading', { name: QUESTION_TEXT })).toBeVisible()

  await repPage.getByLabel(rep.answer.amount).fill('350')
  await repPage.getByLabel(rep.answer.note).fill('בתוקף מ-1/1')
  await repPage.getByRole('button', { name: rep.answer.submit, exact: true }).click()

  const answered = repPage.getByRole('region', { name: rep.answered.title })
  await expect(answered).toContainText('350 ₪')
  await expect(answered).toContainText('בתוקף מ-1/1')
  await expect(repQuestionItems(repPage).filter({ hasText: QUESTION_TEXT })).toHaveCount(0)
  await repPage.reload()
  await expect(repPage.getByRole('region', { name: rep.answered.title })).toContainText('350 ₪')
  await repPage.getByRole('button', { name: rep.tabs.answered, exact: true }).click()
  await expect(repQuestionItems(repPage).filter({ hasText: QUESTION_TEXT })).toHaveCount(1)

  // 3. Both employee tabs pick the answer up by polling - no reload.
  await expectResumed(page)
  await expectResumed(secondTab)

  // PER-05: after a few more poll cycles there is still exactly one follow-up.
  await page.waitForTimeout(POLL_INTERVAL_MS * 2 + 500)
  await expect(followUps(page)).toHaveCount(1)
  await expect(followUps(secondTab)).toHaveCount(1)
  const after = await getConversation(request, conversationId)
  expect(after.busy).toBe(false)
  expect(after.openQuestions).toHaveLength(0)
  expect(after.messages.filter((m) => m.continuationFor === questionId)).toHaveLength(1)

  await page.reload()
  await secondTab.reload()
  await expectResumed(page)
  await expectResumed(secondTab)

  await repContext.close()
})
