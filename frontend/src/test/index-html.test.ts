import { readFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'

// NFR-01 / SPEC: the app is Hebrew, right-to-left end to end.
describe('index.html', () => {
  it('declares <html dir="rtl" lang="he">', () => {
    const here = dirname(fileURLToPath(import.meta.url))
    const html = readFileSync(resolve(here, '../../index.html'), 'utf-8')
    expect(html).toMatch(/<html[^>]*\bdir="rtl"[^>]*\blang="he"[^>]*>/)
  })
})
