import { expect, test } from 'claude-code/testing'
import type { On } from 'claude-code'

import { DOC } from './view.fixture'

const PANE = {
  plugin: 'pursue-view',
  component: 'Pane',
  requestId: 'pursue-goal',
  props: {
    title: 'Goal',
    isFocused: false,
    bodyColumns: 60,
    placement: 'dock',
    scroll: { offset: 0, bodyRows: 80 },
    view: {},
  },
} as const

const OPEN = {
  command: 'pursue-view',
  args: '',
  origin: { kind: 'composer' },
  presentation: { isFullscreen: false, columns: 120 },
} as const

/** `asUser` holds, for each prompt, whether it went in as the person's own words. */
type Seen = { prompts: string[]; asUser: (true | undefined)[]; opened: string[] }

/** Stands in for the engine: a workspace with goals, and goal.py answering with `doc`. */
function engine(on: On, doc: unknown, hasGoals = true): Seen {
  const seen: Seen = { prompts: [], asUser: [], opened: [] }
  on('command.register', () => ({ value: { command: 'pursue-view' } }))
  on('ui.open', (_, e) => {
    seen.opened.push(String((e as { id?: string }).id))
    return { value: { isPlaced: true } }
  })
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('session.root', () => ({ value: '/ws' }))
  on('session.id', () => ({ value: 'session-1' }))
  on('fs.exists', (_, e) => ({ value: hasGoals || !String((e as { path?: string }).path).endsWith('.deliver/goals') }))
  on('process.run', () => ({
    value: { exitCode: 0, stdout: JSON.stringify(doc), stderr: '', isStdoutTruncated: false, isStderrTruncated: false },
  }))
  on('prompt.submit', (_, e) => {
    seen.prompts.push(e.text)
    seen.asUser.push(e.origin.kind === 'plugin' ? e.origin.asUser : undefined)
    return { text: e.text }
  })
  return seen
}

test('the pane shows the goal and answers a question in the user\'s name', async ($, on) => {
  const seen = engine(on, DOC)
  await $.session.start({ cwd: '/ws', surface: 'desktop', isInteractive: true })
  await $.command.run(OPEN)
  expect(seen.opened).toContain('pursue-goal')

  for (const surface of ['terminal', 'desktop'] as const) {
    const ui = await $.ui.mount({ ...PANE, surface })
    expect(await ui.find({ type: 'Text', text: /Needs you · 2/ })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: /Q1 · Rejected guestbook entries/ })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: /ready to merge/ })).toBeDefined()
    await ui.unmount()
  }

  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await ui.press({ key: 'answer-Q1-0' })
  expect(seen.prompts).toEqual([
    'Answer to open question Q1 ("Rejected guestbook entries: hide or delete?"), from the goal view: Hide, restorable for 30 days.',
  ])
  expect(await ui.find({ type: 'Text', text: /Sent: Hide, restorable for 30 days/ })).toBeDefined()
  expect(await ui.find({ key: 'answer-Q1-1' })).toBeUndefined()

  // The second question, and its recommended option, which isn't the first.
  await ui.press({ key: 'next' })
  expect(await ui.find({ type: 'Text', text: /Q2 · Promote main to test/ })).toBeDefined()
  await ui.press({ key: 'answer-Q2-1' })
  expect(seen.prompts[1]).toContain('Q2')
  expect(seen.prompts[1]).toContain('Promote tonight')
  // Both go in as the user's words, not framed as the plugin's message.
  expect(seen.asUser).toEqual([true, true])
  await ui.unmount()
})

test('talking a question through asks in the user\'s name', async ($, on) => {
  const seen = engine(on, DOC)
  await $.command.run(OPEN)
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await ui.press({ key: 'discuss-Q1' })
  expect(seen.prompts).toEqual([
    'Let\'s go through open question Q1 ("Rejected guestbook entries: hide or delete?") together.',
  ])
  expect(seen.asUser).toEqual([true])
  expect(await ui.find({ type: 'Text', text: /Sent: talk it through/ })).toBeDefined()
  await ui.unmount()
})

test('the widget is a glance', async ($, on) => {
  engine(on, DOC)
  await $.command.run(OPEN)
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop', props: { ...PANE.props, placement: 'widget' } })
  expect(await ui.find({ type: 'Text', text: /2 questions: Rejected guestbook entries/ })).toBeDefined()
  await ui.unmount()
})

test('a project without goals reads nothing and says so', async ($, on) => {
  engine(on, DOC, false)
  await $.command.run(OPEN)
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  expect(await ui.find({ type: 'Text', text: /No goals in this project yet/ })).toBeDefined()
  await ui.unmount()
})
