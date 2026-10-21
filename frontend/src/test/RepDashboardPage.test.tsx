import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { api, ApiError, repApi } from '../api/client'
import type { RepQuestionDetail, RepQuestionSummary } from '../api/types'
import { REP_TOKEN_KEY, RepDashboardPage } from '../pages/RepDashboardPage'

const QUESTION_ID = '00000000-0000-0000-0000-000000000abc'
const CREATED = '2026-10-20T09:00:00Z'

const SUMMARY: RepQuestionSummary = {
  id: QUESTION_ID,
  kind: 'participation_amount',
  questionText: 'העובד/ת מערער/ת על סכום ההשתתפות עבור ATTO 3 (2025)',
  status: 'open',
  createdAt: CREATED,
  scenario: 'alt:CAR-10',
  answeredAt: null,
}

// The generated type renders free-form JSON objects (context, answer) as
// Record<string, never>, so test data is built loosely and cast once here.
function detail(overrides: Partial<Record<keyof RepQuestionDetail, unknown>> = {}): RepQuestionDetail {
  return {
    id: QUESTION_ID,
    conversationId: '00000000-0000-0000-0000-000000000001',
    kind: 'participation_amount',
    context: { scenario: 'alt:CAR-10', carLabel: 'ATTO 3 (2025)', group: 'ג' },
    questionText: SUMMARY.questionText,
    status: 'open',
    createdAt: CREATED,
    answeredAt: null,
    repContact: null,
    scenario: 'alt:CAR-10',
    answer: null,
    answerNote: null,
    ...overrides,
  } as unknown as RepQuestionDetail
}

function withUrl(search: string) {
  window.history.replaceState(null, '', `/rep${search}`)
}

beforeEach(() => {
  vi.spyOn(api, 'listGroups').mockResolvedValue([{ name: 'ג', budget: 4500 }])
  vi.spyOn(api, 'listOccupations').mockResolvedValue([])
})

afterEach(() => {
  vi.restoreAllMocks()
  window.sessionStorage.clear()
  withUrl('')
})

describe('RepDashboardPage', () => {
  it('asks for the token first and keeps it in sessionStorage only', async () => {
    const list = vi.spyOn(repApi, 'listQuestions').mockResolvedValue([SUMMARY])
    render(<RepDashboardPage />)
    expect(list).not.toHaveBeenCalled()

    fireEvent.click(screen.getByRole('button', { name: 'כניסה' }))
    expect(screen.getByRole('alert')).toHaveTextContent('יש להזין קוד גישה')

    fireEvent.change(screen.getByLabelText('קוד גישה לנציג'), { target: { value: 'secret' } })
    fireEvent.click(screen.getByRole('button', { name: 'כניסה' }))
    expect(await screen.findByText(SUMMARY.questionText)).toBeInTheDocument()
    expect(list).toHaveBeenCalledWith('secret', 'open')
    expect(window.sessionStorage.getItem(REP_TOKEN_KEY)).toBe('secret')
    expect(window.location.href).not.toContain('secret')
  })

  it('a 401 clears the stored token and shows the token prompt again', async () => {
    window.sessionStorage.setItem(REP_TOKEN_KEY, 'wrong')
    vi.spyOn(repApi, 'listQuestions').mockRejectedValue(new ApiError(401, 'UNAUTHORIZED', 'טוקן נציג חסר או שגוי'))
    render(<RepDashboardPage />)
    expect(await screen.findByText('קוד הגישה חסר או שגוי. יש להזין אותו מחדש.')).toBeInTheDocument()
    expect(screen.getByLabelText('קוד גישה לנציג')).toBeInTheDocument()
    expect(window.sessionStorage.getItem(REP_TOKEN_KEY)).toBeNull()
  })

  it('renders only the allow-listed context it receives (UIR-05)', async () => {
    window.sessionStorage.setItem(REP_TOKEN_KEY, 'tok')
    vi.spyOn(repApi, 'listQuestions').mockResolvedValue([SUMMARY])
    const extra = { ...detail().context, baseSalary: 18500 }
    vi.spyOn(repApi, 'getQuestion').mockResolvedValue(detail({ context: extra }))
    render(<RepDashboardPage />)
    fireEvent.click(await screen.findByRole('button', { name: /מערער\/ת/ }))

    expect(await screen.findByText('ATTO 3 (2025)')).toBeInTheDocument()
    expect(screen.getByText('חלופה: ATTO 3 (2025)')).toBeInTheDocument()
    expect(document.body.textContent).not.toMatch(/CAR-\d/)
    expect(document.body.textContent).not.toContain('18500')
    expect(document.body.textContent).not.toContain('18,500')
    expect(screen.queryByText('מספר עובד')).not.toBeInTheDocument()
    expect(new URLSearchParams(window.location.search).get('q')).toBe(QUESTION_ID)
  })

  it('never shows an internal car id, even in a question stored before car names', async () => {
    window.sessionStorage.setItem(REP_TOKEN_KEY, 'tok')
    withUrl(`?q=${QUESTION_ID}`)
    vi.spyOn(repApi, 'listQuestions').mockResolvedValue([])
    vi.spyOn(repApi, 'getQuestion').mockResolvedValue(
      detail({ context: { scenario: 'alt:CAR-10', choice: 'CAR-10', group: 'ג' } }),
    )
    render(<RepDashboardPage />)
    expect(await screen.findByText('חלופה')).toBeInTheDocument()
    expect(screen.queryByText(/CAR-10/)).not.toBeInTheDocument()
  })

  it('shows the employee number only when the backend includes it', async () => {
    window.sessionStorage.setItem(REP_TOKEN_KEY, 'tok')
    withUrl(`?q=${QUESTION_ID}`)
    vi.spyOn(repApi, 'listQuestions').mockResolvedValue([])
    vi.spyOn(repApi, 'getQuestion').mockResolvedValue(
      detail({
        kind: 'profile_consistency',
        context: { statedGroup: 'א', statedOccupation: 'מנהל/ת מוצר', tableGroup: 'ג' },
        repContact: { employeeNumber: '100001' },
      }),
    )
    render(<RepDashboardPage />)
    expect(await screen.findByText('100001')).toBeInTheDocument()
    expect(screen.getByText('הקבוצה לפי טבלת העיסוקים')).toBeInTheDocument()
  })

  it('answers, shows the answered state and refreshes the list', async () => {
    window.sessionStorage.setItem(REP_TOKEN_KEY, 'tok')
    withUrl(`?q=${QUESTION_ID}`)
    const list = vi.spyOn(repApi, 'listQuestions').mockResolvedValueOnce([SUMMARY]).mockResolvedValue([])
    vi.spyOn(repApi, 'getQuestion').mockResolvedValue(detail())
    const answer = vi.spyOn(repApi, 'answerQuestion').mockResolvedValue(
      detail({
        status: 'answered',
        answeredAt: '2026-10-20T10:00:00Z',
        answer: { kind: 'participation_amount', amount: '350' },
        answerNote: 'בתוקף מ-1/1',
      }),
    )
    render(<RepDashboardPage />)

    fireEvent.change(await screen.findByLabelText('סכום ההשתתפות החודשי (₪)'), { target: { value: '350' } })
    fireEvent.change(screen.getByLabelText(/הערה לעובד/), { target: { value: 'בתוקף מ-1/1' } })
    fireEvent.click(screen.getByRole('button', { name: 'שליחת תשובה' }))

    expect(await screen.findByText('התשובה שנשלחה')).toBeInTheDocument()
    expect(answer).toHaveBeenCalledWith('tok', QUESTION_ID, {
      kind: 'participation_amount',
      answer: { amount: '350' },
      note: 'בתוקף מ-1/1',
    })
    expect(screen.getByText('350 ₪')).toBeInTheDocument()
    expect(screen.getByText('בתוקף מ-1/1')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'שליחת תשובה' })).not.toBeInTheDocument()
    await waitFor(() => expect(list.mock.calls.length).toBeGreaterThanOrEqual(2))
    expect(await screen.findByText('אין כרגע שאלות פתוחות.')).toBeInTheDocument()
  })

  it('a 409 shows "השאלה כבר נענתה" and refreshes the list and the question', async () => {
    window.sessionStorage.setItem(REP_TOKEN_KEY, 'tok')
    withUrl(`?q=${QUESTION_ID}`)
    const list = vi.spyOn(repApi, 'listQuestions').mockResolvedValue([SUMMARY])
    const get = vi
      .spyOn(repApi, 'getQuestion')
      .mockResolvedValueOnce(detail())
      .mockResolvedValue(detail({ status: 'answered', answeredAt: '2026-10-20T10:00:00Z' }))
    vi.spyOn(repApi, 'answerQuestion').mockRejectedValue(
      new ApiError(409, 'REP_QUESTION_ALREADY_ANSWERED', 'השאלה נענתה כבר'),
    )
    render(<RepDashboardPage />)

    fireEvent.change(await screen.findByLabelText('סכום ההשתתפות החודשי (₪)'), { target: { value: '350' } })
    fireEvent.click(screen.getByRole('button', { name: 'שליחת תשובה' }))

    expect(await screen.findByText('השאלה כבר נענתה')).toBeInTheDocument()
    expect(await screen.findByText('התשובה שנשלחה')).toBeInTheDocument()
    expect(get).toHaveBeenCalledTimes(2)
    await waitFor(() => expect(list.mock.calls.length).toBeGreaterThanOrEqual(2))
  })

  it('lists answered questions on the answered tab', async () => {
    window.sessionStorage.setItem(REP_TOKEN_KEY, 'tok')
    const list = vi
      .spyOn(repApi, 'listQuestions')
      .mockImplementation((_token, status) =>
        Promise.resolve(
          status === 'answered'
            ? [{ ...SUMMARY, status: 'answered', answeredAt: '2026-10-20T10:00:00Z' }]
            : [],
        ),
      )
    render(<RepDashboardPage />)
    expect(await screen.findByText('אין כרגע שאלות פתוחות.')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'נענו' }))
    expect(await screen.findByText(SUMMARY.questionText)).toBeInTheDocument()
    expect(list).toHaveBeenCalledWith('tok', 'answered')
  })
})
