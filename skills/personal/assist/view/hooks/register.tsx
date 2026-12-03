// The assist view: a pane beside the assistant session that shows the agenda and takes presses, a band above the
// prompt in every session, and /jot, which adds an item from any session. It reads `agenda.py view` every 30 seconds
// while an assistant holds the agenda, and after each press and each agenda.py call of the assistant session.
//
// Done, dismiss, delete and snooze run agenda.py, with no model turn. What needs judgment goes to the assistant session
// in words: a draft from its own pane, and every jot that may name a time, for it to set. A press never sets a reminder
// itself. Waking an item or undoing a close can make a reminder due at once, so then the view wakes the assistant.

import { atom, read, update } from 'claude-code'
import type { CommandRunResult, EngineInterface, Register } from 'claude-code'

import type { Outcome, View } from '../types'
import { type AgendaArgs, type Change, countsLine, holdsAgenda, mayOweReminder, todayOf } from './agenda'
import { type Presses, drawBand, drawPane, drawUnread, drawWidget } from './draw'
import { jotArgs, mayHoldTime, readJot } from './jot'

const PANE = 'assist'
const TITLE = 'Assist'
const POLL_MS = 30_000
/** Before any session has claimed the agenda there is little to show, so it is read less often. */
const IDLE_POLL_MS = 300_000
const REASON_CHARS = 300
/** The store keys of jots the assistant hasn't had yet, each `jot:<item id>` holding the user's words. */
const HELD_JOT = 'jot:'
/** The wake prompt the assistant's own cron jobs carry (reference/assistant.md, Heartbeat). */
const WAKE = 'assist wake: run AGENDA tick and act on what it prints (the assist skill\'s reference/assistant.md, Heartbeat).'

const view = atom({ plugin: 'assist-view', key: 'view' } as const, null, { shape: 'view-1' })
const error = atom({ plugin: 'assist-view', key: 'error' } as const, null)
const shown = atom({ plugin: 'assist-view', key: 'shown' } as const, null)
const outcome = atom({ plugin: 'assist-view', key: 'outcome' } as const, null, { shape: 'outcome-1' })
const openedFor = atom({ plugin: 'assist-view', key: 'openedFor' } as const, null)

type Engine = EngineInterface
type AgendaResult = { ok: true; out: unknown } | { ok: false; reason: string }

// --- agenda.py ---------------------------------------------------------------------------------------------------------

/** agenda.py sits in the skill's scripts/, beside this plugin's folder; a copy of the plugin loaded from elsewhere
 *  while it is developed links scripts/ inside it. */
function scriptsOf(root: string): string[] {
  return [`${root}/../scripts/agenda.py`, `${root}/scripts/agenda.py`]
}

function lastLines(text: string): string {
  return text.trim().split('\n').slice(-2).join(' ').slice(0, REASON_CHARS)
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
  let script: string | undefined
  for (const candidate of scriptsOf($.plugin.root)) {
    if (await $.fs.exists(candidate)) {
      script = candidate
      break
    }
  }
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

/** Queues words in this session. A hook that holds the turn, as a command's does, can't submit, so the words go in
 *  once it is done. */
function submitSoon($: Engine, text: string, asUser: boolean): void {
  $.clock.after(0, () => void $.prompt.submit(asUser ? { text, asUser: true } : { text }))
}

/** Where words for the assistant went: into this session, which is the assistant; to it in another session; or
 *  nowhere, as no assistant runs or it didn't take the message. */
type Delivery = 'here' | 'sent' | 'unreachable'

async function tellAssistant($: Engine, here: { text: string; asUser: boolean }, elsewhere: string): Promise<Delivery> {
  const current = await read($, view)
  if (holdsAgenda(current, await $.session.id())) {
    submitSoon($, here.text, here.asUser)
    return 'here'
  }
  const assistant = current?.assistant
  if (!assistant?.session || !assistant.up) {
    return 'unreachable'
  }
  const sent = await $.session.send({ to: { sessionId: assistant.session }, text: elsewhere })
  return sent.isDelivered ? 'sent' : 'unreachable'
}

/** Hands the assistant session the jots made while no assistant could take them. Only that session takes them from
 *  the store, so each goes to it once. */
async function handOverHeldJots($: Engine): Promise<void> {
  const keys = (await $.store.keys()).filter(key => key.startsWith(HELD_JOT))
  const jots: string[] = []
  for (const key of keys) {
    const words = await $.store.get(key)
    await $.store.delete(key)
    if (typeof words === 'string') {
      jots.push(`item ${key.slice(HELD_JOT.length)}, "${words}"`)
    }
  }
  if (jots.length > 0) {
    submitSoon($, `I jotted these while you were away: ${jots.join('; ')}. Set their times from my words, where they name one.`, true)
  }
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

  const session = await $.session.id()
  if (!ran.ok || !holdsAgenda(current, session)) {
    return
  }
  await handOverHeldJots($)
  // Open the pane by itself once in the assistant session.
  if ((await read($, openedFor)) !== session) {
    await update($, openedFor, () => session)
    void $.ui.open({ id: PANE, title: TITLE })
  }
}

// --- presses -----------------------------------------------------------------------------------------------------------

/** A press in flight; another press waits for none and is dropped, so a double click changes the agenda once. */
let pressing = false

async function runChange($: Engine, args: AgendaArgs, done: Outcome): Promise<void> {
  if (pressing) {
    return
  }
  pressing = true
  try {
    const ran = await agenda($, args)
    await update($, outcome, () => (ran.ok ? done : { text: ran.reason, isRefusal: true, undo: null }))
    await refresh($)
    if (ran.ok && mayOweReminder(args)) {
      await wakeIfDue($, args[1] ?? '')
    }
  } finally {
    pressing = false
  }
}

/** Wakes the assistant when the item's reminder is due now, so it goes out without waiting for the next beat. */
async function wakeIfDue($: Engine, id: string): Promise<void> {
  const due = await agenda($, ['due'])
  const isDue = due.ok && Array.isArray(due.out) && due.out.some(entry => (entry as { id?: unknown }).id === id)
  if (isDue) {
    await tellAssistant($, { text: WAKE, asUser: false }, WAKE)
  }
}

async function ask($: Engine, words: string): Promise<void> {
  await update($, outcome, () => ({ text: `Asked the assistant: ${words}`, isRefusal: false, undo: null }))
  void $.prompt.submit({ text: words, asUser: true })
}

async function openPane($: Engine): Promise<boolean> {
  return (await $.ui.open({ id: PANE, title: TITLE })).isPlaced
}

// --- /jot --------------------------------------------------------------------------------------------------------------

const JOT_USAGE =
  'Usage: /jot <what to do>. Start with note:, link:, waiting: or heads-up: for another kind. ' +
  'The assistant reads a to-do or waiting-on for a time to set.'

/** Adds the jot at once. A to-do or waiting-on then goes to the assistant session to read for a time: as the user's
 *  words when this is that session, or as a message from this plugin when it is another. When no assistant can take
 *  it, the store holds it for the next one. */
async function jot($: Engine, typed: string): Promise<CommandRunResult> {
  const made = readJot(typed)
  if (!made) {
    return { text: JOT_USAGE, isTextDisplayOnly: true }
  }
  const added = await agenda($, jotArgs(made))
  if (!added.ok) {
    return { text: `Not jotted: ${added.reason}`, isTextDisplayOnly: true }
  }
  const id = (added.out as { id: string }).id
  await refresh($)
  const line = `Jotted ${id}: ${made.title}.`
  if (!mayHoldTime(made.kind)) {
    return { text: line, isTextDisplayOnly: true }
  }
  const delivery = await tellAssistant(
    $,
    { text: `I jotted item ${id}, "${made.words}". Set its time from my words, if they name one.`, asUser: true },
    `assist jot: the user jotted item ${id} in another session, in their words: "${made.words}". ` +
      'Set its time from them, if they name one (the assist skill\'s reference/assistant.md, The view).',
  )
  if (delivery === 'unreachable') {
    await $.store.set(`${HELD_JOT}${id}`, made.words)
    return { text: `${line} No assistant is running; the next one reads it for a time.`, isTextDisplayOnly: true }
  }
  return { text: delivery === 'sent' ? `${line} The assistant reads it for a time.` : line, isTextDisplayOnly: true }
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

  on('turn.complete', async ($, e, next) => {
    if (await inAssistant($)) {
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
    const presses: Presses = {
      change: (made: Change) => runChange($, made.args, { text: made.said, isRefusal: false, undo: made.undo }),
      undo: args => runChange($, args, { text: 'Undone.', isRefusal: false, undo: null }),
      ask: words => ask($, words),
      show: async id => void (await update($, shown, () => id)),
    }
    return drawPane(ui, presses, {
      view: current,
      today: todayOf(current),
      shown: picked,
      outcome: await read($, outcome),
      inAssistant: holdsAgenda(current, await $.session.id()),
      hasPointer: e.surface === 'desktop' || e.surface === 'vscode',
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
