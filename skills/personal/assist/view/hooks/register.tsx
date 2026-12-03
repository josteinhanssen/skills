// The assist view: a pane beside the assistant session that shows the agenda and takes presses, a band above the
// prompt in every session, and /jot, which adds an item from any session. It reads `agenda.py view` every 30 seconds
// while an assistant holds the agenda, and after each press and each agenda.py call of the assistant session.
//
// Simple presses (done, dismiss, delete, snooze) run agenda.py, with no model turn. What needs judgment goes to the
// assistant session as the user's words: a draft from the pane, or the time a jot's words name. A press never sets a
// reminder itself, so the turn that sets one is the assistant's own, and its Heartbeat gives the reminder its wake.

import { atom, read, update } from 'claude-code'
import type { CommandRunResult, EngineInterface, Register } from 'claude-code'

import type { Outcome, View } from '../types'
import { type Change, jotArgs, plural, readJot } from './agenda'
import { type Do, drawBand, drawPane, drawWidget } from './draw'

const PANE = 'assist'
const TITLE = 'Assist'
const POLL_MS = 30_000
/** Before any session has claimed the agenda there is little to show, so it is read less often. */
const IDLE_POLL_MS = 300_000
const REASON_CHARS = 300

const view = atom({ plugin: 'assist-view', key: 'view' } as const, null, { shape: 'view-1' })
const error = atom({ plugin: 'assist-view', key: 'error' } as const, null)
const shown = atom({ plugin: 'assist-view', key: 'shown' } as const, null)
const outcome = atom({ plugin: 'assist-view', key: 'outcome' } as const, null, { shape: 'outcome-1' })
const openedFor = atom({ plugin: 'assist-view', key: 'openedFor' } as const, null)

type Engine = EngineInterface
type Ran = { ok: true; out: unknown } | { ok: false; reason: string }

// --- agenda.py ---------------------------------------------------------------------------------------------------------

/** agenda.py sits in the skill's scripts/, beside this plugin's folder; a copy of the plugin loaded from elsewhere
 *  while it is developed links scripts/ inside it. */
function scriptsOf(root: string): string[] {
  return [`${root}/../scripts/agenda.py`, `${root}/scripts/agenda.py`]
}

function lastLines(text: string): string {
  return text.trim().split('\n').slice(-2).join(' ').slice(0, REASON_CHARS)
}

/** Runs agenda.py with these arguments. A refusal comes back as its reason, as does a script that can't be run. */
async function agenda($: Engine, args: string[]): Promise<Ran> {
  const session = await $.session.id()
  let reason = 'agenda.py not found beside the assist view'
  for (const script of scriptsOf($.plugin.root)) {
    if (!(await $.fs.exists(script))) {
      continue
    }
    for (const python of ['python3', '/usr/bin/python3']) {
      let run
      try {
        run = await $.process.run([python, script, ...args], {
          env: { CLAUDE_CODE_SESSION_ID: session },
          timeoutMs: 20_000,
        })
      } catch (thrown) {
        reason = lastLines(String(thrown))
        continue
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
  }
  return { ok: false, reason }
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
    await update($, error, () => null)
  } else {
    await update($, error, () => ran.reason)
  }
  const current = await read($, view)

  const every = current?.assistant.session ? POLL_MS : IDLE_POLL_MS
  if (every !== pollingEvery) {
    poller?.cancel()
    poller = $.clock.every(every, () => void refresh($))
    pollingEvery = every
  }

  // Open the pane by itself once in the assistant session.
  const session = await $.session.id()
  if (current?.assistant.session === session && (await read($, openedFor)) !== session) {
    await update($, openedFor, () => session)
    void $.ui.open({ id: PANE, title: TITLE })
  }
}

async function isAssistant($: Engine): Promise<boolean> {
  const current = await read($, view)
  return !!current?.assistant.session && current.assistant.session === (await $.session.id())
}

// --- presses -----------------------------------------------------------------------------------------------------------

async function settle($: Engine, ran: Ran, done: Outcome): Promise<void> {
  await update($, outcome, () => (ran.ok ? done : { text: ran.reason, isRefusal: true, undo: null }))
  await refresh($)
}

async function change($: Engine, made: Change): Promise<void> {
  await settle($, await agenda($, made.args), { text: made.said, isRefusal: false, undo: made.undo })
}

async function undo($: Engine, args: string[]): Promise<void> {
  await settle($, await agenda($, args), { text: 'Undone.', isRefusal: false, undo: null })
}

async function ask($: Engine, words: string): Promise<void> {
  await update($, outcome, () => ({ text: `Asked the assistant: ${words}`, isRefusal: false, undo: null }))
  void $.prompt.submit({ text: words, asUser: true })
}

async function showItem($: Engine, id: string | null): Promise<void> {
  await update($, shown, () => id)
}

async function openPane($: Engine): Promise<boolean> {
  const opened = await $.ui.open({ id: PANE, title: TITLE })
  return opened.isPlaced
}

// --- /jot --------------------------------------------------------------------------------------------------------------

const JOT_USAGE =
  'Usage: /jot <what to do>. Start with note:, link:, waiting: or heads-up: for another kind; ' +
  'a time in the words goes to the assistant to set.'

/** Adds the jot at once. When its words name a time, the assistant session reads it: as the user's words when this
 *  is that session, or as a message from this plugin when it is another. */
async function jot($: Engine, words: string): Promise<CommandRunResult> {
  const made = readJot(words)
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
  if (!made.hasTime) {
    return { text: line, isTextDisplayOnly: true }
  }
  const assistant = (await read($, view))?.assistant
  if (await isAssistant($)) {
    // This hook holds the turn a prompt would wait on, so the words go in once the command is done.
    const ask = `I jotted item ${id}, "${words.trim()}". Set its time from my words.`
    $.clock.after(0, () => void $.prompt.submit({ text: ask, asUser: true }))
    return { text: line, isTextDisplayOnly: true }
  }
  if (!assistant?.session || !assistant.up) {
    return { text: `${line} The assistant is down, so tell it the time when it's back.`, isTextDisplayOnly: true }
  }
  const sent = await $.session.send({
    to: { sessionId: assistant.session },
    text:
      `assist jot: the user jotted item ${id} in another session, in their words: "${words.trim()}". ` +
      'Set its time from them (the assist skill\'s reference/assistant.md, Jots).',
  })
  return {
    text: sent.isDelivered
      ? `${line} The assistant sets its time.`
      : `${line} The assistant couldn't be reached (${sent.reason}), so tell it the time.`,
    isTextDisplayOnly: true,
  }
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
    if (await isAssistant($)) {
      void refresh($)
    }

    return next(e)
  })

  on('command.run', { command: 'assist-view' }, async $ => {
    await refresh($)
    const current = await read($, view)
    const isPlaced = await openPane($)
    if (!current) {
      return { text: `The agenda can't be read: ${(await read($, error)) ?? 'no reason given'}` }
    }
    const { overdue, sessions, asks, today } = current.counts
    const summary = `${overdue} overdue, ${plural(sessions, 'session')} waiting, ${plural(asks, 'ask')}, ${today} today`
    return { text: isPlaced ? `Agenda open: ${summary}.` : `${summary}.`, isTextDisplayOnly: true }
  })

  on('command.run', { command: 'jot' }, async ($, e) => jot($, e.args))

  on('ui.render', { component: 'Pane', requestId: PANE }, async ($, e) => {
    const ui = $.ui.resolve(e)
    const current = await read($, view)
    const failure = await read($, error)
    const picked = await read($, shown)
    const { Box, Text } = ui
    if (!current) {
      return (
        <Box flexDirection="column" paddingX={1}>
          <Text dimColor>The agenda hasn't been read yet.</Text>
          {failure && <Text color="error">{failure}</Text>}
        </Box>
      )
    }
    if (e.props.placement === 'widget') {
      return drawWidget(ui, current, picked)
    }
    const d: Do = {
      change: made => change($, made),
      ask: words => ask($, words),
      show: id => showItem($, id),
      undo: args => undo($, args),
    }
    return drawPane(ui, d, {
      view: current,
      shown: picked,
      outcome: await read($, outcome),
      error: failure,
      inAssistant: current.assistant.session === (await $.session.id()),
      isTerminal: e.surface === 'terminal',
    })
  })

  // Quiet until a session has claimed the agenda, and while a survey holds the band.
  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    const current = await read($, view)
    if (e.props.hasSurvey || !current?.assistant.session) {
      return next(e)
    }
    return drawBand($.ui.resolve(e), current, async () => void (await openPane($)))
  })
}
