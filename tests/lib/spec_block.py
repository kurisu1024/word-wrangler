"""Print the fenced block under "### Text of `hooks/<name>.md`" in docs/design.md.

Until the skill exists, `full` drops its last paragraph and
`subagent` drops its last sentence, because both name the skill.
"""
import pathlib
import sys

SPEC = pathlib.Path(__file__).resolve().parents[2] / "docs/design.md"
SUBAGENT_LAST = " Before writing one, load the word-wrangler:word-wrangler skill if it's available."


def block(name):
    lines = SPEC.read_text().split("\n")
    heading = "### Text of `hooks/%s.md`" % name
    start = lines.index(heading)
    first = next(i for i in range(start, len(lines)) if lines[i].startswith("```")) + 1
    last = next(i for i in range(first, len(lines)) if lines[i].startswith("```"))
    return "\n".join(lines[first:last]).rstrip("\n") + "\n"


def trimmed(name):
    text = block(name)
    if name == "full":
        paragraphs = text.rstrip("\n").split("\n\n")
        text = "\n\n".join(paragraphs[:-1]) + "\n"
    elif name == "subagent":
        assert text.count(SUBAGENT_LAST) == 1
        text = text.replace(SUBAGENT_LAST, "")
    return text


if __name__ == "__main__":
    sys.stdout.write(trimmed(sys.argv[1]))
