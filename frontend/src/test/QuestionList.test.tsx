import { act, render, screen, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApiError, repApi } from '../api/client'
import type { RepQuestionSummary } from '../api/types'
import { QuestionList, REP_POLL_INTERVAL_MS } from '../components/QuestionList'

function question(id: string, createdAt: string, overrides: Partial<RepQuestionSummary> = {}): RepQuestionSummary {
  return {
    id,
    kind: 'participation_amount',
    questionText: `שאלה ${id}`,
    status: 'open',
    createdAt,
    scenario: 'today',
    answeredAt: null,
    ...overrides,
  }
}

function renderList(overrides: Partial<Parameters<typeof QuestionList>[0]> = {}) {
  const props = {
    token: 'tok',
    status: 'open' as const,
    selectedId: null,
    refreshSignal: 0,
    onSelect: vi.fn(),
    onUnauthorized: vi.fn(),
    ...overrides,
  }
  render(<QuestionList {...props} />)
  return props
}

afterEach(() => {
  vi.useRealTimers()
  vi.restoreAllMocks()
})

describe('QuestionList', () => {
  it('shows only open questions, oldest first (UIR-01)', async () => {
    const list = vi.spyOn(repApi, 'listQuestions').mockResolvedValue([
      question('newer', '2026-10-20T10:00:00Z'),
      question('done', '2026-10-19T08:00:00Z', { status: 'answered' }),
      question('oldest', '2026-10-19T09:00:00Z'),
    ])
    renderList()
    await screen.findByText('שאלה oldest')
    expect(list).toHaveBeenCalledWith('tok', 'open')
    const items = within(screen.getByRole('list')).getAllByRole('button')
    expect(items.map((b) => b.textContent)).toEqual([
      expect.stringContaining('שאלה oldest'),
      expect.stringContaining('שאלה newer'),
    ])
    expect(screen.queryByText('שאלה done')).not.toBeInTheDocument()
  })

  it('refreshes on its interval', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    const list = vi
      .spyOn(repApi, 'listQuestions')
      .mockResolvedValueOnce([])
      .mockResolvedValue([question('new', '2026-10-20T10:00:00Z')])
    renderList()
    expect(await screen.findByText('אין כרגע שאלות פתוחות.')).toBeInTheDocument()

    await act(() => vi.advanceTimersByTimeAsync(REP_POLL_INTERVAL_MS))
    expect(await screen.findByText('שאלה new')).toBeInTheDocument()
    expect(list).toHaveBeenCalledTimes(2)
  })

  it('reports a 401 instead of showing an error', async () => {
    vi.spyOn(repApi, 'listQuestions').mockRejectedValue(new ApiError(401, 'UNAUTHORIZED', 'x'))
    const props = renderList()
    await vi.waitFor(() => expect(props.onUnauthorized).toHaveBeenCalled())
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })

  it('selects a question on click and marks the selected one', async () => {
    vi.spyOn(repApi, 'listQuestions').mockResolvedValue([question('a', '2026-10-20T10:00:00Z')])
    const props = renderList({ selectedId: 'a' })
    const item = await screen.findByRole('button', { name: /שאלה a/ })
    expect(item).toHaveAttribute('aria-current', 'true')
    act(() => item.click())
    expect(props.onSelect).toHaveBeenCalledWith('a')
  })
})
