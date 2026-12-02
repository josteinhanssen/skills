// The goal view: a pane beside a goal session that shows the goal, the open questions and the
// batches, kept current from `goal.py view`. A button answers a question by sending the session a
// prompt in the user's name, as if they had typed it.
//
// It stays quiet in any session whose project has no `.deliver/goals/`, and opens by itself only in
// the session that owns a goal, once per goal. `/pursue-view` opens it anywhere.

import { atom, read, update } from 'claude-code'
import type { Elements, EngineInterface, Register } from 'claude-code'

import type { ViewBatch, ViewDoc, ViewGoal, ViewQuestion } from '../types'

const PANE = 'pursue-goal'
const POLL_MS = 15_000
const SUMMARY_CHARS = 420
const RECENT_SHOWN = 6

const doc = atom({ plugin: 'pursue-view', key: 'doc' } as const, null, { shape: 'view-1' })
const error = atom({ plugin: 'pursue-view', key: 'error' } as const, null)
const shown = atom({ plugin: 'pursue-view', key: 'shown' } as const, null)
const isExpanded = atom({ plugin: 'pursue-view', key: 'isExpanded' } as const, false)
const sent = atom({ plugin: 'pursue-view', key: 'sent' } as const, {}, { shape: 'sent-1' })
const seen = atom({ plugin: 'pursue-view', key: 'seen' } as const, [], { shape: 'seen-1' })
const openedFor = atom({ plugin: 'pursue-view', key: 'openedFor' } as const, null)

type Engine = EngineInterface

// --- reading the goal ------------------------------------------------------------------------------

/** goal.py sits in the pursue skill's scripts/, beside this plugin's folder; a copy of the plugin
 *  loaded from elsewhere while it is developed links scripts/ inside it. */
function scriptsOf(root: string): string[] {
  return [`${root}/../scripts/goal.py`, `${root}/scripts/goal.py`]
}

async function readView($: Engine): Promise<ViewDoc | null> {
  const root: string = await $.session.root()
  if (!(await $.fs.exists(`${root}/.deliver/goals`))) {
    return null
  }
  const session: string = await $.session.id()
  let failure = 'goal.py not found beside the goal view'
  for (const script of scriptsOf($.plugin.root)) {
    if (!(await $.fs.exists(script))) {
      continue
    }
    for (const python of ['python3', '/usr/bin/python3']) {
      try {
        const run = await $.process.run([python, script, 'view'], {
          cwd: root,
          env: { CLAUDE_CODE_SESSION_ID: session },
          timeoutMs: 20_000,
        })
        if (run.exitCode === 0) {
          await update($, error, () => null)
          return JSON.parse(run.stdout) as ViewDoc
        }
        failure = (run.stderr || run.stdout).trim().split('\n').slice(-2).join(' ')
        break
      } catch (thrown) {
        failure = String(thrown)
      }
    }
  }
  await update($, error, () => failure.slice(0, 300))
  return null
}

function plural(count: number, word: string): string {
  return `${count} ${word}${count === 1 ? '' : 's'}`
}

function summaryLine(goal: ViewGoal): string {
  const { delivered, total } = goal.tickets
  const asks = goal.questions.length
  const phase = goal.phase === 'active' ? '' : ` · ${phaseLabel(goal.phase)}`
  return `${goal.slug}: ${delivered}/${total} delivered${asks ? ` · ${plural(asks, 'question')}` : ''}${phase}`
}

// --- the module -------------------------------------------------------------------------------------

// --- keeping it current ----------------------------------------------------------------------------

// The poll timer and the read in progress. Module state starts over at a reload, and so does
// session.start, which reads again.
let ticker: { cancel: () => void } | undefined
let reading: Promise<void> | undefined
let again = false

async function refresh($: Engine, why: 'start' | 'event' | 'tick' | 'command'): Promise<void> {
  if (reading) {
    again = true
    return reading
  }
  reading = (async () => {
    try {
      do {
        again = false
        await refreshOnce($, why)
      } while (again)
    } finally {
      reading = undefined
    }
  })()
  return reading
}

async function refreshOnce($: Engine, why: string): Promise<void> {
  const next = await readView($)
  await update($, doc, () => next)
  const goal = next?.goal ?? null
  const isLive = goal !== null && goal.phase !== 'done'

  $.ui.status(goal ? summaryLine(goal) : undefined)

  if (isLive && !ticker) {
    ticker = $.clock.every(POLL_MS, () => void refresh($, 'tick'))
  } else if (!isLive && ticker) {
    ticker.cancel()
    ticker = undefined
  }
  if (!goal) {
    return
  }

  // Open the pane by itself once per goal, in the session that owns it.
  if (isLive && (await read($, openedFor)) !== goal.slug) {
    await update($, openedFor, () => goal.slug)
    void $.ui.open({ id: PANE, title: `Goal · ${goal.slug}` })
  }

  // Announce questions that weren't open at the last read; the first read only learns them.
  const ids = goal.questions.map(q => q.id)
  const known = await read($, seen)
  const fresh = goal.questions.filter(q => !known.includes(q.id))
  if (why !== 'start' && known.length + fresh.length > 0) {
    for (const question of fresh) {
      $.ui.toast(`Open question ${question.id}: ${question.title}`)
    }
  }
  await update($, seen, list => [...new Set([...list, ...ids])].slice(-200))

  // An answer sent from the pane stays "sent" until the question closes.
  await update($, sent, map => Object.fromEntries(Object.entries(map).filter(([id]) => ids.includes(id))))
}

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    await $.command.register({ name: 'pursue-view', description: 'Open the pursue goal view beside the chat' })
    void refresh($, 'start')

    return next(e)
  })

  // Every write to a goal goes through goal.py or a deliver script in a Bash call, the session's own
  // or an agent's: read again right after one.
  on('tool.call', { tool: 'Bash' }, async ($, e, next) => {
    const result = await next(e)
    const command = String((e as { command?: unknown }).command ?? '')
    if (/goal\.py|state\.py|merge-ticket\.sh|workflow\.py/.test(command)) {
      void refresh($, 'event')
    }

    return result
  }).catch(($, e, next) => next(e))

  on('turn.complete', async ($, e, next) => {
    void refresh($, 'event')

    return next(e)
  })

  on('command.run', { command: 'pursue-view' }, async $ => {
    await refresh($, 'command')
    const view = await read($, doc)
    const opened = await $.ui.open({ id: PANE, title: view?.goal ? `Goal · ${view.goal.slug}` : 'Goal' })
    if (!view?.goal) {
      return { text: view ? 'No goal in this session. The pane lists the workspace\'s goals.' : 'No goals in this project.' }
    }

    return { text: opened.isPlaced ? `Goal view open: ${summaryLine(view.goal)}.` : `${summaryLine(view.goal)}.` }
  })

  on('ui.render', { component: 'Pane', requestId: PANE }, async ($, e) => {
    const ui = $.ui.resolve(e)
    const view = await read($, doc)
    const failure = await read($, error)
    const { Box, Text } = ui

    if (!view?.goal) {
      return (
        <Box flexDirection="column" gap={1} paddingX={1}>
          <Text dimColor>{view ? 'This session drives no goal.' : 'No goals in this project yet.'}</Text>
          {(view?.others ?? []).map(other => (
            <Text>
              {other.slug} <Text dimColor>({other.phase}): {other.statement}</Text>
            </Text>
          ))}
          {failure && <Text color="error">{failure}</Text>}
        </Box>
      )
    }

    const goal = view.goal
    if (e.props.placement === 'widget') {
      return drawWidget(ui, goal)
    }

    const questions = goal.questions
    const shownId = await read($, shown)
    const index = Math.max(0, questions.findIndex(q => q.id === shownId))
    const question = questions[index] as ViewQuestion | undefined
    const expanded = await read($, isExpanded)
    const answers = await read($, sent)

    const pickQuestion = (step: number) => async () => {
      const target = questions[(index + step + questions.length) % questions.length]
      await update($, shown, () => target?.id ?? null)
      await update($, isExpanded, () => false)
    }
    const answer = (q: ViewQuestion, label: string) => async () => {
      await update($, sent, map => ({ ...map, [q.id]: label }))
      void $.prompt.submit({
        text: `Answer to open question ${q.id} ("${q.title}"), from the goal view: ${label}.`,
        asUser: true,
      })
    }
    const discuss = (q: ViewQuestion) => async () => {
      await update($, sent, map => ({ ...map, [q.id]: 'talk it through' }))
      void $.prompt.submit({ text: `Let's go through open question ${q.id} ("${q.title}") together.`, asUser: true })
    }

    return (
      <Box flexDirection="column" gap={1} paddingX={1}>
        {drawHeader(ui, goal)}
        {drawProgress(ui, goal)}
        {question &&
          drawQuestion(ui, {
            question,
            index,
            count: questions.length,
            expanded,
            sentLabel: answers[question.id],
            onPrevious: pickQuestion(-1),
            onNext: pickQuestion(1),
            onToggle: () => update($, isExpanded, open => !open),
            onAnswer: label => answer(question, label),
            onDiscuss: discuss(question),
          })}
        {!question && goal.phase !== 'done' && (
          <Text color="success">No open questions. Nothing waits on you.</Text>
        )}
        {drawBatches(ui, goal.batches)}
        {drawNext(ui, goal)}
        {drawRecent(ui, goal)}
        {drawHealth(ui, goal)}
        {failure && <Text color="error">Last read failed: {failure}</Text>}
      </Box>
    )
  })
}

// --- drawing ----------------------------------------------------------------------------------------

/** The elements every surface draws that the pane uses; each surface's table has them. */
type Ui = Pick<Elements['mobile'], 'Box' | 'Text' | 'Button' | 'Markdown' | 'Progress'>

function phaseLabel(phase: ViewGoal['phase']): string {
  return { active: 'running', paused: 'paused', blocked: 'waiting for you', done: 'goal reached' }[phase] ?? phase
}

function phaseColor(phase: ViewGoal['phase']): string {
  return { active: 'success', paused: 'subtle', blocked: 'warning', done: 'merged' }[phase] ?? 'subtle'
}

function batchColor(batch: ViewBatch): string {
  if (batch.parkedOn) return 'warning'
  if (batch.mergedAt) return 'merged'
  if (batch.readyAt) return 'success'
  if (batch.phase === 'not started') return 'subtle'
  return 'suggestion'
}

function firstParagraph(text: string): string {
  const paragraph = text.split(/\n\s*\n/)[0] ?? ''
  return paragraph.length > SUMMARY_CHARS ? `${paragraph.slice(0, SUMMARY_CHARS).trimEnd()}…` : paragraph
}

function section(ui: Ui, title: string, extra?: string) {
  const { Text } = ui
  return (
    <Text size="caption" weight="semibold" dimColor>
      {title.toUpperCase()}
      {extra ? ` · ${extra}` : ''}
    </Text>
  )
}

function drawWidget(ui: Ui, goal: ViewGoal) {
  const { Box, Text, Progress } = ui
  const first = goal.questions[0]
  return (
    <Box flexDirection="column" gap={0}>
      <Text weight="semibold">
        {goal.slug} <Text color={phaseColor(goal.phase)}>● {phaseLabel(goal.phase)}</Text>
      </Text>
      <Progress
        label="Delivered"
        value={goal.tickets.delivered}
        max={Math.max(1, goal.tickets.total)}
        valueText={`${goal.tickets.delivered}/${goal.tickets.total}`}
        color="success"
      />
      {first ? (
        <Text color="warning" wrap="truncate-end">
          {plural(goal.questions.length, 'question')}: {first.title}
        </Text>
      ) : (
        <Text dimColor>Nothing waits on you</Text>
      )}
    </Box>
  )
}

function drawHeader(ui: Ui, goal: ViewGoal) {
  const { Box, Text } = ui
  const where = [`to ${goal.environment ?? '?'}`, `day ${goal.day}`, goal.goalIssue].filter(Boolean).join(' · ')
  return (
    <Box flexDirection="column">
      <Box flexDirection="row" justifyContent="space-between">
        <Text size="heading" weight="semibold">
          {goal.slug}
        </Text>
        <Text color={phaseColor(goal.phase)}>● {phaseLabel(goal.phase)}</Text>
      </Box>
      <Text dimColor>{goal.statement}</Text>
      <Text size="caption" dimColor>
        {where}
      </Text>
    </Box>
  )
}

function drawProgress(ui: Ui, goal: ViewGoal) {
  const { Box, Text, Progress } = ui
  const t = goal.tickets
  const parts = [
    t.inBatches && `${t.inBatches} in batches`,
    t.queued && `${t.queued} queued`,
    t.parked && `${t.parked} parked`,
    t.dropped && `${t.dropped} dropped`,
  ].filter(Boolean)
  const env = goal.environment ?? 'the environment'
  return (
    <Box flexDirection="column" gap={0}>
      <Progress
        label={`Delivered ${t.delivered} of ${t.total}`}
        value={t.delivered}
        max={Math.max(1, t.total)}
        valueText={t.promoted ? `${t.promoted} on ${env}` : undefined}
        color="success"
      />
      <Text size="caption" dimColor>
        {[...parts, `${t.deliver} deliver, ${t.quick} quick`].join(' · ')}
      </Text>
      {goal.checks.map((check, i) => (
        <Text size="caption" color={check.status === 'passed' ? 'success' : check.status === 'failed' ? 'error' : undefined}>
          {check.status === 'passed' ? '✓' : check.status === 'failed' ? '✗' : '○'} Check {i + 1}: {check.text}
        </Text>
      ))}
    </Box>
  )
}

type QuestionDraw = {
  question: ViewQuestion
  index: number
  count: number
  expanded: boolean
  sentLabel: string | undefined
  onPrevious: () => void
  onNext: () => void
  onToggle: () => void
  onAnswer: (label: string) => () => void
  onDiscuss: () => void
}

function drawQuestion(ui: Ui, d: QuestionDraw) {
  const { Box, Text, Button, Markdown } = ui
  const q = d.question
  const summary = firstParagraph(q.context)
  const hasMore = summary !== q.context.trim() || q.applying.length > 0
  const blocks = q.blocks.map(b => (b === 'promotion' ? 'the promotion' : b.replace(/^batch:/, 'batch '))).join(', ')
  return (
    <Box flexDirection="column" gap={1} borderStyle="round" borderColor="warning" paddingX={1} paddingY={1}>
      <Box flexDirection="row" justifyContent="space-between" alignItems="center">
        <Text weight="semibold" color="warning">
          Needs you · {d.count}
        </Text>
        {d.count > 1 && (
          <Box flexDirection="row" gap={1} alignItems="center">
            <Button key="previous" plain label="‹" onPress={d.onPrevious} />
            <Text dimColor>
              {d.index + 1}/{d.count}
            </Text>
            <Button key="next" plain label="›" onPress={d.onNext} />
          </Box>
        )}
      </Box>
      <Box flexDirection="column" gap={0}>
        <Text weight="semibold">
          {q.id} · {q.title}
        </Text>
        <Text size="caption" dimColor>
          {q.kind} · blocks {blocks || 'nothing'} · asked {q.asked}
        </Text>
      </Box>
      <Markdown key={`context-${q.id}`} text={d.expanded ? q.context : summary} />
      {d.expanded && q.applying && (
        <Box flexDirection="column" gap={0}>
          <Text size="caption" weight="semibold" dimColor>
            WHAT HAPPENS NEXT
          </Text>
          <Markdown key={`applying-${q.id}`} text={q.applying} />
        </Box>
      )}
      {hasMore && <Button key={`more-${q.id}`} plain label={d.expanded ? 'Show less' : 'Show the full context'} onPress={d.onToggle} />}
      {q.recommendation && (
        <Text>
          <Text weight="semibold">Recommendation: </Text>
          {q.recommendation}
        </Text>
      )}
      {d.sentLabel ? (
        <Text color="success">
          Sent: {d.sentLabel}. The orchestrator takes it up on its next turn.
        </Text>
      ) : (
        <Box flexDirection="column" gap={1}>
          {q.options.map((option, i) => (
            <Box flexDirection="column" gap={0}>
              <Button key={`answer-${q.id}-${i}`} variant={option.recommended ? 'primary' : 'secondary'} onPress={d.onAnswer(option.label)}>
                {option.label}
                {option.recommended ? <Text dimColor> · recommended</Text> : ''}
              </Button>
              {option.text && (
                <Text size="caption" dimColor>
                  {option.text}
                </Text>
              )}
            </Box>
          ))}
          <Button key={`discuss-${q.id}`} plain label="Talk it through in the chat" onPress={d.onDiscuss} />
        </Box>
      )}
    </Box>
  )
}

function drawBatches(ui: Ui, batches: ViewBatch[]) {
  const { Box, Text } = ui
  const open = batches.filter(b => b.isOpen)
  const merged = batches.filter(b => !b.isOpen)
  if (!batches.length) {
    return null
  }
  return (
    <Box flexDirection="column" gap={1}>
      {section(ui, 'Batches', `${open.length} open`)}
      {open.map(batch => (
        <Box flexDirection="column" gap={0}>
          <Box flexDirection="row" justifyContent="space-between">
            <Text weight="medium">
              {batch.lane === 'quick' ? '◇' : '◆'} {batch.slug}
            </Text>
            <Text size="caption" color={batchColor(batch)}>
              {batch.readyAt && !batch.parkedOn ? 'ready to merge' : batch.phase}
            </Text>
          </Box>
          <Text size="caption" dimColor>
            {[
              `${batch.lane ?? '?'} lane`,
              plural(batch.tickets.length, 'ticket'),
              batch.prs ? `PR ${batch.prs}` : null,
              batch.stackedOn ? `stacked on ${batch.stackedOn}` : null,
            ]
              .filter(Boolean)
              .join(' · ')}
          </Text>
        </Box>
      ))}
      {merged.length > 0 && (
        <Text size="caption" dimColor>
          Merged: {merged.map(b => b.slug).join(', ')}
        </Text>
      )}
    </Box>
  )
}

function drawNext(ui: Ui, goal: ViewGoal) {
  const { Box, Text, Progress } = ui
  return (
    <Box flexDirection="column" gap={1}>
      {section(ui, 'Next')}
      <Text size="caption">
        <Text weight="semibold">Merge round: </Text>
        {goal.round.due ? `due now (${goal.round.text.replace(/^due: /, '')})` : goal.round.text}
      </Text>
      {goal.wait && (
        <Text size="caption" color="warning">
          Waiting until {goal.wait.untilText}: {goal.wait.reason}
          {goal.wait.cap ? ' (new tickets only)' : ''}
        </Text>
      )}
      {goal.usage && (
        <Progress
          label="Usage today"
          value={Math.min(goal.usage.reading, goal.usage.cap)}
          max={Math.max(1, goal.usage.cap)}
          valueText={`${goal.usage.reading}% of ${goal.usage.cap}% (read ${goal.usage.read})`}
          color={goal.usage.reading >= goal.usage.cap ? 'warning' : 'suggestion'}
        />
      )}
    </Box>
  )
}

function drawRecent(ui: Ui, goal: ViewGoal) {
  const { Box, Text } = ui
  if (!goal.events.length) {
    return null
  }
  return (
    <Box flexDirection="column" gap={0}>
      {section(ui, 'Recent')}
      {goal.events.slice(0, RECENT_SHOWN).map(event => (
        <Text size="caption">
          <Text dimColor tabular>
            {event.time}{'  '}
          </Text>
          {event.text}
        </Text>
      ))}
    </Box>
  )
}

function drawHealth(ui: Ui, goal: ViewGoal) {
  const { Text } = ui
  const live = goal.phase === 'active'
  const worry = live && (goal.heartbeat.kind === 'none' || !goal.hook.seen)
  const parts = [
    `heartbeat ${goal.heartbeat.kind}, ${goal.heartbeat.lastBeat}`,
    `Stop hook ${goal.hook.seen ? goal.hook.lastSeen : 'never ran'}`,
    `merge authority ${goal.authority.on ? 'on' : 'off'}`,
  ]
  return (
    <Text size="caption" dimColor={!worry} color={worry ? 'warning' : undefined}>
      {parts.join(' · ')}
    </Text>
  )
}
