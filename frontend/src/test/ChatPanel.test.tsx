import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import type { MessageResponse } from '../api/types'
import { ChatPanel } from '../components/ChatPanel'

const AT = '2026-01-01T00:00:00Z'

function message(
  id: string,
  role: string,
  content: Record<string, unknown>,
  continuationFor: string | null = null,
): MessageResponse {
  // The generated type for a free-form JSON object is Record<string, never>.
  return { id, role, content: content as MessageResponse['content'], createdAt: AT, continuationFor }
}

const MESSAGES: MessageResponse[] = [
  message('1', 'user', { text: 'קבוצה ג, בסיס 18500' }),
  message('2', 'assistant', { tool: 'update_profile', args: { base_salary: 18500 }, callId: 'a' }),
  message('3', 'tool', { tool: 'update_profile', callId: 'a', result: { updated: ['group'] } }),
  message('4', 'assistant', { text: 'מה העיסוק שלך?' }),
  message('5', 'event', { text: 'הנציג/ה השיב/ה: סכום ההשתתפות עודכן ל-350 ₪.' }),
  message('6', 'assistant', { text: 'עדכנתי את ההשוואה.' }, 'q-1'),
]

function renderPanel(overrides: Partial<Parameters<typeof ChatPanel>[0]> = {}) {
  const onSend = vi.fn()
  render(
    <ChatPanel
      messages={MESSAGES}
      busy={false}
      sending={false}
      pendingText={null}
      notice={null}
      onSend={onSend}
      {...overrides}
    />,
  )
  return onSend
}

describe('ChatPanel', () => {
  it("shows only the employee's and the advisor's own words, never tool or event rows", () => {
    renderPanel()
    expect(screen.getByText('קבוצה ג, בסיס 18500')).toBeInTheDocument()
    expect(screen.getByText('מה העיסוק שלך?')).toBeInTheDocument()
    expect(screen.queryByText(/update_profile/)).not.toBeInTheDocument()
    expect(screen.queryByText(/סכום ההשתתפות עודכן/)).not.toBeInTheDocument()
  })

  it('marks the follow-up written after a representative answer', () => {
    renderPanel()
    const followUp = screen.getByText('עדכנתי את ההשוואה.').closest('li') as HTMLElement
    expect(followUp).toHaveTextContent('עדכון אחרי תשובת הנציג')
  })

  it('always shows the external-AI privacy notice (SEC-08)', () => {
    renderPanel()
    expect(
      screen.getByText('השיחה מעובדת על ידי שירות AI חיצוני. אין להזין שם, תעודת זהות או פרטי קשר.'),
    ).toBeInTheDocument()
  })

  it('sends the trimmed text on Enter and clears the box', () => {
    const onSend = renderPanel()
    const input = screen.getByLabelText('הודעה ליועץ')
    fireEvent.change(input, { target: { value: '  רוצה לבדוק EV3  ' } })
    fireEvent.keyDown(input, { key: 'Enter' })
    expect(onSend).toHaveBeenCalledWith('רוצה לבדוק EV3')
    expect(input).toHaveValue('')
  })

  it('does not send an empty message', () => {
    const onSend = renderPanel()
    fireEvent.click(screen.getByRole('button', { name: 'שליחה' }))
    expect(onSend).not.toHaveBeenCalled()
  })

  it('disables the input and says it is still answering while busy (PER-05)', () => {
    const onSend = renderPanel({ busy: true })
    const input = screen.getByLabelText('הודעה ליועץ')
    expect(input).toBeDisabled()
    expect(screen.getByRole('status')).toHaveTextContent('רגע, אני עוד עונה…')
    fireEvent.keyDown(input, { key: 'Enter' })
    expect(onSend).not.toHaveBeenCalled()
  })

  it('shows the message being sent and a busy-conflict notice', () => {
    renderPanel({ sending: true, pendingText: 'שאלה חדשה', notice: 'רגע, אני עוד עונה - ההודעה לא נשלחה.' })
    expect(screen.getByText('שאלה חדשה')).toBeInTheDocument()
    expect(screen.getByRole('alert')).toHaveTextContent('ההודעה לא נשלחה')
    expect(screen.getByRole('button', { name: 'שולח…' })).toBeDisabled()
  })
})
