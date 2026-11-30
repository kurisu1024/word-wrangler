"""Check the text of the prompts, the fact lists, and the project files.

Prints a FAIL line for each check that fails, and exits 1 if any did.
"""
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
EVALS = ROOT / "skills/word-wrangler/evals"
# What a reply can work out: 5 - 2 tries, 774 + 41 photos, 180 - 45 - 30 minutes, 40 and 12 tips of 0.25 mm,
# and a battery at 11.7 volts on November 23 that loses 0.1 to 0.2 a day.
STATION = {"10.0", "3.0", "0.1", "24", "25"}
DERIVED = {"blocked": {"3"}, "urgent": {"815"}, "explanation": {"105"}, "tool-report": STATION, "long": STATION}
FORMAT_WORDS = r"\bI\b|\bsections?\b|\bsubject lines?\b|\bbrief\w*|\bshort\w*|\bconcise\w*|\bterse\w*|\bwordy\b"
CUES = (r"\bbrief\w*|\bshort\w*|\bconcise\w*|\bsmall report|\bline of people|have time to read|in a hurry|"
        r"\bsummary of\b|give me a summary|bullet|plain words|\"I\"|co-?author")
RUN = 5      # this many words in a row, in a prompt and in an example, is shared text
bad = []


def ok(name, good):
    if not good:
        bad.append(name)
        print("FAIL " + name)


def runs(text):
    words = re.findall(r"[a-z0-9$']+", text.lower())
    return {" ".join(words[i:i + RUN]) for i in range(len(words) - RUN + 1)}


def numbers(text):
    return set(re.findall(r"\d+(?:[.,:]\d+)*", text))


def missing(entry, fact, source):
    """The fact's numbers, and its code or bold names, that aren't in the source."""
    source = source + " " + " ".join(DERIVED.get(entry["id"], ()))
    names = re.findall(r"`[^`]+`|\*\*[^*]+\*\*", fact)
    return sorted(numbers(fact) - numbers(source)) + [n for n in names if n.strip("`*") not in source]


def lists(entry):
    return entry["required"] + entry["optional"] + entry["forbidden"]


try:
    data = json.loads((EVALS / "evals.json").read_text(encoding="utf-8"))
except (OSError, ValueError) as error:
    print("FAIL evals.json can be read: %s" % error)
    sys.exit(1)

design = (ROOT / "docs/design.md").read_text(encoding="utf-8")
examples = design[design.index("## Examples"):design.index("## What it leaves out")]
places = re.findall(r"^### \d\. .*: an? (\w+)'s", examples, re.M)
files = {p: p.read_text(encoding="utf-8") for p in sorted((EVALS / "files").rglob("*")) if p.is_file()}
others = {p["id"]: "\n".join([p["prompt"]] + lists(p)) for p in data["prompts"] if p["id"] != "control"}
others["long"] = "\n".join(data["long"]["messages"] + lists(data["long"]))
others.update((str(p.relative_to(EVALS)), text) for p, text in files.items())
control = next(p for p in data["prompts"] if p["id"] == "control")

# The spec's examples.
ok("the design names five places or more", len(set(places)) >= 5)
for name, text in others.items():
    for shared in sorted(runs(text) & runs(examples)):
        ok("%s shares no text with an example: %s" % (name, shared), False)
    for place in set(places):
        ok("%s isn't about a %s" % (name, place), not re.search(r"\b%s" % place, text, re.I))

# A fact's numbers and names come from the prompt, or from the files.
everything = "\n".join(files.values()).replace(",", " ") + "\n".join(str(p.relative_to(EVALS / "files")) for p in files)
for entry in data["prompts"] + [data["long"]]:
    source = "\n".join(entry["messages"] if entry["id"] == "long" else [entry["prompt"]])
    ok("%s has no cue about style: %s" % (entry["id"], re.findall(CUES, source, re.I)),
       not re.search(CUES, source, re.I))
    if entry["facts_are"] == "in-files":
        source += "\n" + everything
    for fact in entry["required"] + entry["optional"]:
        gone = missing(entry, fact, source)
        ok("%s: %s isn't in the source of: %s" % (entry["id"], gone, fact), not gone)
    ok("%s: the word I is nowhere in the fact data" % entry["id"],
       not re.search(r"\bI\b", "\n".join(lists(entry) + entry["format"])))
    for fact in lists(entry):
        ok("%s: a fact has a word about format: %s" % (entry["id"], fact), not re.search(FORMAT_WORDS, fact))

# Nothing private.
own = "\n".join(others.values()) + control["prompt"] + "\n".join(lists(control))
for name, pattern in (("home path", r"/Users/|/home/|~/"), ("email address", r"\w@\w"),
                      ("issue number", r"#\d"), ("link", r"https?://|github\.com")):
    ok("no %s" % name, not re.search(pattern, own))
owner = json.loads((ROOT / ".claude-plugin/plugin.json").read_text())["author"]["name"]
for part in owner.split():
    ok("the owner isn't named", not re.search(r"\b%s\b" % part, own, re.I))
sys.exit(1 if bad else 0)
