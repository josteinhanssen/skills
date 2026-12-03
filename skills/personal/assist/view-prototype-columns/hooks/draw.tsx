// PROTOTYPE, throw away. The assist pane in three columns: When (the clock, a month, a day), Do (what needs the user)
// and Know (current work and the rest). Wide, three columns; medium, the clock as a strip over Do and Know; narrow,
// one column. Presses only say what they would do.

import type { Elements } from 'claude-code'

import type { CalEvent, DataSource, Extra, Homes, Item, RowActions, View } from '../types'
import {
  type Action,
  type Change,
  type Placed,
  type Where,
  actionsFor,
  closerFor,
  countdown,
  everything,
  hrefOf,
  itemWhen,
  LISTS,
  minutesBetween,
  momentWords,
  needsYou,
  placed,
  snoozable,
  snoozeChange,
  snoozes,
  sourceLabel,
  sourceName,
  stepped,
  timeOf,
  whenShort,
} from './agenda'
import { isoWeek, longDate, monthStart, monthTitle, monthWeeks, weekdayOf } from './dates'

export type Ui = Pick<Elements['mobile'], 'Box' | 'Text' | 'Button' | 'Link' | 'Progress'>

export type Presses = {
  say: (text: string, canUndo: boolean) => Promise<void>
  undo: () => Promise<void>
  show: (id: string | null) => Promise<void>
  day: (date: string | null) => Promise<void>
  month: (delta: number) => Promise<void>
  source: (source: DataSource) => Promise<void>
  rowActions: (where: RowActions) => Promise<void>
}

export type PaneState = {
  view: View
  extra: Extra
  now: string
  day: string | null
  month: number
  shown: string | null
  said: { text: string; undo: boolean } | null
  source: DataSource
  rowActions: RowActions
  homes: Homes
  columns: number
  error: string | null
}

/** A grey that lightens a dark page and darkens a light one a little: a filled panel in either mode. */
const PANEL = '#8080801a'
const ACCENT = 'warning'
const WIDE = 150
const MEDIUM = 96
const WHEN_WIDTH = 44
/** A day's cell in the month grid: room for `30•`. */
const DAY_CELL = 5
/** The day picked in the grid, and a day off, as tints under the day. */
const PICKED = '#58a6ff4d'
const OFF_DAY = '#d2992233'
/** Each kind of row action's icon, muted, and its label's colour under the pointer. */
const DONE = { icon: '✓', tint: '#3fb950b3', color: 'success' }
const SNOOZE = { icon: '◷', tint: '#58a6ffb3', color: 'suggestion' }
const CLOSE = { icon: '✕', tint: '#f85149a6', color: 'error' }
const DETAILS = { icon: '›', tint: '#8b949eb3', color: 'text' }
const DO_LISTS: Where[] = ['overdue', 'today', 'sessions', 'asks']
const KNOW_LISTS: Where[] = ['waiting', 'headsUps', 'upcoming', 'notes', 'links']
const RECENT_SHOWN = 3
const SOURCE_CHARS = 24

function colorOf(extra: Extra, label: string | undefined): string {
  return extra.calendars.find(c => c.label === label)?.color ?? 'subtle'
}

/** The session a session's or goal's item lives in, by the name the sidebar shows, with its page where it has one. */
function homeOf(s: PaneState, item: Item): { name: string; link: string | null } | undefined {
  const ref = item.sources[0]
  if (ref?.source === 'goal') return s.homes[`goal:${ref.ref.split('/')[0]}`]
  if (ref?.source === 'session') return s.homes[`session:${ref.ref.split('@')[0]}`]
  return undefined
}

/** The words at the start of a goal's or session's to-do that name it: `Goal prod-release`, or the session's name. */
function leadOf(item: Item, name: string): string | undefined {
  if (item.sources[0]?.source === 'goal') return /^Goal [^:]+/.exec(item.title)?.[0]
  if (item.title.startsWith(name)) return name
  return /^.+?(?= waits for you)/.exec(item.title)?.[0]
}

/** A label cut to fit beside a title, so a long one can't push the row past its column. */
function capped(text: string, chars: number): string {
  return text.length > chars ? `${text.slice(0, chars - 1)}…` : text
}

function todayOf(s: PaneState): string {
  return s.now.slice(0, 10)
}

function isTimed(e: CalEvent): boolean {
  return e.start.length > 10
}

// --- the pane ----------------------------------------------------------------------------------------------------------

export function drawPane(ui: Ui, p: Presses, s: PaneState) {
  const { Box } = ui
  const card = shownOf(s)
  if (s.columns >= WIDE) {
    return (
      <Box flexDirection="column" gap={1} paddingX={1}>
        {drawBar(ui, p, s)}
        <Box flexDirection="row" gap={2} alignItems="flex-start">
          <Box width={WHEN_WIDTH} flexShrink={0} overflow="hidden" flexDirection="column" gap={1}>
            {drawClock(ui, s)}
            {drawMonth(ui, p, s)}
            {drawDay(ui, p, s)}
          </Box>
          <Box width={0} flexGrow={3} minWidth={0} overflow="hidden" flexDirection="column" gap={1}>
            {drawDo(ui, p, s, card)}
          </Box>
          <Box width={0} flexGrow={2} minWidth={0} overflow="hidden" flexDirection="column" gap={1}>
            {drawKnow(ui, p, s, card)}
          </Box>
        </Box>
      </Box>
    )
  }
  if (s.columns >= MEDIUM) {
    return (
      <Box flexDirection="column" gap={1} paddingX={1}>
        {drawBar(ui, p, s)}
        {drawStrip(ui, s)}
        <Box flexDirection="row" gap={2} alignItems="flex-start">
          <Box width={0} flexGrow={3} minWidth={0} overflow="hidden" flexDirection="column" gap={1}>
            {drawDo(ui, p, s, card)}
            {drawDay(ui, p, s)}
          </Box>
          <Box width={0} flexGrow={2} minWidth={0} overflow="hidden" flexDirection="column" gap={1}>
            {drawKnow(ui, p, s, card)}
          </Box>
        </Box>
      </Box>
    )
  }
  return (
    <Box flexDirection="column" gap={1} paddingX={1}>
      {drawBar(ui, p, s)}
      {drawStrip(ui, s)}
      {drawDo(ui, p, s, card)}
      {drawDay(ui, p, s)}
      {drawKnow(ui, p, s, card)}
    </Box>
  )
}

function shownOf(s: PaneState): Placed | undefined {
  return everything(s.view).find(x => x.item.id === s.shown) ?? needsYou(s.view)[0]
}

/** The prototype's own controls, apart from the design: which data, and how wide the pane is. */
function drawBar(ui: Ui, p: Presses, s: PaneState) {
  const { Box, Text, Button } = ui
  return (
    <Box flexDirection="row" gap={1} alignItems="center" flexWrap="wrap">
      <Text color={ACCENT} weight="semibold" size="caption">
        PROTOTYPE
      </Text>
      <Button key="src-test" variant={s.source === 'test' ? 'primary' : 'secondary'} onPress={() => p.source('test')}>
        Test data
      </Button>
      <Button key="src-yours" variant={s.source === 'yours' ? 'primary' : 'secondary'} onPress={() => p.source('yours')}>
        Your agenda
      </Button>
      <Text dimColor size="caption">
        {s.columns} columns wide · buttons only say what they would do
      </Text>
      {s.error && (
        <Text color="error" size="caption">
          {s.error}
        </Text>
      )}
    </Box>
  )
}

// --- when --------------------------------------------------------------------------------------------------------------

function drawStatus(ui: Ui, view: View) {
  const { Text } = ui
  const { session, up, seenAt } = view.assistant
  if (!session) {
    return (
      <Text dimColor size="footnote">
        ● no assistant
      </Text>
    )
  }
  return (
    <Text size="footnote" color={up ? 'success' : 'error'}>
      ● {up ? 'up' : 'down'}
      <Text dimColor> · beat {seenAt ? timeOf(seenAt) : 'never'}</Text>
    </Text>
  )
}

function hoursWords(s: PaneState): string {
  const today = todayOf(s)
  const parts = [`Week ${isoWeek(today)}`]
  if (s.extra.holidays[today]) parts.push(s.extra.holidays[today] ?? '')
  if (s.extra.hours === 'quiet') parts.push('quiet hours')
  if (s.extra.hours === 'day off') parts.push('day off')
  return parts.join(' · ')
}

/** The event in progress, or else the next one, from every calendar. */
function nextWords(s: PaneState): string | null {
  const now = Date.parse(s.now)
  const today = todayOf(s)
  const next = s.extra.events
    .filter(e => isTimed(e) && Date.parse(e.end ?? e.start) > now)
    .sort((a, b) => Date.parse(a.start) - Date.parse(b.start))[0]
  if (!next) return null
  if (Date.parse(next.start) <= now) {
    return `${next.title} until ${next.end ? timeOf(next.end) : 'later'}`
  }
  const when = momentWords(next.start, today)
  if (next.start.slice(0, 10) !== today) return `${next.title} ${when}`
  return `${next.title} ${when}, ${countdown(minutesBetween(s.now, next.start))}`
}

function drawClock(ui: Ui, s: PaneState) {
  const { Box, Text } = ui
  const next = nextWords(s)
  return (
    <Box key="clock" backgroundColor={PANEL} paddingX={1} paddingY="xs" flexDirection="column">
      <Box flexDirection="row" justifyContent="space-between" alignItems="center">
        <Text size="title" weight="semibold" tabular>
          {timeOf(s.now)}
        </Text>
        {drawStatus(ui, s.view)}
      </Box>
      <Text weight="medium">{longDate(todayOf(s))}</Text>
      <Text dimColor size="footnote">
        {hoursWords(s)}
      </Text>
      {next && (
        <Text size="footnote" wrap="truncate-end">
          <Text color="suggestion">Next</Text> {next}
        </Text>
      )}
    </Box>
  )
}

/** The clock in one row, over the columns, when the pane is too narrow for When. */
function drawStrip(ui: Ui, s: PaneState) {
  const { Box, Text } = ui
  const next = nextWords(s)
  return (
    <Box key="strip" backgroundColor={PANEL} paddingX={1} paddingY="xs" flexDirection="row" gap={2} alignItems="center"
      flexWrap="wrap">
      <Text size="heading" weight="semibold" tabular>
        {timeOf(s.now)}
      </Text>
      <Text>
        {longDate(todayOf(s))} <Text dimColor size="footnote">{hoursWords(s)}</Text>
      </Text>
      {next && (
        <Text size="footnote">
          <Text color="suggestion">Next</Text> {next}
        </Text>
      )}
      {drawStatus(ui, s.view)}
    </Box>
  )
}

/** Each date that has an event that isn't routine, a due or a reminder, with the colour of its dot. */
function dayMarks(s: PaneState): Record<string, string> {
  const marks: Record<string, string> = {}
  for (const e of s.extra.events) {
    const date = e.start.slice(0, 10)
    if (!e.isRoutine && !marks[date]) marks[date] = colorOf(s.extra, e.calendars[0])
  }
  for (const { item } of everything(s.view)) {
    for (const when of [item.due, item.remind]) {
      if (when && item.kind !== 'event' && !marks[when.slice(0, 10)]) marks[when.slice(0, 10)] = 'subtle'
    }
  }
  return marks
}

/** The month's holidays and days off in a line: `25 Christmas Day · 26 Boxing Day · off 24, 28–31`. */
function monthNotes(s: PaneState, month: string): string {
  const holidays = Object.entries(s.extra.holidays)
    .filter(([date]) => date.startsWith(month))
    .map(([date, name]) => `${Number(date.slice(8, 10))} ${name}`)
  const off = s.extra.daysOff.filter(d => d.startsWith(month)).map(d => Number(d.slice(8, 10))).sort((a, b) => a - b)
  const runs: string[] = []
  for (let n = 0; n < off.length; n++) {
    let end = n
    while (end + 1 < off.length && off[end + 1] === (off[end] ?? 0) + 1) end++
    runs.push(end > n ? `${off[n]}–${off[end]}` : `${off[n]}`)
    n = end
  }
  return [...holidays, ...(runs.length ? [`off ${runs.join(', ')}`] : [])].join(' · ')
}

function drawMonth(ui: Ui, p: Presses, s: PaneState) {
  const { Box, Text, Button } = ui
  const today = todayOf(s)
  const first = monthStart(today, s.month)
  const month = first.slice(0, 7)
  const selected = s.day ?? today
  const marks = dayMarks(s)
  const notes = monthNotes(s, month)
  const shownCalendars = s.extra.calendars.filter(c => s.extra.events.some(e => e.calendars.includes(c.label)))
  return (
    <Box key="month" backgroundColor={PANEL} paddingX={1} paddingY="xs" flexDirection="column">
      <Box flexDirection="row" justifyContent="space-between" alignItems="center">
        <Text weight="semibold">{monthTitle(first)}</Text>
        <Box flexDirection="row" gap={1} alignItems="center">
          {s.month !== 0 && (
            <Button key="month-now" plain dimColor onPress={() => p.month(-s.month)}>
              Now
            </Button>
          )}
          <Button key="month-prev" plain dimColor onPress={() => p.month(-1)}>
            ‹
          </Button>
          <Button key="month-next" plain dimColor onPress={() => p.month(1)}>
            ›
          </Button>
        </Box>
      </Box>
      <Box flexDirection="row">
        <Box width={4} />
        {['M', 'T', 'W', 'T', 'F', 'S', 'S'].map((d, n) => (
          <Box key={`wd-${n}`} width={DAY_CELL}>
            <Text dimColor size="caption">
              {d}
            </Text>
          </Box>
        ))}
      </Box>
      {monthWeeks(first).map(({ week, days }) => (
        <Box key={`week-${week}`} flexDirection="row" alignItems="center">
          <Box width={4}>
            <Text dimColor size="caption" tabular>
              {week}
            </Text>
          </Box>
          {days.map(date => {
            const inMonth = date.slice(0, 7) === month
            const isToday = date === today
            const isPicked = date === selected && !isToday
            const isFree = weekdayOf(date) > 4 || !!s.extra.holidays[date]
            const isOff = s.extra.daysOff.includes(date)
            const mark = inMonth ? marks[date] : undefined
            // A Button draws its label in its own style, so the day's colours sit on its Box and the dot beside it.
            const fill = isToday ? 'claude' : isPicked ? PICKED : isOff && inMonth ? OFF_DAY : undefined
            return (
              <Box key={`d-${date}`} width={DAY_CELL} flexDirection="row" backgroundColor={fill}>
                <Button key={`day-${date}`} plain dimColor={!isToday && !isPicked && (!inMonth || isFree)}
                  onPress={() => p.day(isToday ? null : date)}>
                  {String(Number(date.slice(8, 10)))}
                </Button>
                <Text color={mark ?? 'subtle'}>{mark ? '•' : ' '}</Text>
              </Box>
            )
          })}
        </Box>
      ))}
      {notes && (
        <Text dimColor size="footnote">
          {notes}
        </Text>
      )}
      {shownCalendars.length > 1 && (
        <Text size="footnote">
          {shownCalendars.map(c => (
            <Text key={`legend-${c.label}`}>
              <Text color={c.color}>● </Text>
              <Text dimColor>{c.label} </Text>
            </Text>
          ))}
        </Text>
      )}
    </Box>
  )
}

type Moment = {
  key: string
  at: string
  until?: string
  title: string
  glyph: string
  color: string
  isRoutine: boolean
  related?: string
}

/** A day's timed events from every calendar, its timed dues and its reminders, in time order. */
function momentsOf(s: PaneState, date: string): Moment[] {
  const now = Date.parse(s.now)
  const isToday = date === todayOf(s)
  const titleOf = (id: string | undefined) => everything(s.view).find(x => x.item.id === id)?.item.title
  const moments: Moment[] = s.extra.events
    .filter(e => isTimed(e) && e.start.slice(0, 10) === date)
    .map(e => ({ key: e.id, at: e.start, until: e.end, title: e.title, glyph: '●', color: colorOf(s.extra, e.calendars[0]),
      isRoutine: !!e.isRoutine, related: titleOf(e.related) }))
  for (const { item, where } of everything(s.view)) {
    if (item.kind !== 'event' && item.due?.slice(0, 10) === date && timeOf(item.due)) {
      moments.push({ key: `due-${item.id}`, at: item.due, title: `${item.title} (due)`, glyph: '○', color: 'subtle',
        isRoutine: false })
    }
    if (where !== 'snoozed' && item.remind?.slice(0, 10) === date && (!isToday || Date.parse(item.remind) >= now)) {
      moments.push({ key: `remind-${item.id}`, at: item.remind, title: `Reminder: ${item.title}`, glyph: '⏰',
        color: 'subtle', isRoutine: false })
    }
  }
  return moments.sort((a, b) => Date.parse(a.at) - Date.parse(b.at))
}

function drawDay(ui: Ui, p: Presses, s: PaneState) {
  const { Box, Text, Button } = ui
  const today = todayOf(s)
  const date = s.day ?? today
  const isToday = date === today
  const now = Date.parse(s.now)
  const holiday = s.extra.holidays[date]
  const isOff = s.extra.daysOff.includes(date)
  const allDay = s.extra.events.filter(e => !isTimed(e) && e.start === date)
  // What is due that day with no time: the dot in the grid says it is there. Today's are in Do's Today already.
  const dueThatDay = isToday
    ? []
    : everything(s.view).filter(x => x.item.kind !== 'event' && x.item.due?.slice(0, 10) === date && !timeOf(x.item.due))
  const moments = momentsOf(s, date)
  const row = (m: Moment) => {
    const isPast = isToday && Date.parse(m.until ?? m.at) < now
    return (
      <Box key={`m-${m.key}`} flexDirection="row" gap={1}>
        <Box width={5} flexShrink={0}>
          <Text tabular dimColor>
            {timeOf(m.at)}
          </Text>
        </Box>
        <Text color={m.color} dimColor={m.isRoutine || isPast}>
          {m.glyph}
        </Text>
        <Box width={0} flexGrow={1} minWidth={0}>
          <Text wrap="truncate-end" dimColor={m.isRoutine || isPast}>
            {m.title}
            {m.until && timeOf(m.until) && <Text dimColor size="footnote">{` –${timeOf(m.until)}`}</Text>}
            {m.related && <Text color="suggestion" size="footnote">{` ↔ ${m.related}`}</Text>}
          </Text>
        </Box>
      </Box>
    )
  }
  return (
    <Box key="day" backgroundColor={PANEL} paddingX={1} paddingY="xs" flexDirection="column">
      <Box flexDirection="row" justifyContent="space-between" alignItems="center">
        <Text size="caption" weight="semibold" dimColor>
          {isToday ? 'TODAY' : longDate(date).toUpperCase()}
        </Text>
        {!isToday && (
          <Button key="day-today" plain dimColor onPress={() => p.day(null)}>
            Back to today
          </Button>
        )}
      </Box>
      {(holiday || isOff) && (
        <Text color={ACCENT} size="footnote">
          {[holiday, isOff ? 'Day off' : ''].filter(Boolean).join(' · ')}
        </Text>
      )}
      {allDay.map(e => (
        <Text key={`all-${e.id}`} wrap="truncate-end">
          <Text color={colorOf(s.extra, e.calendars[0])}>▬</Text> {e.title}{' '}
          <Text dimColor size="footnote">
            all day
          </Text>
        </Text>
      ))}
      {dueThatDay.map(({ item }) => (
        <Text key={`due-${item.id}`} wrap="truncate-end">
          <Text color="subtle">○</Text> {item.title}{' '}
          <Text dimColor size="footnote">
            due
          </Text>
        </Text>
      ))}
      {moments.length === 0 && allDay.length === 0 && dueThatDay.length === 0 && <Text dimColor>Nothing this day.</Text>}
      {isToday ? moments.filter(m => Date.parse(m.at) <= now).map(row) : moments.map(row)}
      {isToday && (
        <Box key="now-line" flexDirection="row" gap={1}>
          <Box width={5} flexShrink={0}>
            <Text color="claude" tabular>
              {timeOf(s.now)}
            </Text>
          </Box>
          <Text color="claude" wrap="clip">
            ─────────────────────────────────────────────────
          </Text>
        </Box>
      )}
      {isToday && moments.filter(m => Date.parse(m.at) > now).map(row)}
    </Box>
  )
}

// --- do ----------------------------------------------------------------------------------------------------------------

function drawAction(ui: Ui, p: Presses, action: Action, key: string, isMain: boolean) {
  const { Button, Link } = ui
  if (action.type === 'open') {
    return <Link key={key} href={action.href} label={action.label} />
  }
  const text = action.type === 'ask' ? `Would ask the assistant: ${action.words}` : `Would run agenda.py ${action.args.join(' ')}: ${action.said}`
  return (
    <Button key={key} hotkey={action.hotkey} variant={isMain ? 'primary' : 'secondary'}
      onPress={() => p.say(text, action.type === 'change')}>
      {action.label}
    </Button>
  )
}

function drawDo(ui: Ui, p: Presses, s: PaneState, card: Placed | undefined) {
  const { Box, Text, Button } = ui
  const queue = needsYou(s.view)
  const index = queue.findIndex(x => x.item.id === card?.item.id)
  return (
    <Box flexDirection="column" gap={1}>
      {s.said && (
        <Box flexDirection="row" gap={1} alignItems="center">
          <Box width={0} flexGrow={1} minWidth={0}>
            <Text color="success" size="footnote" wrap="truncate-end">
              {s.said.text}
            </Text>
          </Box>
          {s.said.undo && (
            <Button key="undo" hotkey="u" dimColor onPress={() => p.undo()}>
              Undo
            </Button>
          )}
        </Box>
      )}
      <Box flexDirection="column" gap={1}>
        <Box flexDirection="row" justifyContent="space-between" alignItems="center">
          <Text size="caption" weight="semibold" color={queue.length ? ACCENT : 'subtle'}>
            NEEDS YOU{queue.length ? ` · ${queue.length}` : ''}
          </Text>
          {queue.length > 1 && (
            <Box flexDirection="row" gap={1} alignItems="center">
              <Button key="previous" hotkey="p" plain dimColor onPress={() => p.show(stepped(s.view, card?.item.id, -1))}>
                ‹
              </Button>
              <Text dimColor tabular size="footnote">
                {index < 0 ? '–' : index + 1} of {queue.length}
              </Text>
              <Button key="next" hotkey="n" plain dimColor onPress={() => p.show(stepped(s.view, card?.item.id, 1))}>
                ›
              </Button>
            </Box>
          )}
        </Box>
        {card ? drawCard(ui, p, s, card) : <Text color="success">Nothing needs you now.</Text>}
      </Box>
      {DO_LISTS.map(where => drawList(ui, p, s, where, card?.item.id))}
    </Box>
  )
}

function drawCard(ui: Ui, p: Presses, s: PaneState, card: Placed) {
  const { Box, Text, Button, Link } = ui
  const { item, where } = card
  const today = todayOf(s)
  const actions = actionsFor(card, false)
  const close = closerFor(item)
  const choices = snoozable(card) ? snoozes(s.view.now) : []
  const list = LISTS[where]
  const color = where === 'overdue' ? 'error' : ACCENT
  const home = homeOf(s, item)
  const about = [list.why ?? list.title, home?.name ?? sourceName(item), itemWhen(item, today)].filter(Boolean).join(' · ')
  const meeting = s.extra.events.find(e => e.related === item.id)
  const hasContext = item.sources.some(ref => ref.source === 'slack' || ref.source === 'linear')
  return (
    <Box key={`card-${item.id}`} backgroundColor={PANEL} borderStyle="round" borderColor={color} paddingX={1}
      paddingY="xs" flexDirection="column" gap={1}>
      <Box flexDirection="column">
        <Text color={color} size="caption" weight="semibold" wrap="truncate-end">
          {about}
        </Text>
        <Text size="heading" weight="semibold">
          {item.title}
        </Text>
        {item.text && <Text dimColor>{item.text}</Text>}
        {meeting && (
          <Text size="footnote">
            <Text color={colorOf(s.extra, meeting.calendars[0])}>●</Text> Meeting {momentWords(meeting.start, today)}:{' '}
            {meeting.title}
          </Text>
        )}
      </Box>
      <Box flexDirection="row" flexWrap="wrap" gap={1} alignItems="center">
        {actions.map((action, n) => drawAction(ui, p, action, `card-${action.key}`, n === 0))}
        {home?.link && <Link key="card-home" href={home.link} label="Open the session" />}
        {hasContext && (
          <Button key="card-context" hotkey="c" dimColor
            onPress={() => p.say(`Would read the ${sourceName(item)} thread into the card`, false)}>
            Context
          </Button>
        )}
        <Button key="card-close" hotkey="x" dimColor onPress={() => p.say(close.said, true)}>
          {close.label}
        </Button>
        {choices.length > 0 && <Text dimColor>· Snooze</Text>}
        {choices.map(choice => (
          <Button key={`card-snooze-${choice.key}`} hotkey={choice.hotkey} dimColor
            onPress={() => p.say(snoozeChange(item, choice, today).said, true)}>
            {choice.label}
          </Button>
        ))}
      </Box>
    </Box>
  )
}

function drawList(ui: Ui, p: Presses, s: PaneState, where: Where, shownId: string | undefined) {
  const { Box, Text } = ui
  const rows = placed(s.view, where).filter(x => x.item.id !== shownId && !(where === 'today' && x.item.kind === 'event'))
  if (rows.length === 0) {
    return null
  }
  return (
    <Box key={`list-${where}`} flexDirection="column">
      <Text size="caption" weight="semibold" color={where === 'overdue' ? 'error' : 'subtle'}>
        {LISTS[where].title.toUpperCase()} · {rows.length}
      </Text>
      {rows.flatMap((row, n) =>
        s.rowActions === 'under' && n > 0 ? [drawDivider(ui, `div-${where}-${n}`), drawRow(ui, p, s, row)] : [drawRow(ui, p, s, row)],
      )}
    </Box>
  )
}

function drawDivider(ui: Ui, key: string) {
  const { Box, Text } = ui
  return (
    <Box key={key} paddingLeft={6}>
      <Text color="subtle" dimColor wrap="clip">
        {'─'.repeat(200)}
      </Text>
    </Box>
  )
}

/** A row's actions: a muted icon in the action's colour, then its word, drawn dim and in that colour while the pointer
 *  is anywhere on the row. Always there, so nothing moves. A Button draws its label in its own style, so the colour at
 *  rest is on the icon beside it. */
function drawRowActions(ui: Ui, p: Presses, s: PaneState, row: Placed) {
  const { Box, Button, Text } = ui
  const { item } = row
  const scope = `row-${item.id}`
  const first = actionsFor(row, false).find((a): a is Change => a.type === 'change')
  const hour = snoozable(row) ? snoozes(s.view.now).find(c => c.key === 'hour') : undefined
  const close = closerFor(item)
  const word = (key: string, look: typeof DONE, label: string, onPress: () => Promise<void>) => (
    <Box key={`w-${key}`} flexDirection="row" gap={1} alignItems="center">
      <Text size="caption" color={look.tint}>
        {look.icon}
      </Text>
      <Button key={key} plain dimColor hover={{ scope, color: look.color }} onPress={onPress}>
        {label}
      </Button>
    </Box>
  )
  return [
    ...(first
      ? [word(`row-${first.key}-${item.id}`, DONE, first.label,
        () => p.say(`Would run agenda.py ${first.args.join(' ')}: ${first.said}`, true))]
      : []),
    ...(hour
      ? [word(`row-snooze-${item.id}`, SNOOZE, '1 h', () => p.say(snoozeChange(item, hour, todayOf(s)).said, true))]
      : []),
    word(`row-close-${item.id}`, item.kind === 'heads-up' ? DONE : CLOSE, close.label, () => p.say(close.said, true)),
    word(`row-show-${item.id}`, DETAILS, 'Details', () => p.show(item.id)),
  ]
}

/** A row: its time, its title with where it came from beside it, and its actions under it or at the end of it. The
 *  whole row lights while the pointer is on it. */
function drawRow(ui: Ui, p: Presses, s: PaneState, row: Placed) {
  const { Box, Text, Link } = ui
  const { item } = row
  const today = todayOf(s)
  // A goal's or session's to-do links the words that name it, "Goal prod-release", to its session; the rest link
  // their source.
  const home = homeOf(s, item)
  const lead = home?.link ? leadOf(item, home.name) : undefined
  const href = hrefOf(item)
  const source = capped(sourceName(item), SOURCE_CHARS)
  const reminder = item.remind ? `  ⏰ ${momentWords(item.remind, today)}` : ''
  const line = [
    <Box key="when" width={5} flexShrink={0}>
      <Text dimColor tabular>
        {whenShort(item, today)}
      </Text>
    </Box>,
    <Box key="title" flexShrink={1} minWidth={0}>
      <Text wrap="truncate-end">
        {lead && home?.link && <Link href={home.link} label={lead} />}
        {lead ? item.title.slice(lead.length) : item.title}
        <Text dimColor size="footnote">
          {reminder}
        </Text>
      </Text>
    </Box>,
    ...(lead
      ? []
      : [
        <Box key="source" flexShrink={0}>
          {href ? (
            <Link href={href} label={item.kind === 'link' ? 'Open' : source} />
          ) : (
            <Text dimColor size="footnote">
              {source}
            </Text>
          )}
        </Box>,
      ]),
  ]
  if (s.rowActions === 'inline') {
    return (
      <Box key={`row-${item.id}`} flexDirection="row" gap={1} hover={{ backgroundColor: PANEL }}>
        {line}
        <Box flexGrow={1} />
        <Box flexShrink={0} flexDirection="row" gap={2}>
          {drawRowActions(ui, p, s, row)}
        </Box>
      </Box>
    )
  }
  return (
    <Box key={`row-${item.id}`} flexDirection="column" hover={{ scope: `row-${item.id}`, backgroundColor: PANEL }}>
      <Box flexDirection="row" gap={1}>
        {line}
      </Box>
      <Box flexDirection="row" gap={2} paddingLeft={6}>
        {drawRowActions(ui, p, s, row)}
      </Box>
    </Box>
  )
}

// --- know --------------------------------------------------------------------------------------------------------------

function drawWork(ui: Ui, s: PaneState) {
  const { Box, Text, Link } = ui
  const x = s.extra
  return (
    <Box key="work" backgroundColor={PANEL} paddingX={1} paddingY="xs" flexDirection="column">
      <Text size="caption" weight="semibold" dimColor>
        CURRENT WORK
      </Text>
      {!x.hasCurrentWork && (
        <Text dimColor size="footnote">
          Goals, sessions and Linear issues aren't in agenda.py view yet.
        </Text>
      )}
      {x.goals.map(g => (
        <Text key={`goal-${g.slug}`} wrap="truncate-end">
          <Text color={g.state === 'waits' ? ACCENT : g.state === 'blocked' ? 'error' : 'success'}>●</Text> {g.slug}{' '}
          <Text dimColor size="footnote">
            {g.state === 'waits' ? 'waits for you' : g.state}
          </Text>
        </Text>
      ))}
      {x.issues.map(issue => (
        <Box key={`issue-${issue.id}`} flexDirection="row" gap={1}>
          <Link href={issue.url} label={issue.id} />
          <Box width={0} flexGrow={1} minWidth={0}>
            <Text wrap="truncate-end">{issue.title}</Text>
          </Box>
        </Box>
      ))}
      {x.sessions.map(session => (
        <Text key={`session-${session.name}`} wrap="truncate-end">
          <Text color={session.isWorking ? 'success' : 'subtle'}>{session.isWorking ? '●' : '○'}</Text> {session.name}{' '}
          <Text dimColor size="footnote">
            {session.repository} · {session.isWorking ? 'working' : 'idle'}
          </Text>
        </Text>
      ))}
    </Box>
  )
}

/** A log line's ISO times in words: `snoozed until tomorrow 08:00`. */
function momentsInWords(text: string, today: string): string {
  return text.replace(/\d{4}-\d{2}-\d{2}(T\d{2}:\d{2}(:\d{2})?([+-]\d{2}:\d{2}|Z)?)?/g, when => momentWords(when, today))
}

function drawKnow(ui: Ui, p: Presses, s: PaneState, card: Placed | undefined) {
  const { Box, Text, Progress } = ui
  const sources = Object.entries(s.view.sources)
  const spend = s.extra.spend
  return (
    <Box flexDirection="column" gap={1}>
      {drawWork(ui, s)}
      {KNOW_LISTS.map(where => drawList(ui, p, s, where, card?.item.id))}
      <Box key="footer" flexDirection="column">
        {s.view.watch.length > 0 && (
          <Text dimColor size="footnote" wrap="truncate-end">
            Watching: {s.view.watch.join(', ')}
          </Text>
        )}
        {sources.length > 0 && (
          <Text size="footnote" wrap="truncate-end">
            {sources.map(([name, state], n) => (
              <Text key={`src-${name}`}>
                {n > 0 ? <Text dimColor> · </Text> : ''}
                <Text dimColor>{sourceLabel(name)} </Text>
                <Text color={state.ok ? 'success' : 'warning'}>{state.ok ? '✓' : '✗'}</Text>
                <Text dimColor> {timeOf(state.checkedAt)}</Text>
              </Text>
            ))}
          </Text>
        )}
        {spend && (
          <Progress label="Spend today" value={spend.used} max={spend.cap} valueText={`${spend.used}% of ${spend.cap}%`} />
        )}
        {s.view.log.slice(0, RECENT_SHOWN).map(entry => (
          <Text key={`log-${entry.at}-${entry.id}`} dimColor size="footnote" wrap="truncate-end">
            {momentWords(entry.at, todayOf(s))} {momentsInWords(entry.what, todayOf(s))}: {entry.title}
          </Text>
        ))}
      </Box>
    </Box>
  )
}
