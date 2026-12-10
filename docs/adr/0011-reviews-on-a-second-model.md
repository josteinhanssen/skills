---
status: accepted
---

# Reviews run on a second model, Codex on the user's ChatGPT subscription, and Claude reviews when it can't

The user runs many goal sessions in parallel and keeps reaching Claude's weekly limit. From 3 to 10 December 2026, reviews spent about 16.5 of the roughly 99 points of the weekly limit used that week: the final review 10.7, confirm passes 2.8, colleagues' pull requests 1.4, the stand-in reviewer 1.0 and `/code-review` 0.8. Implementers, orchestrators and fixers spent the rest. A reviewer from the same model family as the writer also shares its blind spots. The words are defined in the [glossary](../../CONTEXT.md): second model, spot check, daily pace.

## Decisions

- **The second model does every review.** The final review's correctness and quality reviewers, the confirm pass, the stand-in reviewer, the user's `/code-review` and the reviews of colleagues' pull requests. Claude still orchestrates, implements and fixes. The fixer still disputes a finding it judges wrong, so Claude checks every finding the second model raises.
- **Codex on a ChatGPT Pro subscription.** The user signs in to the Codex CLI on the devbox with their ChatGPT account, on the $100 tier to start. Reviews run with `codex exec`, which is non-interactive, with an output schema that keeps each role's findings format. Codex uses its strongest model at high reasoning. OpenAI allows a ChatGPT sign-in for automation on trusted private infrastructure, which the devbox is.
- **Off until the user signs in.** The expense waits for approval, so this is built switched off. While the switch is off or the devbox has no Codex sign-in, every review runs on Claude as before.
- **Claude reviews when Codex can't.** When Codex is at its limit, its sign-in has expired or a run fails, the Claude agent for that role reviews in its place, without asking. The batch's state and its cost row record which model reviewed. An expired sign-in also becomes an open question in a goal session, and a line in a run's output, because only the user can sign in again.
- **A wrapper agent keeps the workflow view.** Each Codex review runs from a small Haiku agent in the review's workflow ([0003](0003-agents-run-in-workflows.md)), labelled with the model. It starts the review, waits for it, and returns Codex's findings as its final message. The background tasks keep a row per reviewer, and saving reports, cost rows and continuations work as they do for Claude's reviewers.
- **Codex may prove a finding.** As the Opus correctness reviewer does, it gets a worktree, port and database of its own, and runs builds and tests through the heavy-job slots ([0006](0006-heavy-jobs-wait-for-a-slot.md)). It runs in Codex's workspace-write sandbox, with its worktree and the slots' directory writable.
- **Parallel on one sign-in.** Codex reviews run side by side with no queue. Since version 0.167, Codex locks its sign-in file while it refreshes a token, and a three-process run on Linux held for four hours. The first reviews after the user signs in test several at once. If one fails on its sign-in, each review slot gets a sign-in of its own, which is the pattern OpenAI's CI guide describes.
- **At the daily cap, the second model still reviews.** The daily pace counts Claude's limit, and a Codex review spends only its wrapper. A Claude review standing in for Codex waits for the next working day, like any other new work.
- **Findings carry their model.** Every finding records the model that raised it and the fixer's verdict: fixed, disputed or too big. That shows how often each model is wrong, though not what it misses.
- **Spot checks when the user asks.** A spot check runs Claude's review on a batch the second model reviewed, reports the comparison to the user and changes nothing on the batch.
- **A fork of `code-review`.** The user's `/code-review` came from outside this repository. A fork here keeps its two axes, standards and spec, runs them on the second model, and takes a colleague's pull request branch. A spot check runs it with Claude.

## Considered options

- **A shadow trial.** Both models would review every deliver batch for two weeks, with all findings going to the fixer, and a comparison would decide the switch. Rejected: it saves nothing while it runs, and spot checks answer the same question when the user wants it answered.
- **Every fifth batch, or every risk-tagged batch, reviewed by both.** Rejected for the same reason: the user asks for a spot check when they want one.
- **One Codex review at a time on the machine.** OpenAI's CI guide says not to share one sign-in across concurrent jobs. Rejected: with many sessions in parallel, a queue becomes the bottleneck. A sign-in per slot stays ready if the parallel test fails.
- **Pi or OpenCode as a second harness.** OpenAI has allowed both to use a ChatGPT sign-in since 29 September 2026. They draw on the same allowance, have no sandbox, and can't hold their output to a schema, so they would help only when the Codex CLI breaks while the subscription works. Rejected until the cost rows show the CLI failing often.
- **Codex also implements when Claude reaches its daily cap.** Rejected for now. It needs a second implementer path, and the $100 tier's headroom after reviews is unknown. The orchestrator is a Claude session, so at Claude's weekly limit nothing runs either way.
- **An OpenAI API key.** OpenAI recommends one for automation, but it bills per token with no ceiling. The subscription has a fixed price.
- **The orchestrator runs Codex from the shell.** Cheaper than a wrapper agent by a few Haiku turns, but the review would leave the background tasks.
- **A read-only Codex reviewer.** It couldn't measure a race or run a migration on data, so its findings would carry less proof than the Opus reviewer's did.

## Consequences

- A review now depends on a second vendor's service and a sign-in that expires. A batch never waits for Codex, but every review Claude does in its place costs Claude's limit again.
- `cost.py` reads only Claude transcripts, so a Codex review's row shows the wrapper's tokens. The batch records Codex's own weekly reading from its run events, so the Pro meter can be compared with Claude's.
- Earlier cost rows aren't comparable on reviews. A row names the model that did each review, as it names a role that ran off its default.
- The fixer brief already lets the fixer dispute a finding with a reason, and the orchestrator rules on each dispute. A second model that raises more false findings shows up there first.
- Moving to the $200 tier, adding a harness, or letting Codex implement are each a later decision, made on the Codex meter and the fallback counts.
