// Drawing the assist view: the pane beside the assistant session, with the Now card and the rest of today on top of
// the dense lists; its glance when the desktop app minimizes it to a widget; and the band above the prompt.

import type { Elements } from 'claude-code'

import type { Item, Outcome, View } from '../types'
import {
  type Action,
  type Change,
  type Placed,
  type Where,
  actionsFor,
  closerFor,
  countsLine,
  dayWords,
  everything,
  failingLine,
  hm,
  itemWhen,
  LISTS,
  needsYou,
  nextWords,
  placed,
  plural,
  SECTION_NAMES,
  shownItem,
  snoozable,
  snoozeChange,
  snoozes,
  sourceLabel,
  sourceName,
  stepped,
  whenShort,
} from './agenda'

/** The elements every surface draws that the view uses. */
export type Ui = Pick<Elements['mobile'], 'Box' | 'Text' | 'Button' | 'Link'>

/** What a press may ask for. register.tsx makes these closures, since only a hook reaches the engine. */
export type Do = {
  change: (change: Change) => Promise<void>
  ask: (words: string) => Promise<void>
  show: (id: string | null) => Promise<void>
  undo: (args: string[]) => Promise<void>
}

export type PaneState = {
  view: View
  shown: string | null
  outcome: Outcome | null
  error: string | null
  /** Whether this session is the assistant, where words can go to it as the user's own. */
  inAssistant: boolean
  /** The terminal may have no pointer, so a row's button to show it in the card is always drawn there. */
  isTerminal: boolean
}

const COLORS: Partial<Record<Where, string>> = {
  overdue: 'error',
  sessions: 'warning',
  asks: 'warning',
  today: 'suggestion',
}

const WHY: Partial<Record<Where, string>> = {
  overdue: 'Overdue',
  sessions: 'Waits for you',
  today: 'Today',
  asks: 'Asks you',
}

const RECENT_SHOWN = 4

/** A moment's time, with its day when that isn't today. */
function at(when: string, today: string): string {
  return when.slice(0, 10) === today ? hm(when) : `${dayWords(when, today)} ${hm(when)}`
}

function isTimedEventToday(item: Item, today: string): boolean {
  return item.kind === 'event' && !!item.start && item.start.slice(0, 10) <= today && hm(item.start) !== ''
}

// --- the pane ----------------------------------------------------------------------------------------------------------

export function drawPane(ui: Ui, d: Do, s: PaneState) {
  const { Box } = ui
  const card = shownItem(s.view, s.shown)
  return (
    <Box flexDirection="column" gap={1} paddingX={1}>
      {drawHeader(ui, s)}
      {s.outcome && drawOutcome(ui, d, s.outcome)}
      {drawNow(ui, d, s, card)}
      {drawRestOfToday(ui, s.view)}
      {LISTS.map(where => drawList(ui, d, s, where, card?.item.id))}
      {drawRecent(ui, s.view)}
    </Box>
  )
}

function drawStatus(ui: Ui, view: View) {
  const { Text } = ui
  const { session, up, seenAt } = view.assistant
  if (!session) {
    return <Text dimColor>● no assistant</Text>
  }
  const beat = seenAt ? at(seenAt, view.now.slice(0, 10)) : 'never'
  return (
    <Text color={up ? 'success' : 'error'}>
      ● {up ? 'up' : 'down'}
      <Text dimColor> · beat {beat}</Text>
    </Text>
  )
}

function drawHeader(ui: Ui, s: PaneState) {
  const { Box, Text } = ui
  const { view } = s
  const next = nextWords(view)
  return (
    <Box flexDirection="column">
      <Box flexDirection="row" justifyContent="space-between" alignItems="center">
        <Text size="heading" weight="semibold">
          Assist
        </Text>
        {drawStatus(ui, view)}
      </Box>
      {!view.assistant.session && <Text dimColor>Run /assist in a session on the devbox to start the assistant.</Text>}
      {next && (
        <Text wrap="truncate-end">
          <Text color="suggestion">Next</Text> {next}
        </Text>
      )}
      {view.failing.length > 0 && <Text color="warning">⚠ {failingLine(view)}</Text>}
      {s.error && <Text color="error">The last read failed: {s.error}</Text>}
    </Box>
  )
}

function drawOutcome(ui: Ui, d: Do, outcome: Outcome) {
  const { Box, Text, Button } = ui
  const undo = outcome.undo
  return (
    <Box flexDirection="row" gap={1} alignItems="center">
      <Box flexGrow={1} flexShrink={1}>
        <Text color={outcome.isRefusal ? 'error' : 'success'} size="footnote" wrap="truncate-end">
          {outcome.text}
        </Text>
      </Box>
      {undo && (
        <Button key="undo" hotkey="u" dimColor onPress={() => d.undo(undo)}>
          Undo
        </Button>
      )}
    </Box>
  )
}

function drawAction(ui: Ui, d: Do, action: Action, key: string, isMain: boolean) {
  const { Button, Link } = ui
  if (action.type === 'open') {
    return <Link key={key} href={action.href} label={action.label} />
  }
  const press = action.type === 'ask' ? () => d.ask(action.words) : () => d.change(action)
  return (
    <Button key={key} hotkey={action.hotkey} variant={isMain ? 'primary' : 'secondary'} onPress={press}>
      {action.label}
    </Button>
  )
}

function drawNow(ui: Ui, d: Do, s: PaneState, card: Placed | undefined) {
  const { Box, Text, Button } = ui
  const queue = needsYou(s.view)
  const index = queue.findIndex(p => p.item.id === card?.item.id)
  const shownId = card?.item.id
  return (
    <Box flexDirection="column">
      <Box flexDirection="row" justifyContent="space-between" alignItems="center">
        <Text size="caption" weight="semibold" dimColor>
          NEEDS YOU{queue.length ? ` · ${queue.length}` : ''}
        </Text>
        {queue.length > 1 && (
          <Box flexDirection="row" gap={1} alignItems="center">
            <Button key="previous" hotkey="p" dimColor onPress={() => d.show(stepped(s.view, shownId, -1))}>
              ‹
            </Button>
            <Text dimColor tabular>
              {index < 0 ? '–' : index + 1} of {queue.length}
            </Text>
            <Button key="next" hotkey="n" dimColor onPress={() => d.show(stepped(s.view, shownId, 1))}>
              ›
            </Button>
          </Box>
        )}
      </Box>
      {card ? drawCard(ui, d, s, card) : <Text color="success">Nothing needs you now.</Text>}
    </Box>
  )
}

function drawCard(ui: Ui, d: Do, s: PaneState, card: Placed) {
  const { Box, Text, Button } = ui
  const { item, where } = card
  const today = s.view.now.slice(0, 10)
  const actions = actionsFor(card, s.inAssistant)
  const close = closerFor(item)
  const choices = snoozable(card) ? snoozes(s.view.now) : []
  const color = COLORS[where] ?? 'subtle'
  const context = [WHY[where] ?? SECTION_NAMES[where], sourceName(item), itemWhen(item, today)].filter(Boolean)
  const keys = [
    ...actions.flatMap(a => (a.type !== 'open' && a.hotkey ? [`${a.hotkey} ${a.label.toLowerCase()}`] : [])),
    ...(choices.length ? ['s snooze 1 h', 't tomorrow'] : []),
    `x ${close.label.toLowerCase()}`,
  ]
  return (
    <Box key={`card-${item.id}`} flexDirection="column" borderStyle="round" borderColor={color} paddingX={1} gap={1}>
      <Box flexDirection="column">
        <Text color={color} size="caption" weight="semibold" wrap="truncate-end">
          {context.join(' · ')}
        </Text>
        <Text size="heading" weight="semibold">
          {item.title}
        </Text>
        {item.text && <Text dimColor>{item.text}</Text>}
      </Box>
      <Box flexDirection="row" flexWrap="wrap" gap={1} alignItems="center">
        {actions.map((action, n) => drawAction(ui, d, action, `card-${action.key}`, n === 0))}
        {choices.map(choice => (
          <Button
            key={`card-snooze-${choice.key}`}
            hotkey={choice.key === 'hour' ? 's' : choice.key === 'tomorrow' ? 't' : undefined}
            dimColor
            onPress={() => d.change(snoozeChange(item, choice, today))}
          >
            {choice.key === 'hour' ? 'Snooze 1 h' : choice.label}
          </Button>
        ))}
        <Button key="card-close" hotkey="x" dimColor onPress={() => d.change(close)}>
          {close.label}
        </Button>
      </Box>
      <Text dimColor size="footnote">
        Keys: {keys.join(' · ')} · n p next, previous
      </Text>
    </Box>
  )
}

type Moment = { at: string; until?: string; title: string; glyph: string; color?: string; source: string }

/** Today's timed events, the reminders still to come today, and timed dues, around a line for now. */
function drawRestOfToday(ui: Ui, view: View) {
  const { Box, Text } = ui
  const today = view.now.slice(0, 10)
  const now = Date.parse(view.now)
  const moments: Moment[] = []
  for (const { item } of placed(view, 'today')) {
    if (isTimedEventToday(item, today) && item.start) {
      const span = item.end && hm(item.end) ? `  ${hm(item.start)}–${hm(item.end)}` : ''
      moments.push({ at: item.start, until: item.end, title: `${item.title}${span}`, glyph: '●', color: 'suggestion',
        source: sourceName(item) })
    } else if (item.kind !== 'event' && item.due && hm(item.due)) {
      moments.push({ at: item.due, title: `${item.title} (due)`, glyph: '○', source: sourceName(item) })
    }
  }
  for (const { item, where } of everything(view)) {
    if (where !== 'snoozed' && item.remind?.slice(0, 10) === today && Date.parse(item.remind) >= now) {
      moments.push({ at: item.remind, title: `Reminder: ${item.title}`, glyph: '⏰', source: '' })
    }
  }
  if (moments.length === 0) {
    return null
  }
  moments.sort((a, b) => Date.parse(a.at) - Date.parse(b.at))
  const before = moments.filter(m => Date.parse(m.at) <= now)
  const after = moments.filter(m => Date.parse(m.at) > now)
  const row = (m: Moment) => (
    <Box flexDirection="row" gap={1}>
      <Box width={5} flexShrink={0}>
        <Text tabular dimColor>
          {hm(m.at)}
        </Text>
      </Box>
      <Text color={m.color ?? 'subtle'}>{m.glyph}</Text>
      <Box flexGrow={1} flexShrink={1}>
        <Text wrap="truncate-end" dimColor={Date.parse(m.until ?? m.at) < now}>
          {m.title}
        </Text>
      </Box>
      {m.source && (
        <Text dimColor size="footnote">
          {m.source}
        </Text>
      )}
    </Box>
  )
  return (
    <Box flexDirection="column">
      <Text size="caption" weight="semibold" dimColor>
        REST OF TODAY
      </Text>
      {before.map(row)}
      <Box flexDirection="row" gap={1}>
        <Box width={5} flexShrink={0}>
          <Text color="claude" tabular>
            {hm(view.now)}
          </Text>
        </Box>
        <Text color="claude" wrap="clip">
          ── now ────────────────────────────────────────────────────────────
        </Text>
      </Box>
      {after.map(row)}
    </Box>
  )
}

function drawList(ui: Ui, d: Do, s: PaneState, where: Where, shownId: string | undefined) {
  const { Box, Text } = ui
  const today = s.view.now.slice(0, 10)
  // Today's timed events are in the rest of today already.
  const rows = placed(s.view, where).filter(p => where !== 'today' || !isTimedEventToday(p.item, today))
  if (rows.length === 0) {
    return null
  }
  return (
    <Box flexDirection="column">
      <Text size="caption" weight="semibold" color={COLORS[where] ?? 'subtle'}>
        {SECTION_NAMES[where].toUpperCase()} · {rows.length}
      </Text>
      {rows.map(row => drawRow(ui, d, s, row, row.item.id === shownId))}
    </Box>
  )
}

function drawRow(ui: Ui, d: Do, s: PaneState, row: Placed, isShown: boolean) {
  const { Box, Text, Button } = ui
  const { item } = row
  const today = s.view.now.slice(0, 10)
  const first = actionsFor(row, s.inAssistant).find(a => a.type !== 'ask')
  const close = closerFor(item)
  const hour = snoozable(row) ? snoozes(s.view.now)[0] : undefined
  const reminder = item.remind ? `  ⏰ ${at(item.remind, today)}` : ''
  const show = (
    <Button key={`show-${item.id}`} plain dimColor onPress={() => d.show(item.id)}>
      ›
    </Button>
  )
  return (
    <Box key={`row-${item.id}`} flexDirection="row" gap={1}>
      <Box width={5} flexShrink={0}>
        <Text dimColor tabular>
          {whenShort(item, today)}
        </Text>
      </Box>
      <Box flexGrow={1} flexShrink={1}>
        <Text wrap="truncate-end" weight={isShown ? 'semibold' : undefined}>
          {isShown ? '▸ ' : ''}
          {item.title}
          <Text dimColor>{reminder}</Text>
        </Text>
      </Box>
      <Box flexShrink={0}>
        <Text dimColor size="footnote">
          {sourceName(item)}
        </Text>
      </Box>
      {s.isTerminal && show}
      <Box display="none" hover={{ display: 'flex' }} flexShrink={0} flexDirection="row" gap={1}>
        {first && drawAction(ui, d, first, `row-${first.key}-${item.id}`, false)}
        {hour && (
          <Button key={`row-snooze-${item.id}`} dimColor onPress={() => d.change(snoozeChange(item, hour, today))}>
            1 h
          </Button>
        )}
        <Button key={`row-${close.key}-${item.id}`} dimColor onPress={() => d.change(close)}>
          {close.label}
        </Button>
        {!s.isTerminal && show}
      </Box>
    </Box>
  )
}

function drawRecent(ui: Ui, view: View) {
  const { Box, Text } = ui
  const today = view.now.slice(0, 10)
  if (view.log.length === 0) {
    return null
  }
  return (
    <Box flexDirection="column">
      <Text size="caption" weight="semibold" dimColor>
        RECENT
      </Text>
      {view.log.slice(0, RECENT_SHOWN).map(entry => (
        <Text dimColor size="footnote" wrap="truncate-end">
          {at(entry.at, today)} {entry.what}: {entry.title}
        </Text>
      ))}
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
        <Text color={COLORS[card.where]} wrap="truncate-end">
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

/** One row above the prompt of every session: whether the assistant runs, the next event, and what needs the user. */
export function drawBand(ui: Ui, view: View, onOpen: () => Promise<void>) {
  const { Box, Text, Button } = ui
  const { up, seenAt } = view.assistant
  const today = view.now.slice(0, 10)
  const next = nextWords(view)
  const { overdue, sessions, asks, today: todays } = view.counts
  const needs: { text: string; color?: string }[] = [
    ...(overdue ? [{ text: `${overdue} overdue`, color: 'error' }] : []),
    ...(sessions ? [{ text: `${plural(sessions, 'session')} waiting`, color: 'warning' }] : []),
    ...(asks ? [{ text: plural(asks, 'ask'), color: 'warning' }] : []),
    ...(todays ? [{ text: `${todays} today` }] : []),
  ]
  return (
    <Box flexDirection="row" gap={1}>
      <Box flexGrow={1} flexShrink={1}>
        <Text wrap="truncate-end">
          <Text color={up ? 'success' : 'error'}>●</Text> <Text weight="semibold">Assist</Text>
          {!up && <Text color="error"> down{seenAt ? `, last beat ${at(seenAt, today)}` : ''}</Text>}
          {next && <Text> · {next}</Text>}
          {needs.map(n => (
            <Text color={n.color}> · {n.text}</Text>
          ))}
          {view.failing.length > 0 && <Text color="warning"> · {view.failing.map(sourceLabel).join(', ')} failing</Text>}
        </Text>
      </Box>
      <Button key="band-open" dimColor onPress={onOpen}>
        Open
      </Button>
    </Box>
  )
}
