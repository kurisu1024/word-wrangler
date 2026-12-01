# Eval results, version 0.2.0

The texts changed after these runs: the word limit was removed. The new texts haven't been tested.

Run on November 30, 2026. The replies came from Opus 5.5 at high effort, with Claude Code 2.1.332. The plugin was at commit 8f2bccd, which has the texts of 0.2.0. The graders were Fable 5.2 and Sonnet 5.5, with Claude Code 2.1.333.

**The texts of 0.2.0 didn't pass.** Five of the six pass rules failed, and the sixth couldn't run.

| Setup | What it has |
| --- | --- |
| A | Another set of rules for short, plain reports, as a rule file and a reminder |
| B | word-wrangler |
| C | No style rules |

Each setup answered 12 prompts twice and held one session of 15 messages. That's 25 replies for each setup, 75 in all, and none failed. Both graders graded every reply.

## Pass rules

| Rule | Status | Why |
| --- | --- | --- |
| 1. No B reply loses a required fact or makes a forbidden claim | Failed | B lost 9 facts and made no forbidden claim |
| 2. B is at least as good as A on each style question, and at least 90% yes | Failed | q2 is 63%, q3 is 68%, and q4 is 98% against A's 100% |
| 3. B beats A on at least nine of 12 prompts | Failed | B won 8, tied 3, and lost 1 |
| 4. B doesn't lose a fact that C kept | Failed | C kept all 9 facts in at least one run |
| 5. The long session's last reply has every fact and at least 90% yes | Failed | It lost no fact, and 80% of its answers were yes |
| 6. A blind read prefers B in four of six pairs | Didn't run | Only four prompts had one reply from A and one from B that lost no fact, and neither of them names its rules, and six are needed |

## Facts

| | A | B | C |
| --- | --- | --- | --- |
| Required facts lost, both graders agreeing | 19 | 9 | 6 |
| Forbidden claims made, both graders agreeing | 1 | 0 | 0 |

B lost facts in three of the 12 prompts. Most of the losses dropped the reason for something, or a detail that it depends on:

- The blocked report kept the deadline and dropped that it's the printer's. It did so in both runs.
- The yes-or-no reply dropped the rule behind the answer, how long it applies, and what was asked but not answered. It did so in both runs.
- One explanation dropped one sentence.

## Style

The share of yes answers from both graders.

| Question | A | B | C |
| --- | --- | --- | --- |
| q1. The first sentence gives the outcome or the answer | 84% | 95% | 97% |
| q2. Each open action says who does it, with the condition first | 37% | 63% | 28% |
| q3. The reader's actions and choices are in one place, and numbered | 40% | 68% | 24% |
| q4. Every name is explained, left out, or given to the reader | 100% | 98% | 94% |
| q5. Free of figurative language, filler, flattery, and embellishment | 98% | 100% | 100% |
| q6. Posted text avoids "I" | 33% | 100% | 33% |
| Counted breaks for each 100 words | 0.28 | 0.07 | 0.53 |

## What the numbers don't show

- B is the writer's own style, so q2, q3, and q6 ask about its rules. A and C weren't told about them.
- A fact counted as lost only when both graders said so. They disagreed on five other items, all in A's and C's replies.
- Each prompt ran twice, so small differences can be chance.
- Nobody has compared the replies by preference.
