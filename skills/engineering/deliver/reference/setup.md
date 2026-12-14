# deliver setup

Writes the project profile and installs the role agents. Run once per workspace, again when the project changes, and once to migrate a profile written for the old `deliver` (plan, spec, run, close). **Slack and Linear on the devbox** and **the second model** (at the end) are set up once per machine, not per workspace.

## 1. Discover before asking

Look first; ask only what the workspace cannot tell you.

- An existing `docs/agents/delivery-profile.md`: carry every fact over. Drop what the new flow has no use for: spec roots, plan and spec rulings, the volume threshold, grants, lock directories, exclusive resources, the delivery log path, the external review tool, the UI hook.
- Tracker: `docs/agents/issue-tracker.md`, the MCP servers in the session, or files only. Its state names, including the ready state where intake finds tickets to build (added tickets are filed there), whether the risk labels exist, and the tools that move an issue, comment, create one and search open issues: the server that offers them and each tool's own name (`save_issue`). A claude.ai connector's full tool names carry an id that differs between Claude accounts, so record the full names as the ones last seen, not the only ones. On a machine the desktop app reaches over SSH, such as a devbox, the tracker's server is the one that runs on the machine (a plugin's, such as `plugin:linear:linear`), never a connector the app passes in: those answer only while the user's Mac does (**Slack and Linear on the devbox**, below).
- Repositories: every git repository in the workspace, its `origin` host, and which CLI is signed in (`az repos`, `gh`).
- Branches: the default branch, any long-lived branch the current work integrates into (CLAUDE.md, AGENTS.md, recent PR targets), branch policies and required builds, and which merge types the integration branch's policy allows (a batch PR wants a merge commit; squash-only is recorded as such).
- Deploy: pipeline definitions, whether a merge deploys by itself or runs are queued by hand, after-deploy steps.
- Test rungs: `package.json` scripts, solution and project files, validation ladders in CLAUDE.md, durations. The affected rung: a runner that finds the tests importing given files (Vitest's `related`, Jest's `--findRelatedTests`) takes the changed files; otherwise the test files that name a type the changed files declare, through `scripts/affected.py --tests --names`. Its `--shared` paths are the test support, configuration, project, package and migration files any test can depend on.
- Batch pipelines: validation pipelines with no pull-request-only step that can be queued on a batch branch (a `trigger: none` YAML pipeline usually can), what each covers, and the commands that queue one and read its result. What they don't cover stays in a `full-local` rung. Queuing them needs the user's yes when the profile's Never list forbids queueing pipelines; write the exception in the Never list. Tests that need a real database: how they are marked, the switch that runs them, how many a plain run skips, and every step that creates, migrates and drops such a database.
- Memory per rung: each rung's Slots, from its peak memory. Run the rung once through `scripts/slot.py --slots <slot.py count> --label <rung> -- <command>`, which holds every slot so nothing else runs beside it, and read the peak from `slot.py status`. Its Slots is that peak over 4 GiB, rounded up. A rung past half the slots gets its runner's worker count lowered until it fits, measured again, with the cap and its peak written under Worker caps. Test runners' defaults scale with cores, not memory, and Playwright starts half the cores' worth of browsers. Vitest's `vmThreads` and `vmForks` pools keep every finished test file's context in its worker until the worker's heap passes `vmMemoryLimit`, checked between files, and the default is the machine's memory over the worker count. So fewer workers don't lower a run's total, and above Node's heap cap for each thread (4.19 GiB on Node 24) a worker crashes before it is recycled. Give such a run `--vmMemoryLimit` well under that cap: on 2026-11-30 MemoryPage's suite reached 9 to 14.8 GB at 4 workers and crashed at 2. With a limit, more workers cost little memory and save time: `--maxWorkers=4 --vmMemoryLimit=1GiB` passed at 5.2 GiB in 98 s, and `--maxWorkers=2 --vmMemoryLimit=1.5GiB` at 4.7 GiB in 166 s. `--max-old-space-size` is the wrong knob: it fails a worker instead of recycling it. `slot.py` also sizes a command from the peaks of its last runs, so a rung nobody measured takes the right slots from its second run on; the column is what it takes on its first run, and never less.
- Sandbox: worktree directories, port ranges, database naming, per-worktree caches.
- Quality: standards documents, and where shared components, helpers and types live.
- Never: prohibitions in CLAUDE.md or AGENTS.md (databases, environments, secrets).

## 2. Interview the gaps

One round of numbered questions in the `grilling` format, each with a recommended answer, only for fields discovery left empty or ambiguous. Typical gaps: who may vote on a batch PR, the size thresholds, the risk labels, the deploy's after-steps.

## 3. Write the profile

Fill `templates/delivery-profile.md` and write it to `docs/agents/delivery-profile.md`. Every field is a fact or a complete command; "none" where it does not apply.

- Every command runs as written in an agent's shell, which is not a login shell. Check each command's program with `command -v` through the Bash tool, and write the full path of any that isn't on that PATH (for example `~/.dotnet/tools/sqlpackage`).
- A recipe of more than one step, such as creating, migrating and dropping a test database, becomes one script next to the profile. The script stops at its first failed step, prints what it did, and never prints a secret or a connection string. The profile names the script's commands. Agents otherwise re-derive such a recipe each time and retry it step by step.

## 4. Install the role agents

Remove any old `deliver-*` agents from the project's `.claude/agents/` (planner, plan-reviewer, judge, implementer-escalation, reviewer-spec, reviewer-standards, ticket-reviewer). Copy the five templates from `templates/agents/` (the three goal roles there, `deliver-quick-implementer`, `deliver-stand-in-reviewer` and `deliver-goal-planner`, are installed by `/pursue setup`, not here), keeping their frontmatter (`model`, `effort`, `tools`, `disallowedTools`). Replace each `{profile extract}` marker with the profile fields it names, and every `scripts/` reference with the absolute path of the installed skill's `scripts/` directory. Add no other project prose; the templates are the contract and the profile is the data.

On a workspace whose agents exist already, `scripts/agents.py update` does this except for the Profile sections, which it keeps. It backs up the old files and prints the profile fields each template asks for, so check each Profile section against them. `scripts/agents.py check` shows whether the agents match the templates, and every run checks it at step 0.

A workflow spawns only the agents its session has registered, and a running session may not see agents installed after it started. After installing or changing them, start `/deliver` in a new session. The frontmatter's `model` and `effort` are each role's defaults, which `scripts/workflow.py render` reads; keep them as the templates have them. A workspace that wants other models or efforts sets them in the profile's Agents table, which a later setup carries over, and never in these files, which a later setup overwrites. Run `scripts/workflow.py settings` from the workspace root to check the table: it prints what each role runs on and exits 1 on a role, model or effort it can't use.

## 5. Check the settings

Read `~/.claude/settings.json` and the workspace's `.claude/settings.local.json`. Recommend, and set only with the user's yes:

- `autoCompactWindow: 300000` in the workspace's `.claude/settings.local.json` (ADR 0012). Every call re-reads the context, so a goal session or orchestrator that grows to 500k pays for it on each wake. A workflow agent ignores the field in its frontmatter and takes its session's window, so the workspace is the narrowest place this works, and every session and agent in it shares the window. Leave the user setting as it is: it still covers every other workspace. A workspace set to 500000 by an earlier setup (ADR 0004) moves to 300000. Merge the key into the file and keep everything else in it. A session started before the file existed may not load it, so the next `/deliver` starts in a new session;
- `autoContinueAtUsageLimit: true` in the user settings, so a batch waits out a 5-hour limit and continues on its own.

Then run `scripts/usage.py --max-age 0`. It reads plan usage from this machine's own `claude`, and should print a reading. Exit 4 means that `claude` isn't signed in: the user runs `claude` in a terminal on the machine and signs in there. Without a reading, a run's budget is a ticket count.

## 6. The state directory

Create `.deliver/` at the workspace root. If the workspace root is a git repository, add `.deliver/` to `.git/info/exclude`; it is never committed. A deliver-v1 workspace already has one: leave its directories (plans, specs, rulings, grants, locks, briefs, batches, reports) as they are. Its `state.json` is archived by the first `state.py init`.

## 7. Report

What was discovered, what was asked, the profile path, the installed agents, the settings changed, and anything the user should verify by hand (a CLI not signed in, a pipeline id guessed from a name).

## Slack and Linear on the devbox

Once per machine whose sessions the desktop app runs over SSH, such as a devbox (ADR 0010). The app passes such a session the connectors of the user's claude.ai account, and every call to them goes through the user's Mac, so they fail while it sleeps. MCP servers that run on the machine don't. Never sign in to Slack or Linear for the user.

1. **Install the plugins** the workspaces use: `claude plugin install slack@claude-plugins-official` and `claude plugin install linear@claude-plugins-official`. `claude mcp list` then shows `plugin:slack:slack` and `plugin:linear:linear`.
2. **The user signs in** to each in a terminal on this machine: they run `claude`, type `/mcp`, pick the plugin's server and choose Authenticate. `claude mcp list` then shows both as connected.
3. **Find the app's connectors.** In a session the desktop app started on this machine, search the tools for `save_issue` and `slack_read_thread`. A plugin's tools carry its name (`mcp__plugin_linear_linear__save_issue`). The app's connectors carry the account's connector id, a UUID (`mcp__9f482577-…__save_issue`), and `claude mcp list` on the machine doesn't list them, because the machine doesn't configure them. Note each server that is both. A server the machine configures itself is never one of them, whatever tools it offers.
4. **Wait for the running sessions.** A plugin reaches a session when the session starts or restarts, so the sessions already running when it was installed don't have it. Hiding a connector takes it out of those sessions at once, and they would be left without that service. Hide a connector only once every running session that uses it has restarted since its plugin was installed. `/reload-plugins` doesn't do it: it reloads a plugin's skills and agents, and its MCP server only in the next session. To restart a session the desktop app runs on this machine, wait until nothing of its own is running (a goal session says so when asked), stop its `ccd-cli` process, the one whose arguments hold `--resume=<its session id>`, and send the session a message: the app starts a new process for it, which has the plugin. Its session crons come through the restart.
5. **Hide them**: add `mcp__<id>` for each connector found in step 3 to `permissions.deny` in `~/.claude/settings.json`, merged into what is there. Sessions on the machine lose those tools at once and keep the plugins'.
6. **Profiles**: in each workspace's delivery profile whose tracker adapter is `linear-mcp`, the Write tools line names `plugin:linear:linear` as the server, and its full names become the plugin's (`mcp__plugin_linear_linear__save_issue`). Drop any note that the tracker comes through the claude.ai connector.

To check it, start a session from the desktop app on this machine: searching its tools for `save_issue` and `slack_read_thread` finds only the plugins'.

## The second model

Once per machine, when the user asks to turn on reviews by the second model (ADR 0011): Codex on their ChatGPT subscription. It covers every workspace and session on the machine, and it is off until the last step. While it is off, nothing here has run, and every review runs on Claude. Run the scripts from this skill's installed `scripts/` directory. Never sign in to Codex or any OpenAI service yourself, and never ask the user for a code or a password in the chat: they sign in in a terminal on the machine.

1. **Install the Codex CLI**: `npm install -g @openai/codex`, then check that `command -v codex` finds it from the Bash tool, whose shell isn't a login shell (with mise, run `mise reshim`). `codex --version` should print 0.177.4 or later: `codex.py` relies on the `exec` flags, `--output-schema` and session-file rate limits that came in 0.175.0, and 0.175.0 refuses `gpt-6.3-astra` on a ChatGPT sign-in where 0.177.4 runs it (14 December 2026). `npm install -g @openai/codex@latest` upgrades it, best while no review runs. Codex's Linux sandbox needs `bwrap`; `codex sandbox --permission-profile :workspace --cd /tmp -- true` exits 0 when it works.
2. **Keep the sign-in in a file.** Put `cli_auth_credentials_store = "file"` in `~/.codex/config.toml`, so the sign-in is `~/.codex/auth.json`, which Codex locks while it refreshes a token and `codex.py` watches for a new sign-in.
3. **The user signs in.** They enable device code sign-in in ChatGPT's security settings (Settings, Security), then run `codex login --device-auth` in a terminal on this machine and follow its link. `codex login status` then prints `Logged in using ChatGPT`.
4. **The model.** The switch defaults to `gpt-6.3-astra`, the catalog's most capable model, at high reasoning. `codex debug models` lists the catalog the signed-in CLI uses; when its most capable model is another, give it to the warm-up as `--model <id>`, which makes it the switch's model for the test and for every review.
5. **Warm up**: `codex.py warm-up [--model <id>]`. One short run on the fresh `CODEX_HOME`, so its first-run setup happens before two runs share it.
6. **The parallel test**: `codex.py parallel-test --repo <a repository in a workspace>`. It reviews that repository's last three commits three times at once on the one sign-in, the way parallel reviews will, and takes a few minutes. When it passes, go on. When a run fails on its sign-in, each review slot needs a sign-in of its own. Per extra slot, with `<dir>` such as `~/.codex-2`: the same `config.toml` line in `<dir>`, the user's `CODEX_HOME=<dir> codex login --device-auth`, and `codex.py warm-up --home <dir>`. Then step 7 names every home: `codex.py on --home ~/.codex --home ~/.codex-2 ...`, and each review holds one home while it runs, skipping a home whose sign-in has expired. When the test says no token was refreshed while it ran, it passed without testing the lock; the first real reviews keep testing it, and `codex.py status` reports a sign-in that failed while another review shared its home.
7. **Turn it on**: `codex.py on [--home <dir>]...`. It refuses until every home is signed in and warmed up, and, with one home, until the parallel test has passed. There is no role agent to install: the wrapper that runs each review comes from this skill's `templates/second-model/`, so workspaces need no new agent files, and sessions already running pick the switch up at their next review.

`codex.py status` shows the switch, each home's sign-in, the parallel test, Codex's weekly reading, which model reviews now and why, and the last runs. `codex.py off` turns it off and keeps the settings; every review then runs on Claude again. When the sign-in expires, runs say so and fall back to Claude, and the user signs in again as in step 3.
