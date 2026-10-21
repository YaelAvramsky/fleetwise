import { expect, type APIRequestContext, type Locator, type Page } from '@playwright/test'
import { he, rep } from '../src/strings.he'
import { E2E_REP_TOKEN } from './env'

// UI labels come from strings.he.ts (to find elements); every expected amount,
// reason and explanation in the specs is written out from SPEC.md instead, so the
// UI is checked against the reference rather than against itself.

export const MESSAGES_PATH = /\/api\/conversations\/[^/]+\/messages$/

export function chatInput(page: Page): Locator {
  return page.getByLabel(he.chat.inputLabel)
}

export function chatLog(page: Page): Locator {
  return page.getByRole('region', { name: he.chat.title }).getByRole('listitem')
}

export function advisorMessages(page: Page): Locator {
  return chatLog(page).filter({ has: page.getByText(he.chat.botLabel, { exact: true }) })
}

export function followUps(page: Page): Locator {
  return chatLog(page).filter({ has: page.getByText(he.chat.afterRepAnswer, { exact: true }) })
}

export async function openNewConversation(page: Page): Promise<string> {
  await page.goto('/')
  await expect(page).toHaveURL(/[?&]c=[0-9a-f-]{36}/)
  await expect(chatInput(page)).toBeEnabled()
  return conversationIdOf(page)
}

export function conversationIdOf(page: Page): string {
  const id = new URL(page.url()).searchParams.get('c')
  if (!id) throw new Error(`no conversation id in ${page.url()}`)
  return id
}

// Sends one chat message and waits for the agent's turn to finish.
export async function say(page: Page, text: string): Promise<void> {
  const input = chatInput(page)
  await expect(input).toBeEnabled()
  await input.fill(text)
  const turn = page.waitForResponse(
    (response) =>
      response.request().method() === 'POST' && MESSAGES_PATH.test(new URL(response.url()).pathname),
  )
  await page.getByRole('button', { name: he.chat.send, exact: true }).click()
  expect((await turn).status()).toBe(200)
  await expect(chatLog(page).filter({ hasText: text }).first()).toBeVisible()
  await expect(input).toBeEnabled()
}

export function comparisonTable(page: Page): Locator {
  return page.getByRole('table', { name: he.comparison.caption })
}

export type ComparisonRow = keyof typeof he.comparison.rows

// Column 0 is today; alternatives follow in the order they were requested.
export function cell(page: Page, row: ComparisonRow, column: number): Locator {
  return comparisonTable(page)
    .getByRole('row')
    .filter({ has: page.getByRole('rowheader', { name: he.comparison.rows[row], exact: true }) })
    .getByRole('cell')
    .nth(column)
}

export function columnHeader(page: Page, column: number): Locator {
  return comparisonTable(page).getByRole('columnheader').nth(column)
}

export function shekel(amount: string): string {
  return `${amount} ₪`
}

// Reads backend state the screen does not show (question ids, follow-up rows),
// through the same /api proxy the page uses. Never used to change state.
export async function getConversation(
  request: APIRequestContext,
  conversationId: string,
): Promise<ConversationSnapshot> {
  const response = await request.get(`/api/conversations/${conversationId}`)
  expect(response.status()).toBe(200)
  return (await response.json()) as ConversationSnapshot
}

export interface ConversationSnapshot {
  status: string
  busy: boolean
  today: { netDisplay: number } | null
  openQuestions: { id: string; kind: string }[]
  messages: { role: string; continuationFor: string | null; content: Record<string, unknown> }[]
}

export async function signInAsRep(page: Page): Promise<void> {
  await page.goto('/rep')
  await page.getByLabel(rep.token.label).fill(E2E_REP_TOKEN)
  await page.getByRole('button', { name: rep.token.submit, exact: true }).click()
  await expect(page.getByRole('heading', { name: rep.listTitle, exact: true })).toBeVisible()
}

export function repQuestionItems(page: Page): Locator {
  return page.locator('.question-items').getByRole('button')
}

// One <dt>/<dd> pair of the rep's allow-listed question context.
export function contextValue(page: Page, label: string): Locator {
  return page
    .getByRole('region', { name: rep.contextTitle })
    .locator('.profile-row')
    .filter({ has: page.getByText(label, { exact: true }) })
    .getByRole('definition')
}

export function missingFields(page: Page): Locator {
  return page
    .getByRole('region', { name: he.comparison.title })
    .first()
    .locator('.missing-list')
    .getByRole('listitem')
}
