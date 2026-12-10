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
// SECOND is null unless the second model reviews for some of this step's agent types (ADR 0011).
// Such an agent comes with briefFile (the absolute path of its brief) instead of brief, and with
// worktrees ([{repo, path, head}]) for the review to work in. A wrapper agent labelled
// `<label> · <model>` runs the review through SECOND.command and returns its report. The wrapper
// is no installed agent type: its instructions, model and effort come from the skill's
// templates/second-model/review-wrapper.md, rendered in, so a session that started before the
// switch went on can run it. When the report starts with UNAVAILABLE, or the wrapper ends without
// one, the Claude agent of that type reviews in its place under the plain label, with the same
// brief, unless args.atCap is set: at a goal's daily cap a Claude review waits for the next working
// day. The result then holds both labels.
const PHASE = __PHASE__
const ROLES = __ROLES__
const SECOND = __SECOND__
const UNAVAILABLE = 'SECOND MODEL UNAVAILABLE'

const agents = typeof args.agents === 'string' ? JSON.parse(args.agents) : args.agents
const onSecond = a => Boolean(SECOND && SECOND.agentTypes.includes(a.agentType))
for (const a of agents) {
  if (!ROLES[a.agentType]) throw new Error(`agent type ${a.agentType} was not rendered into this script`)
  if (onSecond(a) && !a.briefFile) throw new Error(`${a.label} reviews on the second model: give it briefFile, not brief`)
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
    '--brief', a.briefFile, '--runs', SECOND.runs, '--agents-dir', SECOND.agentsDir]
  for (const w of a.worktrees || []) words.push('--worktree', w.repo, w.path, w.head)
  let report = null
  try {
    report = await agent(`${SECOND.wrapper.prompt}\n\nThe command:\n\n${words.map(quote).join(' ')}`,
      { label, phase: PHASE, ...SECOND.wrapper.settings })
  } catch (error) {
    report = `${UNAVAILABLE}: the wrapper agent failed: ${error && error.message ? error.message : error}`
  }
  if (report && !report.trimStart().startsWith(UNAVAILABLE)) return [[label, report]]
  const why = report ? report.trim().split('\n')[0] : `${UNAVAILABLE}: the wrapper ended without a report`
  if (args.atCap) {
    log(`${a.label}: ${why}. At the daily cap, so Claude doesn't review in its place today.`)
    return [[label, why]]
  }
  log(`${a.label}: ${why}. Claude reviews in its place.`)
  return [[label, why], [a.label, (await claude(a)) ?? null]]
}

phase(PHASE)
const results = await parallel(agents.map(a => () =>
  onSecond(a) ? secondModel(a) : claude(a).then(report => [[a.label, report ?? null]])))
return Object.fromEntries(results.flatMap((pairs, i) => pairs ?? [[agents[i].label, null]]))
