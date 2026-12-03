// PROTOTYPE, throw away. The assist pane redrawn in three columns (When, Do, Know), to judge how it looks in the
// desktop app before the real view changes. It draws the view's test data moved to today, with three made-up
// calendars, current work and spend, or your agenda as `agenda.py view` prints it now (read only). A press changes
// nothing: it says what the real pane would do. The clock moves every half minute.

import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register } from 'claude-code'

import type { DataSource, Homes, RowActions, View } from '../types'
import { atOffset } from './agenda'
import { daysBetween, shiftDates } from './dates'
import { type Presses, drawPane } from './draw'
import { fillTestView, testExtra, yourExtra } from './extra'
import { VIEW } from './view.fixture'

const PANE = 'assist-prototype'
const TITLE = 'Assist (prototype)'
/** The installed assist skill's script; `view` only reads the agenda. */
const AGENDA = '/home/jsh/.claude/skills/assist/scripts/agenda.py'
const TICK_MS = 30_000
/** The test data's goal and session, named as a sidebar would; their pages don't exist. */
const TEST_HOMES: Homes = {
  'goal:orion-ready': { name: 'Orion readiness', link: 'https://claude.ai/code/session_test_orion' },
  'session:sess-1': { name: 'Orion readiness', link: 'https://claude.ai/code/session_test_orion' },
}

const source = atom({ plugin: 'assist-prototype', key: 'source' } as const, 'test' as DataSource)
const yours = atom({ plugin: 'assist-prototype', key: 'yours' } as const, null, { shape: 'view-1' })
const yoursError = atom({ plugin: 'assist-prototype', key: 'yoursError' } as const, null)
const tick = atom({ plugin: 'assist-prototype', key: 'tick' } as const, '')
const day = atom({ plugin: 'assist-prototype', key: 'day' } as const, null)
const month = atom({ plugin: 'assist-prototype', key: 'month' } as const, 0)
const shown = atom({ plugin: 'assist-prototype', key: 'shown' } as const, null)
const said = atom({ plugin: 'assist-prototype', key: 'said' } as const, null, { shape: 'said-1' })
const openedFor = atom({ plugin: 'assist-prototype', key: 'openedFor' } as const, null)
const rowActions = atom({ plugin: 'assist-prototype', key: 'rowActions' } as const, 'under' as RowActions)
const names = atom({ plugin: 'assist-prototype', key: 'names' } as const, {} as Homes, { shape: 'homes-1' })

type Engine = EngineInterface

/** Now on the wall clock in Oslo in winter, which is where the test data lives. */
function nowHere(): string {
  return atOffset(new Date().toISOString(), '+01:00')
}

async function readYours($: Engine): Promise<void> {
  try {
    const run = await $.process.run(['python3', AGENDA, 'view'], { timeoutMs: 20_000 })
    if (run.exitCode !== 0) {
      await update($, yoursError, () => (run.stderr || run.stdout).trim().slice(-300) || `agenda.py exited ${run.exitCode}`)
      return
    }
    const parsed = JSON.parse(run.stdout) as View
    await update($, yours, () => parsed)
    await update($, yoursError, () => null)
    const found = await $.process.run(['python3', '-c', HOMES], { timeoutMs: 20_000 })
    if (found.exitCode === 0) {
      const homes = JSON.parse(found.stdout) as Homes
      await update($, names, () => homes)
    }
  } catch (thrown) {
    await update($, yoursError, () => String(thrown).slice(0, 300))
  }
}

/** Each devbox session's name as the sidebar shows it, and its claude.ai page where Remote Control is on, keyed
 *  `session:<id>`; and each goal's, by the session that owns it, keyed `goal:<slug>`. The live record wins. */
const HOMES = `
import json, glob, os, pathlib
home = pathlib.Path.home()
records = {}
for path in glob.glob(str(home / '.claude/sessions/*.json')):
    try:
        record = json.load(open(path))
    except Exception:
        continue
    sid = record.get('sessionId')
    if not isinstance(sid, str):
        continue
    try:
        os.kill(int(record.get('pid') or 0), 0)
        alive = True
    except Exception:
        alive = False
    rank = (alive, record.get('updatedAt') or 0)
    if sid not in records or rank > records[sid][0]:
        records[sid] = (rank, record)
def entry(record):
    bridge = record.get('bridgeSessionId')
    return {'name': record.get('name') or os.path.basename(record.get('cwd') or ''),
            'link': f'https://claude.ai/code/{bridge}' if bridge else None}
out = {f'session:{sid}': entry(record) for sid, (_, record) in records.items()}
listed = home / '.cache/deliver/slots/goal-workspaces'
if listed.exists():
    for line in listed.read_text().splitlines():
        if line.strip():
            for path in pathlib.Path(line.strip()).glob('.deliver/goals/*/goal.json'):
                try:
                    goal = json.loads(path.read_text())
                except Exception:
                    continue
                if goal.get('owner') in records:
                    out['goal:' + str(goal.get('slug'))] = entry(records[goal['owner']][1])
print(json.dumps(out))
`

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    await $.command.register({ name: 'assist-prototype', description: 'PROTOTYPE: the assist pane in three columns' })
    await update($, tick, () => nowHere())
    $.clock.every(TICK_MS, () => {
      void (async () => {
        await update($, tick, () => nowHere())
        if ((await read($, source)) === 'yours') {
          await readYours($)
        }
      })()
    })
    const session = await $.session.id()
    if ((await read($, openedFor)) !== session) {
      await update($, openedFor, () => session)
      void $.ui.open({ id: PANE, title: TITLE })
    }
    return next(e)
  })

  on('command.run', { command: 'assist-prototype' }, async $ => {
    const opened = await $.ui.open({ id: PANE, title: TITLE })
    return {
      text: opened.isPlaced ? 'The prototype is open beside the chat.' : "The prototype pane can't be placed here.",
      isTextDisplayOnly: true,
    }
  })

  on('ui.render', { component: 'Pane', requestId: PANE }, async ($, e) => {
    const ui = $.ui.resolve(e)
    if (e.props.placement === 'widget') {
      const { Text } = ui
      return <Text>Assist prototype</Text>
    }
    const now = (await read($, tick)) || nowHere()
    const from = await read($, source)
    const real = await read($, yours)
    const isYours = from === 'yours' && !!real
    const view: View = isYours && real
      ? real
      : fillTestView({ ...shiftDates(VIEW, daysBetween(VIEW.now.slice(0, 10), now.slice(0, 10))), now }, now)
    const extra = isYours ? yourExtra(view, now) : testExtra(view, now)
    const presses: Presses = {
      say: async (text, canUndo) => void (await update($, said, () => ({ text, undo: canUndo }))),
      undo: async () => void (await update($, said, () => ({ text: 'Would undo that.', undo: false }))),
      show: async id => void (await update($, shown, () => id)),
      day: async date => void (await update($, day, () => date)),
      month: async delta => void (await update($, month, m => (m ?? 0) + delta)),
      rowActions: async to => void (await update($, rowActions, () => to)),
      source: async to => {
        await update($, source, () => to)
        await update($, shown, () => null)
        if (to === 'yours') {
          await readYours($)
        }
      },
    }
    const failure = from === 'yours' ? ((await read($, yoursError)) ?? (real ? null : 'Reading your agenda…')) : null
    return drawPane(ui, presses, {
      view,
      extra,
      now,
      day: await read($, day),
      month: await read($, month),
      shown: await read($, shown),
      said: await read($, said),
      source: from,
      rowActions: await read($, rowActions),
      homes: isYours ? await read($, names) : TEST_HOMES,
      columns: e.props.bodyColumns,
      error: failure,
    })
  })
}
