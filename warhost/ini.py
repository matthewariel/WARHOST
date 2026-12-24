"""variables.ini as text: read it as Eugen's server does, and change single values without touching the rest.

Measured on his server (docs/EVIDENCE.md, 2026-12-24): spaces around = are free, ; starts a comment unless it stands
in quotes, a byte order mark is skipped, and lines below a [section] count for nothing. A line without = and a key that
is there twice stop the server.
"""
from typing import NamedTuple

BOM = "﻿"


class Line(NamedTuple):
    kind: str  # setting, nothing (empty or a comment), section, or broken
    key: str = ""
    value: str = ""
    # Where the value stands in the line, so that a new one can take its place.
    begin: int = 0
    end: int = 0


def lines(text):
    """Only a line feed ends a line. splitlines() also breaks on characters a server name can hold."""
    found = text.split("\n")
    return found if found[-1] else found[:-1]


def parse(line):
    bare = line.removesuffix("\r")
    text = bare.removeprefix(BOM).strip(" \t")
    if not text or text.startswith(";"):
        return Line("nothing")
    if text.startswith("[") and "=" not in text:
        return Line("section") if text.endswith("]") else Line("broken")
    key, sign, _ = bare.partition("=")
    name = key.removeprefix(BOM).strip(" \t")
    if not sign or not name:
        return Line("broken")
    begin = len(key) + 1
    end, quoted = begin, False
    while end < len(bare) and (quoted or bare[end] != ";"):
        quoted ^= bare[end] == '"'
        end += 1
    if quoted and ";" in bare[begin:]:
        # A quote that is never closed does not hide a comment.
        end = bare.index(";", begin)
    while begin < end and bare[begin] in " \t":
        begin += 1
    while end > begin and bare[end - 1] in " \t":
        end -= 1
    return Line("setting", name, bare[begin:end], begin, end)


def settings(text):
    """(number of the line, Line) for everything that counts."""
    for number, line in enumerate(lines(text)):
        found = parse(line)
        if found.kind == "section":
            return
        if found.kind == "setting":
            yield number, found


def read(text):
    """All settings as the server takes them, and the names of those that are there more than once. The last one counts."""
    values, repeated = {}, set()
    for _, line in settings(text):
        if line.key in values:
            repeated.add(line.key)
        values[line.key] = unquoted(line.value)
    return values, repeated


def spelled(text, key):
    """A value as it stands in the file, with its quotes, or ""."""
    return next((line.value for _, line in reversed([*settings(text)]) if line.key == key), "")


def broken_lines(text):
    """The numbers, from 1, of the lines that stop Eugen's server."""
    found = []
    for number, line in enumerate(lines(text), 1):
        kind = parse(line).kind
        if kind == "section":
            break
        if kind == "broken":
            found.append(number)
    return found


def joined(found):
    return "\n".join(found) + "\n"


def replace(text, key, value):
    """The text with this value at every line of that key."""
    result = lines(text)
    for number, line in settings(text):
        if line.key == key:
            result[number] = result[number][:line.begin] + value + result[number].removesuffix("\r")[line.end:]
    return joined(result)


def put(text, key, value):
    """The text with this value for that key, on a new line when there is none. None takes the line out."""
    there = [number for number, line in settings(text) if line.key == key]
    result = lines(text)
    if value is None:
        return joined([line for number, line in enumerate(result) if number not in there])
    if there:
        return replace(text, key, value)
    at = next((number for number, line in enumerate(result) if parse(line).kind == "section"), len(result))
    while at and not result[at - 1].strip():
        at -= 1
    return joined([*result[:at], f"{key} = {value}", *result[at:]])


def mended(text):
    """The text without what stops the server: broken lines and all but the last of a repeated key become comments."""
    result, last, off = lines(text), {}, [number - 1 for number in broken_lines(text)]
    for number, line in settings(text):
        if line.key in last:
            off.append(last[line.key])
        last[line.key] = number
    for number in off:
        result[number] = f"; {result[number]}"
    return joined(result)


def unquoted(value):
    """What the server makes of a value: without the quotes around it."""
    return value[1:-1] if len(value) > 1 and value[0] == value[-1] == '"' else value


def needs_quotes(name):
    """Eugen's server stops at a name with [ ] or =, unless it is in quotes. A name that works is not changed."""
    return '"' not in name and any(sign in name for sign in "[]=")


def with_quoted_name(text):
    """Quotes around everything after ServerName =, because an owner with [ ] in his name hardly meant ; as a comment."""
    result = lines(text)
    for number, line in settings(text):
        if line.key == "ServerName":
            bare = result[number].removesuffix("\r")
            result[number] = f'{bare[:line.begin]}"{bare[line.begin:]}"'
    return joined(result)
