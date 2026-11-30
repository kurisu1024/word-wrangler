"""Write each "After:" block quote in the spec to its own file in a folder.

Usage: after_blocks.py <folder>. Prints how many blocks it wrote. The leading
"> " is removed, so a fenced block inside an After reaches the counter as a
fence.
"""
import pathlib
import sys

SPEC = pathlib.Path(__file__).resolve().parents[2] / "docs/design.md"


def blocks():
    lines = SPEC.read_text().split("\n")
    found = []
    i = 0
    while i < len(lines):
        if lines[i] == "After:":
            i += 1
            while i < len(lines) and lines[i] == "":
                i += 1
            quote = []
            while i < len(lines) and lines[i].startswith(">"):
                line = lines[i][1:]
                quote.append(line[1:] if line.startswith(" ") else line)
                i += 1
            found.append("\n".join(quote) + "\n")
        else:
            i += 1
    return found


if __name__ == "__main__":
    folder = pathlib.Path(sys.argv[1])
    folder.mkdir(parents=True, exist_ok=True)
    found = blocks()
    for n, text in enumerate(found, 1):
        (folder / ("after-%d.md" % n)).write_text(text)
    print(len(found))
