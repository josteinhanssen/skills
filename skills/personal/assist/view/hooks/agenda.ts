// The agenda as the view reads it: times in words, the lists and what needs the user now, and what a press on an item
// does. Nothing here touches the engine; register.tsx does.

import type { Home, Item, SectionName, View } from '../types'

export type Where = SectionName | 'snoozed' | 'notes' | 'links'
export type Placed = { item: Item; where: Where }
/** The arguments of one agenda.py command, such as `['snooze', '7', 'none']`. */
export type AgendaArgs = readonly string[]

/** A change through agenda.py: its arguments, the line that says it happened, and the arguments that undo it. */
export type Change = {
  type: 'change'
  key: string
  label: string
  hotkey?: string
  args: AgendaArgs
  said: string
  undo: AgendaArgs | null
}
/** Words that go to the assistant session as the user's own, for what needs judgment. */
export type Ask = { type: 'ask'; key: string; label: string; hotkey?: string; words: string }
/** A link to open: the item's URL, or the message it came from. */
export type Open = { type: 'open'; key: string; label: string; href: string }
export type Action = Change | Ask | Open

type List = {
  title: string
  color?: string
  /** Why an item from this list is in the Now card. */
  why?: string
  /** The list's count in words, for the lists the counts line names. */
  counted?: (count: number) => string
}

/** Every list the pane draws, in order: how it is titled, colored and counted. */
export const LISTS: Record<Where, List> = {
  overdue: { title: 'Overdue', color: 'error', why: 'Overdue', counted: n => `${n} overdue` },
  today: { title: 'Today', color: 'suggestion', why: 'Today', counted: n => `${n} today` },
  sessions: {
    title: 'Sessions waiting',
    color: 'warning',
    why: 'Waits for you',
    counted: n => `${plural(n, 'session')} waiting`,
  },
  asks: { title: 'Asks', color: 'warning', why: 'Asks you', counted: n => plural(n, 'ask') },
  waiting: { title: 'Waiting on', counted: n => `${n} waiting` },
  headsUps: { title: 'Heads-ups', counted: n => plural(n, 'heads-up') },
  upcoming: { title: 'Coming up', counted: n => `${n} coming up` },
  snoozed: { title: 'Snoozed' },
  notes: { title: 'Notes' },
  links: { title: 'Links' },
}

export const WHERE = Object.keys(LISTS) as Where[]

/** What the band counts: what needs the user, and today. */
const BAND_COUNTS: SectionName[] = ['overdue', 'sessions', 'asks', 'today']

const SOURCE_NAMES: Record<string, string> = {
  slack: 'Slack',
  linear: 'Linear',
  mail: 'Mail',
  calendar: 'Calendar',
  session: 'Session',
  goal: 'Goal',
  user: 'You',
}

const WEEKDAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat']
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
const DAY_MS = 86_400_000

export function plural(count: number, word: string): string {
  return `${count} ${word}${count === 1 ? '' : 's'}`
}

// --- time ------------------------------------------------------------------------------------------------------------
// Every time the view holds is ISO 8601 in the user's timezone, so a date and a wall-clock time are read off the text.

/** The date of the view's now, `YYYY-MM-DD`. */
export function todayOf(view: View): string {
  return view.now.slice(0, 10)
}

/** The wall-clock time of a moment, `HH:MM`, or '' for a date alone. */
export function timeOf(when: string | null | undefined): string {
  return when && when.length > 10 ? when.slice(11, 16) : ''
}

function dayNumber(date: string): number {
  const [year = 0, month = 1, day = 1] = date.slice(0, 10).split('-').map(Number)
  return Date.UTC(year, month - 1, day) / DAY_MS
}

function dateOf(day: number): string {
  return new Date(day * DAY_MS).toISOString().slice(0, 10)
}

function weekday(date: string): string {
  return WEEKDAYS[new Date(dayNumber(date) * DAY_MS).getUTCDay()] ?? date
}

/** `today`, `tomorrow`, `yesterday`, a weekday within the week either side, or a date such as `7 Dec`. */
export function dayWords(date: string, today: string): string {
  const diff = dayNumber(date) - dayNumber(today)
  if (diff === 0) return 'today'
  if (diff === 1) return 'tomorrow'
  if (diff === -1) return 'yesterday'
  if (Math.abs(diff) < 7) return weekday(date)
  return `${Number(date.slice(8, 10))} ${MONTHS[Number(date.slice(5, 7)) - 1] ?? ''}`
}

/** A moment in words: its time when it is today (`14:00`), else its day and any time (`tomorrow 08:00`, `Fri`). */
export function momentWords(when: string, today: string): string {
  if (when.slice(0, 10) === today) return timeOf(when) || 'today'
  return [dayWords(when, today), timeOf(when)].filter(Boolean).join(' ')
}

/** A moment, written in UTC or any offset, as wall-clock time at the offset `like` has. */
export function atOffset(moment: string, like: string): string {
  const offset = /([+-])(\d\d):(\d\d)$/.exec(like)
  const minutes = offset ? (offset[1] === '-' ? -1 : 1) * (Number(offset[2]) * 60 + Number(offset[3])) : 0
  const wall = new Date(Date.parse(moment) + minutes * 60_000).toISOString().slice(0, 19)
  return `${wall}${offset ? offset[0] : 'Z'}`
}

export function minutesBetween(from: string, to: string): number {
  return Math.round((Date.parse(to) - Date.parse(from)) / 60_000)
}

/** How long until a moment later today: `in 20 min`, `in 1 h 5 min`, `in 3 h`. */
export function countdown(minutes: number): string {
  if (minutes <= 0) return 'now'
  if (minutes < 60) return `in ${minutes} min`
  const rest = minutes % 60
  return `in ${Math.floor(minutes / 60)} h${rest ? ` ${rest} min` : ''}`
}

/** The next event in a phrase: until when it runs, or when it starts, with how long until then when that is today. */
export function nextWords(view: View): string | null {
  const next = view.next
  if (!next?.start) return null
  const today = todayOf(view)
  if (Date.parse(next.start) <= Date.parse(view.now)) {
    return `${next.title} until ${next.end ? momentWords(next.end, today) : 'later'}`
  }
  const when = momentWords(next.start, today)
  if (next.start.slice(0, 10) !== today) return `${next.title} ${when}`
  return `${next.title} ${when}, ${countdown(minutesBetween(view.now, next.start))}`
}

/** A row's time column: a time today, a weekday within the week, or a date such as `7.12`. */
export function whenShort(item: Item, today: string): string {
  const when = item.snoozedUntil ?? item.start ?? item.due
  if (!when) return ''
  if (when.slice(0, 10) === today) return timeOf(when) || 'today'
  if (Math.abs(dayNumber(when) - dayNumber(today)) < 7) return weekday(when)
  return `${Number(when.slice(8, 10))}.${Number(when.slice(5, 7))}`
}

/** When an item is, in words: `was due yesterday`, `due 15:00`, `Thu 10:00–10:30`, `snoozed until tomorrow 08:00`. */
export function itemWhen(item: Item, today: string): string {
  if (item.snoozedUntil) return `snoozed until ${momentWords(item.snoozedUntil, today)}`
  if (item.start) {
    const span = timeOf(item.end) ? `–${timeOf(item.end)}` : ''
    return `${momentWords(item.start, today)}${span}`
  }
  if (item.due) return `${item.due.slice(0, 10) < today ? 'was due' : 'due'} ${momentWords(item.due, today)}`
  return ''
}

/** A local date and time, `YYYY-MM-DDTHH:MM`, so many minutes after another. */
function minutesAfter(local: string, minutes: number): string {
  const [date = '', time = '00:00'] = local.split('T')
  const [hours = 0, mins = 0] = time.split(':').map(Number)
  return new Date(dayNumber(date) * DAY_MS + (hours * 60 + mins + minutes) * 60_000).toISOString().slice(0, 16)
}

export type Snooze = { key: string; label: string; hotkey?: string; until: string }

/** Where a snooze may send an item from now: an hour on, 13:00 while it is morning, tomorrow, and Monday. */
export function snoozes(now: string): Snooze[] {
  const local = now.slice(0, 16)
  const today = local.slice(0, 10)
  const day = dayNumber(today)
  const choices: Snooze[] = [{ key: 'hour', label: '1 h', hotkey: 's', until: minutesAfter(local, 60) }]
  if (Number(local.slice(11, 13)) < 12) {
    choices.push({ key: 'afternoon', label: '13:00', until: `${today}T13:00` })
  }
  choices.push({ key: 'tomorrow', label: 'Tomorrow', hotkey: 't', until: `${dateOf(day + 1)}T08:00` })
  const toMonday = (8 - new Date(day * DAY_MS).getUTCDay()) % 7 || 7
  if (toMonday > 1) {
    choices.push({ key: 'monday', label: 'Monday', until: `${dateOf(day + toMonday)}T08:00` })
  }
  return choices
}

// --- the agenda --------------------------------------------------------------------------------------------------------

/** Whether this session is the one that holds the agenda. */
export function holdsAgenda(view: View | null, session: string): boolean {
  return !!view?.assistant.session && view.assistant.session === session
}

/** A source as the user reads it: `Slack`, `Linear`, `You`. */
export function sourceLabel(source: string): string {
  return SOURCE_NAMES[source] ?? source
}

/** Where an item came from first: a source, or `user`. */
function sourceOf(item: Item): string {
  return item.sources[0]?.source ?? item.origin
}

export function sourceName(item: Item): string {
  return sourceLabel(sourceOf(item))
}

/** Where a link item points, or the item at its source. */
export function hrefOf(item: Item): string | undefined {
  return item.kind === 'link' ? item.url : item.sources.find(ref => ref.link)?.link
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
  return WHERE.flatMap(where => placed(view, where))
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

/** Each list that holds anything, counted: `1 overdue · 4 today · 2 sessions waiting`. */
export function countsLine(view: View): string {
  return view.sections
    .filter(s => s.items.length > 0)
    .map(s => LISTS[s.name].counted?.(s.items.length))
    .filter(Boolean)
    .join(' · ')
}

/** The band's counts: what needs the user, and today, each with its list's color. */
export function bandCounts(view: View): { text: string; color?: string }[] {
  return BAND_COUNTS.filter(name => view.counts[name] > 0).map(name => ({
    text: LISTS[name].counted?.(view.counts[name]) ?? '',
    color: LISTS[name].color,
  }))
}

export function failingLine(view: View): string {
  return view.failing
    .map(name => `${sourceLabel(name)} failing: ${view.sources[name]?.error ?? 'no reason given'}`)
    .join('; ')
}

// --- presses -----------------------------------------------------------------------------------------------------------

function changeOf(change: Omit<Change, 'type'>): Change {
  return { type: 'change', ...change }
}

/** The item's own actions, the main one first. Drafting needs judgment, so it is offered only in the assistant session. */
export function actionsFor(placedItem: Placed, inAssistant: boolean): Action[] {
  const { item, where } = placedItem
  const source = sourceOf(item)
  const actions: Action[] = []
  if (where === 'snoozed') {
    actions.push(changeOf({
      key: 'wake',
      label: 'Wake',
      hotkey: 'w',
      args: ['snooze', item.id, 'none'],
      said: `Woken: ${item.title}`,
      undo: item.snoozedUntil ? ['snooze', item.id, item.snoozedUntil] : null,
    }))
  } else if ((item.kind === 'todo' || item.kind === 'waiting') && source !== 'session' && source !== 'goal') {
    actions.push(changeOf({
      key: 'done',
      label: item.kind === 'waiting' ? 'Got it' : 'Done',
      hotkey: 'd',
      args: ['done', item.id],
      said: `Done: ${item.title}`,
      undo: ['reopen', item.id],
    }))
  }
  if (inAssistant && where !== 'snoozed' && item.kind === 'todo' && (source === 'slack' || source === 'mail')) {
    actions.push({ type: 'ask', key: 'draft', label: 'Draft reply', hotkey: 'r',
      words: `Draft a reply for item ${item.id}, "${item.title}".` })
  }
  if (inAssistant && where !== 'snoozed' && item.kind === 'waiting') {
    actions.push({ type: 'ask', key: 'nudge', label: 'Draft nudge', hotkey: 'r',
      words: `Draft a nudge for item ${item.id}, "${item.title}".` })
  }
  const href = hrefOf(item)
  if (href) {
    actions.push({ type: 'open', key: 'open', label: item.kind === 'link' ? 'Open' : `Open in ${sourceName(item)}`, href })
  }
  return actions
}

/** What takes an item off the agenda: Delete for a note or link, Seen for a heads-up, Dismiss for the rest. */
export function closerFor(item: Item): Change {
  if (item.kind === 'note' || item.kind === 'link') {
    return changeOf({ key: 'delete', label: 'Delete', hotkey: 'x', args: ['delete', item.id],
      said: `Deleted: ${item.title}`, undo: null })
  }
  const isSeen = item.kind === 'heads-up'
  return changeOf({ key: 'dismiss', label: isSeen ? 'Seen' : 'Dismiss', hotkey: 'x', args: ['dismiss', item.id],
    said: `${isSeen ? 'Seen' : 'Dismissed'}: ${item.title}`, undo: ['reopen', item.id] })
}

export function snoozable(placedItem: Placed): boolean {
  const { kind } = placedItem.item
  return placedItem.where !== 'snoozed' && (kind === 'todo' || kind === 'waiting' || kind === 'heads-up')
}

export function snoozeChange(item: Item, choice: Snooze, today: string): Change {
  return changeOf({
    key: `snooze-${choice.key}`,
    label: choice.label,
    hotkey: choice.hotkey,
    args: ['snooze', item.id, choice.until],
    said: `Snoozed until ${momentWords(choice.until, today)}: ${item.title}`,
    undo: ['snooze', item.id, 'none'],
  })
}

/** Whether a change can make a reminder the item held due at once: waking it from a snooze, or opening it again. */
export function mayOweReminder(args: AgendaArgs): boolean {
  return args[0] === 'reopen' || (args[0] === 'snooze' && args[2] === 'none')
}

/** The session a session's or goal's to-do is in, as the sidebar names it, with its page where it has one. */
export function homeOf(view: View, item: Item): Home | undefined {
  const ref = item.sources[0]
  if (ref?.source === 'goal') return view.homes?.[`goal:${ref.ref.split('/')[0]}`]
  if (ref?.source === 'session') return view.homes?.[`session:${ref.ref.split('@')[0]}`]
  return undefined
}

/** The words at the start of a goal's or session's to-do that name it: `Goal prod-release`, or the session's name. */
export function leadOf(item: Item, home: Home): string | undefined {
  if (item.sources[0]?.source === 'goal') return /^Goal [^:]+/.exec(item.title)?.[0]
  if (item.title.startsWith(home.name)) return home.name
  return /^.+?(?= waits for you)/.exec(item.title)?.[0]
}

/** A label cut to fit beside a title, so a long one can't push the row past its column. */
export function capped(text: string, chars: number): string {
  return text.length > chars ? `${text.slice(0, chars - 1)}…` : text
}

/** A log line's times in words: `snoozed until tomorrow 08:00`, not the ISO moment the agenda keeps. */
export function momentsInWords(text: string, today: string): string {
  return text.replace(/\d{4}-\d{2}-\d{2}(T\d{2}:\d{2}(:\d{2})?([+-]\d{2}:\d{2}|Z)?)?/g, when => momentWords(when, today))
}
