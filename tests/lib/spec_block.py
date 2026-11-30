"""Print the fenced block under "### Text of `hooks/<name>.md`" in docs/design.md."""
import pathlib
import sys

SPEC = pathlib.Path(__file__).resolve().parents[2] / "docs/design.md"


def block(name):
    lines = SPEC.read_text().split("\n")
    heading = "### Text of `hooks/%s.md`" % name
    start = lines.index(heading)
    first = next(i for i in range(start, len(lines)) if lines[i].startswith("```")) + 1
    last = next(i for i in range(first, len(lines)) if lines[i].startswith("```"))
    return "\n".join(lines[first:last]).rstrip("\n") + "\n"


if __name__ == "__main__":
    sys.stdout.write(block(sys.argv[1]))
