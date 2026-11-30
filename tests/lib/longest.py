"""Print the word count of the longest sentence in a file.

A sentence ends at ".", "?", or "!" followed by a space or a line end,
or at a line end.
"""
import re
import sys


def longest(text):
    best = 0
    for line in text.split("\n"):
        for sentence in re.split(r"(?<=[.?!])(?:\s+|$)", line):
            best = max(best, len(sentence.split()))
    return best


if __name__ == "__main__":
    print(longest(open(sys.argv[1]).read()))
