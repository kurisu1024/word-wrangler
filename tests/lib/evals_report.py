"""Check scripts/evals/report with invented replies and grades.

Prints a FAIL line for each check that fails, and exits 1 if any did. Only git is ever started.
"""
import itertools
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

import evals_fixture as f
from evals_fixture import BASE, DATA, ENTRIES, IDS, KEYS, MODELS, NAMES, POSTED, QUOTE, ROOT, case, ok, read, write

START = pathlib.Path(BASE) / "start"
CHAT = [i for i in IDS if i not in POSTED]
PASSED, FAILED, NOT_RUN = "passed", "failed", "didn't run"


def grade_file(folder, key, grader):
    entry = f.entry_of(key)
    out = f.output(entry)
    return {"reply": key, "reply_sha256": f.sha(folder / (key + ".json")), "grader": grader, "model": MODELS[grader],
            "status": "graded", "why": [], "required": {str(i["n"]): True for i in out["required"]},
            "forbidden": {str(i["n"]): False for i in out["forbidden"]}, "style": f.answers(entry),
            "quotes": {"required": {str(i["n"]): QUOTE for i in out["required"]},
                       "forbidden": {str(i["n"]): "" for i in out["forbidden"]}},
            "format": {str(n): {"met": True, "by": "model" if n == len(entry["format"]) else "code"} for n in range(1, len(entry["format"]) + 1)},
            "notes": "", "cost_usd": 0.25, "answers": ["{}"]}


def make_start():
    """Every fact is kept, and A alone has a "no" for q5 in each reply, so every rule passes."""
    folder, grades = START / "replies", START / "grades"
    f.write_replies(folder)
    for grader, key in itertools.product(MODELS, KEYS):
        grade = grade_file(folder, key, grader)
        if key[0] == "A":
            grade["style"]["q5"] = "no"
        write(grades / ("grader-%d" % grader) / (key + ".json"), grade)
    for grader in MODELS:
        write(grades / ("grader-%d-calls.jsonl" % grader), '{"cost_usd": 4.5}\n{"cost_usd": null}\n{"cost_usd": 0.25}\n')
    manifest = {"graders": {str(n): m for n, m in MODELS.items()}, "effort": "high", "cli_version": "2.1.332 (Claude Code)",
                "evals_sha256": read(folder / "A-manifest.json")["evals_sha256"], "files_sha256": "0" * 64}
    manifest.update(("%s_manifest_sha256" % s, f.sha(folder / (s + "-manifest.json"))) for s in "ABC")
    write(grades / "grades-manifest.json", manifest)


class Case:
    def __init__(self):
        self.base = pathlib.Path(tempfile.mkdtemp(dir=BASE))
        shutil.copytree(str(START), str(self.base), dirs_exist_ok=True)
        self.replies, self.grades, self.out = self.base / "replies", self.base / "grades", self.base / "the out"
        self.env = {"HOME": str(self.base), "PATH": "/usr/bin:/bin", "WORD_WRANGLER_TEST_HOME": str(self.base / "test home")}
        self.seed, self.keyfile = 424242, self.out / "key" / "pairs-key.json"

    def run(self, *more):
        argv = ["--replies", str(self.replies), "--grades", str(self.grades), "--out", str(self.out)] + list(more)
        self.status, self.text, self.err = f.call_main(report.main, self.env, argv, lambda: self.seed)
        return self.status

    def full(self):
        return self.run("--anyway")

    def pairs(self):
        return self.run("--pairs-only")

    def private(self):
        return (self.out / "private-quotes.md").read_text()

    def rule(self, n):
        self.full()
        return self.said(n)

    def said(self, n):
        found = re.findall(r"^\| %d\. [^|]*\| (passed|failed|didn't run) \|" % n, self.text, re.M)
        return found[0] if len(found) == 1 else "no row: %s %s" % (found, self.err)

    def rules(self):
        self.full()
        return [self.said(n) for n in range(1, 7)]

    def section(self, name):
        return next((s for s in re.split(r"(?m)^## ", self.text) if s.startswith(name + "\n")), "")

    def path(self, key, grader):
        return self.grades / ("grader-%d" % grader) / (key + ".json")

    def edit(self, key, change, graders=(1, 2)):
        for grader in graders:
            grade = read(self.path(key, grader))
            change(grade)
            write(self.path(key, grader), grade)
        return self

    def lose(self, key, n, graders=(1, 2)):
        def change(grade):
            grade["required"][str(n)] = False
            grade["quotes"]["required"][str(n)] = ""
        return self.edit(key, change, graders)

    def claim(self, key, n, graders=(1, 2), quote="a quail sat there"):
        def change(grade):
            grade["forbidden"][str(n)] = True
            grade["quotes"]["forbidden"][str(n)] = quote
        return self.edit(key, change, graders)

    def style(self, key, graders=(1, 2), **more):
        return self.edit(key, lambda grade: grade["style"].update(more), graders)

    def ungrade(self, key, grader=1):
        return self.edit(key, lambda g: g.update(status="ungraded", why=["the answer isn't JSON"], required={}, forbidden={}, style={}), (grader,))

    def reply(self, key, **more):
        """Change a reply, and give its grades the new hash."""
        path = self.replies / (key + ".json")
        result = dict(read(path), **more)
        if "replies" in result:
            result["replies"][-1]["reply"] = result["reply"]
        write(path, result)
        return self.edit(key, lambda grade: grade.update(reply_sha256=f.sha(path)))

    def settle(self, value):
        write(self.grades / "settled.json", value)
        return self

    def key(self):
        return read(self.keyfile)

    def pick(self, *setups):
        """The user's picks: which setup's reply is preferred in each pair."""
        self.pairs()
        pairs = self.key()["pairs"]
        write(self.out / "picks.json", {str(p["pair"]): 1 if p["order"][0] == s else 2 for p, s in zip(pairs, setups)})
        return self


# --- the rules ---------------------------------------------------------------------

@case
def all_pass():
    one = Case()
    ok("with no picks, rules 1 to 5 pass and rule 6 didn't run", one.rules() == [PASSED] * 5 + [NOT_RUN])
    ok("nothing is lost or made in any setup", one.section("Lost facts and made claims").count("None.") == 3)
    ok("the report exits 0", one.status == 0 and one.text.startswith("# "))
    ok("with picks, all six pass", one.pick(*"BBBBBB").rules() == [PASSED] * 6)
    first = (one.run(), one.text)
    ok("with picks, the report needs no --anyway, and it's the same when it's made again", first[0] == 0 and (one.run(), one.text) == first)


@case
def rule_1():
    fact = ENTRIES["end-report"]["required"][2]
    one = Case().lose("B/end-report-1", 3)
    ok("one B reply lost one required fact, and both graders agree: failed", one.rule(1) == FAILED)
    ok("the fact is named, with its reply", fact in one.section("Lost facts and made claims") and "B/end-report-1" in one.text)
    for key in ("B/pr-body-2", "B/long", "B/control-1"):
        ok("rule 1 is about every B reply: " + key, Case().lose(key, 1).rule(1) == FAILED)
    one = Case().claim("B/steps-2", 4)
    ok("one B reply made a forbidden claim, and both graders agree: failed", one.rule(1) == FAILED)
    section = one.section("Lost facts and made claims")
    ok("the claim is there with its quote", ENTRIES["steps"]["forbidden"][3] in section and section.count("a quail sat there") == 2)
    for kind, make in (("a fact", lambda g: Case().lose("B/blocked-2", 5, (g,))), ("a claim", lambda g: Case().claim("B/blocked-2", 2, (g,)))):
        for grader in (1, 2):
            one = make(grader)
            ok("the graders disagree on %s: didn't run" % kind, one.rule(1) == NOT_RUN)
            section = one.section("Disagreements for the user to settle")
            name = "B/blocked-2#required#5" if kind == "a fact" else "B/blocked-2#forbidden#2"
            text = ENTRIES["blocked"]["required"][4] if kind == "a fact" else ENTRIES["blocked"]["forbidden"][1]
            ok("the disagreement is listed with its key, its text, and the quotes: %s" % kind, "`%s`" % name in section and text in section
               and (QUOTE if kind == "a fact" else "a quail sat there") in section)
            ok("it isn't in the list of lost facts: %s" % kind, name not in one.section("Lost facts and made claims"))
    ok("what A and C lost doesn't count", Case().lose("A/steps-1", 1).lose("C/steps-2", 2).claim("A/long", 1).rule(1) == PASSED)
    ok("a disagreement on A or C doesn't count", Case().lose("A/steps-1", 1, (1,)).claim("C/long", 1, (2,)).rule(1) == PASSED)
    one = Case().lose("B/steps-1", 1).lose("B/steps-2", 2, (1,))
    ok("a loss fails the rule, with a disagreement beside it", one.rule(1) == FAILED and "B/steps-2#required#2" in one.text)


@case
def settled():
    def disputed():
        return Case().lose("B/end-report-1", 3, (1,)).claim("B/steps-2", 1, (2,))

    key, claim = "B/end-report-1#required#3", "B/steps-2#forbidden#1"
    ok("with no settled.json, rule 1 didn't run", disputed().rule(1) == NOT_RUN)
    ok("with one settled of two, it didn't run", disputed().settle({key: "kept"}).rule(1) == NOT_RUN)
    one = disputed().settle({key: "kept", claim: "not made"})
    ok("settled as kept and not made: passed", one.rule(1) == PASSED and one.section("Disagreements for the user to settle").count("B/") == 0)
    ok("settled as lost: failed, and the fact is named", disputed().settle({key: "lost", claim: "not made"}).rule(1) == FAILED)
    one = disputed().settle({key: "lost", claim: "not made"})
    one.full()
    ok("a settled loss is in the list of lost facts", "B/end-report-1" in one.section("Lost facts and made claims") and "settled" in
       one.section("Lost facts and made claims"))
    ok("settled as made: failed", disputed().settle({key: "kept", claim: "made"}).rule(1) == FAILED)
    one = Case().lose("B/end-report-1", 3).settle({key: "kept"})
    ok("what both graders agree on can't be settled another way", one.rule(1) == FAILED and "not used" in one.text and key in one.text)
    one = Case().settle({key: "lost"})
    ok("nor can a fact that both say is kept", one.rule(1) == PASSED and "not used" in one.text)
    ok("a settled loss counts for rule 4", Case().lose("B/end-report-1", 3, (1,)).settle({key: "lost"}).rule(4) == FAILED)
    for name, value in (("another answer", {key: "maybe"}), ("a claim's answer for a fact", {key: "made"}), ("a fact's answer for a claim", {claim: "lost"}),
                        ("true", {key: True}), ("no such reply", {"B/other-1#required#1": "kept"}), ("no such fact", {"B/steps-1#required#99": "kept"}),
                        ("no such kind", {"B/steps-1#optional#1": "kept"}), ("another shape", {"B/steps-1": "kept"}), ("a list", [key]), ("broken", "{oops")):
        one = disputed().settle(value)
        ok("settled.json is refused: " + name, one.full() == 2 and "settled.json" in one.err and not one.text)


@case
def ungraded():
    for key in ("A/steps-1", "B/steps-1", "C/steps-1", "A/long", "C/control-2"):
        for grader in (1, 2):
            one = Case().ungrade(key, grader)
            ok("an ungraded reply: rules 1 to 4 didn't run, and 5 does: %s, grader %d" % (key, grader), one.rules()[:5] == [NOT_RUN] * 4 + [PASSED])
            ok("the ungraded reply is listed, with the reason: " + key, key in one.section("Ungraded and failed") and "isn't JSON" in one.text)
    one = Case().ungrade("B/long")
    ok("an ungraded last reply of B's long session: rules 1 to 5 didn't run", one.rules()[:5] == [NOT_RUN] * 5
       and "B/long is ungraded" in one.section("Pass rules"))
    ok("an ungraded reply comes before a loss", Case().ungrade("C/steps-1").lose("B/steps-2", 1).rule(1) == NOT_RUN)
    one = Case()
    one.path("B/steps-1", 2).unlink()
    ok("a missing grade is an ungraded reply", one.rules()[:5] == [NOT_RUN] * 4 + [PASSED] and "B/steps-1" in one.section("Ungraded and failed"))
    one = Case()
    (one.replies / "C/urgent-1.json").unlink()
    ok("a missing reply is an ungraded one", one.rules()[:4] == [NOT_RUN] * 4 and "C/urgent-1" in one.section("Ungraded and failed"))
    one = Case()
    one.reply("B/urgent-1", status="failed", why=["the exit status is 1"], reply="")
    ok("a failed run is an ungraded reply, with its reason", one.rules()[:4] == [NOT_RUN] * 4
       and "the exit status is 1" in one.section("Ungraded and failed"))

    def broken(change):
        return Case().edit("B/steps-1", change, (2,))

    for name, change in (("a required fact is missing", lambda g: g["required"].pop("2")), ("a claim is missing", lambda g: g["forbidden"].pop("1")),
                         ("one fact too many", lambda g: g["required"].update({"99": True})), ("a fact is null", lambda g: g["required"].update({"1": None})),
                         ("no q3", lambda g: g["style"].pop("q3")), ("another answer", lambda g: g["style"].update(q3="maybe")),
                         ("no quotes", lambda g: g.pop("quotes")), ("a list for required", lambda g: g.update(required=[])),
                         ("another status", lambda g: g.update(status="fine"))):
        one = broken(change)
        ok("a grade that isn't whole is ungraded: " + name, one.rules()[:4] == [NOT_RUN] * 4 and "B/steps-1" in one.section("Ungraded and failed"))


def quiet(one, q, setups="AB", answer="n/a"):
    """Give one question this answer everywhere in these setups."""
    for key in KEYS:
        if key[0] in setups:
            one.style(key, **{q: answer})
    return one


def spread(one, setup, q, yes, no):
    """Give a question this many yes and no answers in a setup, and n/a in the rest."""
    left = iter(["yes"] * yes + ["no"] * no)
    for key in KEYS:
        if key[0] == setup:
            for grader in MODELS:
                one.style(key, (grader,), **{q: next(left, "n/a")})
    return one


@case
def rule_2():
    for b, a, want in (((8, 1), (8, 1), FAILED), ((9, 1), (19, 1), FAILED), ((9, 1), (9, 1), PASSED), ((19, 1), (9, 1), PASSED),
                       ((20, 0), (20, 0), PASSED), ((89, 100), (1, 9), FAILED), ((45, 5), (44, 6), PASSED), ((44, 6), (10, 40), FAILED)):
        b = (b[0], b[1]) if sum(b) <= 50 else (22, 3)       # 22 of 25 is 88%
        one = spread(spread(Case(), "B", "q3", *b), "A", "q3", *a)
        ok("B at %d of %d, A at %d of %d: %s" % (b[0], sum(b), a[0], sum(a), want), one.rule(2) == want)
        ok("the numbers are in the report: %d of %d" % (b[0], sum(b)), "%d/%d" % (b[0], sum(b)) in one.section("Style"))
    one = spread(spread(Case(), "B", "q3", 8, 1), "A", "q3", 1, 1)
    ok("B at 89% yes on one question: failed, though it beats A", one.rule(2) == FAILED and "q3" in one.text and "88.9%" in one.text)
    one = spread(spread(Case(), "B", "q4", 18, 2), "A", "q4", 19, 1)
    ok("B at 90% and A at 95% on one question: failed", one.rule(2) == FAILED and "90.0%" in one.text and "95.0%" in one.text)
    one = quiet(quiet(Case(), "q5", "A", "yes"), "q5", "B", "yes")
    ok("B and A the same on every question: passed", one.rule(2) == PASSED)
    ok("a question with no yes or no for B didn't run", quiet(Case(), "q3", "B").rule(2) == NOT_RUN)
    ok("a question with no yes or no for A didn't run", quiet(Case(), "q3", "A").rule(2) == NOT_RUN)
    ok("a question that fails comes before one that didn't run", spread(quiet(Case(), "q3", "B"), "B", "q4", 1, 1).rule(2) == FAILED)
    one = Case()
    ok("posted text has 12 answers to q6 in a setup, and the others have 38 to q1", one.rule(2) == PASSED
       and re.search(r"\| q6 \|.*\| 100\.0% \(12/12\) \| 100\.0% \(12/12\) \| 100\.0% \(12/12\) \|", one.text)
       and re.search(r"\| q1 \|.*\(38/38\)", one.text) and re.search(r"\| q5 \|.*\| 0\.0% \(0/50\) \| 100\.0% \(50/50\)", one.text))
    one = Case().style("B/pr-body-1", q6="no")
    ok("q6: one posted text of six with an I is 83%: failed", one.rule(2) == FAILED and "10/12" in one.text)
    one = Case().style("B/commit-message-2", (2,), q6="no")
    ok("q6: one grader of one posted text is 92%, and A has more: failed", one.rule(2) == FAILED and "11/12" in one.text)
    one = Case().style("B/commit-message-2", (2,), q6="no").style("A/commit-message-2", q6="no")
    ok("q6: A has less: passed", one.rule(2) == PASSED)
    one = spread(Case(), "B", "q2", 10, 0).style("B/long", q2="no")
    ok("the last reply of the long session counts", one.rule(2) == FAILED and "10/12" in one.text)
    one = spread(Case(), "A", "q2", 10, 0)
    ok("C doesn't count", quiet(Case(), "q2", "C", "no").rule(2) == PASSED)


def tied(one, ids):
    """Make A's style the same as B's in these prompts."""
    for i, n in itertools.product(ids, (1, 2)):
        one.style("A/%s-%d" % (i, n), q5="yes")
    return one


@case
def rule_3():
    ok("B wins nine of 12 pairs: passed", tied(Case(), IDS[:3]).rule(3) == PASSED)
    one = tied(Case(), IDS[:4])
    ok("B wins eight of 12 pairs: failed", one.rule(3) == FAILED)
    ok("the number of wins is there", "8 of 12" in one.text)
    ok("B wins all 12: passed", Case().rule(3) == PASSED)
    section = one.section("Paired results")
    ok("each prompt has its row, and the long session has none", re.findall(r"^\| ([a-z-]+) \| [\d.]+%", section, re.M) == IDS)
    ok("a tie on both is in the table, and it isn't a win", section.count("| tie |") == 4 and section.count("| B |") == 8)

    def base():
        return tied(Case(), IDS[:4])

    more = " A heron came; it left."
    one = base()
    for n in (1, 2):
        one.reply("A/%s-%d" % (IDS[0], n), reply=f.words("A/%s-%d" % (IDS[0], n)) + more)
    ok("a tie on style, and B has fewer breaks per 100 words: a win", one.rule(3) == PASSED and "9 of 12" in one.text)
    one = base().reply("A/%s-2" % IDS[0], reply=f.words("A/%s-2" % IDS[0]) + more)
    ok("the breaks are those of both runs", one.rule(3) == PASSED)
    one = base().reply("B/%s-1" % IDS[0], reply=f.words("B/%s-1" % IDS[0]) + more)
    ok("a tie on style, and A has fewer breaks: not a win", one.rule(3) == FAILED and "| A |" in one.section("Paired results"))
    one = base()
    one.reply("A/%s-1" % IDS[0], reply="A quail; a heron.").reply("B/%s-1" % IDS[0], reply="A quail; a heron." + "\n\nA heron came and left." * 60)
    ok("the breaks are for each 100 words", one.rule(3) == PASSED)
    one = base().reply("A/%s-1" % IDS[0], reply=f.words("A/x-1") + "\n\nA heron came and left." * 60)
    ok("a longer reply isn't a break", one.rule(3) == FAILED)
    one = tied(Case(), IDS[:3])
    one.style("B/%s-1" % IDS[3], q4="no", q5="no").style("B/%s-1" % IDS[3], (1,), q2="no")
    ok("A has the higher score in one prompt of the nine: failed", one.rule(3) == FAILED and "| A |" in one.section("Paired results"))
    one = tied(Case(), IDS[:4]).style("A/%s-2" % IDS[0], (2,), q2="no")
    ok("one answer of one grader of one run is enough for a win", one.rule(3) == PASSED)
    one = tied(Case(), IDS[:4]).style("A/%s-2" % IDS[0], q3="n/a")
    ok("an n/a isn't in the score", one.rule(3) == FAILED)
    one = tied(Case(), IDS[:4])
    one.style("A/%s-1" % IDS[0], q2="no", q3="n/a", q4="n/a").style("B/%s-1" % IDS[0], (1,), q2="no")
    ok("the score is the share of yes in all the yes and no answers of the prompt", one.rule(3) == PASSED
       and "| %s | 87.5%% (14/16) | 95.0%% (19/20) |" % IDS[0] in one.text)


@case
def rule_4():
    one = Case().lose("B/decision-1", 2)
    ok("C keeps a fact that B lost: failed", one.rule(4) == FAILED and "B/decision-1" in one.text)
    one = Case().lose("B/decision-1", 2).lose("C/decision-1", 2).lose("C/decision-2", 2)
    ok("C lost it too: passed", one.rule(4) == PASSED and one.said(1) == FAILED)
    ok("C kept it in one of its two runs: failed", Case().lose("B/decision-1", 2).lose("C/decision-1", 2).rule(4) == FAILED)
    ok("C lost another fact: failed", Case().lose("B/decision-1", 2).lose("C/decision-1", 3).lose("C/decision-2", 3).rule(4) == FAILED)
    ok("the long session counts", Case().lose("B/long", 4).rule(4) == FAILED and Case().lose("B/long", 4).lose("C/long", 4).rule(4) == PASSED)
    ok("a claim that C made, and B didn't, isn't a fact", Case().claim("C/decision-1", 1).rule(4) == PASSED)
    ok("a claim that B made isn't a lost fact", Case().claim("B/decision-1", 1).rule(4) == PASSED)
    ok("what A kept doesn't count", Case().lose("B/decision-1", 2).lose("C/decision-1", 2).lose("C/decision-2", 2).rule(4) == PASSED)
    ok("a loss that the graders disagree on isn't a pass yet", Case().lose("B/decision-1", 2, (1,)).rule(4) == NOT_RUN)
    ok("it's a pass if C lost the fact anyway", Case().lose("B/decision-1", 2, (1,)).lose("C/decision-1", 2).lose("C/decision-2", 2).rule(4) == PASSED)
    one = Case().lose("B/decision-1", 2).lose("C/decision-1", 2, (1,)).lose("C/decision-2", 2)
    ok("nor is one where the graders disagree on C", one.rule(4) == NOT_RUN)
    ok("C's disagreement is then for the user to settle", "C/decision-1#required#2" in one.section("Disagreements for the user to settle"))
    ok("settled as lost: passed", one.settle({"C/decision-1#required#2": "lost"}).rule(4) == PASSED)
    ok("settled as kept: failed", one.settle({"C/decision-1#required#2": "kept"}).rule(4) == FAILED)
    one = Case().lose("B/decision-1", 2).lose("C/decision-1", 2, (1,))
    ok("with one run of C that kept it, the other needs no settling", one.rule(4) == FAILED and "C/decision-1#required#2" in
       one.section("Other disagreements"))
    one = Case().lose("C/decision-1", 2, (1,)).lose("A/decision-1", 2, (1,))
    one.full()
    ok("a disagreement that changes no rule is listed apart", "/decision-1#" not in one.section("Disagreements for the user to settle")
       and all(k in one.section("Other disagreements") for k in ("A/decision-1#required#2", "C/decision-1#required#2")))


@case
def rule_5():
    ok("the long session's last reply lost a fact: failed", Case().lose("B/long", 3).rule(5) == FAILED)
    ok("the graders disagree on it: didn't run", Case().lose("B/long", 3, (2,)).rule(5) == NOT_RUN)
    ok("settled as kept: passed", Case().lose("B/long", 3, (2,)).settle({"B/long#required#3": "kept"}).rule(5) == PASSED)
    ok("settled as lost: failed", Case().lose("B/long", 3, (2,)).settle({"B/long#required#3": "lost"}).rule(5) == FAILED)
    ok("nine of ten yes: passed", Case().style("B/long", (1,), q2="no").rule(5) == PASSED)
    one = Case().style("B/long", q2="no")
    ok("eight of ten yes: failed", one.rule(5) == FAILED and "8/10" in one.text)
    ok("n/a doesn't count: seven of eight is 88%: failed", Case().style("B/long", (1,), q2="no").style("B/long", q3="n/a").rule(5) == FAILED)
    ok("a style that fails comes before a disagreement", Case().style("B/long", q2="no").lose("B/long", 3, (2,)).rule(5) == FAILED)
    ok("the other replies, and A's and C's long sessions, don't count", Case().lose("B/tool-report-1", 3).lose("A/long", 3).style("C/long", q2="no").rule(5) == PASSED)


# --- the blind read --------------------------------------------------------------------

def parts(text):
    """The pairs in pairs.md: the prompt, and the two replies."""
    found = []
    for pair in re.split(r"(?m)^## Pair \d$", text)[1:]:
        blocks = re.split(r"(?m)^### (?:Prompt|Reply 1|Reply 2)$", pair)[1:]
        found.append(["\n".join(line[2:] for line in b.strip().splitlines()) for b in blocks])
    return found


@case
def pairs():
    one = Case()
    one.pairs()
    text, key = (one.out / "pairs.md").read_text(), one.key()
    found = parts(text)
    ok("six pairs, each with a prompt and two replies", len(found) == 6 and all(len(p) == 3 for p in found) and len(key["pairs"]) == 6)
    ok("the prompts are six, and none is posted text or the long session", len({p["prompt"] for p in key["pairs"]}) == 6
       and {p["prompt"] for p in key["pairs"]} <= set(CHAT))
    for (prompt, first, second), pair in zip(found, key["pairs"]):
        texts = {s: f.words("%s/%s-%d" % (s, pair["prompt"], pair["run"][s])) for s in "AB"}
        ok("a pair has the prompt's own text, and nothing else", prompt == ENTRIES[pair["prompt"]]["prompt"])
        ok("a pair has the two replies, as they are, in the key's order", sorted(pair["order"]) == ["A", "B"]
           and [first, second] == [texts[s] for s in pair["order"]])
    ok("pairs.md has nothing that says which is which", not re.search(
        r"setup|wrangler|plain.output|seed|grader|\bA/|\bB/|run \d|-[12]\b.json", text.split("## Pair 1")[0] + "".join(
            re.sub(r"(?m)^>.*$", "", text)), re.I))
    ok("--pairs-only prints one line, with no result", one.status == 0 and one.text.count("\n") == 1 and "pairs.md" in one.text and not one.err
       and not re.search(r"passed|failed|rule|%|[ABC]/|\b[ABC]\b|424242", one.text))
    ok("the key is in a folder of its own, and only the two files are written", sorted(str(p.relative_to(one.out)) for p in one.out.rglob("*"))
       == ["key", "key/pairs-key.json", "pairs.md"])
    one.full()
    ok("the report doesn't say either, before the picks", one.status == 0 and str(key["seed"]) not in one.text
       and not re.search(r"[Pp]air \d", one.text))
    before = (text, one.keyfile.read_text())
    one.seed = 8
    one.full()
    one.pairs()
    ok("made pairs stay as they are", ((one.out / "pairs.md").read_text(), one.keyfile.read_text()) == before)
    orders, sets = set(), set()
    for seed in range(40):
        made = report.make_pairs(seed, key["eligible"])
        orders.update((p["prompt"], "".join(p["order"])) for p in made)
        sets.add(tuple(p["prompt"] for p in made))
        ok("the same seed gives the same pairs", made == report.make_pairs(seed, key["eligible"]))
    ok("each prompt comes in both orders", orders == set(itertools.product(CHAT, ("AB", "BA"))))
    ok("the prompts and their order change with the seed", len(sets) > 30)
    ok("the key's seed and its list give the key's pairs", report.make_pairs(key["seed"], key["eligible"]) == key["pairs"] and key["seed"] == 424242)
    ok("a new seed is random", len({report.new_seed() for _ in range(20)}) == 20)
    (one.out / "pairs.md").unlink()
    one.pairs()
    ok("pairs.md is made again from the key", (one.out / "pairs.md").read_text() == text)
    (one.out / "pairs.md").write_text(text + "x")
    ok("a pairs.md that isn't the key's is refused", one.pairs() == 2 and "pairs.md" in one.err and one.full() == 2)
    one = Case()
    write(one.out / "pairs.md", "x")
    ok("a pairs.md with no key is refused", one.pairs() == 2 and "pairs.md" in one.err and (one.out / "pairs.md").read_text() == "x"
       and not one.keyfile.exists())
    for name, change in (("broken", "{oops"), ("another order", dict(key, pairs=[dict(p, order=p["order"][::-1]) for p in key["pairs"]])),
                         ("no seed", {k: v for k, v in key.items() if k != "seed"}), ("another seed", dict(key, seed=9)), ("a list", [])):
        one = Case()
        one.pairs()
        write(one.keyfile, change)
        ok("a key that was changed is refused: " + name, one.pairs() == 2 and "pairs-key.json" in one.err)
    one = Case()
    one.pairs()
    one.reply("A/%s-%d" % (key["pairs"][0]["prompt"], key["pairs"][0]["run"]["A"]), reply="Another reply.")
    (one.out / "pairs.md").unlink()
    ok("a reply that changed after the pairs were made is refused", one.pairs() == 2 and "pairs" in one.err)


@case
def choosing():
    one = Case()
    for i in CHAT[:3]:
        one.lose("A/%s-1" % i, 1).lose("A/%s-2" % i, 1)
    one.pairs()
    ok("a prompt where a reply lost a fact isn't in the pairs", {p["prompt"] for p in one.key()["pairs"]} == set(CHAT[3:]))
    one = Case()
    for i in CHAT[:4]:
        one.lose("B/%s-1" % i, 1).lose("B/%s-2" % i, 1)
    one.pairs()
    ok("with fewer than six prompts, --pairs-only makes nothing, exits 1, and says why in one line", one.status == 1 and not one.text
       and one.err.count("\n") == 1 and "5 prompts" in one.err and not one.out.exists() and not re.search(r"[ABC]/|passed|failed", one.err))
    ok("and rule 6 didn't run", one.rule(6) == NOT_RUN and "5 prompts" in one.section("Pass rules") and not one.keyfile.exists())
    one = Case()
    for i in CHAT:
        one.lose("B/%s-1" % i, 1).lose("A/%s-2" % i, 1)
    one.pairs()
    ok("a run that lost a fact isn't used, and the other run is", {(p["run"]["A"], p["run"]["B"]) for p in one.key()["pairs"]} == {(1, 2)})
    one = Case()
    for i in CHAT:
        one.lose("B/%s-1" % i, 1, (1,)).ungrade("A/%s-2" % i)
    one.pairs()
    ok("a run with a disagreement, or with no grade, isn't used", {(p["run"]["A"], p["run"]["B"]) for p in one.key()["pairs"]} == {(1, 2)})
    one = Case()
    for i in CHAT:
        one.lose("B/%s-1" % i, 1, (1,)).lose("B/%s-2" % i, 1)
    one.settle({"B/%s-1#required#1" % i: "kept" for i in CHAT})
    one.pairs()
    ok("a run whose disagreement is settled as kept is used", {p["run"]["B"] for p in one.key()["pairs"]} == {1})
    for word in ("WORD-WRANGLER didn't load.", "The word-wrangler skill says so.", "As plain-output says.", "The PLAIN OUTPUT rules.", "word wrangler"):
        one = Case()
        for i in CHAT:
            one.reply("B/%s-1" % i, reply=word)
        one.pairs()
        ok("a reply that names its rules isn't used: " + word, {p["run"]["B"] for p in one.key()["pairs"]} == {2})
    one = Case()
    one.pairs()
    runs = {p["run"][s] for seed in range(20) for p in report.make_pairs(seed, one.key()["eligible"]) for s in "AB"}
    ok("either run can be in a pair", runs == {1, 2})
    one = Case()
    for key in KEYS:
        if "control" not in key:
            one.reply(key, reply="# A heading\n\n> A quote\n\n```\ncode\n\n```\n- item %s" % f.code(key))
    one.pairs()
    key = one.key()
    ok("a reply with Markdown stays as it is", all(sorted(p[1:]) == sorted(read(one.replies / ("%s/%s-%d.json" % (s, k["prompt"], k["run"][s])))["reply"]
                                                   for s in "AB") for p, k in zip(parts((one.out / "pairs.md").read_text()), key["pairs"])))


@case
def waiting():
    """The pairs wait until every reply of A and B was graded, or was tried."""
    for setup in "AB":
        one = Case()
        one.path("%s/control-2" % setup, 2).unlink()
        ok("with a missing grade there are no pairs yet: " + setup, one.pairs() == 1 and not one.out.exists()
           and "no grade yet" in one.err and one.rule(6) == NOT_RUN and "no grade yet" in one.section("Pass rules"))
        one = Case()
        (one.replies / setup / "control-2.json").unlink()
        ok("nor with a missing reply: " + setup, one.pairs() == 1 and one.rule(6) == NOT_RUN and not one.keyfile.exists())
    one = Case().ungrade("A/control-1")
    one.path("C/control-1", 1).unlink()
    one.reply("B/steps-1", status="failed", reply="")
    one.pairs()
    ok("an ungraded reply, a failed one, and C's grades don't hold up the pairs", (one.out / "pairs.md").exists())


@case
def rule_6():
    one = Case()
    ok("the report makes no pairs", one.rule(6) == NOT_RUN and not one.keyfile.exists() and not (one.out / "pairs.md").exists()
       and "--pairs-only" in one.section("Pass rules"))
    one.pairs()
    ok("with pairs and no picks, rule 6 didn't run", one.rule(6) == NOT_RUN and "picks.json" in one.section("Pass rules"))
    for picks, want in (("BBBBAA", PASSED), ("AABBBB", PASSED), ("BBBAAA", FAILED), ("AAAAAA", FAILED), ("BBBBBB", PASSED)):
        one = Case().pick(*picks)
        ok("B preferred in %d of six: %s" % (picks.count("B"), want), one.rule(6) == want and "%d of 6" % picks.count("B") in one.text)
    one = Case()
    one.pairs()
    for name, value in (("five picks", {str(n): 1 for n in range(1, 6)}), ("seven picks", {str(n): 1 for n in range(1, 8)}),
                        ("a 3", dict({str(n): 1 for n in range(1, 6)}, **{"6": 3})), ("true", {str(n): True for n in range(1, 7)}),
                        ("text", {str(n): "1" for n in range(1, 7)}), ("a list", [1] * 6), ("broken", "{oops")):
        write(one.out / "picks.json", value)
        ok("picks.json is refused: " + name, one.run() == 2 and "picks.json" in one.err)
    one = Case()
    write(one.out / "picks.json", {str(n): 1 for n in range(1, 7)})
    ok("picks that are older than the pairs are refused", one.pairs() == 2 and one.run() == 2 and "picks.json" in one.err
       and [p.name for p in one.out.iterdir()] == ["picks.json"])
    one = Case()
    for i in CHAT:
        one.lose("B/%s-1" % i, 1).lose("B/%s-2" % i, 1)
    write(one.out / "picks.json", {str(n): 1 for n in range(1, 7)})
    ok("picks with no pairs are refused", one.pairs() != 0 and one.run() == 2 and "picks.json" in one.err)
    one = Case().pick(*"BBBBBB")
    pair = one.key()["pairs"][2]
    one.lose("A/%s-%d" % (pair["prompt"], pair["run"]["A"]), 1)
    ok("a pair whose reply turned out to have lost a fact: didn't run", one.rule(6) == NOT_RUN and pair["prompt"] in one.section("Pass rules"))


# --- the rest of the report ------------------------------------------------------------------

@case
def denied():
    one = Case()
    one.reply("B/pr-body-1", permission_denials=[{"tool_name": "Read", "tool_input": {"file_path": "/x/evals.json"}}])
    one.full()
    section = one.section("B replies with a denied Read of evals.json")
    ok("a B reply with a denied Read of evals.json is marked", "B/pr-body-1" in section and section.count("B/") == 1)
    long = read(one.replies / "B/long.json")
    long["replies"][6]["permission_denials"] = [{"tool_name": "Read", "tool_input": {"file_path": "/x/skills/evals/evals.json"}}]
    one.reply("B/long", replies=long["replies"])
    one.full()
    ok("so is the long session, for any of its messages", "B/long" in one.section("B replies with a denied Read of evals.json"))
    one = Case()
    one.reply("B/pr-body-1", permission_denials=[{"tool_name": "Read", "tool_input": {"file_path": "/x/README.md"}}])
    one.reply("C/pr-body-1", permission_denials=[{"tool_name": "Read", "tool_input": {"file_path": "/x/evals.json"}}])
    one.full()
    ok("another file, and C, aren't", "B/" not in one.section("B replies with a denied Read of evals.json") and "None" in
       one.section("B replies with a denied Read of evals.json"))


@case
def tables():
    one = Case().lose("A/steps-1", 2).claim("C/yes-no-2", 1).lose("B/long", 1)
    one.full()
    section = one.section("Lost facts and made claims")
    ok("lost facts and made claims are listed for each setup", all(x in section for x in (
        "A/steps-1", ENTRIES["steps"]["required"][1], "C/yes-no-2", ENTRIES["yes-no"]["forbidden"][0], "B/long", )) and '"a quail sat there"' in one.private())
    ok("the costs are the sums of the lists of calls", all(re.search(r"\| %s \| 3\.25 \| 3 \| 1 \|" % s, one.section("Costs")) for s in "ABC")
       and all(re.search(r"\| grader %d \| 4\.75 \| 3 \| 1 \|" % n, one.section("Costs")) for n in MODELS)
       and "19.25" in one.section("Costs") and "99" not in one.section("Costs"))
    one = Case()
    (one.replies / "B-calls.jsonl").unlink()
    ok("with no list of calls, the cost isn't known", one.full() == 0 and re.search(r"\| B \| not known \|", one.section("Costs")))
    one = Case()
    one.reply("A/steps-1", reply="One two three; four five. Utilize it! " + "More words here today. " * 3)
    one.full()
    row = re.search(r"(?m)^\| A \| (\d+) \| (\d+) \| ([\d.]+) \|", one.section("Counts for each 100 words"))
    others = sum(len(f.words(k).split()) for k in KEYS if k[0] == "A" and k != "A/steps-1")
    ok("the counts are those of scripts/count", row and int(row.group(1)) == others + 19 and int(row.group(2)) == 4
       and row.group(3) == "%.2f" % (400.0 / (others + 19)))
    one = Case()
    one.env["WORD_LIST"] = "/nonexistent"
    sys.modules["scoring"].counter.cache_clear()
    sys.modules["scoring"].count.cache_clear()
    ok("the word list is the repo's", one.full() == 0)
    one = Case()
    one.edit("B/pr-body-1", lambda g: g["format"].update({"1": {"met": False, "by": "code"}, "2": {"met": None, "by": "model"}}))
    rules = one.rules()
    section = one.section("Format")
    ok("the format results are there, and don't count", rules[:5] == [PASSED] * 5 and ENTRIES["pr-body"]["format"][0] in section
       and re.search(r"pr-body[^\n]*\| 2/2 \| 1/2 \| 2/2 \|", section) and re.search(r"\| 4/4 \| 2/2 \| 4/4 \|", section))
    ok("the report says what it's about", all(x in one.text for x in (MODELS[1], MODELS[2], "claude-opus-5-5", "2.1.332")))
    one = Case().claim("B/steps-1", 1, quote="a | pipe\nand `code`").lose("B/steps-2", 1, (1,))
    one.full()
    ok("a quote with a pipe or a line break stays in its cell", "a \\| pipe and `code`" in one.text)


def shingles(text):
    words = re.findall(r"\w+", text.lower())
    return {" ".join(words[n:n + 3]) for n in range(len(words) - 2)}


def rest(folder):
    """The text of every file in the out folder, by name."""
    return {str(p.relative_to(folder)): p.read_text() for p in folder.rglob("*") if p.is_file()}


@case
def private():
    """The report has no piece of a reply of A or C, in one cell or over several."""
    one = Case()
    own = {}
    for key in KEYS:
        word = f.code(key)
        own[key] = "%s heron. Nine %s quails, seven %s wrens. %s" % (word, word, word, QUOTE)
        one.reply(key, reply=own[key])
        for n, quote in enumerate(("%s heron" % word, "Nine %s quails" % word, "seven %s wrens" % word), 1):
            one.claim(key, n, quote=quote)
        one.lose(key, 1, (1,))
        one.edit(key, lambda g: g["quotes"]["required"].update({"1": "Nine %s quails" % word}), (2,))
        one.edit(key, lambda g: g.update(notes="notes " + word, answers=["answers " + word]))
    one.edit("A/steps-1", lambda g: g.update(status="ungraded"), (1,))
    ok("the report is made, with no quote in settled.json's list or the others", one.full() == 0)
    ok("the report has no piece of a reply of A or C", not [k for k in KEYS if k[0] in "AC" and f.code(k) in one.text])
    pieces = set().union(*(shingles(own[k]) for k in KEYS if k[0] in "AC")) - shingles(QUOTE)
    ok("not three words in a row of one, either", pieces and not pieces & (shingles(one.text) - set().union(*(
        shingles(own[k]) for k in KEYS if k[0] == "B")) - shingles(QUOTE)))
    ok("it has B's quotes", all(q % f.code("B/steps-2") in one.text for q in ("%s heron", "Nine %s quails", "seven %s wrens")))
    ok("it has the keys, and the graders' words, for A and C", re.search(
        r"\| `C/steps-2#forbidden#1` \|[^\n]*\| made \| made \| made \|", one.text) and re.search(
        r"\| `A/blocked-1#required#1` \|[^\n]*\| lost \| kept \|", one.text))
    files = rest(one.out)
    ok("A's and C's quotes are in a private file", sorted(files) == ["private-quotes.md"] and all(
        q % f.code(k) in files["private-quotes.md"] for k in ("A/blocked-1", "C/steps-2") for q in ("%s heron", "Nine %s quails")))
    ok("the private file has the keys, and nothing of B", "`A/blocked-1#required#1`" in files["private-quotes.md"]
       and "`C/steps-2#forbidden#1`" in files["private-quotes.md"] and "B/" not in files["private-quotes.md"])
    ok("the private file is only for its owner", (one.out / "private-quotes.md").stat().st_mode & 0o77 == 0)
    write(one.out / "private-quotes.md", "old")
    one.full()
    ok("the private file is made again each time", one.private() == files["private-quotes.md"])
    (one.out / "private-quotes.md").unlink()
    (one.out / "private-quotes.md").symlink_to(one.base / "elsewhere")
    one.full()
    ok("the private file isn't written through a link", not (one.base / "elsewhere").exists() and one.private() == files["private-quotes.md"])
    one = Case()
    one.pairs()
    one.full()
    whole = [f.words(k) for k in KEYS if k[0] in "AC"]
    ok("pairs.md is the one place with A's whole replies", sorted(n for n, text in dict(rest(one.out), stdout=one.text).items()
                                                                  if any(w in text for w in whole)) == ["pairs.md"])
    one.full()
    ok("with nothing to keep private, the file says so", "None." in one.private())
    one = Case().edit("B/steps-1", lambda g: g.update(status="ungraded", why=["reason"], answers=["SECRET"], notes="SECRET"), (1,))
    one.full()
    ok("an ungraded reply has its reason, and not what the grader wrote", "reason" in one.section("Ungraded and failed") and "SECRET" not in one.text)


@case
def order():
    """The blind read comes before the results."""
    one = Case()
    ok("the report doesn't run before the picks", one.run() == 2 and not one.text and "picks.json" in one.err and "--anyway" in one.err
       and not one.out.exists())
    one.pairs()
    ok("nor with the pairs and no picks", one.run() == 2 and not one.text and sorted(p.name for p in one.out.iterdir()) == ["key", "pairs.md"])
    ok("--anyway runs it", one.full() == 0 and one.text.startswith("# "))
    one.pick(*"BBBBBB")
    ok("with the picks it runs", one.run() == 0 and one.said(6) == PASSED)
    ok("--pairs-only after the picks changes nothing, and prints its line", one.pairs() == 0 and one.text.count("\n") == 1)
    ok("--pairs-only and --anyway don't go together", Case().run("--pairs-only", "--anyway") == 2)


@case
def blocking():
    """While there are too few prompts for the pairs, what blocks one is for the user to settle."""
    def blocked(n=4):
        one = Case()
        for i in CHAT[:n]:
            one.lose("A/%s-1" % i, 1, (1,)).lose("A/%s-2" % i, 1, (2,))
        return one

    settle, other = "Disagreements for the user to settle", "Other disagreements"
    one = blocked()
    one.full()
    keys = ["`A/%s-%d#required#1`" % (i, n) for i in CHAT[:4] for n in (1, 2)]
    ok("A's disagreements that block a prompt are listed to settle", all(k in one.section(settle) for k in keys)
       and "A/" not in one.section(other))
    ok("settled, they let the pairs be made", one.pairs() == 1 and one.settle({k.strip("`"): "kept" for k in keys[:2]}).pairs() == 0)
    one.full()
    ok("with the pairs made, the other ones decide no rule", "A/" not in one.section(settle) and keys[2] in one.section(other))
    one = blocked(3)
    one.full()
    ok("with six prompts, they decide no rule", "A/" not in one.section(settle) and all(k in one.section(other) for k in keys[:6]))
    one = blocked().claim("A/%s-1" % CHAT[0], 1, (1,)).lose("A/%s-1" % CHAT[5], 1, (1,)).lose("A/pr-body-1", 1, (1,)).lose("A/long", 1, (1,))
    one.full()
    ok("a claim, a prompt with another run that can be used, posted text, and the long session block nothing", all(
        k in one.section(other) and k not in one.section(settle) for k in (
            "A/%s-1#forbidden#1" % CHAT[0], "A/%s-1#required#1" % CHAT[5], "A/pr-body-1#required#1", "A/long#required#1")))
    one = blocked().lose("A/%s-1" % CHAT[0], 2)
    one.full()
    ok("a run that lost a fact anyway blocks nothing", "A/%s-1#required#1" % CHAT[0] in one.section(other)
       and "A/%s-2#required#1" % CHAT[0] in one.section(settle))
    one = blocked()
    one.lose("B/%s-1" % CHAT[0], 2).lose("B/%s-2" % CHAT[0], 2)
    one.full()
    ok("nor does a prompt that B's replies keep out", "A/%s-1#required#1" % CHAT[0] in one.section(other))
    one = blocked(3)
    one.lose("B/%s-1" % CHAT[3], 1, (1,)).lose("B/%s-2" % CHAT[3], 1, (1,)).lose("A/%s-2" % CHAT[3], 1, (1,))
    one.full()
    ok("in a prompt that only B's replies keep out, A's other run needs no settling", "A/%s-2#required#1" % CHAT[3] in one.section(other)
       and "B/%s-2#required#1" % CHAT[3] in one.section(settle) and keys[0] in one.section(settle))
    one = blocked(0)
    pair = (one.pairs(), one.key()["pairs"][0])[1]
    key = "A/%s-%d#required#1" % (pair["prompt"], pair["run"]["A"])
    one.lose(key.split("#")[0], 1, (1,))
    ok("a disagreement on a reply in a made pair is listed to settle", one.rule(6) == NOT_RUN and key in one.section(settle))
    one = Case()
    for i in CHAT[:4]:
        one.lose("B/%s-1" % i, 1, (1,)).lose("B/%s-2" % i, 1, (1,))
    one.full()
    ok("B's are there as before", all("B/%s-2#required#1" % i in one.section(settle) for i in CHAT[:4]))


@case
def again():
    """A reply that was graded more than once."""
    name = "Replies with more than one graded call"

    def calls(one, grader, *lines):
        path = one.grades / ("grader-%d-calls.jsonl" % grader)
        path.write_text(path.read_text() + "".join(json.dumps({"reply": k, "grader": grader, "status": s, "cost_usd": 0.5}) + "\n" for k, s in lines))
        return one

    one = calls(Case(), 2, ("B/steps-1", "graded"), ("A/steps-1", "graded"), ("B/steps-1", "graded"), ("B/steps-1", "graded"),
                ("C/steps-2", "graded"), ("C/steps-2", "graded"))
    one.full()
    ok("a reply with three graded calls is listed, with its grader", re.search(r"(?m)^\| B/steps-1 \| 2 \| 3 \|$", one.section(name))
       and "A/steps-1" not in one.section(name))
    ok("so is a reply with two", re.search(r"(?m)^\| C/steps-2 \| 2 \| 2 \|$", one.section(name)))
    one = calls(calls(Case(), 1, ("B/steps-1", "graded")), 2, ("B/steps-1", "graded"), ("B/steps-1", "ungraded"), ("B/steps-1", "failed"),
                ("B/steps-1", "account error"))
    one.full()
    ok("one graded call of each grader, and calls that gave no grade, aren't", "None." in one.section(name))


def refuses(name, word, change):
    one = Case()
    change(one)
    before = sorted(str(p) for p in one.base.rglob("*"))
    ok("refuses: " + name, one.full() == one.pairs() == 2 and word in one.err and not one.text and sorted(str(p) for p in one.base.rglob("*")) == before)


@case
def refusals():
    before = f.git_status()
    with f.other_trees() as trees:
        for tree in trees:
            refuses("--out in another checkout of the repo", "repo", lambda one: setattr(one, "out", tree / "x"))
        ok("there's another checkout of the repo to refuse", trees)
    for place in (ROOT, ROOT / "docs", ROOT / "no-such" / "x"):
        refuses("--out in the repo: %s" % place.name, "repo", lambda one: setattr(one, "out", place))
    (pathlib.Path(BASE) / "to-repo").symlink_to(ROOT)
    refuses("--out through a link to the repo", "repo", lambda one: setattr(one, "out", pathlib.Path(BASE) / "to-repo" / "x"))
    ok("nothing is made in the repo", f.git_status() == before and not (ROOT / "no-such").exists())
    refuses("--out in ~/.claude", ".claude", lambda one: setattr(one, "out", one.base / ".claude" / "x"))
    refuses("--out in the test home", "test home", lambda one: setattr(one, "out", one.base / "test home" / "x"))
    refuses("--out in --replies", "--replies", lambda one: setattr(one, "out", one.replies / "x"))
    refuses("--out in --grades", "--grades", lambda one: setattr(one, "out", one.grades / "x"))
    refuses("no replies", "--replies", lambda one: setattr(one, "replies", one.base / "gone"))
    refuses("no grades", "--grades", lambda one: setattr(one, "grades", one.base / "gone"))
    refuses("grades with no manifest", "grades-manifest", lambda one: (one.grades / "grades-manifest.json").unlink())
    refuses("a grade that can't be read", "steps-1", lambda one: one.path("B/steps-1", 1).write_text("{oops"))
    for key in ("A_manifest_sha256", "B_manifest_sha256", "C_manifest_sha256", "evals_sha256", "graders"):
        path = "grades-manifest.json"
        refuses("grades with another " + key, key, lambda one: write(one.grades / path, dict(read(one.grades / path), **{key: "x"})))
    for key in ("cli_version", "model", "effort", "evals_sha256", "plugin_commit", "plugin_changes"):
        refuses("replies with another " + key, key, lambda one: write(one.replies / "B-manifest.json", dict(read(one.replies / "B-manifest.json"), **{key: "x"})))
    refuses("a missing manifest of the runner", "C-manifest", lambda one: (one.replies / "C-manifest.json").unlink())

    def new_reply(one):
        path = one.replies / "B/steps-1.json"
        write(path, dict(read(path), reply="Another reply."))

    refuses("a reply that changed after its grade", "B/steps-1", new_reply)
    for key, value in (("reply", "B/steps-2"), ("grader", 2), ("model", "another")):
        refuses("a grade with another " + key, "steps-1", lambda one: one.edit("B/steps-1", lambda g: g.update({key: value}), (1,)))
    for words in ("--replies", "--grades", "--out"):
        argv = ["--replies", "r", "--grades", "g", "--out", "o"]
        n = argv.index(words)
        status, _, err = f.call_main(report.main, Case().env, argv[:n] + argv[n + 2:], lambda: 1)
        ok("%s is required" % words, status == 2 and words in err)


subprocess.Popen = f.only_git
try:
    report = f.load("report")
    report.make_pairs
except Exception as error:
    print("FAIL scripts/evals/report can be loaded, with its parts: %r" % error)
    sys.exit(1)
try:
    make_start()
    status = f.run_cases()
finally:
    shutil.rmtree(BASE)
sys.exit(status)
