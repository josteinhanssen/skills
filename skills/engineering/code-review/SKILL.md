---
name: code-review
description: "Review the changes since a fixed point (commit, branch, tag, or merge-base), or a colleague's pull request by number or branch, along two axes: Standards (does the code follow this repo's documented coding standards?) and Spec (does the code match what the originating issue/spec asked for?). The second model (Codex) reviews both axes when it can, Claude when it can't, and the two reports are shown side by side. Asked for Claude, it runs a spot check that compares Claude's review with the second model's. Use when the user wants to review a branch, a PR, a colleague's pull request, work-in-progress changes, or asks to \"review since X\"."
---

Two-axis review of a change:

- **Standards**: does the code conform to this repo's documented coding standards?
- **Spec**: does the code faithfully implement the originating issue / spec?

Each axis runs on its own, so neither pollutes the other's context, then this skill aggregates their findings. The **second model** reviews both: Codex, on the user's ChatGPT sign-in, through the deliver skill's `codex.py`. Claude reviews an axis when the second model can't (its switch is off, it is at its usage limit, its sign-in has expired, or the run failed), and when the user asks for Claude, which is a **spot check** (below).

Forked from Matt Pocock's `code-review` ([mattpocock/skills](https://github.com/mattpocock/skills), `skills/engineering/code-review` at commit `793bb19`), under the MIT licence in `LICENSE` here. The fork adds the second model, spot checks and colleagues' pull requests, and moves each axis's instructions into `axes/`, so both models get the same ones. ADR 0011 in the skills repository records why.

The issue tracker should have been provided to you. If not, tell the user to run `/setup-matt-pocock-skills`.

Paths below: `HERE` is this skill's directory, and `CODEX` is `HERE/../deliver/scripts/codex.py`, the deliver skill installed beside this one. Call both by absolute path. Without deliver installed there, Claude reviews both axes.

## Process

### 1. Pin what to review

What the user named decides the kind of review. A branch name on its own, a commit, a tag or `HEAD~5` is a **fixed point**. A number, a pull request's URL, or a branch the user calls a pull request or a colleague's is a **pull request**. Ask when you can't tell, and ask for a fixed point when they named nothing.

Either way, pin a **head**, the commit the review reads, and a **base**, the commit the change starts from.

- **A fixed point** in the current repository. The review reads the checkout as it stands, uncommitted and untracked work included, through a snapshot commit. From the repository root:

  ```
  index=$(mktemp) && cp "$(git rev-parse --git-path index)" "$index"
  GIT_INDEX_FILE="$index" git add -A && tree=$(GIT_INDEX_FILE="$index" git write-tree) && rm "$index"
  GIT_AUTHOR_DATE='@0 +0000' GIT_COMMITTER_DATE='@0 +0000' git commit-tree "$tree" -p HEAD -m 'code-review snapshot'
  ```

  The last command prints the head. The snapshot changes neither the checkout nor its index, and the same work on the same commit always gives the same head. The base is `git merge-base <fixed-point> HEAD`. The diff is `git diff <base> <head>`, and the commits `git log <fixed-point>..HEAD --oneline`.
- **A pull request on GitHub**: `gh pr view <number, URL or branch> --json number,title,body,url,headRefOid,baseRefName`. Fetch with `git fetch origin <baseRefName> pull/<number>/head`, which brings the head from a fork too. The head is `headRefOid`.
- **A pull request on Azure DevOps**: `az repos pr show --id <id>` (`az repos pr list --source-branch <branch>` finds the id from a branch). The target is `targetRefName` without its `refs/heads/`, and the head is `lastMergeSourceCommit.commitId`. Fetch with `git fetch origin <target> refs/pull/<id>/merge`, which brings the head from a fork too.
- **A colleague's branch with no pull request**: `git fetch origin <branch> <target>`, and the head is `git rev-parse origin/<branch>`. The target is the branch it was cut from; ask the user which one when it isn't the repository's default branch.

For a pull request or a branch, the base is `git merge-base origin/<target> <head>`, the diff `git diff <base> <head>`, and the commits `git log <base>..<head> --oneline`.

Before going further, confirm the head is there (`git cat-file -e <head>^{commit}`) and the diff is non-empty (`git diff --quiet <base> <head>` exits 1). A bad ref or empty diff should fail here, not inside two parallel reviews. Neither model reads the user's checkout: both read a worktree at the head.

### 2. Identify the spec source

Look for the originating spec, in this order:

1. For a pull request, its description and the issues it links.
2. Issue references in the commit messages (`#123`, `Closes #45`, GitLab `!67`, etc.), fetched via the workflow in the tracker doc.
3. A path the user passed as an argument.
4. A spec file under `docs/`, `specs/`, or `.scratch/` matching the branch name or feature.
5. If nothing is found, ask the user where the spec is. If they say there isn't one, skip the **Spec** axis and report "no spec available".

### 3. Identify the standards sources

Search the repo for every file that documents how code should be written. When `CODING_STANDARDS.md` or `CONTRIBUTING.md` exists, it must be on the list. On top of whatever the repo documents, the Standards axis always carries the **smell baseline** in `axes/standards.md`: a fixed set of Fowler code smells that applies even when a repo documents nothing, always as a judgement call, and always overridden by a documented repo standard.

### 4. Write the briefs

The review directory for this change is `~/.cache/code-review/<repository name>/<head, 12 characters>-<base, 12 characters>/`. The same change always lands in the same directory, and a changed one never does.

Write each axis's brief there as `<axis>-brief.md`, every path absolute:

- the repository's path, the head and the base, and what the head is: a snapshot of the user's checkout, or a pull request's head with its number and URL;
- the diff command and the commit list from step 1;
- Standards: the standards files from step 3;
- Spec: the spec's path, or its text when it came from the tracker or a pull request description.

### 5. Run both axes

Run `python3 CODEX available`. It prints `second model` and exits 0 when the second model can review now; otherwise it prints `Claude: <why>` and exits 1.

**On the second model**, start both axes at once, each as a Bash call with `run_in_background`, and wait for both to finish:

```
python3 CODEX review --role-file HERE/axes/<axis>.md --heading "## <Axis>" --label <axis> --slug <repository name> \
  --brief <review dir>/<axis>-brief.md --runs <review dir>/runs --worktree <repository root> <head> \
  --out <review dir>/<axis>-codex.md --wait 7200
```

`codex.py` makes a worktree at the head inside its run's directory, Codex reads it in its read-only sandbox, and `codex.py` removes it afterwards. The axes read the code and the spec and run nothing, so the review needs no write access.

- Exit 0 prints the axis's report, which `--out` also saved for a spot check. The same command for an unchanged change returns the finished review without running it again.
- Exit 3 means the review is still running after two hours: run the same command again.
- Exit 4 prints one line, `SECOND MODEL UNAVAILABLE: <reason>`. That axis runs on Claude instead, and the report says why in one line. When the reason is an expired sign-in, tell the user that only they can sign in again, with the command the reason names, in a terminal on this machine.
- Any other exit is a failed command: that axis runs on Claude, and the report says the command failed, with its last line of output.

**On Claude**, spawn one sub-agent per axis, in one message when both run on Claude, in the foreground, each with a fresh context window. First make a worktree for them at the head: `git worktree add --detach <review dir>/worktree-claude <head>`, after removing one an interrupted review left there (`git worktree remove --force <path>`, then `git worktree prune`). Each prompt is the text of `HERE/axes/<axis>.md`, then the brief, then the worktree's path as the place to read. Remove the worktree once they have reported.

### 6. Aggregate

Present the two reports under `## Standards` and `## Spec` headings, verbatim or lightly cleaned, each with the line naming the model that reviewed it. The second model's report carries its own `Reviewed by:` line. Claude's sub-agents run on your model, so put `Reviewed by: <your model id>` under the heading of theirs. Do **not** merge or rerank findings, because the two axes are deliberately separate (see _Why two axes_).

End with a one-line summary: total findings per axis, and the worst issue _within each axis_ (if any). Don't pick a single winner across axes: that's the reranking the separation exists to prevent.

For a colleague's pull request the review is for the user: post nothing to the pull request unless they ask.

## Spot check

When the user asks for Claude ("review it with Claude", "spot check this"), run a spot check: Claude's review of a change the second model has already reviewed, to compare the two. It changes nothing: no fix, no comment on a pull request, no ticket.

1. Pin the change and write the briefs as in steps 1 to 4. The review directory holds the second model's reports for this exact change as `<axis>-codex.md` when it reviewed it.
2. An axis with no such report gets a review on the second model first, as in step 5, when the second model can review. When it can't, say so: that axis gets a plain Claude review and no comparison.
3. Run both axes on Claude, as in step 5.
4. Report per axis: the findings both models raised, those only the second model raised, and those only Claude raised, each with its severity and place. Match findings by what they say is wrong, not by wording. Then one line per axis on which model's extra findings look real, from the code.

## Why two axes

A change can pass one axis and fail the other:

- Code that follows every standard but implements the wrong thing → **Standards pass, Spec fail.**
- Code that does exactly what the issue asked but breaks the project's conventions → **Spec pass, Standards fail.**

Reporting them separately stops one axis from masking the other.
