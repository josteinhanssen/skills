// PROTOTYPE, throw away. Three layouts for the assist skill's agenda pane, drawn
// from a fixture of `agenda.py view`, to answer one question: how should the pane
// look, and how dense should it be? A press changes only this session's copy of
// the fixture and says, in the bar at the top, what the real pane would do.
import { atom, read, update } from 'claude-code'
import type { ElementTable, Register } from 'claude-code'

import type { Item, Variant, View } from '../types'
import { FIXTURE } from './fixture'

const PANE = 'assist-pane-prototype'
const TITLE = 'Assist (prototype)'

const variant = atom({ plugin: 'assist-pane-prototype', key: 'variant' } as const, 'A' as Variant)
const view = atom({ plugin: 'assist-pane-prototype', key: 'view' } as const, FIXTURE, { shape: 'view-1' })
const lastPress = atom({ plugin: 'assist-pane-prototype', key: 'lastPress' } as const, null as string | null)
const focus = atom({ plugin: 'assist-pane-prototype', key: 'focus' } as const, 0)
const tab = atom({ plugin: 'assist-pane-prototype', key: 'tab' } as const, 'needs')
const source = atom({ plugin: 'assist-pane-prototype', key: 'source' } as const, 'all')
const opened = atom({ plugin: 'assist-pane-prototype', key: 'opened' } as const, [] as string[], { shape: 'opened-1' })

type UI = ElementTable

// What a press asks for: a change to the agenda, or words for the bar alone.
type Press = { change: Change; id: string; until?: string } | { say: string }

// The writes a drawing may ask for. The render hook makes them, since only a hook
// may touch `$`; the views get these closures instead.
type Do = {
  press: (p: Press) => Promise<void>
  pick: (k: Variant) => Promise<void>
  step: (delta: number, size: number) => Promise<void>
  show: (tab: string) => Promise<void>
  filter: (source: string) => Promise<void>
  toggle: (group: string) => Promise<void>
  reset: () => Promise<void>
}

// The prototype's clock stands still at the fixture's moment, Wed 2 Dec 10:40.
const NOW = FIXTURE.now
const TODAY = NOW.slice(0, 10)

const VARIANTS: Record<Variant, string> = { A: 'Sections', B: 'Focus', C: 'Inbox' }

const SOURCE_NAMES: Record<string, string> = {
  slack: 'Slack',
  linear: 'Linear',
  mail: 'Mail',
  calendar: 'Calendar',
  session: 'Session',
  goal: 'Goal',
  user: 'You',
}

const SECTION_NAMES: Record<string, string> = {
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

const SECTION_COLORS: Record<string, string> = {
  overdue: 'error',
  sessions: 'warning',
  asks: 'warning',
  today: 'suggestion',
}

// Hard-coded against the fixture's clock: the real pane would compute these.
const SNOOZES = [
  { value: 'pick', label: '…' },
  { value: '2026-12-02T11:40', label: 'For an hour' },
  { value: '2026-12-02T13:00', label: 'After lunch, 13:00' },
  { value: '2026-12-03T08:00', label: 'Tomorrow, 08:00' },
  { value: '2026-12-07T08:00', label: 'Monday, 08:00' },
]
const IN_AN_HOUR = '2026-12-02T11:40'
const TOMORROW = '2026-12-03T08:00'

const WEEKDAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat']
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

// ---- Reading the view ------------------------------------------------------

type Placed = { item: Item; where: string }

function hm(iso: string | undefined | null): string {
  return iso && iso.length > 10 ? iso.slice(11, 16) : ''
}

function utc(date: string): number {
  const [y = 0, m = 1, d = 1] = date.slice(0, 10).split('-').map(Number)
  return Date.UTC(y, m - 1, d)
}

function daysFromToday(date: string): number {
  return Math.round((utc(date) - utc(TODAY)) / 86_400_000)
}

function weekday(date: string): string {
  return WEEKDAYS[new Date(utc(date)).getUTCDay()] ?? ''
}

function dayWords(date: string): string {
  const diff = daysFromToday(date)
  if (diff === 0) return 'today'
  if (diff === 1) return 'tomorrow'
  if (diff === -1) return 'yesterday'
  if (Math.abs(diff) < 7) return weekday(date)

  return `${Number(date.slice(8, 10))} ${MONTHS[Number(date.slice(5, 7)) - 1] ?? ''}`
}

function shortDay(date: string): string {
  const diff = daysFromToday(date)
  if (Math.abs(diff) < 7) return weekday(date)

  return `${Number(date.slice(8, 10))}.${Number(date.slice(5, 7))}`
}

function minutesUntil(iso: string): number {
  return Math.round((Date.parse(iso) - Date.parse(NOW)) / 60_000)
}

function inWords(minutes: number): string {
  if (minutes < 0) return 'started'
  if (minutes < 60) return `in ${minutes} min`

  return `in ${Math.floor(minutes / 60)} h ${minutes % 60} min`
}

function when(item: Item): string {
  const at = item.start ?? item.due ?? item.snoozedUntil
  if (!at) return ''
  if (at.slice(0, 10) === TODAY) return hm(at) || 'today'

  return shortDay(at)
}

function whenInWords(item: Item): string {
  if (item.snoozedUntil) return `until ${dayWords(item.snoozedUntil)} ${hm(item.snoozedUntil)}`
  if (item.start) return `${dayWords(item.start)} ${hm(item.start)}–${hm(item.end)}`
  if (item.due) {
    const late = item.due.slice(0, 10) < TODAY

    return `${late ? 'was due' : 'due'} ${dayWords(item.due)}${hm(item.due) ? ' ' + hm(item.due) : ''}`
  }

  return ''
}

function sourceOf(item: Item): string {
  return item.sources[0]?.source ?? item.origin
}

function sourceName(item: Item): string {
  return SOURCE_NAMES[sourceOf(item)] ?? sourceOf(item)
}

function linkOf(item: Item): string | undefined {
  return item.sources[0]?.link ?? item.url
}

function section(v: View, name: string): Item[] {
  return v.sections.find(s => s.name === name)?.items ?? []
}

function placed(v: View, names: string[]): Placed[] {
  return names.flatMap(where => {
    if (where === 'snoozed') return v.snoozed.map(item => ({ item, where }))
    if (where === 'notes') return v.notes.map(item => ({ item, where }))
    if (where === 'links') return v.links.map(item => ({ item, where }))

    return section(v, where).map(item => ({ item, where }))
  })
}

function countsLine(v: View): string {
  return v.sections
    .filter(s => s.items.length > 0)
    .map(s => `${s.items.length} ${SECTION_NAMES[s.name]?.toLowerCase() ?? s.name}`)
    .join(' · ')
}

function failingLine(v: View): string {
  return v.failing
    .map(s => `${SOURCE_NAMES[s] ?? s} failing: ${v.sources[s]?.error ?? 'no reason given'}`)
    .join('; ')
}

// ---- Presses ---------------------------------------------------------------

function find(v: View, id: string): Item | undefined {
  return [...v.sections.flatMap(s => s.items), ...v.snoozed, ...v.notes, ...v.links].find(i => i.id === id)
}

function without(v: View, id: string): View {
  const keep = (items: Item[]) => items.filter(i => i.id !== id)

  return {
    ...v,
    next: v.next?.id === id ? null : v.next,
    sections: v.sections.map(s => ({ ...s, items: keep(s.items) })),
    snoozed: keep(v.snoozed),
    notes: keep(v.notes),
    links: keep(v.links),
  }
}

type Change = 'done' | 'dismiss' | 'delete' | 'snooze' | 'wake'

function changed(v: View, id: string, change: Change, until?: string): View {
  const item = find(v, id)
  if (!item) return v
  const rest = without(v, id)
  const { snoozedUntil: _was, ...awake } = item
  const moved =
    change === 'snooze'
      ? { ...rest, snoozed: [...rest.snoozed, { ...item, snoozedUntil: `${until}:00+01:00` }] }
      : change === 'wake'
        ? { ...rest, sections: rest.sections.map(s => (s.name === 'today' ? { ...s, items: [...s.items, awake] } : s)) }
        : rest
  const what = change === 'snooze' ? `snoozed until ${until}` : change === 'wake' ? 'woken' : `${change === 'done' ? 'done' : change + 'd'}`

  return { ...moved, log: [{ at: NOW, id, title: item.title, what }, ...moved.log] }
}

function words(p: Press): string {
  if ('say' in p) return p.say
  const args = p.change === 'snooze' ? `snooze ${p.id} ${p.until}` : p.change === 'wake' ? `snooze ${p.id} none` : `${p.change} ${p.id}`

  return `would run agenda.py ${args}`
}

type Act = { key: string; label: string; hotkey: string; press: Press }

// What a press on an item does first: the one action the item is for.
function actsFor(item: Item, where: string): Act[] {
  const src = sourceOf(item)
  const link = linkOf(item)
  const ref = item.sources[0]?.ref.split('@')[0] ?? ''
  const acts: Act[] = []
  if (where === 'snoozed') return [{ key: 'wake', label: 'Wake', hotkey: 'w', press: { change: 'wake', id: item.id } }]
  if (src === 'session') {
    acts.push({ key: 'open', label: 'Open session', hotkey: 'o', press: { say: `would open session ${ref} beside this one` } })
  } else if (src === 'goal') {
    acts.push({ key: 'answer', label: 'Answer', hotkey: 'a', press: { say: `would open goal ${ref.replace('/', ' at its question ')}` } })
  } else if (item.kind === 'todo') {
    acts.push({ key: 'done', label: 'Done', hotkey: 'd', press: { change: 'done', id: item.id } })
  } else if (item.kind === 'waiting') {
    acts.push({ key: 'done', label: 'Got it', hotkey: 'd', press: { change: 'done', id: item.id } })
  }
  if (item.kind === 'todo' && (src === 'slack' || src === 'mail')) {
    acts.push({
      key: 'draft',
      label: 'Draft reply',
      hotkey: 'r',
      press: { say: `would send the assistant, as your words: "Draft a reply for [${item.id}]"` },
    })
  }
  if (item.kind === 'waiting') {
    acts.push({
      key: 'nudge',
      label: 'Draft nudge',
      hotkey: 'r',
      press: { say: `would send the assistant, as your words: "Draft a nudge for [${item.id}]"` },
    })
  }
  if (link && src !== 'session' && src !== 'goal') {
    acts.push({ key: 'link', label: 'Open', hotkey: 'o', press: { say: `would open ${link}` } })
  }

  return acts
}

function closer(item: Item, where: string): Act {
  if (where === 'notes' || where === 'links') {
    return { key: 'delete', label: 'Delete', hotkey: 'x', press: { change: 'delete', id: item.id } }
  }

  return {
    key: 'dismiss',
    label: item.kind === 'heads-up' ? 'Seen' : 'Dismiss',
    hotkey: 'x',
    press: { change: 'dismiss', id: item.id },
  }
}

function snoozable(item: Item, where: string): boolean {
  return where !== 'snoozed' && (item.kind === 'todo' || item.kind === 'waiting' || item.kind === 'heads-up')
}

// ---- The bar every variant shares -----------------------------------------

function bar(ui: UI, d: Do, which: Variant, last: string | null) {
  const { Box, Text, Button } = ui

  return (
    <Box flexDirection="column" borderStyle="dashed" borderColor="warning" paddingX={1}>
      <Text color="warning" size="caption" weight="semibold">
        PROTOTYPE · fixture at Wed 2 Dec 10:40 · presses change nothing real
      </Text>
      <Box flexDirection="row" flexWrap="wrap" gap={1} alignItems="center">
        {(['A', 'B', 'C'] as const).map((k, n) => (
          <Button
            key={`variant-${k}`}
            hotkey={String(n + 1)}
            variant={k === which ? 'primary' : 'secondary'}
            dimColor={k !== which}
            onPress={() => d.pick(k)}
          >
            {`${k} ${VARIANTS[k]}`}
          </Button>
        ))}
        <Button key="reset" dimColor onPress={() => d.reset()}>
          Reset
        </Button>
      </Box>
      <Text dimColor size="footnote" wrap="truncate-end">
        {last ?? 'A press says here what the real pane would do.'}
      </Text>
    </Box>
  )
}

// ---- A: sections, a dense list ----------------------------------------------

function rowA(ui: UI, d: Do, item: Item, where: string) {
  const { Box, Text, Button } = ui
  const first = actsFor(item, where)[0]
  const close = closer(item, where)
  const reminder = item.remind ? `  ⏰ ${hm(item.remind)}` : ''
  const other = item.start && item.start.slice(0, 10) !== TODAY ? `  ${hm(item.start)}` : ''

  return (
    <Box key={`a-${item.id}`} flexDirection="row" gap={1}>
      <Box width={5} flexShrink={0}>
        <Text dimColor tabular>
          {when(item)}
        </Text>
      </Box>
      <Box flexGrow={1} flexShrink={1}>
        <Text wrap="truncate-end">
          {item.title}
          <Text dimColor>
            {other}
            {reminder}
          </Text>
        </Text>
      </Box>
      <Box flexShrink={0}>
        <Text dimColor size="footnote">
          {sourceName(item)}
        </Text>
      </Box>
      <Box display="none" hover={{ display: 'flex' }} flexShrink={0} flexDirection="row" gap={1}>
        {first && (
          <Button key={`a-${first.key}-${item.id}`} onPress={() => d.press(first.press)}>
            {first.label}
          </Button>
        )}
        {snoozable(item, where) && (
          <Button key={`a-snooze-${item.id}`} dimColor onPress={() => d.press({ change: 'snooze', id: item.id, until: IN_AN_HOUR })}>
            1 h
          </Button>
        )}
        <Button key={`a-${close.key}-${item.id}`} dimColor onPress={() => d.press(close.press)}>
          {close.label}
        </Button>
      </Box>
    </Box>
  )
}

function groupA(ui: UI, d: Do, name: string, rows: Placed[]) {
  const { Box, Text } = ui
  if (rows.length === 0) return null

  return (
    <Box flexDirection="column">
      <Text size="caption" weight="semibold" color={SECTION_COLORS[name] ?? 'subtle'}>
        {(SECTION_NAMES[name] ?? name).toUpperCase()}
      </Text>
      {rows.map(r => rowA(ui, d, r.item, r.where))}
    </Box>
  )
}

function variantA(ui: UI, d: Do, v: View) {
  const { Box, Text } = ui
  const next = v.next

  return (
    <Box flexDirection="column" gap={1}>
      <Box flexDirection="column">
        <Text>
          <Text color={v.assistant.up ? 'success' : 'error'}>●</Text> Assistant {v.assistant.up ? 'up' : 'down'}
          <Text dimColor> · last beat {hm(v.assistant.seenAt)}</Text>
        </Text>
        {next?.start && (
          <Text wrap="truncate-end">
            Next <Text weight="semibold">{next.title}</Text>
            <Text dimColor>
              {' '}
              {hm(next.start)} · {inWords(minutesUntil(next.start))}
            </Text>
          </Text>
        )}
        {v.failing.length > 0 && <Text color="error">⚠ {failingLine(v)}</Text>}
        <Text dimColor size="footnote">
          {countsLine(v)}
        </Text>
      </Box>
      {v.sections.map(s => groupA(ui, d, s.name, placed(v, [s.name])))}
      {groupA(ui, d, 'snoozed', placed(v, ['snoozed']))}
      {groupA(ui, d, 'notes', placed(v, ['notes']))}
      {groupA(ui, d, 'links', placed(v, ['links']))}
      <Box flexDirection="column">
        <Text size="caption" weight="semibold" color="subtle">
          RECENT
        </Text>
        {v.log.slice(0, 4).map(l => (
          <Text dimColor size="footnote" wrap="truncate-end">
            {hm(l.at)} {l.what}: {l.title}
          </Text>
        ))}
      </Box>
    </Box>
  )
}

// ---- B: focus, one card and the rest of the day -------------------------------

const WHY: Record<string, string> = {
  overdue: 'Overdue',
  sessions: 'Waits for you',
  today: 'Due today',
  asks: 'Asks you',
}

function queueB(v: View): Placed[] {
  return [
    ...placed(v, ['overdue', 'sessions']),
    ...placed(v, ['today']).filter(p => p.item.kind === 'todo'),
    ...placed(v, ['asks']),
  ]
}

function cardB(ui: UI, d: Do, p: Placed) {
  const { Box, Text, Button } = ui
  const { item, where } = p
  const acts = actsFor(item, where)
  const close = closer(item, where)
  const color = SECTION_COLORS[where] ?? 'subtle'
  const context = [WHY[where] ?? where, sourceName(item), whenInWords(item)].filter(Boolean).join(' · ')

  return (
    <Box key={`b-card-${item.id}`} flexDirection="column" borderStyle="round" borderColor={color} paddingX={2} paddingY={1} gap={1}>
      <Text color={color} size="caption" weight="semibold">
        {context}
      </Text>
      <Text size="title" weight="semibold">
        {item.title}
      </Text>
      <Box flexDirection="row" flexWrap="wrap" gap={1}>
        {acts.map((a, n) => (
          <Button key={`b-${a.key}`} hotkey={a.hotkey} variant={n === 0 ? 'primary' : 'secondary'} autoFocus={n === 0 ? true : undefined} onPress={() => d.press(a.press)}>
            {a.label}
          </Button>
        ))}
        {snoozable(item, where) && (
          <Button key="b-hour" hotkey="s" onPress={() => d.press({ change: 'snooze', id: item.id, until: IN_AN_HOUR })}>
            Snooze 1 h
          </Button>
        )}
        {snoozable(item, where) && (
          <Button key="b-tomorrow" hotkey="t" onPress={() => d.press({ change: 'snooze', id: item.id, until: TOMORROW })}>
            Tomorrow
          </Button>
        )}
        <Button key="b-close" hotkey="x" dimColor onPress={() => d.press(close.press)}>
          {close.label}
        </Button>
      </Box>
      <Text dimColor size="footnote">
        Keys: {acts.map(a => `${a.hotkey} ${a.label.toLowerCase()}`).join(' · ')}
        {snoozable(item, where) ? ' · s snooze · t tomorrow' : ''} · x {close.label.toLowerCase()} · n p next, previous
      </Text>
    </Box>
  )
}

type Moment = { at: string; title: string; glyph: string; color?: string; source: string }

function timelineB(ui: UI, v: View) {
  const { Box, Text } = ui
  const today = section(v, 'today')
  const moments: Moment[] = []
  for (const item of today) {
    if (item.start) moments.push({ at: item.start, title: `${item.title}  ${hm(item.start)}–${hm(item.end)}`, glyph: '●', color: 'suggestion', source: sourceName(item) })
    if (item.remind && item.remind.slice(0, 10) === TODAY) moments.push({ at: item.remind, title: `Reminder: ${item.title}`, glyph: '⏰', source: '' })
    if (!item.start && item.due && hm(item.due)) moments.push({ at: item.due, title: `${item.title} (due)`, glyph: '○', source: sourceName(item) })
  }
  moments.push({ at: NOW, title: 'now', glyph: '─', color: 'claude', source: '' })
  moments.sort((a, b) => Date.parse(a.at) - Date.parse(b.at))
  const anyTime = today.filter(i => !i.start && !(i.due && hm(i.due)))

  return (
    <Box flexDirection="column">
      <Text size="caption" weight="semibold" color="subtle">
        REST OF TODAY
      </Text>
      {moments.map(m =>
        m.title === 'now' ? (
          <Box flexDirection="row" gap={1}>
            <Box width={5} flexShrink={0}>
              <Text color="claude" tabular>
                {hm(m.at)}
              </Text>
            </Box>
            <Text color="claude" wrap="clip">
              ── now ─────────────────────────────────────────────────────────
            </Text>
          </Box>
        ) : (
          <Box flexDirection="row" gap={1}>
            <Box width={5} flexShrink={0}>
              <Text tabular dimColor={m.at < NOW}>
                {hm(m.at)}
              </Text>
            </Box>
            <Text color={m.color ?? 'subtle'}>{m.glyph}</Text>
            <Box flexGrow={1} flexShrink={1}>
              <Text wrap="truncate-end" dimColor={m.at < NOW}>
                {m.title}
              </Text>
            </Box>
            <Text dimColor size="footnote">
              {m.source}
            </Text>
          </Box>
        ),
      )}
      {anyTime.length > 0 && (
        <Text dimColor size="footnote" wrap="truncate-end">
          Any time today: {anyTime.map(i => i.title).join(' · ')}
        </Text>
      )}
    </Box>
  )
}

function laterB(ui: UI, d: Do, v: View, open: string[]) {
  const { Box, Text, Button } = ui
  const groups = ['waiting', 'headsUps', 'upcoming', 'snoozed', 'notes', 'links']
    .map(name => ({ name, rows: placed(v, [name]) }))
    .filter(g => g.rows.length > 0)

  return (
    <Box flexDirection="column" gap={1}>
      <Text size="caption" weight="semibold" color="subtle">
        LATER
      </Text>
      <Box flexDirection="row" flexWrap="wrap" gap={1}>
        {groups.map(g => (
          <Button
            key={`b-group-${g.name}`}
            dimColor={!open.includes(g.name)}
            onPress={() => d.toggle(g.name)}
          >
            {`${open.includes(g.name) ? '▾' : '▸'} ${SECTION_NAMES[g.name] ?? g.name} ${g.rows.length}`}
          </Button>
        ))}
      </Box>
      {groups
        .filter(g => open.includes(g.name))
        .map(g => (
          <Box flexDirection="column">
            <Text size="caption" color="subtle">
              {SECTION_NAMES[g.name] ?? g.name}
            </Text>
            {g.rows.map(({ item, where }) => {
              const act = actsFor(item, where)[0] ?? closer(item, where)

              return (
                <Box key={`b-row-${item.id}`} flexDirection="row" gap={1}>
                  <Box flexGrow={1} flexShrink={1}>
                    <Text wrap="truncate-end">
                      {item.title}
                      <Text dimColor> · {[sourceName(item), whenInWords(item)].filter(Boolean).join(' · ')}</Text>
                    </Text>
                  </Box>
                  <Button key={`b-${act.key}-${item.id}`} dimColor onPress={() => d.press(act.press)}>
                    {act.label}
                  </Button>
                </Box>
              )
            })}
          </Box>
        ))}
    </Box>
  )
}

function variantB(ui: UI, d: Do, v: View, at: number, open: string[]) {
  const { Box, Text, Button } = ui
  const queue = queueB(v)
  const i = Math.max(0, Math.min(at, queue.length - 1))
  const current = queue[i]
  const next = v.next

  return (
    <Box flexDirection="column" gap={1}>
      <Box flexDirection="row" justifyContent="space-between" alignItems="center">
        <Text size="heading" weight="semibold">
          Now
        </Text>
        {queue.length > 1 && (
          <Box flexDirection="row" gap={1} alignItems="center">
            <Button key="b-prev" hotkey="p" dimColor onPress={() => d.step(-1, queue.length)}>
              ‹
            </Button>
            <Text dimColor tabular>
              {i + 1} of {queue.length}
            </Text>
            <Button key="b-next" hotkey="n" dimColor onPress={() => d.step(1, queue.length)}>
              ›
            </Button>
          </Box>
        )}
      </Box>
      {current ? cardB(ui, d, current) : <Text>Nothing needs you now.</Text>}
      {next?.start && (
        <Text>
          <Text color="suggestion">Next</Text> {next.title}
          <Text dimColor>
            {' '}
            · {inWords(minutesUntil(next.start))}
          </Text>
        </Text>
      )}
      {timelineB(ui, v)}
      {laterB(ui, d, v, open)}
      <Text dimColor size="footnote">
        <Text color={v.assistant.up ? 'success' : 'error'}>●</Text> Assistant {v.assistant.up ? 'up' : 'down'}, last beat {hm(v.assistant.seenAt)}
        {v.failing.length > 0 ? ` · ${failingLine(v)}` : ''}
      </Text>
    </Box>
  )
}

// ---- C: inbox, tabs of cards ---------------------------------------------------

const TABS: { key: string; label: string; where: string[] }[] = [
  { key: 'needs', label: 'Needs you', where: ['overdue', 'sessions', 'asks'] },
  { key: 'today', label: 'Today', where: ['today'] },
  { key: 'waiting', label: 'Waiting', where: ['waiting'] },
  { key: 'heads', label: 'Heads-ups', where: ['headsUps'] },
  { key: 'later', label: 'Later', where: ['upcoming', 'snoozed'] },
  { key: 'kept', label: 'Notes & links', where: ['notes', 'links'] },
]

const KIND_LABELS: Record<string, string> = {
  overdue: 'OVERDUE',
  sessions: 'NEEDS YOUR ANSWER',
  asks: 'ASKS YOU',
  waiting: 'WAITING ON',
  headsUps: 'HEADS-UP',
  upcoming: 'COMING UP',
  snoozed: 'SNOOZED',
  notes: 'NOTE',
  links: 'LINK',
}

function kindLabel(p: Placed): string {
  if (p.where === 'today') return p.item.kind === 'event' ? 'EVENT' : 'DUE TODAY'

  return KIND_LABELS[p.where] ?? p.where.toUpperCase()
}

function cardC(ui: UI, d: Do, p: Placed) {
  const { Box, Text, Button, Select } = ui
  const { item, where } = p
  const acts = actsFor(item, where)
  const close = closer(item, where)
  const color = SECTION_COLORS[where]

  return (
    <Box key={`c-${item.id}`} flexDirection="column" borderStyle="round" borderColor={color ?? 'subtle'} paddingX={1}>
      <Box flexDirection="row" justifyContent="space-between" gap={1}>
        <Text size="caption" weight="semibold" color={color ?? 'subtle'}>
          {kindLabel(p)}
        </Text>
        <Text size="caption" dimColor wrap="truncate-end">
          {[sourceName(item), whenInWords(item)].filter(Boolean).join(' · ')}
        </Text>
      </Box>
      <Text weight="medium">{item.title}</Text>
      {item.text && (
        <Text dimColor italic>
          {item.text}
        </Text>
      )}
      {item.url && (
        <Text dimColor size="footnote" wrap="truncate-end">
          {item.url}
        </Text>
      )}
      <Box flexDirection="row" flexWrap="wrap" gap={1} alignItems="center">
        {acts.map((a, n) => (
          <Button key={`c-${a.key}-${item.id}`} variant={n === 0 ? 'primary' : 'secondary'} onPress={() => d.press(a.press)}>
            {a.label}
          </Button>
        ))}
        {snoozable(item, where) && (
          <Select
            key={`c-snooze-${item.id}`}
            label="Snooze"
            value="pick"
            options={SNOOZES}
            onSelect={until => (until === 'pick' ? undefined : void d.press({ change: 'snooze', id: item.id, until: until }))}
          />
        )}
        <Button key={`c-${close.key}-${item.id}`} dimColor onPress={() => d.press(close.press)}>
          {close.label}
        </Button>
      </Box>
    </Box>
  )
}

function variantC(ui: UI, d: Do, v: View, which: string, from: string) {
  const { Box, Text, Button, Select } = ui
  const current = TABS.find(t => t.key === which) ?? TABS[0]!
  const all = placed(v, current.where)
  const sources = [...new Set(all.map(p => sourceOf(p.item)))]
  const shown = from === 'all' ? all : all.filter(p => sourceOf(p.item) === from)
  const next = v.next

  return (
    <Box flexDirection="column" gap={1}>
      <Box flexDirection="row" justifyContent="space-between" alignItems="center" gap={1}>
        <Text size="heading" weight="semibold">
          Assist
        </Text>
        <Text dimColor size="footnote">
          <Text color={v.assistant.up ? 'success' : 'error'}>●</Text> {hm(v.assistant.seenAt)}
          {v.failing.length > 0 && <Text color="error"> · ⚠ {v.failing.map(s => SOURCE_NAMES[s] ?? s).join(', ')}</Text>}
        </Text>
      </Box>
      {next?.start && (
        <Box borderStyle="single" borderColor="suggestion" paddingX={1} flexDirection="row" gap={1}>
          <Text color="suggestion" weight="semibold">
            {inWords(minutesUntil(next.start))}
          </Text>
          <Box flexGrow={1} flexShrink={1}>
            <Text wrap="truncate-end">
              {next.title}{' '}
              <Text dimColor>
                {hm(next.start)}–{hm(next.end)}
              </Text>
            </Text>
          </Box>
        </Box>
      )}
      {v.failing.length > 0 && (
        <Text color="error" size="footnote">
          {failingLine(v)}
        </Text>
      )}
      <Box flexDirection="row" flexWrap="wrap" gap={1}>
        {TABS.map(t => {
          const n = placed(v, t.where).length

          return (
            <Button
              key={`c-tab-${t.key}`}
              variant={t.key === current.key ? 'primary' : 'secondary'}
              dimColor={t.key !== current.key && n === 0}
              onPress={() => d.show(t.key)}
            >
              {`${t.label} ${n}`}
            </Button>
          )
        })}
      </Box>
      {sources.length > 1 && (
        <Select
          key={`c-source-${current.key}`}
          label="Source"
          value={sources.includes(from) ? from : 'all'}
          options={[{ value: 'all', label: 'All' }, ...sources.map(s => ({ value: s, label: SOURCE_NAMES[s] ?? s }))]}
          onSelect={s => void d.filter(s)}
        />
      )}
      {shown.length === 0 && <Text dimColor>Nothing here.</Text>}
      {shown.map(p => cardC(ui, d, p))}
    </Box>
  )
}

// ---- Wiring -------------------------------------------------------------------

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    await $.command.register({
      name: 'assist-pane-prototype',
      description: 'PROTOTYPE: open the three layouts of the assist pane',
    })
    void $.ui.open({ id: PANE, title: TITLE })

    return next(e)
  })

  on('command.run', { command: 'assist-pane-prototype' }, async $ => {
    await $.ui.open({ id: PANE, title: TITLE })

    return { text: 'The assist pane prototype is open.' }
  })

  on('ui.render', { component: 'Pane', requestId: PANE }, async ($, e) => {
    const ui = $.ui.resolve(e)
    const { Box } = ui
    const v = await read($, view)
    const which = await read($, variant)
    const last = await read($, lastPress)
    const at = await read($, focus)
    const t = await read($, tab)
    const from = await read($, source)
    const open = await read($, opened)
    const d: Do = {
      press: async p => {
        if ('change' in p) await update($, view, current => changed(current, p.id, p.change, p.until))
        await update($, lastPress, () => words(p))
      },
      pick: async k => {
        await update($, variant, () => k)
      },
      step: async (delta, size) => {
        await update($, focus, n => Math.max(0, Math.min(size - 1, Math.min(n, size - 1) + delta)))
      },
      show: async key => {
        await update($, tab, () => key)
        await update($, source, () => 'all')
      },
      filter: async from => {
        await update($, source, () => from)
      },
      toggle: async group => {
        await update($, opened, list => (list.includes(group) ? list.filter(n => n !== group) : [...list, group]))
      },
      reset: async () => {
        await update($, view, () => FIXTURE)
        await update($, focus, () => 0)
        await update($, opened, () => [])
        await update($, tab, () => 'needs')
        await update($, source, () => 'all')
        await update($, lastPress, () => 'reset to the fixture')
      },
    }

    return (
      <Box flexDirection="column" gap={1} paddingX={1}>
        {bar(ui, d, which, last)}
        {which === 'A' && variantA(ui, d, v)}
        {which === 'B' && variantB(ui, d, v, at, open)}
        {which === 'C' && variantC(ui, d, v, t, from)}
      </Box>
    )
  })
}
