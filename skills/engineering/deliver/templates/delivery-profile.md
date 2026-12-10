# Delivery profile

Read by `/deliver`; written by `/deliver setup`. Every field is a fact or a copy-pasteable command with placeholders in braces. Write "none" where a field does not apply, so a reader knows it was considered. A sentence about a pipeline, a policy or a gate names the file and line that makes it true.

## Workspace

- Workspace root (holds `.deliver/`): {path}
- ADR location: {path; say if no repository tracks it}

## Tracker

- Adapter: {linear-mcp | github-issues | files}
- Team: {value}
- Ticket id pattern: {for example ATE-123}
- States: ready {name} (where intake finds tickets to build, and where the run files added tickets); in progress {name}; in review {name}; done {name}; backlog {name}
- Write tools (the tracker clerk's): {the server and each tool's own name for moving, commenting on, creating and searching issues, then the full names last seen (`mcp__<id>__<tool>`; a claude.ai connector's id differs between accounts, and the run finds the current one) | none for a files tracker}
- Risk labels: {risk:auth, risk:concurrency, risk:migration, risk:data-loss}; created by `/deliver` if missing: {yes | no}

## Repositories

One block per repository, in delivery order (the first one's batch PR merges first).

### {name}

- Path: {path}
- Host: {azure-devops | github}; organisation, project and repository exactly as the CLI needs them: {values}
- Integration branch: {branch} (`/deliver --into` overrides it per run)
- Batch branch pattern: `batch/{slug}`
- Ticket branch pattern: `{feature/{ticket}}`
- Fix branch pattern: `fix/{slug}`
- Create PR: `{command with {branch} {target} {title} {body}}`
- PR status (CI and policy builds): `{command with {pr}}`; done when {field and value}
- Vote: `{command}`; who may vote: {the creator's vote counts | a named reviewer, which makes it a stop}
- Complete batch PR: `{command}` (strategy: merge commit or squash, the policy that allows it, and who chose it. With squash, the ticket commits leave the integration branch's history, and the PR description becomes the commit message)
  - By hand, when the permission check refuses the orchestrator's vote: {the option to pick in the host's completion dialog, and the boxes to leave off}
- Required policy builds: {pipeline and the file:line that requires it | none}
- Deploy: {automatic on merge to the integration branch | queued by hand}
  - Queue: `{command}` {or none}
  - Watch: `{command with {run-id} or by commit}`; succeeded when {field and value}
  - After deploy: {steps, e.g. a reseed pipeline, with commands | none}
- PR description limit: {characters}
- Sweep: `scripts/sweep.py --path {path} {host arguments, every one the host needs: --host azure-devops --org {url} --project {project} --repo {repo}, or --host github --repo {owner/name}}`

## Test rungs

| Rung | Repository | Command | Duration | Slots |
|---|---|---|---|---|
| targeted | {repo} | `{command with {file}}` | {seconds} | {1} |
| affected | {repo} | `{command with {selection}}` | {seconds} | {1} |
| unit | {repo} | `{command}` | {seconds} | {n} |
| full | {repo} | `{command}` | {minutes} | {n} |
| full-local | {repo} | `{the part of the full rung the batch pipelines don't run}` {or no row} | {minutes} | {n} |

- Slots: the machine's heavy-job slots (`scripts/slot.py`, about 4 GiB each) that a rung's command holds while it runs, from its peak memory run alone: {per rung, the peak and the date it was measured}. Agents run a rung by name, `run-quiet.sh --rung <repository> <rung> [--set <name>=<value>]`, which reads its command, a `{name}` placeholder filled by each `--set`, and its Slots from this table (the first code span in the Command cell; write a `|` inside it as `\|`); `slot.py` takes more when the command's last runs peaked higher, or two of the rung's last five did. A `{file}` placeholder takes test files or folders that exist: a test runner reads any other word as a filter, which can match the whole suite, so `rung.py` refuses it.
- Affected selection, {repo}: `{scripts/affected.py arguments: --sources <globs> --shared <paths that can affect any test> [--tests <dir> --names '<regex whose first group is a declared name>' --item '<the runner's filter for {stem}>' --join '<separator>']}`. The affected rung puts the selection in `{selection}`, and runs the unit rung instead when a shared path changed or the selection is too wide (ADR 0007). `{path}` items come shell-quoted, so leave `{selection}` bare for them; quote it for items joined into one filter (`--filter "{selection}"`).
- Batch pipelines, {repo}: {the host's validation pipelines that can run on a batch branch and what they cover | none}. Queue: `{command with {branch}}`. Watch: `{command with {run}}`, done when {the field and value}. They take the full rung's place for what they cover; `full-local` runs the rest.

- Typechecks, formatter, linters (all must pass on a final head): `{commands}`
- Invariants (each a command that fails loudly): `{commands | none}`
- Worker caps: the flags that keep each runner inside its rung's slots, with the peak at that cap: {for example `--maxWorkers=2` (3.1 GiB), `--workers=2` (3.8 GiB with the dev server)}
- Known flakes and how to attribute them: {list | none}
- Database-backed tests: {how they are marked, the switch that runs them (for example an environment variable naming a migrated database) and what the rungs do without it, e.g. report them as skipped | none}

## Sandbox

- Worktree path pattern: `{repo}/.worktrees/{ticket}`; orchestrator scratch: `{repo}/.worktrees/batch-{slug}`; fixer: `{repo}/.worktrees/fix-{slug}`
- Port ranges: {per purpose}
- Dev servers: `{command with {port}}`; an agent starts one only through `slot.py`, on its assigned port, and stops it before it reports. A browser test's own web server runs inside its test command's slot.
- Database naming: {pattern per ticket, fixer, correctness reviewer and batch | none}
- Test database: create and migrate `{script command with {database} and {worktree}}`; run a command against it `{script command with {database} and {command}}`; drop `{script command with {database}}`. One script that stops at its first failed step and never prints a connection string {| none}
- Cache directories that must be per worktree: {list}
- Dependency install: `{command}`; symlink rule: {text}
- Silence threshold before a liveness check: {minutes}

## Quality

- Standards documents: {paths | none}
- Shared-code locations reviewers search for reuse: {paths, e.g. components/ui, src/lib}
- File size threshold: {400} lines; function size threshold: {50} lines

## Agents

The model and effort each role runs on in this workspace. `default` keeps the role agent's frontmatter (`scripts/workflow.py settings` shows it); a run can override any cell for its batch. A model is an alias (opus, sonnet, haiku, fable) or a `claude-` id; an effort is low, medium, high, xhigh or max, and Haiku 4.5 takes none.

| Role | Model | Effort |
|---|---|---|
| implementer | default | default |
| correctness-reviewer | default | default |
| quality-reviewer | default | default |
| fixer | default | default |
| tracker-clerk | default | default |
| quick-implementer | default | default |
| stand-in-reviewer | default | default |
| goal-planner | default | default |
| review-wrapper | default | default |

Quick-implementer, stand-in-reviewer and goal-planner are the goal roles, which only a goal session (`/pursue`) spawns; leave them out where pursue isn't set up. The review wrapper runs each review on the second model while the machine's switch is on (`scripts/codex.py status`); its default comes from the skill's `templates/second-model/review-wrapper.md`, as no agent file holds it.

## Goals

Read by `/pursue`; written by its setup. "none" where a field does not apply.

- Review bot on pull requests: {CodeRabbit | none}; it reviewed a head when {for example a comment naming the head's short sha}; its rate-limit notice reads {text}; allowance {reviews per hour per pushing user}
- Bot threads: list `{command with {pr}}`; reply `{command with {pr} {thread} {text}}`; resolve `{command with {pr} {thread}}`
- Local bot review, before a pull request opens: `{command run in the scratch worktree, with {base}}` | none (the stand-in reviewer covers quick batches)
- Promotion, per later environment: {integration branch} to {branch} ({environment}); create PR `{command}`; completed by {the orchestrator, on the user's answer | the user}; deploy watch `{command}`; after promotion: {steps | none}; rules: {file and line, e.g. the AGENTS.md section on promotion}
- Revert a batch merge: `{commands: a branch from the integration head, git revert -m 1 {merge sha}, the PR command}`
- Daily pace: {20}% of the weekly limit per working day; working days {Mon-Fri}; the working day starts at {07:00}
- Merge rounds: at least {2} hours apart; a ready pull request waits up to {1} hour for the other open batch
- Batch pull requests in a goal session: {completed by the orchestrator under merge authority, in merge rounds, overriding the by-hand rule under Complete batch PR | completed by hand as above}
- Merge authority: allow rules in `.claude/settings.local.json`: {the exact rules | none yet}; the workspace's AGENTS.md {allows a goal session to vote and complete (file:line) | not yet changed}

## Never

What no agent does in this project, beyond the skill's own rules: {e.g. touch the user's local database, target test or prod branches, queue prod deploys, print .env values}

## Cleanup

- Protected branches never deleted: {list}
- Worktrees never removed: {list}

## Cost baseline

- {figures to compare `.deliver/costs.md` against, or none}
