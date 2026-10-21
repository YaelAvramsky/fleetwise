import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { api, ApiError } from '../api/client'
import type { ConversationResponse } from '../api/types'
import { EmployeeChatPage } from '../pages/EmployeeChatPage'
import { POLL_INTERVAL_MS } from '../viewModel'
import { fixture } from './fixtures'

function withUrl(search: string) {
  window.history.replaceState(null, '', `/${search}`)
}

beforeEach(() => {
  vi.spyOn(api, 'listCatalogue').mockResolvedValue([])
  vi.spyOn(api, 'listOccupations').mockResolvedValue([])
})

afterEach(() => {
  vi.useRealTimers()
  vi.restoreAllMocks()
  withUrl('')
})

describe('EmployeeChatPage', () => {
  it('creates a conversation and keeps its id in the URL (UIR-04)', async () => {
    withUrl('')
    const empty = fixture('empty')
    const create = vi.spyOn(api, 'createConversation').mockResolvedValue(empty)
    render(<EmployeeChatPage />)
    await screen.findByText('כדי לחשב את המצב היום חסרים:')
    expect(create).toHaveBeenCalledTimes(1)
    expect(new URLSearchParams(window.location.search).get('c')).toBe(empty.id)
  })

  it('reloads an existing conversation from the URL after a refresh, without creating one', async () => {
    const existing = fixture('E-001')
    withUrl(`?c=${existing.id}`)
    const create = vi.spyOn(api, 'createConversation')
    const get = vi.spyOn(api, 'getConversation').mockResolvedValue(existing)
    render(<EmployeeChatPage />)
    expect((await screen.findAllByText('11,693 ₪')).length).toBeGreaterThan(0)
    expect(get).toHaveBeenCalledWith(existing.id)
    expect(create).not.toHaveBeenCalled()
  })

  it('offers a fresh start when the conversation in the URL no longer exists', async () => {
    withUrl('?c=00000000-0000-0000-0000-00000000dead')
    vi.spyOn(api, 'getConversation').mockRejectedValue(
      new ApiError(404, 'CONVERSATION_NOT_FOUND', 'השיחה לא נמצאה'),
    )
    render(<EmployeeChatPage />)
    expect(await screen.findByRole('alert')).toHaveTextContent('השיחה לא נמצאה. אפשר להתחיל שיחה חדשה.')
  })

  it('polls while waiting for the rep and shows the answer when it arrives (UIE-06)', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    const pending = fixture('pending')
    const answered: ConversationResponse = {
      ...fixture('E-001'),
      id: pending.id,
      stateVersion: pending.stateVersion + 1,
    }
    withUrl(`?c=${pending.id}`)
    const get = vi
      .spyOn(api, 'getConversation')
      .mockResolvedValueOnce(pending)
      .mockResolvedValueOnce(pending)
      .mockResolvedValue(answered)
    render(<EmployeeChatPage />)

    expect(await screen.findByText('שאלתי את הנציג. ההשוואה תתעדכן כאן אוטומטית כשתגיע תשובה.')).toBeInTheDocument()
    expect(screen.queryByText('11,693 ₪')).not.toBeInTheDocument()

    await act(() => vi.advanceTimersByTimeAsync(POLL_INTERVAL_MS))
    await act(() => vi.advanceTimersByTimeAsync(POLL_INTERVAL_MS))
    expect((await screen.findAllByText('11,693 ₪')).length).toBeGreaterThan(0)
    const callsWhenActive = get.mock.calls.length

    await act(() => vi.advanceTimersByTimeAsync(POLL_INTERVAL_MS * 3))
    expect(get.mock.calls.length).toBe(callsWhenActive)
  })

  it("shows the rep's answer in the chat and the recomputed, labelled comparison (UIR-03)", async () => {
    const answered = fixture('repAnswered')
    withUrl(`?c=${answered.id}`)
    vi.spyOn(api, 'getConversation').mockResolvedValue(answered)
    render(<EmployeeChatPage />)

    expect(await screen.findByText('סכום ההשתתפות: 350 ₪ · הערה: בתוקף מ-1/1')).toBeInTheDocument()
    expect(screen.getByText('הנציג/ה')).toBeInTheDocument()
    expect(screen.getByText('עדכון אחרי תשובת הנציג')).toBeInTheDocument()
    expect(screen.getAllByText('11,643 ₪').length).toBeGreaterThan(0)
    expect(screen.getByText('לפי תשובת הנציג')).toBeInTheDocument()
    expect(screen.queryByText(/שאלתי את הנציג/)).not.toBeInTheDocument()
  })

  it('does not poll an active, idle conversation', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    const active = fixture('E-001')
    withUrl(`?c=${active.id}`)
    const get = vi.spyOn(api, 'getConversation').mockResolvedValue(active)
    render(<EmployeeChatPage />)
    await screen.findAllByText('11,693 ₪')
    await act(() => vi.advanceTimersByTimeAsync(POLL_INTERVAL_MS * 3))
    expect(get).toHaveBeenCalledTimes(1)
  })

  it('a 409 while the advisor is busy shows "רגע, אני עוד עונה" instead of failing', async () => {
    const active = fixture('E-001')
    withUrl(`?c=${active.id}`)
    vi.spyOn(api, 'getConversation').mockResolvedValue(active)
    vi.spyOn(api, 'postMessage').mockRejectedValue(
      new ApiError(409, 'CONVERSATION_BUSY', 'רגע, אני עוד עונה'),
    )
    render(<EmployeeChatPage />)
    const input = await screen.findByLabelText('הודעה ליועץ')
    fireEvent.change(input, { target: { value: 'שאלה' } })
    fireEvent.click(screen.getByRole('button', { name: 'שליחה' }))
    expect(await screen.findByText(/רגע, אני עוד עונה - ההודעה לא נשלחה/)).toBeInTheDocument()
  })

  it('locks the message box while the conversation is busy', async () => {
    const busy = { ...fixture('E-001'), busy: true }
    withUrl(`?c=${busy.id}`)
    vi.spyOn(api, 'getConversation').mockResolvedValue(busy)
    render(<EmployeeChatPage />)
    expect(await screen.findByLabelText('הודעה ליועץ')).toBeDisabled()
  })

  it('shows the employee-number field only when the backend asks for it (Q2)', async () => {
    const active = fixture('E-001')
    withUrl(`?c=${active.id}`)
    vi.spyOn(api, 'getConversation').mockResolvedValue(active)
    render(<EmployeeChatPage />)
    await screen.findAllByText('11,693 ₪')
    expect(screen.queryByLabelText('מספר עובד')).not.toBeInTheDocument()
  })

  it('stores the employee number outside the chat and never echoes it (Q2, SEC-08)', async () => {
    const needsContact = { ...fixture('E-001'), repContactRequired: true }
    const afterSave = fixture('E-001')
    withUrl(`?c=${needsContact.id}`)
    vi.spyOn(api, 'getConversation').mockResolvedValueOnce(needsContact).mockResolvedValue(afterSave)
    const setContact = vi.spyOn(api, 'setRepContact').mockResolvedValue(undefined)
    const post = vi.spyOn(api, 'postMessage')
    render(<EmployeeChatPage />)

    fireEvent.change(await screen.findByLabelText('מספר עובד'), { target: { value: '100001' } })
    const save = screen.getByRole('button', { name: 'שמירה' })
    expect(save).toBeDisabled()
    fireEvent.click(screen.getByLabelText(/אני מסכים\/ה שמספר העובד יוצג לנציג/))
    fireEvent.click(save)

    await waitFor(() => expect(setContact).toHaveBeenCalledWith(needsContact.id, '100001'))
    expect(await screen.findByText(/מספר העובד נשמר/)).toBeInTheDocument()
    expect(screen.queryByLabelText('מספר עובד')).not.toBeInTheDocument()
    expect(document.body.textContent).not.toContain('100001')
    expect(post).not.toHaveBeenCalled()
  })

  async function saveEmployeeNumber() {
    fireEvent.change(await screen.findByLabelText('מספר עובד'), { target: { value: '100001' } })
    fireEvent.click(screen.getByLabelText(/אני מסכים\/ה שמספר העובד יוצג לנציג/))
    fireEvent.click(screen.getByRole('button', { name: 'שמירה' }))
  }

  it('adds no notice when storing the number sent the waiting question (Q2)', async () => {
    const needsContact = { ...fixture('E-001'), repContactRequired: true }
    const sent: ConversationResponse = {
      ...fixture('E-001'),
      status: 'waiting_for_rep',
      openQuestions: [
        {
          id: 'q-1',
          kind: 'profile_consistency',
          questionText: '?',
          status: 'open',
          createdAt: '2026-01-01T00:00:00Z',
          scenario: null,
          answeredAt: null,
        },
      ],
    }
    withUrl(`?c=${needsContact.id}`)
    vi.spyOn(api, 'getConversation').mockResolvedValueOnce(needsContact).mockResolvedValue(sent)
    const setContact = vi.spyOn(api, 'setRepContact').mockResolvedValue(undefined)
    render(<EmployeeChatPage />)

    await saveEmployeeNumber()

    await waitFor(() => expect(setContact).toHaveBeenCalledWith(needsContact.id, '100001'))
    await waitFor(() => expect(screen.queryByLabelText('מספר עובד')).not.toBeInTheDocument())
    expect(screen.queryByText('מספר העובד נשמר.')).not.toBeInTheDocument()
  })

  it('clears the saved notice once the employee writes again', async () => {
    const needsContact = { ...fixture('E-001'), repContactRequired: true }
    const afterSave = fixture('E-001')
    withUrl(`?c=${needsContact.id}`)
    vi.spyOn(api, 'getConversation').mockResolvedValueOnce(needsContact).mockResolvedValue(afterSave)
    vi.spyOn(api, 'setRepContact').mockResolvedValue(undefined)
    vi.spyOn(api, 'postMessage').mockResolvedValue(afterSave)
    render(<EmployeeChatPage />)

    await saveEmployeeNumber()
    expect(await screen.findByText('מספר העובד נשמר.')).toBeInTheDocument()

    fireEvent.change(screen.getByLabelText('הודעה ליועץ'), { target: { value: 'שאלה' } })
    fireEvent.click(screen.getByRole('button', { name: 'שליחה' }))
    await waitFor(() => expect(screen.queryByText('מספר העובד נשמר.')).not.toBeInTheDocument())
  })

  it('shows a server validation error from a data correction', async () => {
    const active = fixture('E-001')
    withUrl(`?c=${active.id}`)
    vi.spyOn(api, 'getConversation').mockResolvedValue(active)
    vi.spyOn(api, 'compare').mockRejectedValue(
      new ApiError(422, 'UNKNOWN_CATALOGUE_CAR', 'רכב CAR-99 אינו בקטלוג'),
    )
    render(<EmployeeChatPage />)
    fireEvent.click(await screen.findByRole('button', { name: 'חישוב השוואה' }))
    expect(await screen.findByText('רכב CAR-99 אינו בקטלוג')).toBeInTheDocument()
  })
})
