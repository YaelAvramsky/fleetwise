import { describe, expect, it } from 'vitest'
import { diffDirection, formatShekel, formatSignedShekel } from '../format'

// UIE-08: ₪, thousands separators and an explicit sign on diffs, with no
// invisible bidi characters that would break copy/paste or screen readers.
describe('shekel formatting', () => {
  it('groups thousands and appends ₪', () => {
    expect(formatShekel(11032)).toBe('11,032 ₪')
    expect(formatShekel(0)).toBe('0 ₪')
    expect(formatShekel(250)).toBe('250 ₪')
  })

  it('signs diffs explicitly in both directions', () => {
    expect(formatSignedShekel(661)).toBe('+661 ₪')
    expect(formatSignedShekel(-3522)).toBe('-3,522 ₪')
    expect(formatSignedShekel(0)).toBe('0 ₪')
  })

  it('emits no bidi control characters', () => {
    expect(formatSignedShekel(-1938)).not.toMatch(/[‎‏؜]/)
  })

  it('classifies the diff direction', () => {
    expect(diffDirection(721)).toBe('up')
    expect(diffDirection(-1)).toBe('down')
    expect(diffDirection(0)).toBe('same')
  })
})
