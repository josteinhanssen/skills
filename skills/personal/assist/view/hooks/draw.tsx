// Drawing the assist view: the pane beside the assistant session, with the Now card and the rest of today on top of
// the full lists; its glance when the desktop app minimizes it to a widget; and the band above the prompt.

import type { Elements } from 'claude-code'

import type { Item, ItemContext, Outcome, View } from '../types'
import {
  type Action,
  type AgendaArgs,
  type Change,
  type Placed,
  type Where,
  actionsFor,
  bandCounts,
  closerFor,
  countsLine,
  everything,
  failingLine,
  hrefOf,
  itemWhen,
  LISTS,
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
import { readingOf } from './context'

/** The elements every surface draws that the view uses. */
export type Ui = Pick<Elements['mobile'], 'Box' | 'Text' | 'Button' | 'Link' | 'Markdown'>

/** What a press in the pane may ask for. register.tsx makes these, since only a hook reaches the engine. */
export type Presses = {
  change: (change: Change) => Promise<void>
  undo: (args: AgendaArgs) => Promise<void>
  ask: (words: string) => Promise<void>
  show: (id: string | null) => Promise<void>
  /** Reads the item's source into the card, or hides what was read. */
  context: (item: Item) => Promise<void>
}

export type PaneState = {
  view: View
  today: string
  shown: string | null
  outcome: Outcome | null
  context: ItemContext | null
  /** Whether this session is the assistant, where words can go to it as the user's own. */
  inAssistant: boolean
  /** Whether a pointer can hover a row to reveal its buttons; a terminal or a phone may have none. */
  hasPointer: boolean
}

const RECENT_SHOWN = 4

function isTimedEventToday(item: Item, today: string): boolean {
  return item.kind === 'event' && !!item.start && item.start.slice(0, 10) <= today && timeOf(item.start) !== ''
}

// --- the pane ----------------------------------------------------------------------------------------------------------

export function drawPane(ui: Ui, presses: Presses, s: PaneState) {
  const { Box } = ui
  const card = shownItem(s.view, s.shown)
  return (
    <Box flexDirection="column" gap={1} paddingX={1}>
      {drawHeader(ui, s.view)}
      {s.outcome && drawOutcome(ui, presses, s.outcome)}
      {drawNow(ui, presses, s, card)}
      {drawRestOfToday(ui, s.view)}
      {WHERE.map(where => drawList(ui, presses, s, where, card?.item.id))}
      {drawRecent(ui, s.view)}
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

function drawStatus(ui: Ui, view: View) {
  const { Text } = ui
  const { session, up, seenAt } = view.assistant
  if (!session) {
    return <Text dimColor>● no assistant</Text>
  }
  return (
    <Text color={up ? 'success' : 'error'}>
      ● {up ? 'up' : 'down'}
      <Text dimColor> · beat {seenAt ? momentWords(seenAt, todayOf(view)) : 'never'}</Text>
    </Text>
  )
}

function drawHeader(ui: Ui, view: View) {
  const { Box, Text } = ui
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
    </Box>
  )
}

function drawOutcome(ui: Ui, presses: Presses, outcome: Outcome) {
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

function drawNow(ui: Ui, presses: Presses, s: PaneState, card: Placed | undefined) {
  const { Box, Text, Button } = ui
  const queue = needsYou(s.view)
  const index = queue.findIndex(p => p.item.id === card?.item.id)
  const shownId = card?.item.id
  const canStep = queue.length > 1
  return (
    <Box flexDirection="column">
      <Box flexDirection="row" justifyContent="space-between" alignItems="center">
        <Text size="caption" weight="semibold" dimColor>
          NEEDS YOU{queue.length ? ` · ${queue.length}` : ''}
        </Text>
        {canStep && (
          <Box flexDirection="row" gap={1} alignItems="center">
            <Button key="previous" hotkey="p" dimColor onPress={() => presses.show(stepped(s.view, shownId, -1))}>
              ‹
            </Button>
            <Text dimColor tabular>
              {index < 0 ? '–' : index + 1} of {queue.length}
            </Text>
            <Button key="next" hotkey="n" dimColor onPress={() => presses.show(stepped(s.view, shownId, 1))}>
              ›
            </Button>
          </Box>
        )}
      </Box>
      {card ? drawCard(ui, presses, s, card, canStep) : <Text color="success">Nothing needs you now.</Text>}
    </Box>
  )
}

function drawCard(ui: Ui, presses: Presses, s: PaneState, card: Placed, canStep: boolean) {
  const { Box, Text, Button } = ui
  const { item, where } = card
  const actions = actionsFor(card, s.inAssistant)
  const close = closerFor(item)
  const choices = snoozable(card) ? snoozes(s.view.now) : []
  const list = LISTS[where]
  const color = list.color ?? 'subtle'
  const about = [list.why ?? list.title, sourceName(item), itemWhen(item, s.today)].filter(Boolean)
  const reading = readingOf(item)
  const context = s.context?.id === item.id ? s.context : null
  const keys = [
    ...actions.flatMap(a => (a.type !== 'open' && a.hotkey ? [`${a.hotkey} ${a.label.toLowerCase()}`] : [])),
    ...(reading ? [context ? 'c hide context' : 'c context'] : []),
    ...choices.flatMap(c => (c.hotkey ? [`${c.hotkey} snooze ${c.label.toLowerCase()}`] : [])),
    `x ${close.label.toLowerCase()}`,
    ...(canStep ? ['n p next, previous'] : []),
  ]
  return (
    <Box key={`card-${item.id}`} flexDirection="column" borderStyle="round" borderColor={color} paddingX={1} gap={1}>
      <Box flexDirection="column">
        <Text color={color} size="caption" weight="semibold" wrap="truncate-end">
          {about.join(' · ')}
        </Text>
        <Text size="heading" weight="semibold">
          {item.title}
        </Text>
        {item.text && <Text dimColor>{item.text}</Text>}
      </Box>
      {context && drawContext(ui, context, s.today)}
      <Box flexDirection="row" flexWrap="wrap" gap={1} alignItems="center">
        {actions.map((action, n) => drawAction(ui, presses, action, `card-${action.key}`, n === 0))}
        {reading && (
          <Button key="card-context" hotkey="c" dimColor onPress={() => presses.context(item)}>
            {context ? 'Hide context' : 'Context'}
          </Button>
        )}
        <Button key="card-close" hotkey="x" dimColor onPress={() => presses.change(close)}>
          {close.label}
        </Button>
      </Box>
      {choices.length > 0 && (
        <Box flexDirection="row" flexWrap="wrap" gap={1} alignItems="center">
          <Text dimColor>Snooze</Text>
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
      )}
      <Text dimColor size="footnote">
        Keys: {keys.join(' · ')}
      </Text>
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

type Moment = { at: string; until?: string; title: string; glyph: string; color?: string; source: string }

/** Today's timed events, the reminders still to come today, and timed dues, around a line for now. */
function drawRestOfToday(ui: Ui, view: View) {
  const { Box, Text } = ui
  const today = todayOf(view)
  const now = Date.parse(view.now)
  const moments: Moment[] = []
  for (const { item } of placed(view, 'today')) {
    if (isTimedEventToday(item, today) && item.start) {
      const span = timeOf(item.end) ? `  ${timeOf(item.start)}–${timeOf(item.end)}` : ''
      moments.push({ at: item.start, until: item.end, title: `${item.title}${span}`, glyph: '●', color: 'suggestion',
        source: sourceName(item) })
    } else if (item.kind !== 'event' && item.due && timeOf(item.due)) {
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
  const row = (m: Moment) => (
    <Box flexDirection="row" gap={1}>
      <Box width={5} flexShrink={0}>
        <Text tabular dimColor>
          {timeOf(m.at)}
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
      {moments.filter(m => Date.parse(m.at) <= now).map(row)}
      <Box flexDirection="row" gap={1}>
        <Box width={5} flexShrink={0}>
          <Text color="claude" tabular>
            {timeOf(view.now)}
          </Text>
        </Box>
        <Text color="claude" wrap="clip">
          ── now ────────────────────────────────────────────────────────────
        </Text>
      </Box>
      {moments.filter(m => Date.parse(m.at) > now).map(row)}
    </Box>
  )
}

function drawList(ui: Ui, presses: Presses, s: PaneState, where: Where, shownId: string | undefined) {
  const { Box, Text } = ui
  // Today's timed events are in the rest of today already.
  const rows = placed(s.view, where).filter(p => where !== 'today' || !isTimedEventToday(p.item, s.today))
  if (rows.length === 0) {
    return null
  }
  return (
    <Box flexDirection="column">
      <Text size="caption" weight="semibold" color={LISTS[where].color ?? 'subtle'}>
        {LISTS[where].title.toUpperCase()} · {rows.length}
      </Text>
      {rows.map(row => drawRow(ui, presses, s, row, row.item.id === shownId))}
    </Box>
  )
}

/** A row: its buttons show on hover where there is a pointer, with Details, which brings it into the card; where
 *  nothing hovers, its `›` does that. Its source's name opens it there. */
function drawRow(ui: Ui, presses: Presses, s: PaneState, row: Placed, isShown: boolean) {
  const { Box, Text, Button, Link } = ui
  const { item } = row
  const first = actionsFor(row, s.inAssistant).find(a => a.type !== 'ask')
  const close = closerFor(item)
  const hour = snoozable(row) ? snoozes(s.view.now).find(c => c.key === 'hour') : undefined
  const reminder = item.remind ? `  ⏰ ${momentWords(item.remind, s.today)}` : ''
  const show = (
    <Button key={`show-${item.id}`} plain dimColor onPress={() => presses.show(item.id)}>
      {s.hasPointer ? 'Details' : '›'}
    </Button>
  )
  const href = hrefOf(item)
  return (
    <Box key={`row-${item.id}`} flexDirection="row" gap={1}>
      <Box width={5} flexShrink={0}>
        <Text dimColor tabular>
          {whenShort(item, s.today)}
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
        {href ? (
          <Link href={href} label={item.kind === 'link' ? 'Open' : sourceName(item)} />
        ) : (
          <Text dimColor size="footnote">
            {sourceName(item)}
          </Text>
        )}
      </Box>
      {s.hasPointer ? (
        <Box display="none" hover={{ display: 'flex' }} flexShrink={0} flexDirection="row" gap={1}>
          {first && drawAction(ui, presses, first, `row-${first.key}-${item.id}`, false)}
          {hour && (
            <Button
              key={`row-snooze-${item.id}`}
              dimColor
              onPress={() => presses.change(snoozeChange(item, hour, s.today))}
            >
              {hour.label}
            </Button>
          )}
          <Button key={`row-${close.key}-${item.id}`} dimColor onPress={() => presses.change(close)}>
            {close.label}
          </Button>
          {show}
        </Box>
      ) : (
        show
      )}
    </Box>
  )
}

function drawRecent(ui: Ui, view: View) {
  const { Box, Text } = ui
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
          {momentWords(entry.at, todayOf(view))} {entry.what}: {entry.title}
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
