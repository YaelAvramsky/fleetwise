import { expect, test } from '@playwright/test'
import { he, MISSING_FIELD_LABELS, PARTICIPATION_SOURCE_LABELS, rep } from '../src/strings.he'
import {
  advisorMessages,
  cell,
  chatLog,
  contextValue,
  conversationIdOf,
  followUps,
  getConversation,
  missingFields,
  openNewConversation,
  repQuestionItems,
  say,
  shekel,
  signInAsRep,
} from './support'

// X11/DATA-11: a non-catalogue car the employee cannot narrow down. The value of
// use is never guessed: the rep picks the exact Tax Authority CSV row, and only
// then - with the employee's own participation - is today computed.
const QUESTION_TEXT = 'זיהוי רכב לא הושלם - נדרש אימות נציג'
const EMPLOYEE_NUMBER = '100001'
// MAZDA 3, 2025 (catalogue CAR-13's CSV key): value of use 4,570 per SPEC.md.
const MAZDA3_KEY = '2025 / 1 / 00588 / 00446'

test('an unidentified current car: the rep picks the CSV row and today updates', async ({
  page,
  browser,
  request,
}, testInfo) => {
  await openNewConversation(page)
  await say(
    page,
    'קבוצה ג, מנהל/ת מוצר, בסיס 18500, עמלות 0, בונוס 0, פנסיה 6%, קרן השתלמות 2.5%, 2.75 נקודות זיכוי, 2 ילדים',
  )
  await say(page, 'הרכב שלי לא מהקטלוג, MAZDA שנת 2025')
  await expect(advisorMessages(page).last()).toContainText('יש כמה רכבים תואמים במאגר')
  await expect(missingFields(page).filter({ hasText: MISSING_FIELD_LABELS.current_situation })).toHaveCount(1)

  // Q2: this kind needs the employee number, entered outside the chat.
  await say(page, 'לא יודע את הפרטים האלה')
  await expect(advisorMessages(page).last()).toContainText('מספר העובד')
  await expect(page.getByText(he.waitingForRep(1))).toHaveCount(0)
  const repContact = page.getByRole('region', { name: he.repContact.title })
  await repContact.getByLabel(he.repContact.label, { exact: true }).fill(EMPLOYEE_NUMBER)
  const save = repContact.getByRole('button', { name: he.repContact.save, exact: true })
  await expect(save).toBeDisabled() // no consent yet
  await repContact.getByLabel(he.repContact.consent).check()
  await save.click()
  // Storing the number sends the waiting question; the employee writes nothing more.
  await expect(advisorMessages(page).last()).toContainText('שלחתי את השאלה לנציג')
  await expect(page.getByText(he.waitingForRep(1))).toBeVisible()
  await expect(repContact).toHaveCount(0)
  await expect(page.getByText(he.repContact.saved)).toHaveCount(0)
  await expect(page.getByRole('region', { name: he.chat.title })).not.toContainText(EMPLOYEE_NUMBER)
  await page.reload()
  await expect(page.getByText(he.waitingForRep(1))).toBeVisible()

  const before = await getConversation(request, conversationIdOf(page))
  expect(before.openQuestions.map((q) => q.kind)).toEqual(['vehicle_identification'])
  const questionId = before.openQuestions[0].id

  // The rep sees what the employee stated, the candidates and the employee number.
  const repContext = await browser.newContext({ baseURL: testInfo.project.use.baseURL, locale: 'he-IL' })
  const repPage = await repContext.newPage()
  await signInAsRep(repPage)
  await repQuestionItems(repPage).filter({ hasText: QUESTION_TEXT }).click()
  await expect(contextValue(repPage, rep.contextFields.statedName)).toHaveText('MAZDA')
  await expect(contextValue(repPage, rep.contextFields.statedRegYear)).toHaveText('2025')
  await expect(contextValue(repPage, rep.employeeNumber)).toHaveText(EMPLOYEE_NUMBER)
  await expect(repPage.getByText(/18,?500/)).toHaveCount(0)

  const submit = repPage.getByRole('button', { name: rep.answer.submit, exact: true })
  await submit.click()
  await expect(repPage.getByText(rep.answer.vehicleRequired)).toBeVisible()

  await repPage.getByRole('radio', { name: new RegExp(MAZDA3_KEY) }).check()
  await submit.click()
  await expect(repPage.getByRole('region', { name: rep.answered.title })).toContainText(MAZDA3_KEY)

  // The employee's screen resumes by polling: the car is identified, and the
  // participation is still asked for rather than defaulted.
  const currentCar = page.getByRole('region', { name: he.current.title })
  await expect(currentCar).toContainText(he.current.identifiedByRep)
  await expect(chatLog(page).filter({ hasText: 'הרכב זוהה במאגר רשות המסים' })).toHaveCount(1)
  await expect(followUps(page)).toHaveCount(1)
  await expect(page.getByText(he.waitingForRep(1))).toHaveCount(0)
  await expect(missingFields(page)).toHaveText([MISSING_FIELD_LABELS.current_participation])

  await page.reload()
  await expect(currentCar).toContainText(he.current.identifiedByRep)
  await expect(missingFields(page)).toHaveText([MISSING_FIELD_LABELS.current_participation])
  await expect(followUps(page)).toHaveCount(1)

  await currentCar.getByLabel(he.current.participation).fill('350')
  await currentCar.getByRole('button', { name: he.current.saveParticipation, exact: true }).click()

  await expect(cell(page, 'valueOfUse', 0)).toHaveText(shekel('4,570'))
  await expect(cell(page, 'participation', 0)).toContainText(shekel('350'))
  await expect(cell(page, 'participation', 0)).toContainText(PARTICIPATION_SOURCE_LABELS.employee)
  await expect(currentCar).toContainText(he.current.identifiedByRep)

  const after = await getConversation(request, conversationIdOf(page))
  // The net itself is the engine's (golden-tested); the screen must show exactly it.
  expect(after.today).not.toBeNull()
  await expect(cell(page, 'net', 0)).toHaveText(shekel(after.today!.netDisplay.toLocaleString('en-US')))
  expect(after.messages.filter((m) => m.continuationFor === questionId)).toHaveLength(1)

  await page.reload()
  await expect(cell(page, 'valueOfUse', 0)).toHaveText(shekel('4,570'))
  await expect(currentCar).toContainText(he.current.identifiedByRep)

  await repContext.close()
})
