// The agenda as the view reads it: times in words, the items that need the user now, what a press on an item does,
// and what /jot makes of the user's words. Nothing here touches the engine; register.tsx does.

import type { Item, Kind, SectionName, View } from '../types'

export type Where = SectionName | 'snoozed' | 'notes' | 'links'
export type Placed = { item: Item; where: Where }

/** A change through agenda.py: its arguments, the line that says it happened, and the arguments that undo it. */
export type Change = {
  type: 'change'
  key: string
  label: string
  hotkey?: string
  args: string[]
  said: string
  undo: string[] | null
}
/** Words that go to the assistant session as the user's own, for what needs judgment. */
export type Ask = { type: 'ask'; key: string; label: string; hotkey?: string; words: string }
/** A link to open: the item's URL, or the message it came from. */
export type Open = { type: 'open'; key: string; label: string; href: string }
export type Action = Change | Ask | Open

const SOURCE_NAMES: Record<string, string> = {
  slack: 'Slack',
  linear: 'Linear',
  mail: 'Mail',
  calendar: 'Calendar',
  session: 'Session',
  goal: 'Goal',
  user: 'You',
}

export const SECTION_NAMES: Record<Where, string> = {
  overdue: 'Overdue',
  today: 'Today',
  sessions: 'Sessions waiting',
  asks: 'Asks',
  waiting: 'Waiting on',
  headsUps: 'Heads-ups',
  upcoming: 'Coming up',
  snoozed: 'Snoozed',
  notes: 'Notes',
  links: 'Links',
}

/** The lists the pane draws, in order: the sections, then what is hidden or kept. */
export const LISTS: Where[] = [
  'overdue', 'today', 'sessions', 'asks', 'waiting', 'headsUps', 'upcoming', 'snoozed', 'notes', 'links',
]

const WEEKDAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat']
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
const TITLE_CHARS = 120

export function plural(count: number, word: string): string {
  return `${count} ${word}${count === 1 ? '' : 's'}`
}

// --- time ------------------------------------------------------------------------------------------------------------

/** The wall-clock time of a moment, `HH:MM`, or '' for a date. */
export function hm(when: string | null | undefined): string {
  return when && when.length > 10 ? when.slice(11, 16) : ''
}

function dayNumber(date: string): number {
  const [year = 0, month = 1, day = 1] = date.slice(0, 10).split('-').map(Number)
  return Date.UTC(year, month - 1, day) / 86_400_000
}

function dateOf(day: number): string {
  return new Date(day * 86_400_000).toISOString().slice(0, 10)
}

/** `today`, `tomorrow`, `yesterday`, a weekday within the week either side, or a date such as `7 Dec`. */
export function dayWords(date: string, today: string): string {
  const diff = dayNumber(date) - dayNumber(today)
  if (diff === 0) return 'today'
  if (diff === 1) return 'tomorrow'
  if (diff === -1) return 'yesterday'
  if (Math.abs(diff) < 7) return WEEKDAYS[new Date(dayNumber(date) * 86_400_000).getUTCDay()] ?? date
  return `${Number(date.slice(8, 10))} ${MONTHS[Number(date.slice(5, 7)) - 1] ?? ''}`
}

/** A day and time in words, such as `tomorrow 08:00` or `Thu`. */
function whenWords(when: string, today: string): string {
  return [dayWords(when, today), hm(when)].filter(Boolean).join(' ')
}

export function minutesBetween(from: string, to: string): number {
  return Math.round((Date.parse(to) - Date.parse(from)) / 60_000)
}

/** How long until a moment: `in 20 min`, `in 1 h 5 min`, `in 3 h`. */
export function countdown(minutes: number): string {
  if (minutes <= 0) return 'now'
  if (minutes < 60) return `in ${minutes} min`
  const rest = minutes % 60
  return `in ${Math.floor(minutes / 60)} h${rest ? ` ${rest} min` : ''}`
}

/** The next event in a phrase: what, when, and how long until it, or until when it runs. */
export function nextWords(view: View): string | null {
  const next = view.next
  if (!next?.start) return null
  const today = view.now.slice(0, 10)
  if (Date.parse(next.start) <= Date.parse(view.now)) {
    return `${next.title} until ${next.end ? hm(next.end) : 'later'}`
  }
  const at = next.start.slice(0, 10) === today ? hm(next.start) : whenWords(next.start, today)
  return `${next.title} ${at}, ${countdown(minutesBetween(view.now, next.start))}`
}

/** The row's time column: a time today, or the day. */
export function whenShort(item: Item, today: string): string {
  const at = item.snoozedUntil ?? item.start ?? item.due
  if (!at) return ''
  if (at.slice(0, 10) === today) return hm(at) || 'today'
  const diff = dayNumber(at) - dayNumber(today)
  if (Math.abs(diff) < 7) return WEEKDAYS[new Date(dayNumber(at) * 86_400_000).getUTCDay()] ?? ''
  return `${Number(at.slice(8, 10))}.${Number(at.slice(5, 7))}`
}

/** When an item is, in words: `was due yesterday`, `due today 15:00`, `Thu 10:00–10:30`, `until tomorrow 08:00`. */
export function itemWhen(item: Item, today: string): string {
  if (item.snoozedUntil) return `snoozed until ${whenWords(item.snoozedUntil, today)}`
  if (item.start) {
    const span = item.end && hm(item.end) ? `–${hm(item.end)}` : ''
    return `${whenWords(item.start, today)}${span}`
  }
  if (item.due) {
    return `${item.due.slice(0, 10) < today ? 'was due' : 'due'} ${whenWords(item.due, today)}`
  }
  return ''
}

/** A local date and time, `YYYY-MM-DDTHH:MM`, so many minutes after another. */
function minutesAfter(local: string, minutes: number): string {
  const [date = '', time = '00:00'] = local.split('T')
  const [hours = 0, mins = 0] = time.split(':').map(Number)
  const at = dayNumber(date) * 86_400_000 + (hours * 60 + mins + minutes) * 60_000
  return new Date(at).toISOString().slice(0, 16)
}

export type Snooze = { key: string; label: string; until: string }

/** Where a snooze may send an item from now: an hour on, 13:00 while it is morning, tomorrow, and Monday. */
export function snoozes(now: string): Snooze[] {
  const local = now.slice(0, 16)
  const today = local.slice(0, 10)
  const day = dayNumber(today)
  const choices: Snooze[] = [{ key: 'hour', label: '1 h', until: minutesAfter(local, 60) }]
  if (Number(local.slice(11, 13)) < 12) {
    choices.push({ key: 'afternoon', label: '13:00', until: `${today}T13:00` })
  }
  choices.push({ key: 'tomorrow', label: 'Tomorrow', until: `${dateOf(day + 1)}T08:00` })
  const toMonday = (8 - new Date(day * 86_400_000).getUTCDay()) % 7 || 7
  if (toMonday > 1) {
    choices.push({ key: 'monday', label: 'Monday', until: `${dateOf(day + toMonday)}T08:00` })
  }
  return choices
}

// --- the agenda --------------------------------------------------------------------------------------------------------

/** A source as the user reads it: `Slack`, `Linear`, `You`. */
export function sourceLabel(source: string): string {
  return SOURCE_NAMES[source] ?? source
}

/** Where an item came from first. */
export function sourceName(item: Item): string {
  return sourceLabel(item.sources[0]?.source ?? item.origin)
}

export function placed(view: View, where: Where): Placed[] {
  const items =
    where === 'snoozed' ? view.snoozed
    : where === 'notes' ? view.notes
    : where === 'links' ? view.links
    : (view.sections.find(s => s.name === where)?.items ?? [])
  return items.map(item => ({ item, where }))
}

/** Every open item, with the list it is in. */
export function everything(view: View): Placed[] {
  return LISTS.flatMap(where => placed(view, where))
}

/** What needs the user now, in the order the Now card steps through it: overdue, sessions, today's to-dos, asks. */
export function needsYou(view: View): Placed[] {
  return [
    ...placed(view, 'overdue'),
    ...placed(view, 'sessions'),
    ...placed(view, 'today').filter(p => p.item.kind === 'todo'),
    ...placed(view, 'asks'),
  ]
}

/** The item the Now card shows: the one picked, while it is open, or the first that needs the user. */
export function shownItem(view: View, picked: string | null): Placed | undefined {
  return everything(view).find(p => p.item.id === picked) ?? needsYou(view)[0]
}

/** The item a step from the shown one along what needs the user, wrapping at either end. */
export function stepped(view: View, shown: string | undefined, step: number): string | null {
  const queue = needsYou(view)
  if (queue.length === 0) return null
  const at = queue.findIndex(p => p.item.id === shown)
  const from = at < 0 ? (step > 0 ? -1 : 0) : at
  return queue[(from + step + queue.length) % queue.length]?.item.id ?? null
}

const COUNTED: Record<SectionName, (count: number) => string> = {
  overdue: n => `${n} overdue`,
  today: n => `${n} today`,
  sessions: n => `${plural(n, 'session')} waiting`,
  asks: n => plural(n, 'ask'),
  waiting: n => `${n} waiting`,
  headsUps: n => plural(n, 'heads-up'),
  upcoming: n => `${n} coming up`,
}

/** Each section that holds anything, counted: `1 overdue · 4 today · 2 sessions waiting`. */
export function countsLine(view: View): string {
  return view.sections
    .filter(s => s.items.length > 0)
    .map(s => COUNTED[s.name](s.items.length))
    .join(' · ')
}

export function failingLine(view: View): string {
  return view.failing
    .map(name => `${sourceLabel(name)} failing: ${view.sources[name]?.error ?? 'no reason given'}`)
    .join('; ')
}

// --- presses -----------------------------------------------------------------------------------------------------------

function change(key: string, label: string, args: string[], said: string, undo: string[] | null, hotkey?: string): Change {
  return { type: 'change', key, label, args, said, undo, hotkey }
}

/** The item's own actions, the main one first. Drafting needs judgment, so it is offered only in the assistant session. */
export function actionsFor(placedItem: Placed, inAssistant: boolean): Action[] {
  const { item, where } = placedItem
  const source = item.sources[0]?.source ?? item.origin
  const actions: Action[] = []
  if (where === 'snoozed') {
    actions.push(change('wake', 'Wake', ['snooze', item.id, 'none'], `Woken: ${item.title}`,
      item.snoozedUntil ? ['snooze', item.id, item.snoozedUntil] : null, 'w'))
  } else if ((item.kind === 'todo' || item.kind === 'waiting') && source !== 'session' && source !== 'goal') {
    actions.push(change('done', item.kind === 'waiting' ? 'Got it' : 'Done', ['done', item.id],
      `Done: ${item.title}`, ['reopen', item.id], 'd'))
  }
  if (inAssistant && where !== 'snoozed' && item.kind === 'todo' && (source === 'slack' || source === 'mail')) {
    actions.push({ type: 'ask', key: 'draft', label: 'Draft reply', hotkey: 'r',
      words: `Draft a reply for item ${item.id}, "${item.title}".` })
  }
  if (inAssistant && where !== 'snoozed' && item.kind === 'waiting') {
    actions.push({ type: 'ask', key: 'nudge', label: 'Draft nudge', hotkey: 'r',
      words: `Draft a nudge for item ${item.id}, "${item.title}".` })
  }
  const href = item.kind === 'link' ? item.url : item.sources[0]?.link
  if (href) {
    const name = item.kind === 'link' ? '' : ` in ${sourceName(item)}`
    actions.push({ type: 'open', key: 'open', label: `Open${name}`, href })
  }
  return actions
}

/** What takes an item off the agenda: Delete for a note or link, Seen for a heads-up, Dismiss for the rest. */
export function closerFor(item: Item): Change {
  if (item.kind === 'note' || item.kind === 'link') {
    return change('delete', 'Delete', ['delete', item.id], `Deleted: ${item.title}`, null, 'x')
  }
  const label = item.kind === 'heads-up' ? 'Seen' : 'Dismiss'
  return change('dismiss', label, ['dismiss', item.id], `${label === 'Seen' ? 'Seen' : 'Dismissed'}: ${item.title}`,
    ['reopen', item.id], 'x')
}

export function snoozable(placedItem: Placed): boolean {
  const { kind } = placedItem.item
  return placedItem.where !== 'snoozed' && (kind === 'todo' || kind === 'waiting' || kind === 'heads-up')
}

export function snoozeChange(item: Item, choice: Snooze, today: string): Change {
  return change(`snooze-${choice.key}`, choice.label, ['snooze', item.id, choice.until],
    `Snoozed until ${whenWords(choice.until, today)}: ${item.title}`, ['snooze', item.id, 'none'])
}

// --- /jot --------------------------------------------------------------------------------------------------------------

export type Jot = { kind: Kind; title: string; url?: string; text?: string; hasTime: boolean }

const PREFIXES: [RegExp, Kind][] = [
  [/^(note|idea)\s*:\s*/i, 'note'],
  [/^link\s*:\s*/i, 'link'],
  [/^waiting( on)?\s*:\s*/i, 'waiting'],
  [/^heads[- ]?up\s*:\s*/i, 'heads-up'],
  [/^to-?do\s*:\s*/i, 'todo'],
]
const URL = /https?:\/\/\S+/

// Words that may set a due date or a reminder, in English and Norwegian. A jot with any of them goes to the
// assistant session to read the time; one it reads needlessly costs a turn, one it misses loses a reminder.
const TIME_WORDS = new RegExp(
  [
    '\\d',
    '\\b(today|tonight|tomorrow|morning|afternoon|evening|noon|lunch|weekend|week|month)\\b',
    '\\b(monday|tuesday|wednesday|thursday|friday|saturday|sunday)\\b',
    '\\b(i dag|i morgen|i kveld|kl|mandag|tirsdag|onsdag|torsdag|fredag|lørdag|søndag|neste uke)\\b',
  ].join('|'),
  'i',
)

/** The item a jot makes: its kind from a prefix or a URL, its title one line of the words, the rest kept as text. */
export function readJot(words: string): Jot | null {
  let rest = words.trim().replace(/\s+/g, ' ')
  if (!rest) return null
  let kind: Kind = 'todo'
  for (const [prefix, named] of PREFIXES) {
    if (prefix.test(rest)) {
      kind = named
      rest = rest.replace(prefix, '')
      break
    }
  }
  const url = rest.match(URL)?.[0]
  if (url && (kind === 'link' || rest === url)) {
    const title = rest.replace(url, '').replace(/^[\s:–-]+|[\s:–-]+$/g, '') || url.replace(/^https?:\/\//, '')
    return { kind: 'link', title: oneLine(title), url, hasTime: false }
  }
  if (!rest || kind === 'link') return null
  const title = oneLine(rest)
  const hasTime = (kind === 'todo' || kind === 'waiting') && TIME_WORDS.test(rest)
  return { kind, title, ...(title !== rest ? { text: rest } : {}), hasTime }
}

function oneLine(words: string): string {
  if (words.length <= TITLE_CHARS) return words
  const cut = words.slice(0, TITLE_CHARS - 1)
  return `${cut.slice(0, cut.lastIndexOf(' ') > 60 ? cut.lastIndexOf(' ') : cut.length)}…`
}

/** agenda.py's arguments for a jot. */
export function jotArgs(jot: Jot): string[] {
  return [
    'add', jot.kind, jot.title,
    ...(jot.url ? ['--url', jot.url] : []),
    ...(jot.text ? ['--text', jot.text] : []),
  ]
}
