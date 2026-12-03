// Drawing the assist view: the pane beside the assistant session, its glance when the desktop app minimizes it to a
// widget, and the band above the prompt. The pane has three columns: When (the clock, a month and a day), Do (what
// needs the user) and Know (current work and the rest). Narrower, the clock is a strip over Do and Know with the day
// under Do; narrower still, everything is one column.

import type { Elements, RenderChildren } from 'claude-code'

import type { Issues, Item, ItemContext, Outcome, View } from '../types'
import {
  type Action,
  type AgendaArgs,
  type Change,
  type Placed,
  type Where,
  actionsFor,
  bandCounts,
  capped,
  closerFor,
  countsLine,
  everything,
  failingLine,
  hrefOf,
  itemWhen,
  LISTS,
  momentsInWords,
  momentWords,
  needsYou,
  nextWords,
  placed,
  shownItem,
  snoozable,
  snoozeChange,
  snoozes,
  sourceLabel,
  sourceName,
  stepped,
  timeOf,
  todayOf,
  WHERE,
  whenShort,
} from './agenda'
import { type DayRow, colorOf, dayMarks, dayRows, isTimed, labelsOf, monthNotes, nextEvent, untimedDues } from './calendar'
import { readingOf } from './context'
import { isoWeek, longDate, monthStart, monthTitle, monthWeeks, weekdayOf } from './dates'

/** The elements every surface draws that the view uses. */
export type Ui = Pick<Elements['mobile'], 'Box' | 'Text' | 'Button' | 'Link' | 'Markdown' | 'Progress'>

/** What a press in the pane may ask for. register.tsx makes these, since only a hook reaches the engine. */
export type Presses = {
  change: (change: Change) => Promise<void>
  undo: (args: AgendaArgs) => Promise<void>
  ask: (words: string) => Promise<void>
  show: (id: string | null) => Promise<void>
  /** Reads the item's source into the card, or hides what was read. */
  context: (item: Item) => Promise<void>
  /** Shows a day under the month, or today for null. */
  day: (date: string | null) => Promise<void>
  /** Moves the month grid so many months on, or back. */
  month: (delta: number) => Promise<void>
}

export type PaneState = {
  view: View
  today: string
  shown: string | null
  outcome: Outcome | null
  context: ItemContext | null
  /** Whether this session is the assistant, where words can go to it as the user's own. */
  inAssistant: boolean
  /** The day shown under the month, or null for today. */
  day: string | null
  /** How many months from now's the grid shows. */
  month: number
  issues: Issues | null
  /** How wide the pane's body is, in columns. */
  columns: number
}

/** A grey that lightens a dark page and darkens a light one a little: a filled block in either mode. */
const FILL = '#8080801a'
const ACCENT = 'warning'
/** From this wide, three columns; from MEDIUM, the clock as a strip over two. */
const WIDE = 150
const MEDIUM = 96
const WHEN_WIDTH = 44
/** A day's cell in the month grid: room for `30•`. */
const DAY_CELL = 5
/** The day picked in the grid, and a day off, as tints under the day. */
const PICKED = '#58a6ff4d'
const OFF_DAY = '#d2992233'
/** Each kind of row action: its icon, muted, and its word's colour while the pointer is on the row. */
type Look = { icon: string; tint: string; color: string }
const DONE: Look = { icon: '✓', tint: '#3fb950b3', color: 'success' }
const SNOOZE: Look = { icon: '◷', tint: '#58a6ffb3', color: 'suggestion' }
const CLOSE: Look = { icon: '✕', tint: '#f85149a6', color: 'error' }
const DETAILS: Look = { icon: '›', tint: '#8b949eb3', color: 'text' }
const DO_LISTS = WHERE.filter(where => LISTS[where].column === 'do')
const KNOW_LISTS = WHERE.filter(where => LISTS[where].column === 'know')
const RECENT_SHOWN = 3
const SOURCE_CHARS = 24
/** How much of a related item's title fits beside an event. */
const RELATED_CHARS = 24

/** Shows a day under the month: today as itself, so the day follows the clock. */
function showDay(presses: Presses, s: PaneState, date: string): Promise<void> {
  return presses.day(date === s.today ? null : date)
}

/** Overdue is drawn in red wherever it shows; every other list in the colour given. */
function overdueOr(where: Where, color: string): string {
  return where === 'overdue' ? 'error' : color
}

// --- the pane ----------------------------------------------------------------------------------------------------------

export function drawPane(ui: Ui, presses: Presses, s: PaneState) {
  const { Box } = ui
  const card = shownItem(s.view, s.shown)
  const column = (key: string, grow: number, children: RenderChildren[]) => (
    <Box key={key} width={0} flexGrow={grow} minWidth={0} overflow="hidden" flexDirection="column" gap={1}>
      {children}
    </Box>
  )
  if (s.columns >= WIDE) {
    return (
      <Box flexDirection="row" gap={2} alignItems="flex-start" paddingX={1}>
        <Box key="when" width={WHEN_WIDTH} flexShrink={0} overflow="hidden" flexDirection="column" gap={1}>
          {drawClock(ui, s.view)}
          {drawMonth(ui, presses, s)}
          {drawDay(ui, presses, s)}
        </Box>
        {column('do', 3, [drawDo(ui, presses, s, card)])}
        {column('know', 2, [drawKnow(ui, presses, s, card)])}
      </Box>
    )
  }
  if (s.columns >= MEDIUM) {
    return (
      <Box flexDirection="column" gap={1} paddingX={1}>
        {drawStrip(ui, s.view)}
        <Box flexDirection="row" gap={2} alignItems="flex-start">
          {column('do', 3, [drawDo(ui, presses, s, card), drawDay(ui, presses, s)])}
          {column('know', 2, [drawKnow(ui, presses, s, card)])}
        </Box>
      </Box>
    )
  }
  return (
    <Box flexDirection="column" gap={1} paddingX={1}>
      {drawStrip(ui, s.view)}
      {drawDo(ui, presses, s, card)}
      {drawDay(ui, presses, s)}
      {drawKnow(ui, presses, s, card)}
    </Box>
  )
}

/** The pane while the agenda can't be read: why, and when it last was, with nothing stale to press. */
export function drawUnread(ui: Ui, view: View | null, failure: string | null) {
  const { Box, Text } = ui
  return (
    <Box flexDirection="column" paddingX={1}>
      <Text size="heading" weight="semibold">
        Assist
      </Text>
      {failure ? (
        <Text color="error">The agenda can't be read: {failure}</Text>
      ) : (
        <Text dimColor>The agenda hasn't been read yet.</Text>
      )}
      {view && failure && <Text dimColor>Last read {momentWords(view.now, todayOf(view))}.</Text>}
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
      <Text dimColor> · beat {seenAt ? momentWords(seenAt, todayOf(view)) : 'never'}</Text>
    </Text>
  )
}

/** `Week 49`, and today's holiday, quiet hours or day off when they apply. */
function hoursWords(view: View): string {
  const today = todayOf(view)
  const holiday = view.span.holidays[today]
  return [
    `Week ${isoWeek(today)}`,
    ...(holiday ? [holiday] : []),
    ...(view.span.hours === 'quiet' ? ['quiet hours'] : view.span.hours === 'dayOff' ? ['day off'] : []),
  ].join(' · ')
}

/** What the clock says under itself: sources that fail, and how to start an assistant when none runs. */
function drawWarnings(ui: Ui, view: View) {
  const { Text } = ui
  return [
    ...(view.failing.length > 0
      ? [
        <Text key="failing" color="warning" size="footnote">
          ⚠ {failingLine(view)}
        </Text>,
      ]
      : []),
    ...(!view.assistant.session
      ? [
        <Text key="no-assistant" dimColor size="footnote">
          Run /assist in a session on the devbox to start the assistant.
        </Text>,
      ]
      : []),
  ]
}

function drawNext(ui: Ui, view: View) {
  const { Text } = ui
  const next = nextWords(view)
  return next ? (
    <Text key="next" size="footnote" wrap="truncate-end">
      <Text color="suggestion">Next</Text> {next}
    </Text>
  ) : null
}

function drawClock(ui: Ui, view: View) {
  const { Box, Text } = ui
  return (
    <Box key="clock" backgroundColor={FILL} paddingX={1} paddingY="xs" flexDirection="column">
      <Box flexDirection="row" justifyContent="space-between" alignItems="center">
        <Text size="title" weight="semibold" tabular>
          {timeOf(view.now)}
        </Text>
        {drawStatus(ui, view)}
      </Box>
      <Text weight="medium">{longDate(todayOf(view))}</Text>
      <Text dimColor size="footnote">
        {hoursWords(view)}
      </Text>
      {drawNext(ui, view)}
      {drawWarnings(ui, view)}
    </Box>
  )
}

/** The clock in a row over the columns, when the pane is too narrow for When. */
function drawStrip(ui: Ui, view: View) {
  const { Box, Text } = ui
  return (
    <Box key="strip" backgroundColor={FILL} paddingX={1} paddingY="xs" flexDirection="column">
      <Box flexDirection="row" gap={2} alignItems="center" flexWrap="wrap">
        <Text size="heading" weight="semibold" tabular>
          {timeOf(view.now)}
        </Text>
        <Text>
          {longDate(todayOf(view))}{' '}
          <Text dimColor size="footnote">
            {hoursWords(view)}
          </Text>
        </Text>
        {drawNext(ui, view)}
        {drawStatus(ui, view)}
      </Box>
      {drawWarnings(ui, view)}
    </Box>
  )
}

/** A month, Monday first, with ISO weeks. Today is filled, the day picked tinted, and a day with something in it
 *  dotted in its calendar's colour. It steps only within the span the view gives. */
function drawMonth(ui: Ui, presses: Presses, s: PaneState) {
  const { Box, Text, Button } = ui
  const today = s.today
  const first = monthStart(today, s.month)
  const month = first.slice(0, 7)
  const selected = s.day ?? today
  const span = s.view.span
  const marks = dayMarks(s.view)
  const notes = monthNotes(span, month)
  const canBack = monthStart(today, s.month - 1) >= span.from
  const canOn = monthStart(today, s.month + 1) <= span.to
  const labels = labelsOf(span)
  return (
    <Box key="month" backgroundColor={FILL} paddingX={1} paddingY="xs" flexDirection="column">
      <Box flexDirection="row" justifyContent="space-between" alignItems="center">
        <Text weight="semibold">{monthTitle(first)}</Text>
        <Box flexDirection="row" gap={1} alignItems="center">
          {s.month !== 0 && (
            <Button key="month-now" plain dimColor onPress={() => presses.month(-s.month)}>
              Now
            </Button>
          )}
          {canBack && (
            <Button key="month-prev" plain dimColor onPress={() => presses.month(-1)}>
              ‹
            </Button>
          )}
          {canOn && (
            <Button key="month-next" plain dimColor onPress={() => presses.month(1)}>
              ›
            </Button>
          )}
        </Box>
      </Box>
      <Box flexDirection="row">
        <Box width={4} />
        {['M', 'T', 'W', 'T', 'F', 'S', 'S'].map((letter, n) => (
          <Box key={`weekday-${n}`} width={DAY_CELL}>
            <Text dimColor size="caption">
              {letter}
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
            const isFree = weekdayOf(date) > 4 || !!span.holidays[date]
            const isOff = span.daysOff.includes(date)
            const mark = inMonth ? marks[date] : undefined
            // A Button draws its label in its own style, so the day's colours sit on its Box and the dot beside it.
            const fill = isToday ? 'claude' : isPicked ? PICKED : isOff && inMonth ? OFF_DAY : undefined
            return (
              <Box key={`cell-${date}`} width={DAY_CELL} flexDirection="row" backgroundColor={fill}>
                <Button key={`day-${date}`} plain dimColor={!isToday && !isPicked && (!inMonth || isFree)}
                  onPress={() => showDay(presses, s, date)}>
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
      {labels.length > 1 && (
        <Text size="footnote">
          {labels.map(label => (
            <Text key={`legend-${label}`}>
              <Text color={colorOf(span, label)}>● </Text>
              <Text dimColor>{label} </Text>
            </Text>
          ))}
        </Text>
      )}
    </Box>
  )
}

/** The day picked in the month, today unless another is: its all-day events, what is due that day, and its timed
 *  moments. Today's are drawn around a line for now. */
function drawDay(ui: Ui, presses: Presses, s: PaneState) {
  const { Box, Text, Button } = ui
  const span = s.view.span
  const date = s.day ?? s.today
  const isToday = date === s.today
  const now = Date.parse(s.view.now)
  const holiday = span.holidays[date]
  const isOff = span.daysOff.includes(date)
  const allDay = span.events.filter(e => !isTimed(e) && e.start.slice(0, 10) === date)
  const dueThatDay = untimedDues(s.view, date)
  const moments = dayRows(s.view, date)
  const row = (m: DayRow) => {
    const isPast = isToday && Date.parse(m.until ?? m.at) < now
    const relatedId = m.related?.id
    return (
      <Box key={`moment-${m.key}`} flexDirection="row" gap={1}>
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
            {m.related && !m.related.id && <Text color="suggestion" size="footnote">{` ↔ ${m.related.title}`}</Text>}
          </Text>
        </Box>
        {relatedId && drawRelated(ui, `related-${m.key}`, capped(m.related?.title ?? '', RELATED_CHARS),
          () => presses.show(relatedId))}
      </Box>
    )
  }
  return (
    <Box key="day" backgroundColor={FILL} paddingX={1} paddingY="xs" flexDirection="column">
      <Box flexDirection="row" justifyContent="space-between" alignItems="center">
        <Text size="caption" weight="semibold" dimColor>
          {isToday ? 'TODAY' : longDate(date).toUpperCase()}
        </Text>
        {!isToday && (
          <Button key="day-today" plain dimColor onPress={() => presses.day(null)}>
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
        <Text key={`all-day-${e.id}`} wrap="truncate-end">
          <Text color={colorOf(span, e.calendars[0])}>▬</Text> {e.title}{' '}
          <Text dimColor size="footnote">
            all day
          </Text>
        </Text>
      ))}
      {dueThatDay.map(item => (
        <Text key={`due-that-day-${item.id}`} wrap="truncate-end">
          <Text color="subtle">○</Text> {item.title}{' '}
          <Text dimColor size="footnote">
            due
          </Text>
        </Text>
      ))}
      {moments.length === 0 && allDay.length === 0 && dueThatDay.length === 0 && <Text dimColor>Nothing this day.</Text>}
      {(isToday ? moments.filter(m => Date.parse(m.at) <= now) : moments).map(row)}
      {isToday && (
        <Box key="now-line" flexDirection="row" gap={1}>
          <Box width={5} flexShrink={0}>
            <Text color="claude" tabular>
              {timeOf(s.view.now)}
            </Text>
          </Box>
          <Text color="claude" wrap="clip">
            {'─'.repeat(200)}
          </Text>
        </Box>
      )}
      {isToday && moments.filter(m => Date.parse(m.at) > now).map(row)}
    </Box>
  )
}

// --- do ----------------------------------------------------------------------------------------------------------------

function drawOutcome(ui: Ui, presses: Presses, outcome: Outcome) {
  const { Box, Text, Button } = ui
  const undo = outcome.undo
  return (
    <Box key="outcome" flexDirection="row" gap={1} alignItems="center">
      <Box width={0} flexGrow={1} minWidth={0}>
        <Text color={outcome.isRefusal ? 'error' : 'success'} size="footnote" wrap="truncate-end">
          {outcome.text}
        </Text>
      </Box>
      {undo && (
        <Button key="undo" hotkey="u" dimColor onPress={() => presses.undo(undo)}>
          Undo
        </Button>
      )}
    </Box>
  )
}

function drawAction(ui: Ui, presses: Presses, action: Action, key: string, isMain: boolean) {
  const { Button, Link } = ui
  if (action.type === 'open') {
    return <Link key={key} href={action.href} label={action.label} />
  }
  const press = action.type === 'ask' ? () => presses.ask(action.words) : () => presses.change(action)
  return (
    <Button key={key} hotkey={action.hotkey} variant={isMain ? 'primary' : 'secondary'} onPress={press}>
      {action.label}
    </Button>
  )
}

function drawDo(ui: Ui, presses: Presses, s: PaneState, card: Placed | undefined) {
  const { Box, Text, Button } = ui
  const queue = needsYou(s.view)
  const index = queue.findIndex(p => p.item.id === card?.item.id)
  const shownId = card?.item.id
  return (
    <Box key="do-lists" flexDirection="column" gap={1}>
      {s.outcome && drawOutcome(ui, presses, s.outcome)}
      <Box flexDirection="column" gap={1}>
        <Box flexDirection="row" justifyContent="space-between" alignItems="center">
          <Text size="caption" weight="semibold" color={queue.length ? ACCENT : 'subtle'}>
            NEEDS YOU{queue.length ? ` · ${queue.length}` : ''}
          </Text>
          {queue.length > 1 && (
            <Box flexDirection="row" gap={1} alignItems="center">
              <Button key="previous" hotkey="p" plain dimColor onPress={() => presses.show(stepped(s.view, shownId, -1))}>
                ‹
              </Button>
              <Text dimColor tabular size="footnote">
                {index < 0 ? '–' : index + 1} of {queue.length}
              </Text>
              <Button key="next" hotkey="n" plain dimColor onPress={() => presses.show(stepped(s.view, shownId, 1))}>
                ›
              </Button>
            </Box>
          )}
        </Box>
        {card ? drawCard(ui, presses, s, card) : <Text color="success">Nothing needs you now.</Text>}
      </Box>
      {DO_LISTS.map(where => drawList(ui, presses, s, where, shownId))}
    </Box>
  )
}

/** The item that needs the user first, or the one they picked: what it is, and every press for it in one row. */
function drawCard(ui: Ui, presses: Presses, s: PaneState, card: Placed) {
  const { Box, Text, Button, Link } = ui
  const { item, where } = card
  const actions = actionsFor(card, s.inAssistant)
  const close = closerFor(item)
  const choices = snoozable(card) ? snoozes(s.view.now) : []
  const list = LISTS[where]
  const color = overdueOr(where, ACCENT)
  const home = item.home
  const about = [list.why ?? list.title, home?.name ?? sourceName(item), itemWhen(item, s.today)].filter(Boolean)
  const related = nextEvent(s.view, e => e.related === item.id)
  const reading = readingOf(item)
  const context = s.context?.id === item.id ? s.context : null
  return (
    <Box key={`card-${item.id}`} backgroundColor={FILL} borderStyle="round" borderColor={color} paddingX={1}
      paddingY="xs" flexDirection="column" gap={1}>
      <Box flexDirection="column">
        <Text color={color} size="caption" weight="semibold" wrap="truncate-end">
          {about.join(' · ')}
        </Text>
        <Text size="heading" weight="semibold">
          {item.title}
        </Text>
        {item.text && <Text dimColor>{item.text}</Text>}
        {related && (
          <Box flexDirection="row" gap={1} alignItems="center">
            <Text color={colorOf(s.view.span, related.calendars[0])} size="footnote">
              ●
            </Text>
            <Button key="card-event" plain dimColor onPress={() => showDay(presses, s, related.start.slice(0, 10))}>
              {`Event ${momentWords(related.start, s.today)}: ${related.title}`}
            </Button>
          </Box>
        )}
      </Box>
      {context && drawContext(ui, context, s.today)}
      <Box flexDirection="row" flexWrap="wrap" gap={1} alignItems="center">
        {actions.map((action, n) => drawAction(ui, presses, action, `card-${action.key}`, n === 0))}
        {home?.link && <Link href={home.link} label="Open the session" />}
        {reading && (
          <Button key="card-context" hotkey="c" dimColor onPress={() => presses.context(item)}>
            {context ? 'Hide context' : 'Context'}
          </Button>
        )}
        <Button key="card-close" hotkey="x" dimColor onPress={() => presses.change(close)}>
          {close.label}
        </Button>
        {choices.length > 0 && <Text dimColor>· Snooze</Text>}
        {choices.map(choice => (
          <Button
            key={`card-snooze-${choice.key}`}
            hotkey={choice.hotkey}
            dimColor
            onPress={() => presses.change(snoozeChange(item, choice, s.today))}
          >
            {choice.label}
          </Button>
        ))}
      </Box>
    </Box>
  )
}

/** The item's source as read just now: drawn in the pane only. */
function drawContext(ui: Ui, context: ItemContext, today: string) {
  const { Box, Text, Markdown } = ui
  const source = sourceLabel(context.source)
  if (context.state === 'reading') {
    return <Text dimColor>Reading it in {source}…</Text>
  }
  if (context.state === 'failed') {
    return <Text color="warning">{context.reason}</Text>
  }
  return (
    <Box key={`context-${context.id}`} flexDirection="column" borderStyle="single" borderColor="subtle" paddingX={1}>
      <Text dimColor size="footnote">
        From {source}, read {momentWords(context.at, today)}
      </Text>
      <Markdown text={context.markdown} />
    </Box>
  )
}

/** A list, without the item the card shows; Today leaves out its events, which the day draws. */
function drawList(ui: Ui, presses: Presses, s: PaneState, where: Where, shownId: string | undefined) {
  const { Box, Text } = ui
  const rows = placed(s.view, where).filter(p => p.item.id !== shownId && !(where === 'today' && p.item.kind === 'event'))
  if (rows.length === 0) {
    return null
  }
  return (
    <Box key={`list-${where}`} flexDirection="column">
      <Text size="caption" weight="semibold" color={overdueOr(where, 'subtle')}>
        {LISTS[where].title.toUpperCase()} · {rows.length}
      </Text>
      {rows.flatMap((row, n) => [
        ...(n > 0 ? [drawDivider(ui, `divider-${row.item.id}`)] : []),
        drawRow(ui, presses, s, row),
      ])}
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

/** A row's actions: a muted icon in the action's colour beside its word, which takes that colour while the pointer is
 *  anywhere on the row. They are always there, so nothing moves. A Button draws its label in its own style, so the
 *  colour at rest is on the icon. */
function drawRowActions(ui: Ui, presses: Presses, s: PaneState, row: Placed) {
  const { Box, Button, Text } = ui
  const { item } = row
  const scope = `row-${item.id}`
  const first = actionsFor(row, s.inAssistant).find((a): a is Change => a.type === 'change')
  const hour = snoozable(row) ? snoozes(s.view.now).find(c => c.key === 'hour') : undefined
  const close = closerFor(item)
  const word = (key: string, look: Look, label: string, onPress: () => Promise<void>) => (
    <Box key={`word-${key}`} flexDirection="row" gap={1} alignItems="center">
      <Text size="caption" color={look.tint}>
        {look.icon}
      </Text>
      <Button key={key} plain dimColor hover={{ scope, color: look.color }} onPress={onPress}>
        {label}
      </Button>
    </Box>
  )
  return [
    ...(first ? [word(`row-${first.key}-${item.id}`, DONE, first.label, () => presses.change(first))] : []),
    ...(hour
      ? [word(`row-snooze-${item.id}`, SNOOZE, hour.label, () => presses.change(snoozeChange(item, hour, s.today)))]
      : []),
    word(`row-${close.key}-${item.id}`, item.kind === 'heads-up' ? DONE : CLOSE, close.label,
      () => presses.change(close)),
    word(`show-${item.id}`, DETAILS, 'Details', () => presses.show(item.id)),
  ]
}

/** A row: its time, its title with where it came from beside it, and its actions under it. A goal's or session's
 *  to-do links the words that name it to the session's page, or, with no page, names the session beside it; the rest
 *  link their source. The whole row lights while the pointer is on it. */
function drawRow(ui: Ui, presses: Presses, s: PaneState, row: Placed) {
  const { Box, Text, Link } = ui
  const { item } = row
  const home = item.home
  const lead = home?.link ? home.lead : undefined
  const href = hrefOf(item)
  const source = capped(home?.name ?? sourceName(item), SOURCE_CHARS)
  const reminder = item.remind ? `  ⏰ ${momentWords(item.remind, s.today)}` : ''
  return (
    <Box key={`row-${item.id}`} flexDirection="column" hover={{ scope: `row-${item.id}`, backgroundColor: FILL }}>
      <Box flexDirection="row" gap={1}>
        <Box width={5} flexShrink={0}>
          <Text dimColor tabular>
            {whenShort(item, s.today)}
          </Text>
        </Box>
        <Box flexShrink={1} minWidth={0}>
          <Text wrap="truncate-end">
            {lead && home?.link && <Link href={home.link} label={lead} />}
            {lead ? item.title.slice(lead.length) : item.title}
            <Text dimColor size="footnote">
              {reminder}
            </Text>
          </Text>
        </Box>
        {!lead && (
          <Box flexShrink={0}>
            {href ? (
              <Link href={href} label={item.kind === 'link' ? 'Open' : source} />
            ) : (
              <Text dimColor size="footnote">
                {source}
              </Text>
            )}
          </Box>
        )}
      </Box>
      <Box flexDirection="row" flexWrap="wrap" columnGap={2} paddingLeft={6}>
        {drawRowActions(ui, presses, s, row)}
      </Box>
    </Box>
  )
}

// --- know --------------------------------------------------------------------------------------------------------------

/** A repository by its folder's name. */
function folderOf(path: string): string {
  return path.replace(/\/+$/, '').split('/').pop() || path
}

/** A `↔` and a pressable label: what an event relates to, or the event a line of current work relates to. */
function drawRelated(ui: Ui, key: string, label: string, onPress: () => Promise<void>) {
  const { Box, Button, Text } = ui
  return (
    <Box key={`${key}-line`} flexShrink={0} flexDirection="row" gap={1}>
      <Text color="suggestion" size="footnote">
        ↔
      </Text>
      <Button key={key} plain dimColor onPress={onPress}>
        {label}
      </Button>
    </Box>
  )
}

/** A line of current work, with the next event the judge related to it, which shows that event's day. */
function drawWorkLine(ui: Ui, presses: Presses, s: PaneState, name: string, line: RenderChildren) {
  const { Box } = ui
  const event = nextEvent(s.view, e => e.work === name)
  return (
    <Box key={`work-${name}`} flexDirection="row" gap={1}>
      <Box width={0} flexGrow={1} minWidth={0}>
        {line}
      </Box>
      {event && drawRelated(ui, `work-event-${name}`, momentWords(event.start, s.today),
        () => showDay(presses, s, event.start.slice(0, 10)))}
    </Box>
  )
}

/** The goals that aren't done, the Linear issues in progress, and the sessions at work, or what couldn't be read. */
function drawWork(ui: Ui, presses: Presses, s: PaneState) {
  const { Box, Text, Link } = ui
  const work = s.view.work
  const issues = s.issues
  const isEmpty = !work.goals.length && !work.sessions.length && !work.unread.length &&
    !(issues && 'issues' in issues && issues.issues.length)
  return (
    <Box key="work" backgroundColor={FILL} paddingX={1} paddingY="xs" flexDirection="column">
      <Text size="caption" weight="semibold" dimColor>
        CURRENT WORK
      </Text>
      {isEmpty && (
        <Text dimColor size="footnote">
          No goals, issues in progress or sessions at work.
        </Text>
      )}
      {work.unread.length > 0 && (
        <Text color="warning" size="footnote">
          ⚠ The {work.unread.join(' and ')} on the devbox can't be read.
        </Text>
      )}
      {work.goals.map(goal => drawWorkLine(ui, presses, s, goal.slug,
        <Text wrap="truncate-end">
          <Text color={goal.state === 'waits' ? ACCENT : 'success'}>●</Text>{' '}
          {goal.session?.link ? <Link href={goal.session.link} label={goal.slug} /> : goal.slug}{' '}
          <Text dimColor size="footnote">
            {goal.state === 'waits' ? 'waits for you' : 'running'}
          </Text>
        </Text>))}
      {issues && 'issues' in issues && issues.issues.map(issue => drawWorkLine(ui, presses, s, issue.id,
        <Text wrap="truncate-end">
          <Link href={issue.url} label={issue.id} /> {issue.title}
        </Text>))}
      {issues && 'issues' in issues && issues.hasMore && (
        <Text dimColor size="footnote">
          More in Linear.
        </Text>
      )}
      {issues && 'error' in issues && (
        <Text dimColor size="footnote" wrap="truncate-end">
          Linear issues couldn't be read: {issues.error}
        </Text>
      )}
      {work.sessions.map(session => drawWorkLine(ui, presses, s, session.name,
        <Text wrap="truncate-end">
          <Text color={session.status === 'waiting' ? ACCENT : 'success'}>●</Text>{' '}
          {session.link ? <Link href={session.link} label={session.name} /> : session.name}{' '}
          <Text dimColor size="footnote">
            {folderOf(session.repository)} · {session.status === 'waiting' ? 'waits' : 'working'}
          </Text>
        </Text>))}
      {work.idle > 0 && (
        <Text dimColor size="footnote">
          {work.idle} idle
        </Text>
      )}
    </Box>
  )
}

function drawKnow(ui: Ui, presses: Presses, s: PaneState, card: Placed | undefined) {
  const { Box, Text, Progress } = ui
  const sources = Object.entries(s.view.sources)
  const spend = s.view.spend
  return (
    <Box key="know-lists" flexDirection="column" gap={1}>
      {drawWork(ui, presses, s)}
      {KNOW_LISTS.map(where => drawList(ui, presses, s, where, card?.item.id))}
      <Box key="footer" flexDirection="column">
        {s.view.watch.length > 0 && (
          <Text dimColor size="footnote" wrap="truncate-end">
            Watching: {s.view.watch.join(', ')}
          </Text>
        )}
        {sources.length > 0 && (
          <Text size="footnote" wrap="truncate-end">
            {sources.map(([name, state], n) => (
              <Text key={`source-${name}`}>
                {n > 0 ? <Text dimColor> · </Text> : ''}
                <Text dimColor>{sourceLabel(name)} </Text>
                <Text color={state.ok ? 'success' : 'warning'}>{state.ok ? '✓' : '✗'}</Text>
                <Text dimColor> {momentWords(state.checkedAt, s.today)}</Text>
              </Text>
            ))}
          </Text>
        )}
        {spend.percent !== null && (
          <Progress label="Spend today" value={Math.min(spend.percent, spend.cap)} max={spend.cap}
            valueText={`${spend.percent}% of the week, cap ${spend.cap}%`} />
        )}
        {s.view.log.slice(0, RECENT_SHOWN).map(entry => (
          <Text key={`log-${entry.at}-${entry.id}`} dimColor size="footnote" wrap="truncate-end">
            {momentWords(entry.at, s.today)} {momentsInWords(entry.what, s.today)}: {entry.title}
          </Text>
        ))}
      </Box>
    </Box>
  )
}

// --- the widget and the band -------------------------------------------------------------------------------------------

/** The pane minimized on the desktop: what is next and what needs the user, readable at a glance. */
export function drawWidget(ui: Ui, view: View, shown: string | null) {
  const { Box, Text } = ui
  const card = shownItem(view, shown)
  const next = nextWords(view)
  return (
    <Box flexDirection="column">
      <Text weight="semibold">Assist {drawStatus(ui, view)}</Text>
      {next && <Text wrap="truncate-end">Next: {next}</Text>}
      {card ? (
        <Text color={LISTS[card.where].color} wrap="truncate-end">
          {card.item.title}
        </Text>
      ) : (
        <Text dimColor>Nothing needs you now</Text>
      )}
      <Text size="caption" dimColor wrap="truncate-end">
        {countsLine(view)}
      </Text>
    </Box>
  )
}

/** One row above the prompt of every session: whether the assistant runs, the next event, and what needs the user.
 *  While the agenda can't be read it says that alone, since what it last read may be out of date. */
export function drawBand(ui: Ui, view: View, failure: string | null, onOpen: () => Promise<void>) {
  const { Box, Text, Button } = ui
  const { up, seenAt } = view.assistant
  const next = nextWords(view)
  return (
    <Box flexDirection="row" gap={1}>
      <Box flexGrow={1} flexShrink={1}>
        {failure ? (
          <Text wrap="truncate-end">
            <Text color="warning">●</Text> <Text weight="semibold">Assist</Text>
            <Text color="warning"> · the agenda can't be read</Text>
          </Text>
        ) : (
          <Text wrap="truncate-end">
            <Text color={up ? 'success' : 'error'}>●</Text> <Text weight="semibold">Assist</Text>
            {!up && <Text color="error"> down{seenAt ? `, last beat ${momentWords(seenAt, todayOf(view))}` : ''}</Text>}
            {next && <Text> · {next}</Text>}
            {bandCounts(view).map(count => (
              <Text color={count.color}> · {count.text}</Text>
            ))}
            {view.failing.length > 0 && (
              <Text color="warning"> · {view.failing.map(sourceLabel).join(', ')} failing</Text>
            )}
          </Text>
        )}
      </Box>
      <Button key="band-open" dimColor onPress={onOpen}>
        Open
      </Button>
    </Box>
  )
}
