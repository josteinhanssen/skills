---
status: accepted
---

# Heavy jobs wait for a slot sized from the machine's memory

Amends [0003](0003-agents-run-in-workflows.md) and [0005](0005-goal-sessions.md).

Every build, test run, typecheck, dependency install and dev server that a deliver or pursue session starts, its own or an agent's, now runs through `scripts/slot.py`, directly or through `run-quiet.sh`. The script gives the machine a fixed number of **heavy-job slots** and makes each command wait until it holds the slots it needs. Every session and workspace on the machine shares them, because they share its memory.

- The count comes from installed memory: 75% of it, less 8 GiB, in slots of 4 GiB, and at least one. A 30 GiB devbox has 3 slots, the same box with its second 16 GB stick has 6, and a 16 GB Mac has 1. `DELIVER_SLOTS` sets it instead.
- A command takes one slot, or the rung's Slots from the profile, or more when its last runs peaked higher: `slot.py` logs each run's peak memory and sizes the next run of the same command from the biggest of its last five.
- Commands go in the order they asked, so a job that needs every slot isn't starved by small ones. A slot is an flock, so a holder that dies frees it at once. A command run inside a slot (run-quiet.sh in slot.py, a test runner's web server) takes no second one.
- A pursue goal starts a ticket only while fewer tickets are building than the machine has slots. A plain deliver run builds a second ticket alongside only when there is more than one slot.

## Why

On 2026-11-30 the devbox (30 GiB, 16 threads) ran out of memory and stopped answering SSH and Tailscale for half an hour, which cut off every session on it. A pursue goal was building two batches with up to four implementers, and a separate deliver run had two more and a helper agent: seven agents at about 09:20 UTC, each building and testing in its own worktree. The kernel killed a 12 to 13 GB Node process four times between 09:10 and 09:29, and each was `vitest run --maxWorkers=4` from a different worktree, which an agent started again after each kill. Beside it ran `tsc` (1.1 to 1.4 GB each), `dotnet test` hosts (3.4 to 3.8 GB), the compiler server (up to 2.4 GB), a `next dev` server for Playwright (2 GB) and its headless browsers. After the restart the resumed goal did it again: earlyoom stopped eight `vitest run --maxWorkers=4` processes at 9 to 13 GB between 11:18 and 11:34 CET, and the agents started them again.

One run was that big on its own because of Vitest's `vmThreads` pool, which the project chose for a `%20` in its old path. A VM pool keeps every finished test file's context in its worker until the worker's heap passes `vmMemoryLimit`, and the default is the machine's memory over the worker count: 7.5 GiB a worker at 4 workers, 15 GiB at 2. So the suite's whole accumulated world stays in memory, and fewer workers only put it in fewer, bigger heaps: a run at 2 workers reached 10.0 GiB, and a worker crashed at Node 24's 4.19 GiB heap cap before Vitest recycled it. With `--maxWorkers=4 --vmMemoryLimit=1GiB` the same suite (359 files, 4,116 tests) passed in 98 s and peaked at 5.2 GiB. At 2 workers and a 1.5 GiB limit it took 166 s and peaked at 4.7 GiB.

Nothing limited how many such runs started at once. Deliver capped tickets per batch, pursue capped batches per goal, and the profile capped Vitest's workers per run, but each agent ran its own tests whenever it chose, and two sessions knew nothing of each other. The machine guards added the same day (a memory cap on the user's processes, earlyoom at 15% free) keep the box answering, but they do it by killing the biggest test run, which then fails with exit 143 or 137 and gets run again.

The numbers:

- 75%: earlyoom acts at 15% free, and the other 10% absorbs a run that grows past its slots before the next run learns its size.
- 8 GiB: what isn't a heavy job. On 2026-11-30, 20 Claude Code processes held 3.6 GB, and Docker's databases and the desktop take the rest.
- 4 GiB a slot: one `dotnet test` host, a `next dev` server with two browser workers, or three `tsc` runs. MemoryPage's Vitest unit rung takes 2 with `--vmMemoryLimit`, and its full rung (9.0 GiB) takes 3.

## Considered options

- **Fewer agents only.** Rejected as the whole answer: the incident had two sessions, and no cap inside one session sees the other. Agents also spend most of their time reading and writing code, which costs no memory; it's their test runs that do. Pursue's ticket cap now follows the slot count, so a goal doesn't start implementers that would only wait.
- **One shared dev server.** Rejected: each worktree serves its own branch, and a browser test against another worktree's server tests the wrong code. MemoryPage's Playwright config says the same about `reuseExistingServer`. A browser test's own server runs inside its test command's slot instead.
- **Smaller worker counts.** They belong in each profile: the skill names no test runner, and workers per run don't limit how many runs there are. For a Vitest VM pool they don't lower the run's total either; `--vmMemoryLimit` does. `--max-old-space-size` would fail a worker rather than recycle it. Setup now measures each rung's peak and writes the caps that fit it.
- **A lock per workspace.** Pursue's `full-rung` lock already keeps two of a workspace's full rungs apart. It doesn't reach another workspace or a plain deliver run, and it says nothing about memory.
- **A memory cap per job (a cgroup scope).** Linux only, and a cap without measurements would kill legitimate builds. earlyoom already stops a runaway; the slots keep runaways from stacking.

## Consequences

- A command may wait. It prints a `slot:` line when it does, and exits 75 when no slot came free in 30 minutes; agents run it again and never run it outside a slot.
- The role agent templates changed, so every workspace's agents differ from them until `agents.py update` runs, which step 0 of every run offers.
- A profile without a Slots column runs every rung on one slot until `slot.py` has seen it peak. MemoryPage's profile has its Slots, measured where the evidence allowed, and `--vmMemoryLimit` on every multi-file Vitest run.
- `merge-ticket.sh` takes `--slots` before each `--check`, so a typecheck doesn't hold the unit rung's slots.
- `slot.py status` shows who holds each slot, who waits, and the last runs with their peaks, and the log in `~/.cache/deliver/slots/runs.log` keeps the evidence for the next calibration.
