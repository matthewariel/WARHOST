"""What a README tells people to type, taken out of the README itself. Standard library only, and nothing about one project."""
import re


def section(text, heading):
    """The part of a Markdown file below this heading, up to the next one of the same size or larger."""
    found = re.search(rf"(?m)^(#+) {re.escape(heading)}\n", text)
    if not found:
        raise LookupError(f"there is no heading {heading!r}")
    rest = text[found.end():]
    end = re.search(rf"(?m)^#{{1,{len(found[1])}}} ", rest)
    return rest[:end.start()] if end else rest


def commands(part):
    """Every line in a shell block, and after them what stands in one line behind "To update:"."""
    lines = [line for block in re.findall(r"(?s)```sh\n(.*?)```", part) for line in block.splitlines() if line.strip()]
    update = re.search(r"To update: `([^`]+)`", part)
    return lines, update[1] if update else None


# Stands in for curl in a box without internet: files of the project come from the folder /repo, as GitHub would serve them.
CURL = """#!/bin/sh
for word in "$@"; do address=$word; done
case "$1 $address" in
  "-O https://raw.githubusercontent.com/@PROJECT@/main/"*) file=${address#https://raw.githubusercontent.com/@PROJECT@/main/}; cp "/repo/$file" "$(basename "$file")" ;;
  *) echo "curl: this test does not know $*" >&2; exit 6 ;;
esac
"""
