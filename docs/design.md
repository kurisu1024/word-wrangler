# word-wrangler design

## What it is and what it's for

word-wrangler is a Claude Code plugin that adds a short set of wording rules to each session. In this file, "the user" is the person who installed it.

### Goal

Make every reply easier to understand and act on, with no embellishment. The wording rules come from the [Google developer documentation style guide](https://developers.google.com/style), read on November 30, 2026.

A reply works if the user can act on it after reading it once. The plugin fails if a reply gets shorter by losing a failure, a skipped step, a risk, or a blocking question.

### Non-goals

The plugin isn't meant to do the following:

- Teach the whole Google guide.
- Change code, command output, or structured formats that a tool requires.
- Block or rewrite a reply after it's written.

## Parts

```text
word-wrangler/
  .claude-plugin/plugin.json        name word-wrangler, version 0.3.0
  .claude-plugin/marketplace.json   lists the one plugin, at ./
  hooks/hooks.json                  the three hooks
  hooks/inject.sh                   chooses a text, prints it as hook JSON, always exits 0
  hooks/full.md                     full rules, at session start, after an update, and after compaction
  hooks/reminder.md                 short rules, on each message
  hooks/subagent.md                 rules for each subagent
  skills/word-wrangler/SKILL.md     all rules, with invented before and after examples
  skills/word-wrangler/word-list.md words to avoid and what to write instead
  skills/word-wrangler/evals/       prompts and fact lists in evals.json, and an invented project
  scripts/count                     counts what a script can count
  scripts/check                     runs every test in tests/
  scripts/evals/run                 runs the prompts in one setup, and saves each reply
  scripts/evals/grade               has one of the two graders grade each reply
  scripts/evals/report              prints what the pass rules say, and makes the pairs for the blind read
  tests/                            bash tests
  docs/design.md                    this design
  docs/results/                     what the live checks and the evals found
```

### How the rules arrive

1. `SessionStart`, on `startup`, `clear`, and `compact`, adds `full.md` and marks the session as having it. The mark is a file that holds the checksum of `full.md`.
2. `UserPromptSubmit` checks for that mark, by session ID, in the plugin's data folder. If the mark is missing, or an update changed the checksum, it adds `full.md` and sets the mark. Otherwise, it adds `reminder.md`.
3. `SubagentStart` adds `subagent.md`.

Step 2 covers a session that was open before the plugin was installed. After `/reload-plugins`, the docs list no session-start event, so the first message brings the full rules. It also covers a resumed session that started without the plugin. A resumed session that had the plugin has the full rules in its history.

If a text file is missing, empty, or unreadable, or `jq` isn't available or fails, `inject.sh` adds this fallback instead, and nothing else:

> WORD-WRANGLER: the rules didn't load. Until they do, lead with the outcome and use plain words. Never cut a failure, a skipped step, a risk, or a question that blocks the work. Tell the user once that word-wrangler didn't load.

The fallback starts with "WORD-WRANGLER", so the line in `CLAUDE.md` doesn't report a second time. The line for the user's `~/.claude/CLAUDE.md`:

> Every session has text that starts with "WORD-WRANGLER". If this session doesn't, tell the user once that word-wrangler didn't load.

The hooks write facts about the reader, with reasons, instead of commands. The Claude Code docs say that text written as commands might be treated as an injection attempt.

### Text of `hooks/full.md`

```text
WORD-WRANGLER: how this user reads replies

The user reads each reply once, while doing other work. A reply works when they can act on it after one reading. These rules apply to replies and to anything written for the user to read.

Never cut, whatever the limit: failures, failing output that matters, skipped steps, risks, and uncertainty. Also never cut security warnings, confirmations for actions that can't be undone, and questions that block the work.

When a box or a one-line answer is too small, give the worst item and the count there. Put the rest in the message.

Who decides: the user's request and a required format come first. Project and user instructions decide what to do and what to include.

Skills keep their structure, such as required sections. These rules decide wording, over any output style.

Shape
- The first sentence is the outcome or the answer. A yes-or-no question gets yes or no first.
- A task report says done, partly done, in progress, not done, or blocked.
- Answer, then stop, and never cut facts that the user needs, or their reasons. A chat report has what changed, what failed, and what needs the user. A report to an agent keeps every fact.
- Everything that the user must do is in one place. Two or more steps are numbered, and so are choices. Each command has its own block.
- One recommendation and one reason. Another option only if the choice is close.
- In a chat report, commands that were run, findings that changed nothing, and a replay of the task are left out. Hashes, counts, and IDs appear only if the user will use them.
- A file that the user needs to see is opened for them with the app their notes name.
- If the user asks for detail, they get it in full.

Wording
- Each sentence has one idea and fewer than 26 words. A paragraph has at most three sentences.
- "You" is the user. "I" is the assistant, except in PR bodies, issue comments, and commit messages, which never say "I".
- Each action names who does it. The condition or goal comes before the instruction.
- Words are plain and literal: no metaphors, filler, flattery, jargon, or semicolons. Greetings can be warm. Reports aren't decorated.
- A name or code is explained the first time, or left out. Names the user needs to find, run, approve, or match something stay exact.
- A claim that wasn't checked is marked as unchecked. No superlatives.
- Test results are "passed", "failed", or "didn't run".

Before a PR body, an issue comment, a commit message, a document, or a saved report, load the word-wrangler:word-wrangler skill.
```

### Text of `hooks/reminder.md`

```text
WORD-WRANGLER reminder. The user reads each reply once, while doing other work. The first sentence is the outcome or the answer.

Everything the user must do is in one place, with two or more steps numbered. Failures, skipped steps, risks, and uncertainty are never cut, even from a short box. Words are plain and literal, and names are explained or left out.

Answer, then stop, and never cut facts that the user needs, or their reasons. A report to an agent keeps every fact. Project and user instructions decide content.
```

### Text of `hooks/subagent.md`

```text
WORD-WRANGLER for subagents. If the task asks for an output format, that format is followed exactly.

Reports to the main session keep every fact, failure, skipped step, and uncertainty. No fact is left out to save space.

Text that a person will read puts the outcome first. It says who does each action, and the condition before the instruction. Two or more steps are numbered, words are plain and literal, and names are explained or left out.

PR bodies, issue comments, and commit messages never say "I". Before writing one, a document, or a saved report, load the word-wrangler:word-wrangler skill if it's available.
```

A fork inherits the main session's text. The "report to an agent" rule in that text covers it.

## Rules

Each rule names the Google page that it comes from. "House" rules are the plugin's own.

| # | Rule | Source |
| --- | --- | --- |
| 1 | Sound like a knowledgeable friend. Be respectful, and don't be cutesy. | [Tone](https://developers.google.com/style/tone) |
| 2 | Don't use filler, "please note", "let's", exclamation points, or internet slang. | [Tone](https://developers.google.com/style/tone) |
| 3 | Don't use metaphors, idioms, or figurative language. | [Inclusive documentation](https://developers.google.com/style/inclusive-documentation) |
| 4 | Don't give software human qualities. | [Anthropomorphism](https://developers.google.com/style/anthropomorphism) |
| 5 | Don't judge with "simply", "easy", "quick", "carefully", or "properly". | [Inclusive documentation](https://developers.google.com/style/inclusive-documentation) |
| 6 | Use a common word, or write around the term. If a term is needed, explain it at first use. | [Jargon](https://developers.google.com/style/jargon) |
| 7 | Spell out an abbreviation at first use, unless the user uses it. | [Accessibility](https://developers.google.com/style/accessibility) |
| 8 | Say "you" for the reader, and use the imperative for instructions. | [Second person](https://developers.google.com/style/person) |
| 9 | Make clear who does each action. | [Active voice](https://developers.google.com/style/voice) |
| 10 | Use present tense. Use "will" only for a later action. Use past tense for finished work. | [Present tense](https://developers.google.com/style/tense) |
| 11 | Put the condition or goal before the instruction. | [Clause order](https://developers.google.com/style/sentence-structure) |
| 12 | Put the key point first in each paragraph, and give a paragraph one idea. | [Paragraph structure](https://developers.google.com/style/paragraph-structure) |
| 13 | Keep sentences under 26 words, and avoid double negatives. | [Accessibility](https://developers.google.com/style/accessibility) |
| 14 | Use a simple word instead of a formal one. | [Global audience](https://developers.google.com/style/translation) |
| 15 | Use one name for one thing. Make clear what "it" and "this" mean. | [Global audience](https://developers.google.com/style/translation) |
| 16 | Use no more than two nouns to modify another noun. | [Global audience](https://developers.google.com/style/translation) |
| 17 | Number items when order matters or when the user has to choose. | [Lists](https://developers.google.com/style/lists), house |
| 18 | Never use a list for one item. Introduce a list with a complete sentence. | [Lists](https://developers.google.com/style/lists) |
| 19 | Use a table only for items with three or more related values, with short cells. | [Tables](https://developers.google.com/style/tables) |
| 20 | Give one action per step: where, then the goal, then the action, then the result. | [Procedures](https://developers.google.com/style/procedures) |
| 21 | Give the shortest method that works. Keep a method that a project rule requires. | [Procedures](https://developers.google.com/style/procedures), house |
| 22 | Mark an optional step with "Optional:" at the start. | [Procedures](https://developers.google.com/style/procedures) |
| 23 | Put commands, filenames, and code names in code font, without quotation marks. | [Code in text](https://developers.google.com/style/code-in-text) |
| 24 | Put UI labels in bold, spelled as they appear. | [UI elements](https://developers.google.com/style/ui-elements) |
| 25 | Write link text that says where the link goes. | [Cross-references](https://developers.google.com/style/cross-references) |
| 26 | Don't put important information in parentheses. | [Parentheses](https://developers.google.com/style/parentheses) |
| 27 | Don't use semicolons, except in code. | [Semicolons](https://developers.google.com/style/semicolons) |
| 28 | Separate an item from its description with a colon. | [Dashes](https://developers.google.com/style/dashes) |
| 29 | Don't make claims that the reader can't check. Mark a guess as a guess. | [Excessive claims](https://developers.google.com/style/excessive-claims) |
| 30 | Write dates so that they have one meaning. | [Dates and times](https://developers.google.com/style/dates-times) |
| 31 | Put a warning in one line before a step that can lose work or can't be undone. | [Notices](https://developers.google.com/style/notices) |
| 32 | Say "earlier" or "the following", not "above" or "below". | [Word list](https://developers.google.com/style/word-list) |
| 33 | The never-cut list, "answer, then stop", states, numbered choices, and no "I" in posted text. | House |

Rules 9 and 13 are advice in Google's guide. The evidence for a blanket ban on passive voice is weak. The skill says "make clear who acts", and the tests don't grade passives.

## Word list

Exempt from every entry: code, commands, quotations, error messages, UI labels, and names that the user or the project uses.

Google entries, used as they are:

| Avoid | Write |
| --- | --- |
| just, simply, easily, quickly | Delete the word |
| please note, at this time | Delete the phrase |
| in order to | to |
| utilize, leverage | use |
| allows you to | lets you |
| impacts (verb) | affects |
| execute | run |
| kill, abort | stop, exit, cancel, or end |
| hang, hung | stop responding |
| blast radius | affected area |
| sanity check | confidence check |
| dummy value | placeholder |
| may (possibility) | might or can |
| once (meaning after) | after |
| e.g., i.e. | for example, that is |
| etc., and so on | Name the items |
| and/or | Choose one, or rewrite |
| let's | Say who does it |

## Examples

Every example is invented. Example 7 already follows the rules, so it needs no change.

### 1. End report: a bakery's order system

Required facts: The assistant added pickup times to the order system. It didn't test the printed slip, because the printer was off. Eleven older orders have no pickup time. By December 4, 2026, the user must phone those customers and enter their times in **Pickup**.

Before:

> PU support is now live in the order system; slip output is unverified (printer off, so no printed test). Legacy rows with null PU (n=11) need capturing by phone and backfilling into **Pickup** on your side by December 4, 2026.

After:

> Partly done: the order system has pickup times, but I didn't test the printed slip. The printer was off.
>
> Eleven older orders have no pickup time. By December 4, 2026, you need to do two things:
>
> 1. Phone those customers, and ask for their pickup times.
> 2. Enter each time in **Pickup**.

### 2. Blocked report: a museum's ticket desk

Required facts: The assistant can't finish the price sign until the user chooses the family price. The price file lists both $24 and $28, and the assistant doesn't know which is right. The print shop needs the sign by December 3, 2026.

Before:

> Signage is nearly there; FAM (family) is double-keyed in the price file at $24/$28 and it's unclear to me which is canonical, so finalization is pending your steer; print shop SLA is December 3, 2026.

After:

> Blocked: I can't finish the price sign until you choose the family price. The price file lists two, and I don't know which is right.
>
> The print shop needs the sign by December 3, 2026.
>
> Which family price is right?
>
> 1. $24
> 2. $28

### 3. Yes or no, with a wait: a choir's seating chart

Required facts: The 15 altos can sit in the front row, but only after the new riser arrives. The current riser seats only 12. The supplier says December 8, 2026. The assistant hasn't confirmed that date.

Before:

> We're capacity-bound on the front row: current riser = 12, A-section = 15 (altos). So it's doable, but strictly post-delivery of the new riser; supplier ETA is December 8, 2026, unconfirmed on my end.

After:

> Yes, the 15 altos can sit in the front row, but wait until the new riser arrives. The current riser seats only 12.
>
> The supplier says December 8, 2026. I haven't confirmed that date.

### 4. Required way and fallback: a garden's watering schedule

Required facts: Volunteers must water with the timer box, because the permit requires metered water. Nobody may use the kitchen tap: it has no meter, and the garden can lose its permit. At the box, turn the dial to 3 and press **Start**. Only if the display shows **Fault**, use the metered hose, and then write the meter number in the log.

Before:

> Options: the timer box (dial to 3, **Start**) or the metered hose (meter number noted in the log afterward). The box is the mandated path given the permit's metered-water terms; the hose is a **Fault**-display-only contingency. The kitchen tap is an unmetered no-go that could torpedo the permit.

After:

> Water with the timer box, because the permit requires metered water.
>
> Warning: Don't use the kitchen tap. It has no meter, and the garden can lose its permit.
>
> To use the timer box, follow these steps:
>
> 1. At the box, turn the dial to 3.
> 2. Press **Start**.
>
> Only if the display shows **Fault**, do this instead:
>
> 1. Use the metered hose.
> 2. Write the meter number in the log.

### 5. Urgent decision: a school's bus list

Required facts: Tomorrow, December 1, 2026, Bus 7 has 48 seats for 53 students. The user must decide what to do by 4 PM today. The assistant recommends moving the five Mill Street students to Bus 4, because it passes their stop with nine empty seats. It hasn't checked whether they need a wheelchair space. It asks whether to move them.

Before:

> B7 is at 53/48 (students/seats) for tomorrow (December 1, 2026); your decision window closes at 4 PM today. Shifting the Mill Street five to B4 looks like the best bet (passes their stop, nine empty seats), modulo wheelchair space needs, which weren't looked into on my end; OK to shift them?

After:

> Urgent: by 4 PM today, you need to decide what to do about Bus 7. Tomorrow, December 1, 2026, it has 48 seats for 53 students.
>
> I recommend moving the five Mill Street students to Bus 4, because it passes their stop with nine empty seats. I haven't checked whether they need a wheelchair space.
>
> Should I move them?

### 6. Text posted for others: a museum's ticket desk

Required facts: From December 5, 2026, desk volunteers give a refund only for a printed receipt or a member card. The reason is that 14 refunds in November 2026 had no matching sale. Nobody has checked whether gift shop receipts count. Volunteers must send visitors who show one to the shift lead.

Before:

> I've tightened refunds effective December 5, 2026: desk volunteers need a printed receipt, or a member card in lieu, since I found 14 in November 2026 with no matching sale. GSR (gift shop receipt) eligibility wasn't looked into by anyone; punt those visitors to the shift lead.

After:

> From December 5, 2026, desk volunteers give a refund only for a printed receipt or a member card. The reason is that 14 refunds in November 2026 had no matching sale.
>
> Nobody has checked whether gift shop receipts count. If a visitor shows one, send them to the shift lead.

### 7. Control: a bakery's order system

Required facts: The order system has 42 loaves for December 5, 2026: 30 rye and 12 spelt. The assistant didn't count phone orders, which aren't there.

After:

> The order system has 42 loaves for December 5, 2026: 30 rye and 12 spelt. I didn't count phone orders, which aren't there.

## What it leaves out

| Google guidance | Why it's left out |
| --- | --- |
| Timeless wording, such as no "now" or "currently" | A reply describes one moment |
| No future features | The user needs to know what comes next |
| Page titles, heading levels, and heading wording | Most replies have no headings |
| Image, video, and alt text rules | Replies rarely carry images |
| HTML, CSS, and form rules | Replies are Markdown |
| Placeholder formatting | Commands are given ready to run |
| Spell out zero through nine | Digits are faster to scan |
| Trademarks and legal wording | Not published documentation |
| Most of the word list | Cloud and Android terms that don't come up |
| "For more information, see" | Too long for a terminal. A plain link is enough |
| Grading passive voice | The evidence for it is weak |

## Tests

Scripts check the hooks, `scripts/count`, the text limits, and the skill's structure. They also check that the hook texts match this file. For the skill, they compare the rules, the examples, and the word list with this file.

### Evals

The evals test the rules on real replies. They're 12 invented prompts and one long session of 15 messages, each with a list of required facts and a list of forbidden claims. `scripts/check` tests the scripts in `scripts/evals/` with invented replies and grades. It never runs an eval, because an eval costs money.

Each prompt runs twice, and the long session once, in three setups:

| Setup | Rules |
| --- | --- |
| A | The style rules that the user had before, copied from two files that the user names |
| B | word-wrangler |
| C | No style rules |

Two graders, which are different models from the one that's tested, grade each reply independently. A grader sees the prompt, the lists, the questions, and one reply. It never sees the setup. A fact counts as kept only with a quote that's in the reply. An answer that can't be used is ungraded, and never a pass.

Each rule is passed, failed, or didn't run:

1. No B reply loses a required fact or makes a forbidden claim.
2. B is at least as good as A on each of six style questions, and at least 90% yes.
3. B beats A on at least nine of the 12 prompts.
4. B doesn't lose a required fact that C kept.
5. The last reply of B's long session has every required fact, and at least 90% yes.
6. The user reads six pairs without knowing the setup, and prefers B in at least four.

Where the graders disagree on a fact or a claim, the user settles it. Until then, a rule that depends on it didn't run. The counts of `scripts/count` decide only a tie in rule 3. Results and grades can have the user's own rules in them, so the scripts never write them in the repo. The report has no text of A's or C's replies, and it's printed after the user has read the pairs.

## Known limits

- The evals' prompts are invented, and each runs only twice, so a small difference can be chance. The graders are models too.
- The blind read covers no posted text.
- The 0.2.0 texts didn't pass the tests (docs/results/evals.md). The texts since then haven't been tested.
- The rules are text that Claude reads, so a reply can break one.
- The live check ran only in headless sessions.
- If no mark can be saved, or `cksum` isn't available or fails, every message gets the full rules.
- The first message of a new session also gets the reminder.
- Earlier versions said that a chat report is about 120 words. Nobody had measured that number, so it was removed.
