// Display-only formatting of integers the backend has already rounded (CALC-10).
// No arithmetic on money happens in the frontend. The sign is added by hand
// because signDisplay in he-IL can emit invisible bidi marks around it.
const grouping = new Intl.NumberFormat('he-IL', { maximumFractionDigits: 0 })

export function formatNumber(value: number): string {
  return grouping.format(value)
}

// Profile inputs arrive as decimal strings ("18500.0", "2.75"). Display only:
// thousands separators, and no trailing ".0".
const decimal = new Intl.NumberFormat('he-IL', { maximumFractionDigits: 2 })

export function formatDecimal(value: string): string {
  const number = Number(value)
  return value.trim() !== '' && Number.isFinite(number) ? decimal.format(number) : value
}

// The same value as an editable plain number: "18500.0" -> "18500".
export function plainDecimal(value: string): string {
  const number = Number(value)
  return value.trim() !== '' && Number.isFinite(number) ? String(number) : value
}

export function formatShekel(value: number): string {
  return `${formatNumber(value)} ₪`
}

export function formatSignedShekel(value: number): string {
  if (value === 0) return formatShekel(0)
  const sign = value > 0 ? '+' : '-'
  return `${sign}${formatShekel(Math.abs(value))}`
}

export type DiffDirection = 'up' | 'down' | 'same'

export function diffDirection(value: number): DiffDirection {
  if (value > 0) return 'up'
  if (value < 0) return 'down'
  return 'same'
}

const dateTime = new Intl.DateTimeFormat('he-IL', { dateStyle: 'short', timeStyle: 'short' })

export function formatDateTime(iso: string): string {
  const date = new Date(iso)
  return Number.isNaN(date.getTime()) ? iso : dateTime.format(date)
}
