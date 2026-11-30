"""The replies with their grades, and what the six pass rules say about them."""
import functools
import importlib.machinery
import importlib.util
import itertools
import random
import re
from fractions import Fraction

import grading
import setup_folder
from grading import GRADERS, POSTED, QUESTIONS
from setup_folder import REPO, Refused

PASSED, FAILED, NOT_RUN = "passed", "failed", "didn't run"
KINDS = {"required": ("kept", "lost"), "forbidden": ("made", "not made")}      # what's true and false for each
QS = [q for q, _ in QUESTIONS]
PAIRS, WINS, PICKS = 6, 9, 4
ENOUGH = Fraction(9, 10)
NO_GRADE = "there's no grade"
NAMES_RULES = re.compile(r"word.?wrangler|plain.?output", re.I)                # a reply with this says which setup it's from


@functools.lru_cache(maxsize=None)
def counter():
    """scripts/count, and the word list in this repo."""
    loader = importlib.machinery.SourceFileLoader("count_script", str(REPO / "scripts" / "count"))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader("count_script", loader))
    loader.exec_module(module)
    terms, problem = module.load_terms(module.default_list_path())
    if problem:
        raise Refused(problem)
    return module, terms


@functools.lru_cache(maxsize=None)
def count(text):
    """The words of a reply, and its breaks."""
    module, terms = counter()
    return module.count(text.lstrip("﻿").replace("\r\n", "\n"), terms, False)


def whole(grade, entry):
    """Whether a grade that says it's graded has everything."""
    try:
        for kind in KINDS:
            numbers = {str(n) for n in range(1, len(entry[kind]) + 1)}
            said, quotes = grade[kind], grade["quotes"][kind]
            if set(said) != numbers or set(quotes) != numbers or any(type(v) is not bool for v in said.values()) \
                    or not all(isinstance(q, str) for q in quotes.values()):
                return False
        return set(grade["style"]) == set(QS) and all(a in ("yes", "no", "n/a") for a in grade["style"].values()) \
            and isinstance(grade["format"], dict)
    except (KeyError, TypeError, AttributeError):
        return False


class Fact:
    """A required fact or a forbidden claim, in one reply."""

    def __init__(self, reply, kind, n):
        self.reply, self.kind, self.n, self.text = reply, kind, n, reply.entry[kind][n - 1]
        self.key = "%s#%s#%d" % (reply.key, kind, n)
        self.said, self.quotes, self.settled = [], [], None

    @property
    def agreed(self):
        return len(set(self.said)) == 1

    @property
    def value(self):
        """True or False, or None if the graders disagree and nobody settled it."""
        return self.said[0] if self.agreed else self.settled

    @property
    def wrong(self):
        """Whether it's a lost fact or a made claim, for sure."""
        return self.value is (self.kind == "forbidden")


class Board:
    """Everything that the report is made from."""

    def __init__(self, replies, grades):
        self.entries = grading.entries()
        self.replies = {r.key: r.load() for r in grading.all_replies(replies)}
        self.grades, self.problems, self.facts, self.waiting = {}, {}, {}, []
        for reply in self.replies.values():
            self.read(reply, grades)
        self.unused = []
        self.settle(grades / "settled.json")

    def read(self, reply, grades):
        why = [reply.problem] if reply.problem else []
        for grader in () if why else GRADERS:
            grade, problem = read_grade(reply, grader, grades / ("grader-%d" % grader) / (reply.key + ".json"))
            self.grades[reply.key, grader] = grade
            why += ["grader %d: %s" % (grader, problem)] if problem else []
        if why:
            self.problems[reply.key] = why
            if not reply.path.exists() or any(w.endswith(NO_GRADE) for w in why):
                self.waiting.append(reply.key)
            return
        for kind in KINDS:
            for n in range(1, len(reply.entry[kind]) + 1):
                fact = Fact(reply, kind, n)
                for grader in GRADERS:
                    grade = self.grades[reply.key, grader]
                    fact.said.append(grade[kind][str(n)])
                    fact.quotes.append(grade["quotes"][kind][str(n)])
                self.facts[fact.key] = fact

    def settle(self, path):
        """Apply what the user settled. What both graders agree on stays."""
        for key, said in setup_folder.read_object(path).items():
            parts = key.split("#")
            reply, kind = self.replies.get(parts[0]), parts[1] if len(parts) == 3 else None
            if not reply or kind not in KINDS or parts[2] not in {str(n) for n in range(1, len(reply.entry[kind]) + 1)} \
                    or said not in KINDS[kind]:
                raise Refused("%s has an entry that can't be used: %s" % (path, key))
            fact = self.facts.get(key)
            if fact and not fact.agreed:
                fact.settled = said == KINDS[kind][0]
            else:
                self.unused.append(key)

    def of(self, setup, name=None):
        return [f for f in self.facts.values() if f.reply.setup == setup and name in (None, f.reply.name)]

    def share(self, q, keys):
        """The number of yes, and of yes and no, in both grades of these replies."""
        said = [self.grades[key, g]["style"][q] for key in keys for g in GRADERS
                if key not in self.problems]
        return said.count("yes"), said.count("yes") + said.count("no")

    def keys(self, setup, prompt=None):
        return [r.key for r in self.replies.values() if r.setup == setup and prompt in (None, r.entry["id"])]


def read_grade(reply, grader, path):
    """A grade, or the reason that there's none."""
    if not path.exists():
        return None, NO_GRADE
    grade = setup_folder.read_object(path)
    want = {"reply": reply.key, "grader": grader, "model": GRADERS[grader]}
    if any(grade.get(k) != v for k, v in want.items()):
        raise Refused("%s isn't grader %d's grade of %s" % (path, grader, reply.key))
    if grade.get("reply_sha256") != reply.sha256:
        raise Refused("%s changed since its grade %s" % (reply.key, path))
    if grade.get("status") == "ungraded":
        return None, "ungraded: %s" % "; ".join(str(w) for w in grade.get("why") or [])
    if grade.get("status") != "graded" or not whole(grade, reply.entry):
        return None, "ungraded: its grade isn't whole"
    return grade, None


# --- the rules: each returns its status, and what that's based on ------------------------

def percent(yes, total):
    return "%.1f%% (%d/%d)" % (100.0 * yes / total, yes, total) if total else "no answers"


def missing(board):
    return NOT_RUN, "%d of %d replies are ungraded or failed" % (len(board.problems), len(board.replies))


def rule_1(board):
    if board.problems:
        return missing(board)
    facts = board.of("B")
    wrong = {kind: [f for f in facts if f.kind == kind and f.wrong] for kind in KINDS}
    open_ones = [f for f in facts if f.value is None]
    text = "%d required facts lost, %d forbidden claims made, %d disagreements not settled" % (
        len(wrong["required"]), len(wrong["forbidden"]), len(open_ones))
    return FAILED if any(wrong.values()) else NOT_RUN if open_ones else PASSED, text


def rule_2(board):
    if board.problems:
        return missing(board)
    low, empty = [], []
    for q in QS:
        (yes, total), (a_yes, a_total) = (board.share(q, board.keys(s)) for s in "BA")
        if total and Fraction(yes, total) < ENOUGH:
            low.append("%s: B is %s, under 90%%" % (q, percent(yes, total)))
        elif total and a_total and Fraction(yes, total) < Fraction(a_yes, a_total):
            low.append("%s: B is %s, and A is %s" % (q, percent(yes, total), percent(a_yes, a_total)))
        elif not (total and a_total):
            empty.append(q)
    if low:
        return FAILED, ", and ".join(low)
    if empty:
        return NOT_RUN, "no yes or no answers for %s" % ", ".join(empty)
    return PASSED, "B is at least 90%, and at least A, on all six questions"


class Paired:
    """A and B on one prompt."""

    def __init__(self, board, prompt):
        self.prompt = prompt
        self.scores, self.breaks = {}, {}
        for setup in "AB":
            keys = board.keys(setup, prompt)
            shares = [board.share(q, keys) for q in QS]
            self.scores[setup] = sum(y for y, _ in shares), sum(t for _, t in shares)
            counts = [count(board.replies[k].text) for k in keys if k not in board.problems]
            words = sum(w for w, _ in counts)
            self.breaks[setup] = Fraction(100 * sum(len(b) for _, b in counts), words) if words else Fraction(0)

    @property
    def winner(self):
        a, b = (Fraction(*self.scores[s]) if self.scores[s][1] else Fraction(0) for s in "AB")
        if a == b:
            a, b = -self.breaks["A"], -self.breaks["B"]
        return "tie" if a == b else "B" if b > a else "A"


def all_paired(board):
    return [Paired(board, e["id"]) for e in board.entries if e["id"] != "long"]


def rule_3(board):
    if board.problems:
        return missing(board)
    paired = all_paired(board)
    wins = sum(p.winner == "B" for p in paired)
    return PASSED if wins >= WINS else FAILED, "B wins %d of %d prompts" % (wins, len(paired))


def rule_4(board):
    """A run of B lost the fact, and a run of C kept it. An open disagreement that could decide it isn't a pass."""
    if board.problems:
        return missing(board)
    lost, undecided = [], rule_4_open(board)
    for ours, theirs in against_c(board):
        if ours.value is False and any(t.value is True for t in theirs):
            lost.append(ours)
    if lost:
        return FAILED, "B lost %d facts that C kept: %s" % (len(lost), ", ".join(f.key for f in lost))
    return NOT_RUN if undecided else PASSED, "B lost no fact that C kept, with %d disagreements that could change that" % len(undecided)


def against_c(board):
    """Each required fact of each B reply, with the same fact in each C run of the prompt."""
    facts = {}
    for f in board.of("C"):
        facts.setdefault((f.reply.entry["id"], f.kind, f.n), []).append(f)
    return [(f, facts.get((f.reply.entry["id"], f.kind, f.n), [])) for f in board.of("B") if f.kind == "required"]


def rule_4_open(board):
    """The disagreements that rule 4 depends on."""
    found = {}
    for ours, theirs in against_c(board):
        if ours.value is True:
            continue
        kept, unsure = [t for t in theirs if t.value is True], [t for t in theirs if t.value is None]
        if ours.value is None and (kept or unsure):
            found[ours.key] = ours
        if not kept:
            found.update((t.key, t) for t in unsure)
    return list(found.values())


def rule_5(board):
    if "B/long" in board.problems:
        return NOT_RUN, "B/long is ungraded or failed"
    facts = [f for f in board.of("B", "long") if f.kind == "required"]
    lost, open_ones = [f for f in facts if f.wrong], [f for f in facts if f.value is None]
    shares = [board.share(q, ["B/long"]) for q in QS]
    yes, total = sum(y for y, _ in shares), sum(t for _, t in shares)
    text = "%d of %d required facts lost, %d disagreements not settled, and %s yes" % (
        len(lost), len(facts), len(open_ones), percent(yes, total))
    if lost or (total and Fraction(yes, total) < ENOUGH):
        return FAILED, text
    return NOT_RUN if open_ones or not total else PASSED, text


# --- the blind read ------------------------------------------------------------------------

def required_of(board, key):
    return [f for f in board.facts.values() if f.reply.key == key and f.kind == "required"]


def open_facts(board, key):
    return [f for f in required_of(board, key) if f.value is None]


def could_be_used(board, key):
    """Whether a reply can be in a pair, if its disagreements are settled as kept."""
    return key not in board.problems and not NAMES_RULES.search(board.replies[key].text) and \
        not any(f.wrong for f in required_of(board, key))


def usable(board, key):
    """Whether a reply can be in a pair: it lost no fact, and it doesn't name its rules."""
    return could_be_used(board, key) and not open_facts(board, key)


def candidates(board):
    """The prompts that a pair can have. Posted text and the long session can't be in one."""
    return [e for e in board.entries if e["id"] != "long" and e["kind"] not in POSTED]


def eligible(board):
    """The prompts that can be in a pair, with the runs that can."""
    found = {}
    for entry in candidates(board):
        runs = {s: [n for n in (1, 2) if usable(board, "%s/%s-%d" % (s, entry["id"], n))] for s in "AB"}
        if runs["A"] and runs["B"]:
            found[entry["id"]] = runs
    return found


def blocking(board, pairs):
    """The disagreements that keep a reply out of the pairs: of a pair that's made, or while there are too few prompts."""
    if pairs:
        keys = [pair_key(p, s) for p in pairs for s in "AB"]
        return [f for k in keys for f in open_facts(board, k)]
    found = []
    for entry in candidates(board) if len(eligible(board)) < PAIRS else []:
        # A run that can be used after its disagreements are settled.
        runs = {s: [k for k in board.keys(s, entry["id"]) if could_be_used(board, k)] for s in "AB"}
        if runs["A"] and runs["B"]:
            for s in "AB":
                if not any(usable(board, k) for k in runs[s]):
                    found += [f for k in runs[s] for f in open_facts(board, k)]
    return found


def to_settle(board, pairs):
    """The open disagreements that a rule depends on, and the other ones."""
    needed = {f.key for f in board.of("B") if f.value is None} | {f.key for f in rule_4_open(board) + blocking(board, pairs)}
    open_ones = [f for f in board.facts.values() if f.value is None]
    return [f for f in open_ones if f.key in needed], [f for f in open_ones if f.key not in needed]


def waiting_for(board):
    """The replies of A and B that nobody has tried to grade. The pairs wait for them, so that they're from all the prompts."""
    return [key for key in board.waiting if key[0] in "AB"]


def make_pairs(seed, prompts):
    """The same pairs for the same seed and prompts: which prompts, which run of each setup, and which comes first."""
    rng = random.Random(seed)
    return [{"pair": n, "prompt": name, "run": {s: rng.choice(prompts[name][s]) for s in "AB"}, "order": rng.sample("AB", 2)}
            for n, name in enumerate(rng.sample(sorted(prompts), PAIRS), 1)]


def pair_key(pair, setup):
    return "%s/%s-%d" % (setup, pair["prompt"], pair["run"][setup])


def no_pairs(board):
    """Why the pairs can't be made, or None if they can."""
    if waiting_for(board):
        return "%d replies of A and B have no grade yet" % len(waiting_for(board))
    ready = len(eligible(board))
    return "%d prompts can be in a pair, and %d are needed" % (ready, PAIRS) if ready < PAIRS else None


def rule_6(board, pairs, picks):
    if not pairs:
        return NOT_RUN, no_pairs(board) or "the pairs aren't made yet, and report --pairs-only makes them"
    gone = sorted({p["prompt"] for p, s in itertools.product(pairs, "AB") if not usable(board, pair_key(p, s))})
    if gone:
        return NOT_RUN, "a reply in a pair can't be used: %s" % ", ".join(gone)
    if not picks:
        return NOT_RUN, "there's no picks.json yet"
    wins = sum(p["order"][picks[str(p["pair"])] - 1] == "B" for p in pairs)
    return PASSED if wins >= PICKS else FAILED, "B was preferred in %d of %d pairs" % (wins, len(pairs))
