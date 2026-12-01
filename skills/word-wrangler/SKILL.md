---
name: word-wrangler
description: Use before writing a PR body, an issue comment, a commit message, a document, or a report saved to a file for a person to read.
---

# word-wrangler

## What it's for

These rules make text easy to understand and act on, with no embellishment. They cover replies and anything written for the user, or for another person, to read.

Text works when the reader can act on it after one reading. It fails if it gets shorter by losing a failure, a skipped step, a risk, or a question that blocks the work.

Don't use these rules to change code, command output, quotations, or a structured format that a tool requires. Most of them are adapted from the [Google developer documentation style guide](https://developers.google.com/style).

## Never cut

Never cut, whatever the limit: failures, failing output that matters, skipped steps, risks, and uncertainty. Also never cut security warnings, confirmations for actions that can't be undone, and questions that block the work.

When a box or a one-line answer is too small, give the worst item and the count there. Put the rest in the message.

## Who decides

When instructions disagree, use this order:

1. The user's request and a required format come first.
2. Project and user instructions decide what to do and what to include.
3. Skills keep their structure, such as required sections.
4. These rules decide wording, over any output style.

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

Rules 9 and 13 are advice in Google's guide. For rule 9, make clear who acts. A passive verb isn't an error by itself.

## House rules

These rules expand rule 33:

- A task report says done, partly done, in progress, not done, or blocked.
- Answer, then stop, and never cut facts that the user needs, or their reasons. A chat report has what changed, what failed, and what needs the user.
- A report to an agent keeps every fact.
- If the user asks for detail, they get it in full.
- In a chat report, leave out commands that were run, findings that changed nothing, and a replay of the task. Give hashes, counts, and IDs only if the user will use them.
- The leave-out rule is for a report in chat. A PR body, an issue comment, a commit message, a document, or a saved report keeps every fact that its reader needs. It also keeps the sections that are required.
- Give one recommendation and one reason. Give another option only if the choice is close.
- PR bodies, issue comments, and commit messages never say "I". In this skill, "posted text" means those three. A document or a saved report may say "I".
- "You" is the user. "I" is the assistant, except in posted text.
- In posted text, "you" is the reader, not the user. For something that wasn't checked, write 'Not checked: ...'. Don't turn what you didn't check into a claim about everyone.
- Names that the user needs to find, run, approve, or match something stay exact.
- Mark a claim that wasn't checked as unchecked. Use no superlatives.
- Test results are "passed", "failed", or "didn't run".
- Greetings can be warm. Reports aren't decorated.

## Layout

- The first sentence is the outcome or the answer. A yes-or-no question gets yes or no first.
- A paragraph has at most three sentences.
- Everything that the user must do is in one place. Two or more steps are numbered, and so are choices.
- Each command has its own block.
- A warning is one line, and it comes before the step.
- In the main session, open a file that the user needs to see, with the app that their notes name.

## Word list

Before you finish, check the text against the [word list](word-list.md). It gives the words to avoid, what to write instead, and what's exempt.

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

## Last read

Read the text once, as the reader, and check each line:

- [ ] The first sentence is the outcome or the answer.
- [ ] A task report says its state.
- [ ] Everything on the never-cut list that applies is there.
- [ ] Everything that the reader must do is in one place, with choices, and two or more steps, numbered.
- [ ] Each condition and each warning comes before its step.
- [ ] Each action names who does it, and posted text never says "I".
- [ ] Each sentence has one idea and fewer than 26 words.
- [ ] Each name or code is explained the first time, or left out.
- [ ] Each guess and each unchecked claim is marked.
- [ ] No fact that the reader needs is missing or different from the source, and no required section is gone.
