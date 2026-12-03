// PROTOTYPE, throw away. Dates for the month grid and the clock, all as `YYYY-MM-DD` wall-clock dates.

const DAY_MS = 86_400_000
const WEEKDAYS_LONG = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday']
const MONTHS_LONG = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October',
  'November', 'December']

function dayNo(date: string): number {
  const [year = 0, month = 1, day = 1] = date.slice(0, 10).split('-').map(Number)
  return Date.UTC(year, month - 1, day) / DAY_MS
}

function dateOfNo(n: number): string {
  return new Date(n * DAY_MS).toISOString().slice(0, 10)
}

export function addDays(date: string, n: number): string {
  return dateOfNo(dayNo(date) + n)
}

export function daysBetween(from: string, to: string): number {
  return dayNo(to) - dayNo(from)
}

/** Monday 0 to Sunday 6. */
export function weekdayOf(date: string): number {
  return (new Date(dayNo(date) * DAY_MS).getUTCDay() + 6) % 7
}

export function isoWeek(date: string): number {
  const thursday = dayNo(date) - weekdayOf(date) + 3
  const year = new Date(thursday * DAY_MS).getUTCFullYear()
  return Math.floor((thursday - Date.UTC(year, 0, 1) / DAY_MS) / 7) + 1
}

/** `Thursday 3 December`. */
export function longDate(date: string): string {
  const weekday = WEEKDAYS_LONG[new Date(dayNo(date) * DAY_MS).getUTCDay()] ?? ''
  return `${weekday} ${Number(date.slice(8, 10))} ${MONTHS_LONG[Number(date.slice(5, 7)) - 1] ?? ''}`
}

/** The first of the month `offset` months from the date's own. */
export function monthStart(date: string, offset: number): string {
  const year = Number(date.slice(0, 4))
  const month = Number(date.slice(5, 7)) - 1 + offset
  const first = new Date(Date.UTC(year, month, 1))
  return first.toISOString().slice(0, 10)
}

/** `December 2026`. */
export function monthTitle(first: string): string {
  return `${MONTHS_LONG[Number(first.slice(5, 7)) - 1] ?? ''} ${first.slice(0, 4)}`
}

/** The month's weeks, Monday first, each with its ISO week number and seven dates (some in the months beside it). */
export function monthWeeks(first: string): { week: number; days: string[] }[] {
  const last = addDays(monthStart(first, 1), -1)
  const weeks: { week: number; days: string[] }[] = []
  for (let monday = addDays(first, -weekdayOf(first)); monday <= last; monday = addDays(monday, 7)) {
    weeks.push({ week: isoWeek(monday), days: Array.from({ length: 7 }, (_, n) => addDays(monday, n)) })
  }
  return weeks
}

/** Every date in a value, at the start of a string, moved by `n` days: the fixture moved to today. */
export function shiftDates<T>(value: T, n: number): T {
  if (typeof value === 'string') {
    return (/^\d{4}-\d{2}-\d{2}/.test(value) ? addDays(value.slice(0, 10), n) + value.slice(10) : value) as T
  }
  if (Array.isArray(value)) {
    return value.map(v => shiftDates(v, n)) as T
  }
  if (value && typeof value === 'object') {
    return Object.fromEntries(Object.entries(value).map(([k, v]) => [k, shiftDates(v, n)])) as T
  }
  return value
}
