// PROTOTYPE, throw away. What the redesigned pane needs beyond `agenda.py view`: three calendars merged, holidays and
// days off, the current work and the spend. Made-up names, dated around today.

import type { CalEvent, Extra, Item, View } from '../types'
import { everything } from './agenda'
import { addDays, isoWeek, weekdayOf } from './dates'

export const CALENDARS = [
  { label: 'Work', color: 'suggestion' },
  { label: 'Family', color: 'merged' },
  { label: 'Personal', color: 'planMode' },
  { label: 'You', color: 'subtle' },
]

const HOLIDAYS: Record<string, string> = {
  '2026-12-25': 'Christmas Day',
  '2026-12-26': 'Boxing Day',
  '2027-01-01': "New Year's Day",
}

const OFF = ['2026-12-24', '2026-12-28', '2026-12-29', '2026-12-30', '2026-12-31']

function at(date: string, time: string): string {
  return `${date}T${time}:00+01:00`
}

/** The agenda's own events, labelled by where they came from, each linked to the item the judge would relate it to. */
function eventsOfView(view: View, relate: boolean): CalEvent[] {
  const items = everything(view).map(p => p.item)
  const find = (start: string) => items.find(i => i.title.startsWith(start))?.id
  const related: Record<string, string | undefined> = relate
    ? { 'Orion sync': find('Goal orion-ready'), '1:1 with Ola': find('Ola: review') }
    : {}
  return items
    .filter((i: Item) => i.kind === 'event' && i.start)
    .map(i => ({
      id: `item-${i.id}`,
      title: i.title,
      start: i.start ?? '',
      end: i.end,
      calendars: [i.origin === 'user' ? 'You' : 'Work'],
      related: related[i.title],
    }))
}

function hoursOf(now: string, holidays: Record<string, string>, daysOff: string[]): Extra['hours'] {
  const date = now.slice(0, 10)
  if (daysOff.includes(date)) return 'day off'
  const time = now.slice(11, 16)
  return weekdayOf(date) > 4 || holidays[date] || time < '07:00' || time >= '18:00' ? 'quiet' : 'working'
}

export function testExtra(view: View, now: string): Extra {
  const today = now.slice(0, 10)
  const events = eventsOfView(view, true)
  for (let d = addDays(today, -40); d <= addDays(today, 70); d = addDays(d, 1)) {
    const weekday = weekdayOf(d)
    if (weekday > 4 || HOLIDAYS[d] || OFF.includes(d)) continue
    events.push({ id: `standup-${d}`, title: 'Stand-up', start: at(d, '09:15'), end: at(d, '09:30'), calendars: ['Work'],
      isRoutine: true })
    if (weekday === 1 || weekday === 3) {
      events.push({ id: `focus-${d}`, title: 'Focus block', start: at(d, '12:30'), end: at(d, '13:45'),
        calendars: ['Work'], isRoutine: true })
    }
    if (weekday === 4 && isoWeek(d) % 2 === 0) {
      events.push({ id: `review-${d}`, title: 'Sprint review', start: at(d, '14:00'), end: at(d, '15:00'),
        calendars: ['Work'] })
    }
  }
  events.push(
    { id: 'bank', title: 'Call with the bank', start: at(today, '16:30'), end: at(today, '17:00'), calendars: ['Family'] },
    { id: 'dentist', title: 'Dentist', start: at(addDays(today, 1), '08:00'), end: at(addDays(today, 1), '08:45'),
      calendars: ['Personal'] },
    { id: 'accountant', title: 'Year-end with the accountant', start: at('2026-12-10', '19:00'),
      end: at('2026-12-10', '20:00'), calendars: ['Family'] },
    { id: 'board', title: 'Board meeting', start: at('2026-12-15', '17:00'), end: at('2026-12-15', '18:30'),
      calendars: ['Family'] },
    { id: 'concert', title: 'School Christmas concert', start: at('2026-12-16', '18:00'), end: at('2026-12-16', '19:00'),
      calendars: ['Personal'] },
    { id: 'party', title: 'Christmas party', start: at('2026-12-18', '19:00'), calendars: ['Work', 'Personal'] },
    { id: 'stocktake', title: 'Stocktaking', start: '2026-12-30', calendars: ['Family'] },
  )
  return {
    calendars: CALENDARS,
    events,
    holidays: HOLIDAYS,
    daysOff: OFF,
    goals: [
      { slug: 'orion-ready', statement: 'Orion ready for production', state: 'waits' },
      { slug: 'contoso-ready', statement: 'Contoso takes live test orders on test', state: 'running' },
    ],
    issues: [
      { id: 'OPS-142', title: 'Live test orders for Contoso', url: 'https://linear.app/example/issue/OPS-142' },
      { id: 'OPS-151', title: 'Seed data for the report builder', url: 'https://linear.app/example/issue/OPS-151' },
      { id: 'OPS-160', title: "Allowlist the vendor's new addresses", url: 'https://linear.app/example/issue/OPS-160' },
    ],
    sessions: [
      { name: 'report builder', repository: '~/Dev/reports', isWorking: true },
      { name: 'skills', repository: '~/Dev/skills', isWorking: false },
    ],
    spend: { used: 1.4, cap: 3 },
    hours: hoursOf(now, HOLIDAYS, OFF),
    hasCurrentWork: true,
  }
}

type More = { kind: Item['kind']; title: string; source: string; due?: string; remind?: string; start?: string }

/** More made-up items, so every column is longer than the pane and it scrolls. */
export function fillTestView(view: View, now: string): View {
  const today = now.slice(0, 10)
  const more: Partial<Record<string, More[]>> = {
    overdue: [{ kind: 'todo', title: 'Approve the November expenses', source: 'user', due: addDays(today, -2) }],
    today: [
      { kind: 'todo', title: 'Review the migration plan for the orders table', source: 'linear', due: today },
      { kind: 'todo', title: 'Send Kari the allowlist diff', source: 'slack', due: `${today}T16:00:00+01:00` },
      { kind: 'todo', title: 'Update the Orion readiness checklist', source: 'user', due: today },
    ],
    sessions: [{ kind: 'todo', title: 'report builder waits for you (permission to run the seed)', source: 'session' }],
    asks: [
      { kind: 'todo', title: 'Erik: can you look at the flaky checkout test?', source: 'slack' },
      { kind: 'todo', title: 'OPS-171: estimate the export rewrite', source: 'linear' },
      { kind: 'todo', title: 'Nina: which customers get the import first?', source: 'slack' },
    ],
    waiting: [
      { kind: 'waiting', title: 'Vendor: new API keys for test', source: 'mail', due: addDays(today, 3) },
      { kind: 'waiting', title: 'Erik: answer on the seed data', source: 'slack' },
      { kind: 'waiting', title: 'Review of PR 412, the export cache', source: 'user' },
    ],
    headsUps: [
      { kind: 'heads-up', title: 'Staging database restarts Saturday 02:00', source: 'slack' },
      {
        kind: 'heads-up',
        title: 'Erik wrote a long message in #platform about the staging database, the migration window, the rollback ' +
          'plan and who needs to be around on Saturday night when it happens, with a link to the runbook',
        source: 'slack',
      },
      { kind: 'heads-up', title: 'OPS-142 moved to In review', source: 'linear' },
      { kind: 'heads-up', title: 'New Node version on the build agents from Monday', source: 'slack' },
      { kind: 'heads-up', title: 'Contoso asked for the go-live date in #customers', source: 'slack' },
    ],
    upcoming: [
      { kind: 'todo', title: 'Quarterly access review', source: 'user', due: addDays(today, 6) },
      { kind: 'event', title: 'Customer demo: Northwind', source: 'calendar', start: `${addDays(today, 5)}T13:00:00+01:00` },
      { kind: 'todo', title: 'Renew the domain for the docs site', source: 'user', due: addDays(today, 9) },
    ],
    notes: [
      { kind: 'note', title: 'The seed script needs the vendor sandbox up', source: 'user' },
      { kind: 'note', title: 'Ask for a staging copy of production data before the demo', source: 'user' },
      { kind: 'note', title: 'Polaris: PDF first, JSON later?', source: 'user' },
    ],
    links: [
      { kind: 'link', title: 'Export rewrite design doc', source: 'user' },
      { kind: 'link', title: 'Grafana: order pipeline', source: 'user' },
    ],
  }
  let id = 900
  const make = (m: More): Item => {
    id += 1
    const isSource = m.source !== 'user'
    return {
      id: String(id),
      kind: m.kind,
      title: m.title,
      origin: m.source,
      status: 'open',
      createdAt: `${today}T08:00:00+01:00`,
      updatedAt: `${today}T08:00:00+01:00`,
      sources: isSource ? [{ source: m.source, ref: `ref-${id}`, link: `https://example.com/${m.source}/${id}` }] : [],
      ...(m.due ? { due: m.due } : {}),
      ...(m.remind ? { remind: m.remind } : {}),
      ...(m.start ? { start: m.start } : {}),
      ...(m.kind === 'link' ? { url: `https://example.com/link/${id}` } : {}),
    }
  }
  return {
    ...view,
    sections: view.sections.map(section => ({ ...section, items: [...section.items, ...(more[section.name] ?? []).map(make)] })),
    notes: [...view.notes, ...(more.notes ?? []).map(make)],
    links: [...view.links, ...(more.links ?? []).map(make)],
  }
}

/** Around your real agenda: its own events, the holidays, and nothing the view doesn't give yet. */
export function yourExtra(view: View, now: string): Extra {
  return {
    calendars: CALENDARS,
    events: eventsOfView(view, false),
    holidays: HOLIDAYS,
    daysOff: [],
    goals: [],
    issues: [],
    sessions: [],
    spend: null,
    hours: hoursOf(now, HOLIDAYS, []),
    hasCurrentWork: false,
  }
}
