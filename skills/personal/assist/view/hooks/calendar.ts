// The pane's calendar as data: each calendar's colour, the rows of a day, the days the month grid dots, and the line
// of a month's holidays and days off. The grid dots a day exactly when the day lists something that isn't routine.
// Nothing here draws; draw.tsx does.

import type { CalendarEvent, Item, Span, View } from '../types'
import { type Where, everything, timeOf, todayOf } from './agenda'

/** Each calendar's colour, by its label's place among the labels in the span. */
const CALENDAR_COLORS = ['suggestion', 'merged', 'autoAccept', 'permission', 'remember']

/** A row of a day: a timed event, a timed due, or a reminder. */
export type DayRow = {
  key: string
  at: string
  until?: string
  title: string
  glyph: string
  color: string
  isRoutine: boolean
  /** What an event relates to: an open item, by its title and id, or the part of the current work, by name. */
  related?: { title: string; id?: string }
}

export function isTimed(event: CalendarEvent): boolean {
  return event.start.length > 10
}

/** The labels of the calendars with events in the span, sorted, so each keeps its colour from day to day. */
export function labelsOf(span: Span): string[] {
  return [...new Set(span.events.flatMap(e => e.calendars))].sort()
}

/** A calendar's colour. An event the user entered is in no calendar and takes `subtle`. */
export function colorOf(span: Span, label: string | undefined): string {
  const at = label === undefined ? -1 : labelsOf(span).indexOf(label)
  return at < 0 ? 'subtle' : (CALENDAR_COLORS[at % CALENDAR_COLORS.length] ?? 'subtle')
}

/** Whether a reminder shows on its day: not while its item is snoozed, and today only while it is still to come. */
function remindsOn(view: View, item: Item, where: Where): string | undefined {
  if (where === 'snoozed' || !item.remind) return undefined
  const date = item.remind.slice(0, 10)
  return date !== todayOf(view) || Date.parse(item.remind) >= Date.parse(view.now) ? date : undefined
}

/** The date an item other than an event is due, if it has one. */
function dueOn(item: Item): string | undefined {
  return item.kind !== 'event' && item.due ? item.due.slice(0, 10) : undefined
}

/** A day's timed events from every calendar, its timed dues and its reminders, in time order. */
export function dayRows(view: View, date: string): DayRow[] {
  const span = view.span
  const titleOf = (id: string | undefined) => (id ? everything(view).find(p => p.item.id === id)?.item.title : undefined)
  const rows: DayRow[] = span.events
    .filter(e => isTimed(e) && e.start.slice(0, 10) === date)
    .map(e => {
      const itemTitle = titleOf(e.related)
      const related = itemTitle ? { title: itemTitle, id: e.related } : e.work ? { title: e.work } : undefined
      return { key: e.id, at: e.start, until: e.end, title: e.title, glyph: '●', color: colorOf(span, e.calendars[0]),
        isRoutine: !!e.routine, related }
    })
  for (const { item, where } of everything(view)) {
    if (dueOn(item) === date && timeOf(item.due)) {
      rows.push({ key: `due-${item.id}`, at: item.due ?? date, title: `${item.title} (due)`, glyph: '○', color: 'subtle',
        isRoutine: false })
    }
    if (remindsOn(view, item, where) === date) {
      rows.push({ key: `remind-${item.id}`, at: item.remind ?? date, title: `Reminder: ${item.title}`, glyph: '⏰',
        color: 'subtle', isRoutine: false })
    }
  }
  return rows.sort((a, b) => Date.parse(a.at) - Date.parse(b.at))
}

/** The first event `about` takes that hasn't ended: the one an open item or a part of the current work links to. */
export function nextEvent(view: View, about: (event: CalendarEvent) => boolean): CalendarEvent | undefined {
  const now = Date.parse(view.now)
  const today = todayOf(view)
  const isOver = (e: CalendarEvent) => (isTimed(e) ? Date.parse(e.end ?? e.start) < now : (e.end ?? e.start) < today)
  return view.span.events.find(e => about(e) && !isOver(e))
}

/** What is due on a day with no time. Today's are in Do's lists, so the day leaves them out. */
export function untimedDues(view: View, date: string): Item[] {
  if (date === todayOf(view)) return []
  return everything(view).flatMap(({ item }) => (dueOn(item) === date && !timeOf(item.due) ? [item] : []))
}

/** Each date the grid dots, with the dot's colour: an event that isn't routine in its calendar's, else a due or a
 *  reminder the day lists in `subtle`. */
export function dayMarks(view: View): Record<string, string> {
  const marks: Record<string, string> = {}
  for (const event of view.span.events) {
    const date = event.start.slice(0, 10)
    if (!event.routine) marks[date] ??= colorOf(view.span, event.calendars[0])
  }
  for (const { item, where } of everything(view)) {
    const due = dueOn(item)
    if (due && (timeOf(item.due) || due !== todayOf(view))) marks[due] ??= 'subtle'
    const reminder = remindsOn(view, item, where)
    if (reminder) marks[reminder] ??= 'subtle'
  }
  return marks
}

/** A month's holidays and days off in a line: `25 Christmas Day · 26 Boxing Day · off 21–23`. */
export function monthNotes(span: Span, month: string): string {
  const holidays = Object.entries(span.holidays)
    .filter(([date]) => date.startsWith(month))
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([date, name]) => `${Number(date.slice(8, 10))} ${name}`)
  const off = span.daysOff.filter(d => d.startsWith(month)).map(d => Number(d.slice(8, 10))).sort((a, b) => a - b)
  const runs: string[] = []
  for (let n = 0; n < off.length; n++) {
    let end = n
    while (end + 1 < off.length && off[end + 1] === (off[end] ?? 0) + 1) end++
    runs.push(end > n ? `${off[n]}–${off[end]}` : `${off[n]}`)
    n = end
  }
  return [...holidays, ...(runs.length ? [`off ${runs.join(', ')}`] : [])].join(' · ')
}
