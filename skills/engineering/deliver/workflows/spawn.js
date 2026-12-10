export const meta = {
  name: __NAME__,
  description: __DESCRIPTION__,
  phases: [{ title: __PHASE__ }],
}

// One deliver spawn point, rendered by scripts/workflow.py, which fills in the literals above and
// ROLES and SECOND below. args.agents lists the agents to run side by side: [{label, agentType, brief}].
// ROLES holds the model and effort each agent type runs on (`workflow.py settings`): a workflow
// agent otherwise runs on the session's, whatever its agent type says. Returns {label: final
// report}, with null for an agent that ended without one.
//
// SECOND is null unless the machine's second-model switch is on and some of this step's agent types
// review (ADR 0011). Such an agent comes with briefFile (the absolute path of its brief) instead of
// brief, and with worktrees ([{repo, head}]), from which the review makes worktrees of its own. A
// wrapper agent labelled `<label> · <model>` runs the review through SECOND.command, which also
// saves the report to SECOND.runs/<label>.md, and returns it. The wrapper is no installed agent
// type: its instructions, model and effort come from the skill's
// templates/second-model/review-wrapper.md, rendered in, so a session that started before the
// switch went on can run it. When the report is an UNAVAILABLE line, or the wrapper ends without
// one, the Claude agent of that type reviews in its place under the plain label, with the same
// brief. The result then holds both labels. SECOND.unavailable, set when render found Codex unable
// to review, sends those agents straight to Claude. Either way, args.atCap holds the Claude review
// back: at a goal's daily cap it waits for the next working day.
const PHASE = __PHASE__
const ROLES = __ROLES__
const SECOND = __SECOND__
const UNAVAILABLE = 'SECOND MODEL UNAVAILABLE'

const agents = typeof args.agents === 'string' ? JSON.parse(args.agents) : args.agents
const reviews = a => Boolean(SECOND && SECOND.agentTypes.includes(a.agentType))
const onSecond = a => reviews(a) && !SECOND.unavailable
for (const a of agents) {
  if (!ROLES[a.agentType]) throw new Error(`agent type ${a.agentType} was not rendered into this script`)
  if (onSecond(a) && !a.briefFile) throw new Error(`${a.label} reviews on the second model: give it briefFile, not brief`)
  if (onSecond(a) && !(Array.isArray(a.worktrees) && a.worktrees.length && a.worktrees.every(w => w.repo && w.head))) {
    throw new Error(`${a.label} reviews on the second model: give it worktrees, [{repo, head}] per repository`)
  }
  if (!a.brief && !a.briefFile) throw new Error(`${a.label} has neither brief nor briefFile`)
}

const quote = word => `'${String(word).replace(/'/g, `'\\''`)}'`

function claude(a) {
  const brief = a.brief || `Your brief is in ${a.briefFile}. Read that file first: it is your whole brief.`
  return agent(brief, { label: a.label, phase: PHASE, agentType: a.agentType, ...ROLES[a.agentType] })
}

async function secondModel(a) {
  const label = `${a.label} · ${SECOND.model}`
  const words = [SECOND.command, 'review', '--agent-type', a.agentType, '--label', a.label, '--slug', SECOND.slug,
    '--brief', a.briefFile, '--runs', SECOND.runs, '--agents-dir', SECOND.agentsDir, '--out', `${SECOND.runs}/${a.label}.md`]
  for (const w of a.worktrees) words.push('--worktree', w.repo, w.head)
  let report = null
  try {
    report = await agent(`${SECOND.wrapper.prompt}\n\nThe command:\n\n${words.map(quote).join(' ')}`,
      { label, phase: PHASE, ...SECOND.wrapper.settings })
  } catch (error) {
    report = `${UNAVAILABLE}: the wrapper agent failed: ${error && error.message ? error.message : error}`
  }
  // Every report codex.py renders has a `Reviewed by:` line, and its UNAVAILABLE line comes alone. So
  // without that line, a line starting UNAVAILABLE means Codex didn't review, even when the wrapper adds
  // words around it; with it, the line is Codex quoting the code it reviewed.
  const lines = report ? report.split('\n').map(line => line.trim()) : []
  const unavailable = !lines.some(line => line.startsWith('Reviewed by: ')) && lines.find(line => line.startsWith(UNAVAILABLE))
  if (report && !unavailable) return [[label, report]]
  const why = unavailable || `${UNAVAILABLE}: the wrapper ended without a report`
  return [[label, why], ...(await inPlace(a, why))]
}

// Claude's review where Codex can't, or, at the daily cap, none until the next working day.
async function inPlace(a, why) {
  if (args.atCap) {
    log(`${a.label}: ${why}. At the daily cap, so Claude doesn't review in its place today.`)
    return []
  }
  log(`${a.label}: ${why}. Claude reviews in its place.`)
  return [[a.label, (await claude(a)) ?? null]]
}

phase(PHASE)
const results = await parallel(agents.map(a => () =>
  onSecond(a) ? secondModel(a)
    : reviews(a) ? inPlace(a, `${UNAVAILABLE}: ${SECOND.unavailable}`).then(pairs => pairs.length ? pairs : [[a.label, `${UNAVAILABLE}: ${SECOND.unavailable}`]])
      : claude(a).then(report => [[a.label, report ?? null]])))
return Object.fromEntries(results.flatMap((pairs, i) => pairs ?? [[agents[i].label, null]]))
