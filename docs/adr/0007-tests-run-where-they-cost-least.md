---
status: accepted
---

# Tickets run their affected tests, the merge check runs the whole suite, and a batch's suites run in CI beside the final review

Amends [0003](0003-agents-run-in-workflows.md), [0005](0005-goal-sessions.md) and [0006](0006-heavy-jobs-wait-for-a-slot.md).

On 2026-11-30 three goal sessions shared the devbox's 3 heavy-job slots. From 11:36 to 15:11 their 202 heavy commands waited 1,932 minutes for a slot and ran for 281. Whole-suite runs, the unit rung and ladder scripts the agents wrote themselves, took about three quarters of the slot time. Implementers alone ran 24 of them for 20 tickets, and the merge check ran 12 more on the same code. Targeted runs, the TDD loop, took 7% of the slot time but 714 of the minutes spent waiting: each red or green step waited about ten minutes behind a five-minute suite. The memory budget from 0006 stays as it is. These decisions cut the slot time a ticket needs, move the batch's suites to the host's pipelines, and stop short commands waiting behind long ones.

## Tests

- An implementer, a quick implementer and a fixer run the targeted rung while they work and, at the end, the **affected rung** and the typechecks instead of the unit rung. The profile names the affected rung per repository. MemoryPage's frontend uses Vitest's `related` on the changed files. Its backend uses the test files that name a type the changed files declare, which `scripts/affected.py` finds with a text search, so the skill still names no test runner. Either falls back to the unit rung when the change touches or deletes shared test support, configuration, project or package files, or migrations, or deletes a source file. The backend's also falls back when it selects more than a third of the test files, or when a changed file declares no type to look for; a changed test helper picks the tests that name it. Vitest decides how wide its own `related` run is, and `slot.py` sizes that rung's slots from its earlier peaks under its label.
- The **merge check** runs the unit rung and the typechecks on every merged head, not only when the batch head moved. A ticket gets one whole-suite run, on the code that lands, in the orchestrator's warm scratch worktree. After a fix round the orchestrator runs the unit rung once on the merged result, as before.
- Agents run a heavy command only as one of the profile's rungs (`run-quiet.sh --rung <repository> <rung>` reads its command and slots from the profile) or, for what the table doesn't hold, through `run-quiet.sh` or `slot.py` with one slot. They write no test scripts of their own and change no rung's flags.
- An implementer starts its end-of-ticket checks in the background, and writes its risk checks and commit message while they run.

## The batch

- After the integration branch is merged into the batch branch, the final reviewers, the local bot review and the full rung start together on the same head. A merge conflict still goes to a merge fix first, since it changes the code the reviewers read. A failing check and the bot's in-scope findings go into the one fix round, so the bot no longer gets a fixer of its own.
- Where the profile names **batch pipelines** for a repository, the orchestrator queues them on the batch branch and runs only its `full-local` rung, the rest of the full rung, on the machine. In MemoryPage, pipelines 114 and 121 cover the build, the publish check, the backend tests with the database tests, the contract checks, both typechecks and Vitest. Playwright and the light frontend checks stay local. The profile's "never queue a pipeline" gets this one exception: 114 and 121, on a batch branch, by an orchestrator.

## Slots and tickets

- The first in line takes its slots only when all of them are free at once, instead of holding each one idle while it waits for the rest.
- `slot.py` **backfills**: a waiting command takes free slots out of turn when the longest of its last runs says it ends before the first in line could start, judged from the soonest the holders that first in line waits for could end (the shortest of their last runs). A label with no runs yet, a command with no `--label` of its own, or a holder whose end can't be told leaves no room, so the first in line is never starved, as 0006 promises. Running rungs by name gives each rung one label and a history, which also sizes its slots.
- `slot.py` starts a command only while the one-minute load average is below the machine's core count. Memory is what the slots budget, and CPU may rise up to that line. `runs.log` records the load each command started at.
- A goal starts a ticket only while fewer tickets are building across every goal on the machine than there are slots (`goal.py capacity`). The slots set the throughput; fewer tickets in flight means each one finishes sooner.

## Considered options

- **Leave whole suites to the pull request's CI.** A break would show at the last step and cost a 17-minute run, a fixer and another run.
- **Whole suites only in the batch's full rung.** Later tickets would branch from a batch head that may be broken.
- **Shortest command first, or a slot kept for short commands.** Backfill uses the slots that sat idle while a big command gathered its own, and keeps 0006's promise that a big command isn't starved.
- **Smaller slot units**, so a targeted run that peaks at 1.5 GiB doesn't hold 4. Not now: revisit when targeted runs still wait more than a minute at the median with 6 slots and these changes.
- **Priority between goals.** Not now: with 6 slots a small goal gets its turn, and the user can pause a goal.
- **Shorter merge rounds.** The day's only round waited a minute for its gap; the time went into building, not landing.
- **Implementers or orchestrators starting other work while a slot is busy.** Another ticket or another test run only lengthens the queue. An implementer's own non-heavy work is the exception above.
- **The backend's affected-test search in the MemoryPage repository, or inline in the profile.** A script there waits for a ticket and a merge round, and an inline one is a long shell line in a table cell; `affected.py` in the skill serves any workspace.
- **The orchestrators' effort.** Ruled out: they start the next step within a minute of a background job ending (median).

## Consequences

- The devbox gets its second 16 GB stick on 2026-12-01: 46 GiB and 6 slots, from the same 75%-less-8-GiB budget.
- Running goal sessions pick up the scripts at once: backfill, the load guard, the merge check on every merge, and the workspace list that `capacity` reads. The playbook and the role agents reach a goal when its session resumes with `/pursue`, which tomorrow's restart for the memory does. The workspace's profile keeps its `full` rung as it was, so an orchestrator on the old playbook still runs it all; the new rows have names only the new playbook reads.
- Each batch adds one validation run per repository to the host's pipelines. Runs of 114 and 121 waited a median of 6 seconds to start, and up to five ran at once, so other people's pull requests don't queue behind them.
- Outside a pull request, 114 skips the contract compatibility check against `main`; the pull request's own run still makes it.
- A change can break a test outside its affected set. The merge check catches it before the next ticket branches from that head, and a continuation fixes it (run.md 4.3, exit 11).
- A backfilled command that runs past its estimate delays the first in line by the overrun.
- The check that this worked: a working day's `runs.log` on 6 slots against 2026-11-30's, on the median wait of targeted runs (about 10 minutes), whole-suite runs per ticket (about 2), slot-minutes per ticket, and the peak load at start.
