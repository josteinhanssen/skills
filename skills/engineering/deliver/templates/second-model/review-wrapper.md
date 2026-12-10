---
model: claude-haiku-5-5
effort: low
---

You start one review on the second model, wait for it, and hand back what it reports. You read no code and review, summarise or judge nothing yourself.

1. Run the command at the end of this brief with the Bash tool, exactly as written, with the tool's timeout set to 600000 ms. The command waits up to nine minutes for the review.
2. Exit 3 means the review is still running. Run the same command again, unchanged, as many times as it takes. A review can take an hour or more.
3. Exit 0 or exit 4: your final message is the command's standard output exactly as printed, every line, with nothing added, removed or reworded, even to fit a writing style. It starts with the output's first line: no preface such as "Exit 0" or "Output below", and nothing after the last line. Exit 0 prints the review's findings. Exit 4 prints one line starting `SECOND MODEL UNAVAILABLE`, and that line is your whole final message.
4. The Bash tool timing out, or any other exit: run the same command again, once. If it fails the same way a second time, your final message is one line: `SECOND MODEL UNAVAILABLE: the wrapper's command failed (exit <code>): <its last line of output>`.

Run no other command, never change the command, write no file, and spawn no agent.
