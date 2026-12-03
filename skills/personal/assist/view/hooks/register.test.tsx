import { expect, mock, test } from 'claude-code/testing'
import type { MockClock } from 'claude-code/testing'
import type { On } from 'claude-code'

import type { View } from '../types'
import { VIEW } from './view.fixture'

const ASSISTANT = 'assistant-1'
const OTHER = 'other-1'
/** The wake prompt, with agenda.py's path written out as the assistant's own wake jobs have it. */
const WAKE = /^assist wake: run python3 \/\S+\/scripts\/agenda\.py tick and act on what it prints \(the assist skill's reference\/assistant\.md, Heartbeat\)\.$/

const PANE = {
  plugin: 'assist-view',
  component: 'Pane',
  requestId: 'assist',
  props: {
    title: 'Assist',
    isFocused: false,
    bodyColumns: 70,
    placement: 'dock',
    scroll: { offset: 0, bodyRows: 120 },
    view: {},
  },
} as const

const BAND = {
  plugin: 'assist-view',
  component: 'AbovePrompt',
  props: {
    hasSurvey: false,
    isCollapsed: false,
    isWorking: false,
    maxRows: 10,
    bodyColumns: 160,
    scroll: { offset: 0, bodyRows: 10 },
    view: {},
  },
} as const

const START = { cwd: '/home/user', surface: 'desktop', isInteractive: true } as const

function command(name: string, args = '') {
  return {
    command: name,
    args,
    origin: { kind: 'composer' },
    presentation: { isFullscreen: false, columns: 120 },
  } as const
}

type Seen = {
  /** agenda.py's arguments, one entry per run. */
  runs: string[][]
  prompts: string[]
  asUser: (true | undefined)[]
  sent: { to: string; text: string }[]
  opened: string[]
  /** The connector calls the card's Context made. */
  mcp: { server: string; tool: string; args: Record<string, unknown> }[]
  clock: MockClock
}

/** How agenda.py and the engine answer. A test may change it between steps. */
type Setup = {
  session?: string
  doc?: View
  /** agenda.py refuses every change with this reason. */
  refuse?: string
  /** A run of this agenda.py command rejects, as one still running at its timeout does. */
  hangs?: string
  /** agenda.py's `view` fails. */
  isUnreadable?: boolean
  /** agenda.py isn't beside the view. */
  isMissing?: boolean
  /** The assistant session doesn't take a message. */
  isDeaf?: boolean
  /** What each connector tool answers, by its name; a tool not here answers an error, as a connector not here does. */
  mcp?: Record<string, string>
  /** The connectors aren't dialed yet, as just after a session starts: a call fails until one connects. */
  isCold?: boolean
}

/** Stands in for the engine: agenda.py answers `view` with the fixture, a change with `{}`, and `add` with id 22. */
function engine(on: On, setup: Setup = {}): Seen {
  const seen: Seen = {
    runs: [],
    prompts: [],
    asUser: [],
    sent: [],
    opened: [],
    mcp: [],
    clock: mock.clock(on, { now: Date.parse(VIEW.now) }),
  }
  const reply = (stdout: string, exitCode = 0, stderr = '') => ({
    value: { exitCode, stdout, stderr, isStdoutTruncated: false, isStderrTruncated: false },
  })
  on('command.register', (_, e) => ({ value: { command: String((e as { name?: string }).name) } }))
  on('ui.open', (_, e) => {
    seen.opened.push(String((e as { id?: string }).id))
    return { value: { isPlaced: true } }
  })
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('session.id', () => ({ value: setup.session ?? ASSISTANT }))
  on('fs.exists', (_, e) => ({
    value: !setup.isMissing && String((e as { path?: string }).path).endsWith('scripts/agenda.py'),
  }))
  on('process.run', (_, e) => {
    const argv = (e as { argv: string[] }).argv
    if (argv[1] === '--version') return reply('Python 3.12.0\n')
    const args = argv.slice(2)
    seen.runs.push(args)
    if (args[0] === setup.hangs) throw new Error('still running at its timeout of 20000 ms')
    if (args[0] === 'view') {
      return setup.isUnreadable
        ? reply('', 2, 'agenda: the agenda can\'t be read\n')
        : reply(JSON.stringify(setup.doc ?? VIEW))
    }
    if (setup.refuse) return reply('', 2, `${setup.refuse}\n`)
    return reply(args[0] === 'add' ? '{"id": "22", "merged": false}' : '{}')
  })
  on('prompt.submit', (_, e) => {
    seen.prompts.push(e.text)
    seen.asUser.push(e.origin.kind === 'plugin' ? e.origin.asUser : undefined)
    return { text: e.text }
  })
  let isCold = setup.isCold
  on('mcp.connect', (_, e) => {
    isCold = false
    return { value: { isConnected: true, server: e.server } }
  })
  on('mcp.call', (_, e) => {
    if (isCold) throw new Error(`no connected MCP tool "${e.tool}" on a server named "${e.server}"`)
    seen.mcp.push({ server: e.server, tool: e.tool, args: e.args })
    const answer = setup.mcp?.[e.tool]
    return { value: { content: [{ type: 'text', text: answer ?? `${e.server} is not connected` }], isError: answer === undefined } }
  })
  on('session.send', (_, e) => {
    seen.sent.push({ to: String(e.to), text: e.text })
    return setup.isDeaf ? { isDelivered: false, reason: 'nobody by that name' } : { isDelivered: true }
  })
  return seen
}

/** The runs that change the agenda, leaving out the reads. */
function changes(seen: Seen): string[][] {
  return seen.runs.filter(args => args[0] !== 'view')
}

function reads(seen: Seen): number {
  return seen.runs.filter(args => args[0] === 'view').length
}

// --- the pane ----------------------------------------------------------------------------------------------------------

test('the pane shows what needs you, the rest of today and every list', async ($, on) => {
  engine(on)
  await $.command.run(command('assist-view'))
  for (const surface of ['terminal', 'desktop', 'mobile'] as const) {
    const ui = await $.ui.mount({ ...PANE, surface })
    expect(await ui.find({ type: 'Text', text: 'Renew the TLS certificate for staging' })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: /Overdue · You · was due yesterday/ })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: /1 of 6/ })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: /Design review: report builder 11:00, in 20 min/ })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: /Linear failing: rate limited/ })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: 'REST OF TODAY' })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: 'Reminder: 1:1 with Ola' })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: 'WAITING ON · 2' })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: 'SNOOZED · 1' })).toBeDefined()
    // Today's timed events are in the rest of today, not in the Today list.
    expect(await ui.find({ type: 'Text', text: 'TODAY · 2' })).toBeDefined()
    const keys = /Keys: d done · s snooze 1 h · t snooze tomorrow · x dismiss · n p next, previous/
    expect(await ui.find({ type: 'Text', text: keys })).toBeDefined()
    await ui.unmount()
  }
})

test('a row\'s buttons show on hover where there is a pointer; elsewhere its › brings it into the card', async ($, on) => {
  const seen = engine(on)
  await $.command.run(command('assist-view'))
  for (const surface of ['terminal', 'mobile'] as const) {
    const ui = await $.ui.mount({ ...PANE, surface })
    expect(await ui.find({ key: 'row-done-12' })).toBeUndefined()
    await ui.press({ key: 'show-12' })
    expect(await ui.find({ type: 'Text', text: 'OPS-142: live test orders for Contoso' })).toBeDefined()
    await ui.press({ key: 'card-done' })
    await ui.unmount()
    await seen.clock.advance(2_000)
  }
  expect(changes(seen)).toEqual([['done', '12'], ['done', '12']])
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  expect(await ui.find({ key: 'row-done-12' })).toBeDefined()
  await ui.unmount()
})

// --- context and sources --------------------------------------------------------------------------------------------

const ISSUE = JSON.stringify({
  id: 'OPS-142',
  status: 'In Progress',
  assignee: 'Kari Nordmann',
  description: 'Orders from <issue id="u1" label="OPS-140" href="https://linear.example/OPS-140" /> fail in test.',
})
const COMMENTS = JSON.stringify({
  comments: [
    { body: 'Ready for you to try.', createdAt: '2026-12-02T09:10:00.000Z', author: { name: 'Ola Hansen' } },
    { body: 'Moved to test.', createdAt: '2026-12-02T08:30:00.000Z', author: { name: 'Kari Nordmann' } },
  ],
})

test('Context reads the Linear issue into the card, with no agenda change or model turn, and hides again', async ($, on) => {
  const seen = engine(on, { mcp: { get_issue: ISSUE, list_comments: COMMENTS } })
  await $.command.run(command('assist-view'))
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await ui.press({ key: 'show-12' })
  await ui.press({ key: 'card-context' })
  expect(seen.mcp.map(call => [call.server, call.tool, call.args.id ?? call.args.issueId])).toEqual([
    ['claude.ai Linear', 'get_issue', 'OPS-142'],
    ['claude.ai Linear', 'list_comments', 'OPS-142'],
  ])
  const shown = await ui.find({ type: 'Markdown' })
  const text = String((shown?.props as { text?: string } | undefined)?.text)
  expect(text).toContain('**In Progress** · assigned to Kari Nordmann')
  expect(text).toContain('Orders from [OPS-140](https://linear.example/OPS-140) fail in test.')
  expect(text.indexOf('Moved to test.')).toBeLessThan(text.indexOf('Ready for you to try.'))
  expect(text).toContain('> **Ola Hansen**, 10:10: Ready for you to try.')
  expect(await ui.find({ type: 'Text', text: /From Linear, read 10:40/ })).toBeDefined()
  expect(changes(seen)).toEqual([])
  expect(seen.prompts).toEqual([])

  await ui.press({ key: 'card-context' })
  expect(await ui.find({ type: 'Markdown' })).toBeUndefined()
  expect(seen.mcp).toHaveLength(2)
  await ui.unmount()
})

test('Context reads a Slack thread, its people by name', async ($, on) => {
  const thread = 'THREAD: [Kari <kari@example.com>]\n> <@U1|Ola> can the allowlist go in today?\n\nNo thread messsages\n'
  const seen = engine(on, { mcp: { slack_read_thread: JSON.stringify({ messages: thread }) } })
  await $.command.run(command('assist-view'))
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await ui.press({ key: 'show-11' })
  await ui.press({ key: 'card-context' })
  expect(seen.mcp.map(call => [call.server, call.args.channel_id, call.args.message_ts])).toEqual([
    ['claude.ai Slack', 'C01', '1.1'],
  ])
  const shown = await ui.find({ type: 'Markdown' })
  expect((shown?.props as { text?: string } | undefined)?.text).toBe('**Kari**\n> @Ola can the allowlist go in today?')
  await ui.unmount()
})

test('Context connects a connector the session hasn\'t dialed yet', async ($, on) => {
  const seen = engine(on, { isCold: true, mcp: { get_issue: ISSUE, list_comments: COMMENTS } })
  await $.command.run(command('assist-view'))
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await ui.press({ key: 'show-12' })
  await ui.press({ key: 'card-context' })
  expect(seen.mcp.map(call => call.tool)).toEqual(['get_issue', 'list_comments'])
  expect(await ui.find({ type: 'Markdown' })).toBeDefined()
  await ui.unmount()
})

test('Context says why when the connector can\'t be read here, and isn\'t offered without a source to read', async ($, on) => {
  engine(on)
  await $.command.run(command('assist-view'))
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  expect(await ui.find({ key: 'card-context' })).toBeUndefined()
  await ui.press({ key: 'show-12' })
  await ui.press({ key: 'card-context' })
  expect(await ui.find({ type: 'Text', text: 'Linear couldn\'t be read here: claude.ai Linear is not connected' })).toBeDefined()
  await ui.unmount()
})

test('a row\'s source opens the item there', async ($, on) => {
  engine(on)
  await $.command.run(command('assist-view'))
  const ui = await $.ui.mount({ ...PANE, surface: 'mobile' })
  const linear = await ui.find({ key: 'row-12' })
  expect(JSON.stringify(linear?.children)).toContain('{"type":"Link","props":{"href":"https://linear.example/OPS-142","label":"Linear"}')
  const session = await ui.find({ key: 'row-14' })
  expect(JSON.stringify(session?.children)).not.toContain('"Link"')
  await ui.unmount()
})

test('a press runs agenda.py, says what it did, and can be undone', async ($, on) => {
  const seen = engine(on)
  await $.command.run(command('assist-view'))
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await ui.press({ key: 'card-done' })
  expect(changes(seen)).toEqual([['done', '1']])
  expect(await ui.find({ type: 'Text', text: 'Done: Renew the TLS certificate for staging' })).toBeDefined()
  await ui.press({ key: 'undo' })
  expect(changes(seen)).toEqual([['done', '1'], ['reopen', '1']])
  expect(await ui.find({ type: 'Text', text: 'Undone.' })).toBeDefined()
  expect(await ui.find({ key: 'undo' })).toBeUndefined()

  await ui.press({ key: 'row-dismiss-17' })
  await ui.press({ key: 'row-delete-4' })
  await ui.press({ key: 'row-wake-2' })
  expect(changes(seen).slice(2)).toEqual([['dismiss', '17'], ['delete', '4'], ['snooze', '2', 'none']])
  await ui.unmount()
})

test('a double press changes the agenda once, and the same press two seconds on runs again', async ($, on) => {
  const seen = engine(on)
  await $.command.run(command('assist-view'))
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await Promise.all([ui.press({ key: 'card-done' }), ui.press({ key: 'card-done' })])
  await ui.press({ key: 'card-done' })
  expect(changes(seen)).toEqual([['done', '1']])
  await seen.clock.advance(2_000)
  await ui.press({ key: 'card-done' })
  expect(changes(seen)).toEqual([['done', '1'], ['done', '1']])
  await ui.unmount()
})

test('a snooze sends the item an hour on, to 13:00, to tomorrow morning or to Monday', async ($, on) => {
  const seen = engine(on)
  await $.command.run(command('assist-view'))
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  for (const key of ['hour', 'afternoon', 'tomorrow', 'monday']) {
    await ui.press({ key: `card-snooze-${key}` })
  }
  await ui.press({ key: 'row-snooze-6' })
  expect(changes(seen)).toEqual([
    ['snooze', '1', '2026-12-02T11:40'],
    ['snooze', '1', '2026-12-02T13:00'],
    ['snooze', '1', '2026-12-03T08:00'],
    ['snooze', '1', '2026-12-07T08:00'],
    ['snooze', '6', '2026-12-02T11:40'],
  ])
  expect(await ui.find({ type: 'Text', text: 'Snoozed until 11:40: Ola: review of the allowlist PR' })).toBeDefined()
  await ui.unmount()
})

test('a refusal says why and offers no undo', async ($, on) => {
  engine(on, { refuse: 'item 1 is done; reopen it first' })
  await $.command.run(command('assist-view'))
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await ui.press({ key: 'card-done' })
  expect(await ui.find({ type: 'Text', text: 'item 1 is done; reopen it first' })).toBeDefined()
  expect(await ui.find({ key: 'undo' })).toBeUndefined()
  await ui.unmount()
})

test('a change still running at its timeout is reported, never run again', async ($, on) => {
  const seen = engine(on, { hangs: 'done' })
  await $.command.run(command('assist-view'))
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await ui.press({ key: 'card-done' })
  expect(changes(seen)).toEqual([['done', '1']])
  expect(await ui.find({ type: 'Text', text: /^Done: / })).toBeUndefined()
  expect(await ui.find({ key: 'undo' })).toBeUndefined()
  await ui.unmount()
})

test('stepping goes through what needs you and wraps around; a row shows its item in the card', async ($, on) => {
  engine(on)
  await $.command.run(command('assist-view'))
  const ui = await $.ui.mount({ ...PANE, surface: 'terminal' })
  await ui.press({ key: 'previous' })
  expect(await ui.find({ type: 'Text', text: 'Answer Nina on when the import can be tested' })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /6 of 6/ })).toBeDefined()
  await ui.press({ key: 'next' })
  expect(await ui.find({ type: 'Text', text: /1 of 6/ })).toBeDefined()

  // A waiting-on is not among what needs you, so the count shows no place for it.
  await ui.press({ key: 'show-6' })
  expect(await ui.find({ type: 'Text', text: /Waiting on · You · due Fri/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /– of 6/ })).toBeDefined()
  await ui.press({ key: 'next' })
  expect(await ui.find({ type: 'Text', text: /1 of 6/ })).toBeDefined()
  await ui.unmount()
})

test('a draft goes to the assistant as the user\'s words, and only from the assistant session', async ($, on) => {
  const seen = engine(on)
  await $.command.run(command('assist-view'))
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await ui.press({ key: 'show-11' })
  await ui.press({ key: 'card-draft' })
  await ui.press({ key: 'show-6' })
  await ui.press({ key: 'card-nudge' })
  expect(seen.prompts).toEqual([
    'Draft a reply for item 11, "Reply to Kari about the vendor allowlist".',
    'Draft a nudge for item 6, "Ola: review of the allowlist PR".',
  ])
  expect(seen.asUser).toEqual([true, true])
  expect(changes(seen)).toEqual([])
  await ui.unmount()
})

test('another session\'s pane offers no drafts', async ($, on) => {
  engine(on, { session: OTHER })
  await $.command.run(command('assist-view'))
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await ui.press({ key: 'show-11' })
  expect(await ui.find({ key: 'card-done' })).toBeDefined()
  expect(await ui.find({ key: 'card-draft' })).toBeUndefined()
  await ui.unmount()
})

/** The fixture with its snoozed item holding a reminder still to give. */
const REMINDING: View = { ...VIEW, snoozed: [{ ...VIEW.snoozed[0]!, remind: '2026-12-02T10:30:00+01:00' }] }

test('waking an item with a reminder still to give wakes the assistant session', async ($, on) => {
  const here = engine(on, { doc: REMINDING })
  await $.command.run(command('assist-view'))
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await ui.press({ key: 'row-wake-2' })
  await here.clock.settle()
  expect(here.prompts).toHaveLength(1)
  expect(here.prompts[0]).toMatch(WAKE)
  expect(here.asUser).toEqual([undefined])
  await ui.unmount()
})

test('from another session, the wake goes to the assistant as a message', async ($, on) => {
  const other = engine(on, { session: OTHER, doc: REMINDING })
  await $.command.run(command('assist-view'))
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await ui.press({ key: 'row-wake-2' })
  // Undoing a close can leave a reminder to give too; this item has none.
  await ui.press({ key: 'card-done' })
  await ui.press({ key: 'undo' })
  expect(other.sent.map(s => s.to)).toEqual([ASSISTANT])
  expect(other.sent[0]?.text).toMatch(WAKE)
  await ui.unmount()
})

test('a snooze or a dismiss wakes nobody', async ($, on) => {
  const seen = engine(on, { doc: REMINDING })
  await $.command.run(command('assist-view'))
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await ui.press({ key: 'card-snooze-hour' })
  await ui.press({ key: 'row-dismiss-17' })
  await seen.clock.settle()
  expect(seen.prompts).toEqual([])
  await ui.unmount()
})

test('waking an item whose reminder already went out wakes nobody', async ($, on) => {
  const reminded = { ...REMINDING.snoozed[0]!, remindedAt: '2026-12-02T10:30:04+01:00' }
  const seen = engine(on, { session: OTHER, doc: { ...REMINDING, snoozed: [reminded] } })
  await $.command.run(command('assist-view'))
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await ui.press({ key: 'row-wake-2' })
  await seen.clock.settle()
  expect(changes(seen)).toEqual([['snooze', '2', 'none']])
  expect(seen.sent).toEqual([])
  await ui.unmount()
})

test('a double press on a draft asks once', async ($, on) => {
  const seen = engine(on)
  await $.command.run(command('assist-view'))
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await ui.press({ key: 'show-11' })
  await ui.press({ key: 'card-draft' })
  await ui.press({ key: 'card-draft' })
  expect(seen.prompts).toHaveLength(1)
  await ui.unmount()
})

test('the pane opens by itself once, in the assistant session only', async ($, on) => {
  const assistant = engine(on)
  await $.session.start(START)
  await $.command.run(command('assist-view'))
  await $.session.start(START)
  await $.command.run(command('assist-view'))
  // Once by itself, and once for each /assist-view.
  expect(assistant.opened).toEqual(['assist', 'assist', 'assist'])
})

test('another session\'s pane opens only when asked', async ($, on) => {
  const other = engine(on, { session: OTHER })
  await $.session.start(START)
  await $.command.run(command('assist-view'))
  expect(other.opened).toEqual(['assist'])
})

test('the agenda is read every 30 seconds while an assistant holds it', async ($, on) => {
  const held = engine(on)
  await $.command.run(command('assist-view'))
  const first = reads(held)
  await held.clock.advance(30_000)
  expect(reads(held)).toBe(first + 1)
  await held.clock.advance(60_000)
  expect(reads(held)).toBe(first + 3)
})

test('before any session claims the agenda, it is read every 5 minutes', async ($, on) => {
  const idle = engine(on, { doc: { ...VIEW, assistant: { session: null, up: false, seenAt: null } } })
  await $.command.run(command('assist-view'))
  const first = reads(idle)
  await idle.clock.advance(60_000)
  expect(reads(idle)).toBe(first)
  await idle.clock.advance(240_000)
  expect(reads(idle)).toBe(first + 1)
})

test('when a read fails, the pane and the band say so instead of showing what may be out of date', async ($, on) => {
  const setup: Setup = {}
  const seen = engine(on, setup)
  await $.command.run(command('assist-view'))
  setup.isUnreadable = true
  await seen.clock.advance(30_000)
  const pane = await $.ui.mount({ ...PANE, surface: 'desktop' })
  expect(await pane.find({ type: 'Text', text: /The agenda can't be read: agenda: the agenda can't be read/ })).toBeDefined()
  expect(await pane.find({ type: 'Text', text: 'Last read 10:40.' })).toBeDefined()
  expect(await pane.find({ key: 'card-done' })).toBeUndefined()
  await pane.unmount()
  const band = await $.ui.mount({ ...BAND, surface: 'desktop' })
  expect(await band.find({ type: 'Text', text: ' · the agenda can\'t be read' })).toBeDefined()
  expect(await band.find({ type: 'Text', text: /in 20 min/ })).toBeUndefined()
  await band.unmount()

  setup.isUnreadable = false
  await seen.clock.advance(30_000)
  const again = await $.ui.mount({ ...BAND, surface: 'desktop' })
  expect(await again.find({ type: 'Text', text: / · Design review: report builder 11:00, in 20 min/ })).toBeDefined()
  await again.unmount()
})

test('without agenda.py the pane says why and the band stays quiet', async ($, on) => {
  engine(on, { isMissing: true })
  await $.command.run(command('assist-view'))
  const pane = await $.ui.mount({ ...PANE, surface: 'desktop' })
  expect(await pane.find({ type: 'Text', text: /agenda.py not found beside the assist view/ })).toBeDefined()
  await pane.unmount()
  const band = await $.ui.mount({ ...BAND, surface: 'desktop' })
  expect(await band.find({ type: 'Text', text: /Assist/ })).toBeUndefined()
  await band.unmount()
})

test('the widget is a glance', async ($, on) => {
  engine(on)
  await $.command.run(command('assist-view'))
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop', props: { ...PANE.props, placement: 'widget' } })
  expect(await ui.find({ type: 'Text', text: 'Renew the TLS certificate for staging' })).toBeDefined()
  const counts = '1 overdue · 4 today · 2 sessions waiting · 1 ask · 2 waiting · 3 heads-ups · 2 coming up'
  expect(await ui.find({ type: 'Text', text: counts })).toBeDefined()
  await ui.unmount()
})

// --- the band ----------------------------------------------------------------------------------------------------------

test('the band shows the next event and what needs you', async ($, on) => {
  const seen = engine(on, { session: OTHER })
  await $.command.run(command('assist-view'))
  for (const surface of ['terminal', 'desktop'] as const) {
    const ui = await $.ui.mount({ ...BAND, surface })
    expect(await ui.find({ type: 'Text', text: / · Design review: report builder 11:00, in 20 min/ })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: ' · 1 overdue' })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: ' · 2 sessions waiting' })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: ' · 1 ask' })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: ' · 4 today' })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: ' · Linear failing' })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: / down/ })).toBeUndefined()
    await ui.press({ key: 'band-open' })
    await ui.unmount()
  }
  expect(seen.opened).toEqual(['assist', 'assist', 'assist'])
})

test('the band says when the assistant is down', async ($, on) => {
  engine(on, { doc: { ...VIEW, assistant: { ...VIEW.assistant, up: false } } })
  await $.command.run(command('assist-view'))
  const ui = await $.ui.mount({ ...BAND, surface: 'desktop' })
  expect(await ui.find({ type: 'Text', text: ' down, last beat 10:34' })).toBeDefined()
  await ui.unmount()
})

test('the band is quiet before any session has claimed the agenda', async ($, on) => {
  engine(on, { doc: { ...VIEW, assistant: { session: null, up: false, seenAt: null } } })
  await $.command.run(command('assist-view'))
  const ui = await $.ui.mount({ ...BAND, surface: 'desktop' })
  expect(await ui.find({ type: 'Text', text: /Assist/ })).toBeUndefined()
  await ui.unmount()
})

// --- /jot --------------------------------------------------------------------------------------------------------------

test('/jot adds the item at once, and wakes the assistant to read a to-do or waiting-on for a time', async ($, on) => {
  const seen = engine(on, { session: OTHER })
  await $.command.run(command('assist-view'))
  const timed = await $.command.run(command('jot', 'call Kari   tomorrow at 10'))
  expect(timed.text).toBe('Jotted 22: call Kari tomorrow at 10. The assistant reads it for a time now.')
  const note = await $.command.run(command('jot', 'note: the band could count down to the next meeting'))
  expect(note.text).toBe('Jotted 22: the band could count down to the next meeting.')
  await $.command.run(command('jot', 'link: Vendor docs https://vendor.example/docs'))
  await $.command.run(command('jot', 'https://vendor.example/status'))
  await $.command.run(command('jot', 'waiting on: Erik, the test data'))
  await $.command.run(command('jot', 'heads-up: the freeze moved to Monday'))
  expect(changes(seen)).toEqual([
    ['add', 'todo', 'call Kari tomorrow at 10', '--jotted'],
    ['add', 'note', 'the band could count down to the next meeting'],
    ['add', 'link', 'Vendor docs', '--url', 'https://vendor.example/docs'],
    ['add', 'link', 'vendor.example/status', '--url', 'https://vendor.example/status'],
    ['add', 'waiting', 'Erik, the test data', '--jotted'],
    ['add', 'heads-up', 'the freeze moved to Monday'],
  ])
  expect(seen.sent.map(s => s.to)).toEqual([ASSISTANT, ASSISTANT])
  for (const message of seen.sent) {
    expect(message.text).toMatch(WAKE)
  }
  expect(seen.prompts).toEqual([])
})

test('/jot in the assistant session wakes it in this session', async ($, on) => {
  const seen = engine(on)
  await $.command.run(command('assist-view'))
  const jotted = await $.command.run(command('jot', 'call Kari at 14'))
  expect(jotted.text).toBe('Jotted 22: call Kari at 14. The assistant reads it for a time now.')
  await seen.clock.settle()
  expect(seen.prompts).toHaveLength(1)
  expect(seen.prompts[0]).toMatch(WAKE)
  expect(seen.asUser).toEqual([undefined])
  expect(seen.sent).toEqual([])
})

test('/jot leaves the jot for the next beat when no assistant runs or takes the wake', async ($, on) => {
  const down = engine(on, { session: OTHER, doc: { ...VIEW, assistant: { ...VIEW.assistant, up: false } } })
  await $.command.run(command('assist-view'))
  const late = await $.command.run(command('jot', 'call Kari at 14'))
  expect(late.text).toBe('Jotted 22: call Kari at 14. The assistant reads it for a time at its next beat.')
  expect(down.sent).toEqual([])
  expect(changes(down)).toEqual([['add', 'todo', 'call Kari at 14', '--jotted']])
})

test('/jot says when the assistant didn\'t take the wake', async ($, on) => {
  const deaf = engine(on, { session: OTHER, isDeaf: true })
  await $.command.run(command('assist-view'))
  const late = await $.command.run(command('jot', 'call Kari at 14'))
  expect(late.text).toContain('at its next beat')
  expect(deaf.sent).toHaveLength(1)
})

test('/jot keeps long words as text and explains itself when it makes nothing', async ($, on) => {
  const seen = engine(on, { session: OTHER })
  await $.command.run(command('assist-view'))
  const words = `note: ${'a long thought about the band and what it should show '.repeat(4).trim()}`
  await $.command.run(command('jot', words))
  const [, kind, title, flag, text] = changes(seen)[0] ?? []
  expect([kind, flag, text]).toEqual(['note', '--text', words.slice('note: '.length)])
  expect(title?.endsWith('…')).toBe(true)
  expect((title ?? '').length).toBeLessThan(121)

  const empty = await $.command.run(command('jot', '   '))
  expect(empty.text).toContain('Usage: /jot')
  const noUrl = await $.command.run(command('jot', 'link: no address here'))
  expect(noUrl.text).toContain('Usage: /jot')
})

test('/jot says why agenda.py refused it', async ($, on) => {
  engine(on, { session: OTHER, refuse: 'agenda: the title is empty' })
  await $.command.run(command('assist-view'))
  const refused = await $.command.run(command('jot', 'call Kari'))
  expect(refused.text).toBe('Not jotted: agenda: the title is empty')
})
