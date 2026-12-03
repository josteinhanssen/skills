// The assist view: a pane beside the assistant session that shows the agenda and takes presses, a band above the
// prompt in every session, and /jot, which adds an item from any session. It reads `agenda.py view` every 30 seconds
// while an assistant holds the agenda, and after each press and each agenda.py call of the assistant session.
//
// Done, dismiss, delete, snooze, wake and undo run agenda.py, with no model turn. A draft goes to the assistant session
// as the user's words. A press never sets a reminder: a jotted to-do or waiting-on is marked for the assistant's next
// beat to read for a time, and the view wakes the assistant so that beat comes now. It wakes it too when waking an item
// or undoing a close leaves a reminder to give. The card's Context reads the item's source through this session's
// connectors and draws it in the pane only. While the pane is drawn, the Linear issues assigned to the user and in
// progress are read through the connector every five minutes, for its current work.

import { atom, read, update } from 'claude-code'
import type { CommandRunResult, EngineInterface, McpToolResult, Register } from 'claude-code'

import type { Issues, Item, ItemContext, Outcome, View } from '../types'
import {
  type AgendaArgs,
  type Change,
  countsLine,
  everything,
  holdsAgenda,
  mayOweReminder,
  sourceLabel,
  todayOf,
} from './agenda'
import { type Call, CONNECTORS, contextText, readingOf } from './context'
import { type Presses, drawBand, drawPane, drawUnread, drawWidget } from './draw'
import { jotArgs, mayHoldTime, readJot } from './jot'

const PANE = 'assist'
const TITLE = 'Assist'
const POLL_MS = 30_000
/** Before any session has claimed the agenda there is little to show, so it is read less often. */
const IDLE_POLL_MS = 300_000
const REASON_CHARS = 300
/** How long a connector has to answer the card's Context. */
const CONTEXT_MS = 20_000
/** How long a press is remembered, so a double click runs it once. */
const PRESS_SETTLE_MS = 2_000
/** How long the line that says what a press did stays. */
const OUTCOME_MS = 60_000
/** How often the Linear issues in progress are read, and how recently the pane must have drawn for them to be. */
const ISSUES_MS = 300_000
const DRAWN_MS = 120_000
const ISSUES_SHOWN = 10

const view = atom({ plugin: 'assist-view', key: 'view' } as const, null, { shape: 'view-1' })
const error = atom({ plugin: 'assist-view', key: 'error' } as const, null)
const shown = atom({ plugin: 'assist-view', key: 'shown' } as const, null)
const outcome = atom({ plugin: 'assist-view', key: 'outcome' } as const, null, { shape: 'outcome-1' })
const openedFor = atom({ plugin: 'assist-view', key: 'openedFor' } as const, null)
const context = atom({ plugin: 'assist-view', key: 'context' } as const, null, { shape: 'context-1' })
const day = atom({ plugin: 'assist-view', key: 'day' } as const, null)
const month = atom({ plugin: 'assist-view', key: 'month' } as const, 0)
const issues = atom({ plugin: 'assist-view', key: 'issues' } as const, null, { shape: 'issues-1' })

type Engine = EngineInterface
type AgendaResult = { ok: true; out: unknown } | { ok: false; reason: string }

// --- agenda.py ---------------------------------------------------------------------------------------------------------

function lastLines(text: string): string {
  return text.trim().split('\n').slice(-2).join(' ').slice(0, REASON_CHARS)
}

/** agenda.py sits in the skill's scripts/, beside this plugin's folder; a copy of the plugin loaded from elsewhere
 *  while it is developed links scripts/ inside it. */
async function scriptOf($: Engine): Promise<string | undefined> {
  const root = $.plugin.root.replace(/\/+$/, '')
  for (const candidate of [`${root.replace(/\/[^/]*$/, '')}/scripts/agenda.py`, `${root}/scripts/agenda.py`]) {
    if (await $.fs.exists(candidate)) {
      return candidate
    }
  }
  return undefined
}

let python: string | undefined

/** The first python3 that runs, found once. The search tries a harmless `--version`, so a change that started and
 *  then failed or timed out is never run a second time under another interpreter. */
async function interpreter($: Engine): Promise<string | undefined> {
  for (const candidate of python ? [] : ['python3', '/usr/bin/python3']) {
    try {
      if ((await $.process.run([candidate, '--version'], { timeoutMs: 10_000 })).exitCode === 0) {
        python = candidate
        break
      }
    } catch {
      // Not there, or not runnable: try the next.
    }
  }
  return python
}

/** Runs agenda.py with these arguments, once. A refusal comes back as its reason, as does a script that can't run. */
async function agenda($: Engine, args: AgendaArgs): Promise<AgendaResult> {
  const runner = await interpreter($)
  if (!runner) {
    return { ok: false, reason: 'python3 not found' }
  }
  const script = await scriptOf($)
  if (!script) {
    return { ok: false, reason: 'agenda.py not found beside the assist view' }
  }
  let run
  try {
    run = await $.process.run([runner, script, ...args], {
      env: { CLAUDE_CODE_SESSION_ID: await $.session.id() },
      timeoutMs: 20_000,
    })
  } catch (thrown) {
    return { ok: false, reason: lastLines(String(thrown)) }
  }
  if (run.exitCode !== 0) {
    return { ok: false, reason: lastLines(run.stderr || run.stdout) || `agenda.py exited ${run.exitCode}` }
  }
  try {
    return { ok: true, out: JSON.parse(run.stdout) }
  } catch {
    return { ok: false, reason: `agenda.py printed what isn't JSON: ${lastLines(run.stdout)}` }
  }
}

// --- the assistant session ---------------------------------------------------------------------------------------------

async function inAssistant($: Engine): Promise<boolean> {
  return holdsAgenda(await read($, view), await $.session.id())
}

/** Wakes the assistant session to run its heartbeat now, with the prompt its own wake jobs carry (reference/
 *  assistant.md, Heartbeat): in this session when it is the assistant, else as a message to it. False when no
 *  assistant runs or it didn't take the message; its next beat then does the same work. */
async function wakeAssistant($: Engine): Promise<boolean> {
  const script = await scriptOf($)
  const assistant = (await read($, view))?.assistant
  if (!script || !assistant?.session) {
    return false
  }
  const wake = `assist wake: run python3 ${script} tick and act on what it prints ` +
    '(the assist skill\'s reference/assistant.md, Heartbeat).'
  if (assistant.session === (await $.session.id())) {
    // A hook that holds the turn, as a command's does, can't submit, so the prompt goes in once it is done.
    $.clock.after(0, () => void $.prompt.submit({ text: wake }))
    return true
  }
  if (!assistant.up) {
    return false
  }
  return (await $.session.send({ to: { sessionId: assistant.session }, text: wake })).isDelivered
}

// --- keeping it current ------------------------------------------------------------------------------------------------

// The poll timer and the read in progress. Module state starts over at a reload, and so does session.start, which
// reads again.
let poller: { cancel: () => void } | undefined
let pollingEvery = 0
let reading: Promise<void> | undefined
let again = false

async function refresh($: Engine): Promise<void> {
  if (reading) {
    again = true
    return reading
  }
  reading = (async () => {
    try {
      do {
        again = false
        await refreshOnce($)
      } while (again)
    } finally {
      reading = undefined
    }
  })()
  return reading
}

async function refreshOnce($: Engine): Promise<void> {
  const ran = await agenda($, ['view'])
  if (ran.ok) {
    await update($, view, () => ran.out as View)
  }
  await update($, error, () => (ran.ok ? null : ran.reason))
  const current = await read($, view)

  const every = current?.assistant.session ? POLL_MS : IDLE_POLL_MS
  if (every !== pollingEvery) {
    poller?.cancel()
    poller = $.clock.every(every, () => void refresh($))
    pollingEvery = every
  }

  // Open the pane by itself once in the assistant session.
  const session = await $.session.id()
  if (ran.ok && holdsAgenda(current, session) && (await read($, openedFor)) !== session) {
    await update($, openedFor, () => session)
    void $.ui.open({ id: PANE, title: TITLE })
  }
  void readIssues($)
}

// --- presses -----------------------------------------------------------------------------------------------------------

let queue: Promise<void> = Promise.resolve()
const pressed = new Set<string>()
let said = 0

/** Says what a press did, under the header, for a minute or until the next press. */
async function say($: Engine, made: Outcome): Promise<void> {
  const mine = ++said
  await update($, outcome, () => made)
  $.clock.after(OUTCOME_MS, () => void (said === mine && update($, outcome, () => null)))
}

/** Runs presses one after another. A press the same as one still queued or running, or done within the last two
 *  seconds, is dropped, so a double click changes the agenda or asks once and a press on another row waits its turn. */
function inTurn($: Engine, key: string, work: () => Promise<void>): Promise<void> {
  if (pressed.has(key)) {
    return Promise.resolve()
  }
  pressed.add(key)
  const run = queue.then(work).finally(() => void $.clock.after(PRESS_SETTLE_MS, () => void pressed.delete(key)))
  queue = run.catch(() => undefined)
  return run
}

function runChange($: Engine, args: AgendaArgs, done: Outcome): Promise<void> {
  return inTurn($, args.join('\u0000'), async () => {
    const ran = await agenda($, args)
    await say($, ran.ok ? done : { text: ran.reason, isRefusal: true, undo: null })
    await refresh($)
    if (ran.ok && mayOweReminder(args) && (await holdsReminderToGive($, args[1]))) {
      await wakeAssistant($)
    }
  })
}

/** Whether the item, as just read, has a reminder that hasn't gone out: the next beat gives it now, or a wake for it. */
async function holdsReminderToGive($: Engine, id: string | undefined): Promise<boolean> {
  const current = await read($, view)
  const item = current ? everything(current).find(p => p.item.id === id)?.item : undefined
  return !!item?.remind && !item.remindedAt
}

function ask($: Engine, words: string): Promise<void> {
  return inTurn($, `ask\u0000${words}`, async () => {
    await say($, { text: `Asked the assistant: ${words}`, isRefusal: false, undo: null })
    void $.prompt.submit({ text: words, asUser: true })
  })
}

// --- context -----------------------------------------------------------------------------------------------------------

/** Calls a connector's tool. One the session hasn't dialed yet, as just after it starts, is connected and called
 *  once more. */
async function callConnector($: Engine, call: Call): Promise<McpToolResult> {
  try {
    return await $.mcp.call(call.server, call.tool, call.args)
  } catch {
    const joined = await $.mcp.connect(call.server)
    if (!joined.isConnected) {
      throw new Error(`${call.server} isn't connected in this session`)
    }
    return $.mcp.call(joined.server, call.tool, call.args)
  }
}

/** A connector tool's answer as text, given within CONTEXT_MS; it throws what the tool said when it failed. */
async function answerOf($: Engine, call: Call): Promise<string> {
  const answer = await Promise.race([
    callConnector($, call),
    $.clock.sleep(CONTEXT_MS).then(() => Promise.reject(new Error(`no answer in ${CONTEXT_MS / 1000} s`))),
  ])
  const text = answer.content.flatMap(block => (block.type === 'text' && block.text ? [block.text] : [])).join('\n')
  if (answer.isError) {
    throw new Error(text || `${call.tool} failed`)
  }
  return text
}

/** Reads the item's source through this session's connector into the card, or hides what the card shows of it. What
 *  is read stays in the pane: never in the agenda, never sent to the model. */
async function readContext($: Engine, item: Item): Promise<void> {
  const shownNow = await read($, context)
  if (shownNow?.id === item.id) {
    if (shownNow.state !== 'reading') {
      await update($, context, () => null)
    }
    return
  }
  const reading = readingOf(item)
  if (!reading) {
    return
  }
  const { source } = reading
  await update($, context, (): ItemContext => ({ id: item.id, state: 'reading', source }))
  let found: ItemContext
  try {
    const answers: string[] = []
    for (const call of reading.calls) {
      answers.push(await answerOf($, call))
    }
    const now = (await read($, view))?.now ?? new Date().toISOString()
    found = { id: item.id, state: 'read', source, markdown: contextText(source, answers, now), at: now }
  } catch (thrown) {
    const why = lastLines(thrown instanceof Error ? thrown.message : String(thrown))
    found = { id: item.id, state: 'failed', source, reason: `${sourceLabel(source)} couldn't be read here: ${why}` }
  }
  // A press on another item's Context while this one read wins.
  await update($, context, latest => (latest?.id === item.id ? found : latest))
}

// --- Linear issues -----------------------------------------------------------------------------------------------------

const LIST_ISSUES: Call = {
  server: CONNECTORS.linear,
  tool: 'list_issues',
  args: { assignee: 'me', state: 'started', fields: ['id', 'title', 'url'], limit: ISSUES_SHOWN },
}

// When the pane last drew, which a render hook can note but not keep in state, and whether issues are being read.
let paneDrawnAt: number | undefined
let readingIssues = false

/** Reads the Linear issues in progress for the pane's current work: while the pane is drawn, at most every ISSUES_MS. */
async function readIssues($: Engine): Promise<void> {
  const now = await $.clock.now()
  const last = await read($, issues)
  if (readingIssues || paneDrawnAt === undefined || now - paneDrawnAt > DRAWN_MS || (last && now - last.at < ISSUES_MS)) {
    return
  }
  readingIssues = true
  let found: Issues
  try {
    const doc = JSON.parse(await answerOf($, LIST_ISSUES)) as { issues?: unknown; hasNextPage?: unknown }
    const listed = Array.isArray(doc.issues) ? (doc.issues as Record<string, unknown>[]) : []
    found = {
      at: now,
      issues: listed.map(issue => ({ id: String(issue.id), title: String(issue.title), url: String(issue.url) })),
      hasMore: doc.hasNextPage === true,
    }
  } catch (thrown) {
    found = { at: now, error: lastLines(thrown instanceof Error ? thrown.message : String(thrown)) }
  } finally {
    readingIssues = false
  }
  await update($, issues, () => found)
}

async function openPane($: Engine): Promise<boolean> {
  return (await $.ui.open({ id: PANE, title: TITLE })).isPlaced
}

// --- /jot --------------------------------------------------------------------------------------------------------------

const JOT_USAGE =
  'Usage: /jot <what to do>. Start with note:, link:, waiting: or heads-up: for another kind. ' +
  'The assistant reads a to-do or waiting-on for a time to set.'

/** Adds the jot at once. A to-do or waiting-on is marked for the assistant's next beat, which reads it for a time,
 *  and the assistant is woken so that beat comes now. */
async function jot($: Engine, typed: string): Promise<CommandRunResult> {
  const made = readJot(typed)
  if (!made) {
    return { text: JOT_USAGE, isTextDisplayOnly: true }
  }
  const added = await agenda($, jotArgs(made))
  if (!added.ok) {
    return { text: `Not jotted: ${added.reason}`, isTextDisplayOnly: true }
  }
  await refresh($)
  const line = `Jotted ${(added.out as { id: string }).id}: ${made.title}.`
  if (!mayHoldTime(made.kind)) {
    return { text: line, isTextDisplayOnly: true }
  }
  const woke = await wakeAssistant($)
  const then = woke ? 'The assistant reads it for a time now.' : 'The assistant reads it for a time at its next beat.'
  return { text: `${line} ${then}`, isTextDisplayOnly: true }
}

// --- the module --------------------------------------------------------------------------------------------------------

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    await $.command.register({ name: 'assist-view', description: 'Open the assistant\'s agenda beside the chat' })
    await $.command.register({
      name: 'jot',
      description: 'Add a to-do, note, link, waiting-on or heads-up to the assistant\'s agenda',
      argumentHint: '<what to do>',
    })
    void refresh($)

    return next(e)
  })

  // The assistant session changes the agenda through agenda.py in a Bash call: read again right after one.
  on('tool.call', { tool: 'Bash' }, async ($, e, next) => {
    const result = await next(e)
    if (/agenda\.py/.test(String((e as { command?: unknown }).command ?? ''))) {
      void refresh($)
    }

    return result
  }).catch(($, e, next) => next(e))

  // The assistant session reads after each of its turns; any session whose polling a reload stopped starts it again.
  on('turn.complete', async ($, e, next) => {
    if (!poller || (await inAssistant($))) {
      void refresh($)
    }

    return next(e)
  })

  on('command.run', { command: 'assist-view' }, async $ => {
    await refresh($)
    const current = await read($, view)
    const failure = await read($, error)
    const isPlaced = await openPane($)
    if (!current || failure) {
      return { text: `The agenda can't be read: ${failure ?? 'no reason given'}`, isTextDisplayOnly: true }
    }
    const counts = countsLine(current) || 'nothing open'
    return { text: isPlaced ? `Agenda open: ${counts}.` : `${counts}.`, isTextDisplayOnly: true }
  })

  on('command.run', { command: 'jot' }, async ($, e) => jot($, e.args))

  on('ui.render', { component: 'Pane', requestId: PANE }, async ($, e) => {
    const ui = $.ui.resolve(e)
    const current = await read($, view)
    const failure = await read($, error)
    const picked = await read($, shown)
    if (!current || failure) {
      return drawUnread(ui, current, failure)
    }
    if (e.props.placement === 'widget') {
      return drawWidget(ui, current, picked)
    }
    paneDrawnAt = await $.clock.now()
    const presses: Presses = {
      change: (made: Change) => runChange($, made.args, { text: made.said, isRefusal: false, undo: made.undo }),
      undo: args => runChange($, args, { text: 'Undone.', isRefusal: false, undo: null }),
      ask: words => ask($, words),
      show: async id => void (await update($, shown, () => id)),
      context: item => readContext($, item),
      day: async date => void (await update($, day, () => date)),
      month: async delta => void (await update($, month, shown => shown + delta)),
    }
    return drawPane(ui, presses, {
      view: current,
      today: todayOf(current),
      shown: picked,
      outcome: await read($, outcome),
      context: await read($, context),
      inAssistant: holdsAgenda(current, await $.session.id()),
      day: await read($, day),
      month: await read($, month),
      issues: await read($, issues),
      columns: e.props.bodyColumns,
    })
  })

  // Quiet until a session has claimed the agenda, and while a survey holds the band.
  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    const current = await read($, view)
    if (e.props.hasSurvey || !current?.assistant.session) {
      return next(e)
    }
    return drawBand($.ui.resolve(e), current, await read($, error), async () => void (await openPane($)))
  })
}
