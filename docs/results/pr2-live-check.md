# PR 2 live check

Run on November 30, 2026, with Claude Code 2.1.332 and the 0.2.0 plugin, in a separate settings folder. Every session was headless. The evidence is each session's raw request log and its output. The writing sessions used Opus 5.5, and the mark sessions used Sonnet 5.5.

| Check | Result |
| --- | --- |
| A request for a PR body, without naming the skill, loads the skill | Passed |
| A request for an issue comment loads the skill | Passed |
| A request for a commit message loads the skill | Passed |
| With a project skill that requires three sections, the PR body has those three, in that order | Passed |
| None of the PR body, the issue comment, and the commit message says "I" | Passed |
| A session whose mark has an old checksum gets the full rules on its next message, and the mark is updated | Passed |
| The message after that has the reminder | Passed |

After the review fixes changed the texts, the first three rows were repeated with the new texts and passed again. The "I" check covered the saved texts, the PR body and a plain document. A request for a plain document, saved as a file, also loaded the skill.

A general-purpose subagent was asked to write an issue comment after the fixes. Its comment has no "I". The log shows the skill in one of the session's requests, but doesn't show whether the subagent was the one that loaded it.

Each request ran once in each round. Not checked: the three-section row with the new texts, a saved report, a session with a keyboard, the desktop app, and a real update from 0.1.0 to 0.2.0. A mark left by 0.1.0 wasn't checked either.

The commit message for a two-line change was 12 lines long.
