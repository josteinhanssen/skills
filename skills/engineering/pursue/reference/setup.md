# pursue setup

Gets a deliver workspace ready for goal sessions. Run `/deliver setup` first: a goal session needs the delivery profile and deliver's five role agents. Run this once per workspace, and again when the skill changes its goal roles or the profile's Goals section. Reviews on the second model are set up once per machine, in deliver's `reference/setup.md`, The second model; a goal session needs nothing more for them.

## Check

Every goal session runs this list at its start (`reference/goal.md`, step 1), and this setup fixes what it finds:

1. `docs/agents/delivery-profile.md` exists, and has a `## Goals` section with every field filled or "none".
2. `DELIVER/scripts/agents.py check --goal` exits 0: the five deliver roles and the three goal roles (`deliver-quick-implementer`, `deliver-stand-in-reviewer`, `deliver-goal-planner`) match the templates.
3. The workspace's `.claude/settings.local.json` allows the vote and completion commands that the profile's repository blocks name (Merge authority, below).
4. The review bot's CLI, when the profile names one, runs: `command -v` finds it, and a dry review in a clean worktree returns without asking for a sign-in.
5. `autoCompactWindow` and `autoContinueAtUsageLimit` are set as deliver's setup says.
6. `DELIVER/scripts/usage.py --max-age 0` prints a reading. Exit 4 means this machine's own `claude` isn't signed in: the user runs `claude` in a terminal on the machine and signs in there. Goal sessions read plan usage this way, never through the desktop app.
7. On a machine the desktop app reaches over SSH, such as a devbox, Slack and Linear come from the machine's own servers: searching this session's tools for `save_issue` and `slack_read_thread` finds only the plugins' (`mcp__plugin_linear_linear__…`, `mcp__plugin_slack_slack__…`). When the app's connectors show up too, or the plugins are missing, follow deliver's `reference/setup.md`, **Slack and Linear on the devbox**: a goal session must not depend on the user's Mac being awake (ADR 0010).
8. The Stop hook ran in an earlier goal session in this workspace, or this is the first one (Stop hook, below).

## 1. The goal roles

Copy `DELIVER/templates/agents/deliver-quick-implementer.md`, `deliver-stand-in-reviewer.md` and `deliver-goal-planner.md` into the workspace's `.claude/agents/`, as deliver's setup step 4 does. Keep their frontmatter, replace each `{profile extract}` marker with the profile fields it names, and give every `scripts/` reference the absolute path of the installed deliver skill's `scripts/` directory. Add their rows to the profile's Agents table as `default`.

A session registers its agents when it starts, so a goal that needs a role installed after its session started runs in a new session.

## 2. The profile's Goals section

Fill the `## Goals` section of `DELIVER/templates/delivery-profile.md` into the workspace's profile. Discover first, then ask only what discovery leaves open, in one round of numbered questions with a recommendation each:

- **Review bot**: whether pull requests get an automatic review (CodeRabbit's summary comment on a recent pull request shows it), how to tell it reviewed a given head (CodeRabbit names the head's short sha), its rate-limit notice, and the commands that list, answer and resolve its threads. In Azure DevOps that is `az devops invoke` on `pullRequestThreads`, written to a file and summarized, never printed whole.
- **Local bot review**: the CLI command that reviews a branch against a base with no pull request (CodeRabbit's CLI: `coderabbit --base <branch>`, unattended with an API key; check its flags with `--help`). Its API key is a secret: the user installs and signs in to it. Until they have, write "none", and the stand-in reviewer covers quick batches.
- **Promotion**: each later environment's branch, the pull request command, who may complete it, the pipeline that deploys it, and the steps after it. Read the workspace's AGENTS.md or CLAUDE.md for promotion rules.
- **Revert**: the commands that revert a batch's merge on a branch from the integration head and open its pull request.
- **Daily pace**, **merge rounds**, **merge authority**: the defaults unless the user says otherwise. When the profile says batch pull requests are completed by hand, the Goals section records that a goal session completes them under merge authority instead, and a plain `/deliver` run keeps the by-hand rule.

## 3. Merge authority

The orchestrator votes on and completes its own batch pull requests, so Claude Code's auto mode would refuse the vote as self-approval. Allow rules resolve before the auto-mode classifier, so a narrow rule for each command lets them through; CLAUDE.md and AGENTS.md grant nothing. Auto mode drops broad rules, so each rule names the command, not the program.

Propose, and add only with the user's yes, rules like these to `WS/.claude/settings.local.json` (`permissions.allow`), merged into what is there:

```json
"Bash(az repos pr set-vote *)",
"Bash(az repos pr update * --status completed *)"
```

Use the profile's own vote and completion commands as the prefixes, one rule each. A `settings.local.json` that git tracks is held until the user trusts the folder, so check that it isn't tracked.

When the workspace's AGENTS.md (or CLAUDE.md) says agents never vote on or complete pull requests, the rule and the document disagree. Draft the change as a quick ticket for the user's first goal in that workspace, one sentence such as: "A goal session that <the user> started under `/pursue` may vote on and complete its own batch pull requests into `main`, and completes them back to back in merge rounds." People and other agents read that document, and it should say what happens on `main`. Until the ticket merges, the profile's Goals section records that AGENTS.md hasn't changed.

## 4. The Stop hook

`SKILL.md`'s frontmatter registers the Stop hook when the skill is invoked. Each run of the hook writes `hook.lastSeenAt` into the goal. When a goal's heartbeat reports that the hook never ran, the frontmatter hook didn't register (for example, when the model invoked the skill rather than the user). Then propose, with the user's yes, the same hook in `WS/.claude/settings.local.json`:

```json
"hooks": {
  "Stop": [
    { "hooks": [ { "type": "command", "command": "f=\"$HOME/.claude/skills/pursue/scripts/stop-hook.py\"; [ -f \"$f\" ] && python3 \"$f\"; exit 0" } ] }
  ]
}
```

Use the path the skill is installed at. The `[ -f ]` guard and `exit 0` matter: a Stop hook that exits 2 blocks every stop, and a missing script would make `python3` exit 2. The hook does nothing in a session that drives no goal. A session loads its settings when it starts, so the hook applies to the next session; until then the heartbeat alone keeps the goal going.

## 5. The goal view (optional)

The goal view is a Claude Code mod in this skill's `view/` folder. It draws a pane beside the chat (the right sidebar in Claude Desktop): the goal and its phase, the open questions one at a time with a button per option, the batches, the next merge round or wait, usage against the cap, and the goal's recent events. It reads `goal.py view` every 15 seconds while the goal is live, after each goal or deliver script the session runs, and at the end of each turn, and it raises a toast for each new open question. It opens by itself the first time a session reads a goal it drives, and `/pursue-view` opens it again. A press sends the answer as a message in the user's name (`reference/goal.md`, Answers from the goal view), so the orchestrator applies it as it applies any answer. In a project with no `.deliver/goals/` it reads nothing.

A mod runs on the machine its session runs on; Claude Desktop only draws it. Install it where the sessions run:

- Claude Desktop on one machine with sessions over SSH on another, such as a devbox: on the devbox.
- Sessions that Claude Desktop runs on its own machine: on that machine.
- Both: on both.

Offer it once; it's the user's choice. With their yes, on each machine, add the installed skill's `view` folder to `CLAUDE_CODE_PLUGIN_DIRS` in the `env` block of `~/.claude/settings.json`, merged into what is there (several folders are separated by `:`):

```json
"env": { "CLAUDE_CODE_PLUGIN_DIRS": "~/.claude/skills/pursue/view" }
```

Use the path the skill is installed at. The view runs the skill's own `scripts/goal.py`, so that machine needs the pursue skill installed and a `python3` of 3.9 or later. Sessions started after the change load it. The view lives in the skill's folder, so installing a new version of the skill updates it for the sessions started after that. To check it, run `claude plugin validate <that folder>`, then `/pursue-view` in a new session in a goal workspace: the pane opens.

## 6. Report

What was found, what was asked, what was changed (agents, profile fields, settings, the goal view and on which machine), and what the user still has to do by hand (the bot's API key, the AGENTS.md ticket).
