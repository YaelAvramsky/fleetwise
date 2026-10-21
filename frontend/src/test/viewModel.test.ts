import { describe, expect, it } from 'vitest'
import {
  hasOpenIdentifyingQuestion,
  isRepPath,
  shouldPoll,
  vehicleKeyText,
  visibleMessages,
} from '../viewModel'
import { fixture } from './fixtures'

describe('viewModel', () => {
  it('routes /rep (with or without a trailing slash) to the rep screen', () => {
    expect(isRepPath('/rep')).toBe(true)
    expect(isRepPath('/rep/')).toBe(true)
    expect(isRepPath('/')).toBe(false)
    expect(isRepPath('/representative')).toBe(false)
  })

  it('keeps polling while a non-blocking free_text question is open', () => {
    const active = fixture('E-001')
    expect(shouldPoll(active)).toBe(false)
    const withNote = {
      ...active,
      openQuestions: [
        {
          id: 'q',
          kind: 'free_text',
          questionText: '?',
          status: 'open',
          createdAt: '2026-01-01T00:00:00Z',
          scenario: null,
          answeredAt: null,
        },
      ],
    }
    expect(withNote.status).toBe('active')
    expect(shouldPoll(withNote)).toBe(true)
  })

  it('knows which open questions wait for the employee number', () => {
    const active = fixture('E-001')
    const withQuestion = (kind: string) => ({
      ...active,
      openQuestions: [
        {
          id: 'q',
          kind,
          questionText: '?',
          status: 'open',
          createdAt: '2026-01-01T00:00:00Z',
          scenario: null,
          answeredAt: null,
        },
      ],
    })
    expect(hasOpenIdentifyingQuestion(active)).toBe(false)
    expect(hasOpenIdentifyingQuestion(withQuestion('profile_consistency'))).toBe(true)
    expect(hasOpenIdentifyingQuestion(withQuestion('vehicle_identification'))).toBe(true)
    expect(hasOpenIdentifyingQuestion(withQuestion('participation_amount'))).toBe(false)
    expect(hasOpenIdentifyingQuestion(withQuestion('free_text'))).toBe(false)
  })

  it("shows the rep's answer event as the rep's words, and no other event row", () => {
    const shown = visibleMessages(fixture('repAnswered').messages ?? [])
    expect(shown.map((m) => m.role)).toEqual(['rep', 'assistant'])
    expect(shown[0].text).toBe('סכום ההשתתפות: 350 ₪ · הערה: בתוקף מ-1/1')
    expect(shown[1].afterRepAnswer).toBe(true)
  })

  it('formats a CSV vehicle key', () => {
    expect(
      vehicleKeyText({ regYear: '2025', vehicleTypeCode: '1', manufacturerCode: '00588', modelCode: '00446' }),
    ).toBe('2025 / 1 / 00588 / 00446')
  })
})
