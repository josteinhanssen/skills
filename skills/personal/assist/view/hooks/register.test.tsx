import { expect, mock, test } from 'claude-code/testing'
import type { MockClock } from 'claude-code/testing'
import type { On } from 'claude-code'

import type { View } from '../types'
import { VIEW } from './view.fixture'

const ASSISTANT = 'assistant-1'
const OTHER = 'other-1'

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
  clock: MockClock
}

type Setup = {
  session?: string
  doc?: View
  /** agenda.py refuses every change with this reason. */
  refuse?: string
  /** agenda.py isn't beside the view. */
  isMissing?: boolean
}

/** Stands in for the engine: agenda.py answers `view` with the fixture, a change with `{}`, and `add` with id 22. */
function engine(on: On, setup: Setup = {}): Seen {
  const seen: Seen = { runs: [], prompts: [], asUser: [], sent: [], opened: [], clock: mock.clock(on, { now: Date.parse(VIEW.now) }) }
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
    const args = (e as { argv: string[] }).argv.slice(2)
    seen.runs.push(args)
    if (args[0] === 'view') return reply(JSON.stringify(setup.doc ?? VIEW))
    if (setup.refuse) return reply('', 2, `${setup.refuse}\n`)
    return reply(args[0] === 'add' ? '{"id": "22", "merged": false}' : '{}')
  })
  on('prompt.submit', (_, e) => {
    seen.prompts.push(e.text)
    seen.asUser.push(e.origin.kind === 'plugin' ? e.origin.asUser : undefined)
    return { text: e.text }
  })
  on('session.send', (_, e) => {
    seen.sent.push({ to: String(e.to), text: e.text })
    return { isDelivered: true }
  })
  return seen
}

/** The runs that change the agenda, leaving out the reads. */
function changes(seen: Seen): string[][] {
  return seen.runs.filter(args => args[0] !== 'view')
}

test('the pane shows what needs you, the rest of today and every list', async ($, on) => {
  engine(on)
  await $.command.run(command('assist-view'))
  for (const surface of ['terminal', 'desktop'] as const) {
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
    await ui.unmount()
  }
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
  expect(await ui.find({ type: 'Text', text: /Snoozed until today 11:40: Ola: review/ })).toBeDefined()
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

test('the agenda is read every 30 seconds while an assistant holds it', async ($, on) => {
  const held = engine(on)
  await $.command.run(command('assist-view'))
  const reads = () => held.runs.filter(args => args[0] === 'view').length
  const first = reads()
  await held.clock.advance(30_000)
  expect(reads()).toBe(first + 1)
  await held.clock.advance(60_000)
  expect(reads()).toBe(first + 3)
})

test('before any session claims the agenda, it is read every 5 minutes', async ($, on) => {
  const idle = engine(on, { doc: { ...VIEW, assistant: { session: null, up: false, seenAt: null } } })
  await $.command.run(command('assist-view'))
  const reads = () => idle.runs.filter(args => args[0] === 'view').length
  const first = reads()
  await idle.clock.advance(60_000)
  expect(reads()).toBe(first)
  await idle.clock.advance(240_000)
  expect(reads()).toBe(first + 1)
})

test('the pane opens by itself once, in the assistant session only', async ($, on) => {
  const assistant = engine(on)
  await $.session.start({ cwd: '/home/user', surface: 'desktop', isInteractive: true })
  await $.command.run(command('assist-view'))
  await $.session.start({ cwd: '/home/user', surface: 'desktop', isInteractive: true })
  await $.command.run(command('assist-view'))
  // Once by itself, and once for each /assist-view.
  expect(assistant.opened).toEqual(['assist', 'assist', 'assist'])
})

test('another session\'s pane opens only when asked', async ($, on) => {
  const other = engine(on, { session: OTHER })
  await $.session.start({ cwd: '/home/user', surface: 'desktop', isInteractive: true })
  await $.command.run(command('assist-view'))
  expect(other.opened).toEqual(['assist'])
})

test('the band shows the next event and what needs you', async ($, on) => {
  engine(on, { session: OTHER })
  await $.command.run(command('assist-view'))
  for (const surface of ['terminal', 'desktop'] as const) {
    const ui = await $.ui.mount({ ...BAND, surface })
    expect(await ui.find({ type: 'Text', text: / · Design review: report builder 11:00, in 20 min/ })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: ' · 1 overdue' })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: ' · 2 sessions waiting' })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: ' · 1 ask' })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: ' · Linear failing' })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: / down/ })).toBeUndefined()
    await ui.press({ key: 'band-open' })
    await ui.unmount()
  }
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

test('without agenda.py the pane says why and the band stays quiet', async ($, on) => {
  engine(on, { isMissing: true })
  await $.command.run(command('assist-view'))
  const pane = await $.ui.mount({ ...PANE, surface: 'desktop' })
  expect(await pane.find({ type: 'Text', text: 'agenda.py not found beside the assist view' })).toBeDefined()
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
  expect(await ui.find({ type: 'Text', text: '1 overdue · 4 today · 2 sessions waiting · 1 ask · 2 waiting · 3 heads-ups · 2 coming up' })).toBeDefined()
  await ui.unmount()
})

test('/jot adds the item at once, and a time in its words goes to the assistant session', async ($, on) => {
  const seen = engine(on, { session: OTHER })
  await $.command.run(command('assist-view'))
  const timed = await $.command.run(command('jot', 'call Kari tomorrow at 10'))
  expect(timed.text).toBe('Jotted 22: call Kari tomorrow at 10. The assistant sets its time.')
  expect(seen.sent).toHaveLength(1)
  expect(seen.sent[0]?.to).toBe(ASSISTANT)
  expect(seen.sent[0]?.text).toContain('the user jotted item 22 in another session, in their words: "call Kari tomorrow at 10"')

  const note = await $.command.run(command('jot', 'note: the band could count down to the next meeting'))
  expect(note.text).toBe('Jotted 22: the band could count down to the next meeting.')
  await $.command.run(command('jot', 'link: Vendor docs https://vendor.example/docs'))
  await $.command.run(command('jot', 'https://vendor.example/status'))
  await $.command.run(command('jot', 'waiting on: Erik, the test data'))
  expect(changes(seen)).toEqual([
    ['add', 'todo', 'call Kari tomorrow at 10'],
    ['add', 'note', 'the band could count down to the next meeting'],
    ['add', 'link', 'Vendor docs', '--url', 'https://vendor.example/docs'],
    ['add', 'link', 'vendor.example/status', '--url', 'https://vendor.example/status'],
    ['add', 'waiting', 'Erik, the test data'],
  ])
  // Only the first named a time.
  expect(seen.sent).toHaveLength(1)
  expect(seen.prompts).toEqual([])
})

test('/jot in the assistant session asks it in the user\'s words', async ($, on) => {
  const seen = engine(on)
  await $.command.run(command('assist-view'))
  await $.command.run(command('jot', 'call Kari at 14'))
  await seen.clock.settle()
  expect(seen.prompts).toEqual(['I jotted item 22, "call Kari at 14". Set its time from my words.'])
  expect(seen.asUser).toEqual([true])
  expect(seen.sent).toEqual([])
})

test('/jot keeps long words as text, says when the assistant is down, and explains itself when empty', async ($, on) => {
  const down = { ...VIEW, assistant: { ...VIEW.assistant, up: false } }
  const seen = engine(on, { session: OTHER, doc: down })
  await $.command.run(command('assist-view'))
  const late = await $.command.run(command('jot', 'call Kari at 14'))
  expect(late.text).toContain('The assistant is down, so tell it the time when it\'s back.')
  expect(seen.sent).toEqual([])

  const words = `note: ${'a long thought about the band and what it should show '.repeat(4).trim()}`
  await $.command.run(command('jot', words))
  const [, kind, title, flag, text] = changes(seen)[1] ?? []
  expect([kind, flag, text]).toEqual(['note', '--text', words.slice('note: '.length)])
  expect(title?.endsWith('…')).toBe(true)
  expect((title ?? '').length).toBeLessThan(121)

  const empty = await $.command.run(command('jot', '   '))
  expect(empty.text).toContain('Usage: /jot')
})
