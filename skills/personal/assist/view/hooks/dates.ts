// Dates, all as `YYYY-MM-DD` wall-clock dates: days apart, weekdays, ISO weeks, and the months of the grid.

export const DAY_MS = 86_400_000
const WEEKDAYS_LONG = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday']
const MONTHS_LONG = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October',
  'November', 'December']

/** A date's number of days since 1970-01-01. */
export function dayNumber(date: string): number {
  const [year = 0, month = 1, day = 1] = date.slice(0, 10).split('-').map(Number)
  return Date.UTC(year, month - 1, day) / DAY_MS
}

export function dateOf(day: number): string {
  return new Date(day * DAY_MS).toISOString().slice(0, 10)
}

export function addDays(date: string, n: number): string {
  return dateOf(dayNumber(date) + n)
}

export function daysBetween(from: string, to: string): number {
  return dayNumber(to) - dayNumber(from)
}

/** Monday 0 to Sunday 6. */
export function weekdayOf(date: string): number {
  return (new Date(dayNumber(date) * DAY_MS).getUTCDay() + 6) % 7
}

export function isoWeek(date: string): number {
  const thursday = dayNumber(date) - weekdayOf(date) + 3
  const year = new Date(thursday * DAY_MS).getUTCFullYear()
  return Math.floor((thursday - Date.UTC(year, 0, 1) / DAY_MS) / 7) + 1
}

/** `Thursday 3 December`. */
export function longDate(date: string): string {
  const weekday = WEEKDAYS_LONG[new Date(dayNumber(date) * DAY_MS).getUTCDay()] ?? ''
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
