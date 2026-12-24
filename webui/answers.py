"""What goes back to the browser."""
import json
from email.utils import formatdate
from http import HTTPStatus
from typing import NamedTuple

POLICY = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; font-src 'self'; connect-src 'self'; "
          "base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
ALWAYS = {"Content-Security-Policy": POLICY, "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "Server": "WARHOST"}


class Answer(NamedTuple):
    status: int
    body: bytes = b""
    headers: dict = {}


def of_json(status, payload, **headers):
    body = json.dumps(payload, separators=(",", ":")).encode()
    return Answer(status, body, {"Content-Type": "application/json", "Cache-Control": "no-store", **headers})


def refusal(status, code, sentence):
    """`code` is for the page's own script, `sentence` for the owner."""
    return of_json(status, {"ok": False, "error": sentence, "error_code": code})


def short_page(status, sentence):
    """`sentence` is one of ours and never holds anything a visitor sent."""
    body = (f'<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
            f"<title>WARHOST</title><h1>WARHOST</h1><p>{sentence}</p></html>\n").encode()
    return Answer(status, body, {"Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store"})


def _wants(header, word):
    """Whether a list such as Accept-Encoding or If-None-Match names `word` and does not switch it off."""
    for part in header.split(","):
        name, _, more = part.partition(";")
        if name.strip().removeprefix("W/") == word:
            return more.replace(" ", "") not in ("q=0", "q=0.0", "q=0.00", "q=0.000")
    return False


def of_file(file, accept_encoding, if_none_match):
    body, tag, headers = file.plain, f'"{file.tag}"', {"Content-Type": file.kind, "Cache-Control": "no-cache", "Vary": "Accept-Encoding"}
    if file.zipped and _wants(accept_encoding.lower(), "gzip"):
        body, tag = file.zipped, f'"{file.tag}-gz"'
        headers["Content-Encoding"] = "gzip"
    headers["ETag"] = tag
    if if_none_match.strip() == "*" or _wants(if_none_match, tag):
        return Answer(304, b"", headers)
    return Answer(200, body, headers)


def as_bytes(answer, close, body=True):
    """The whole answer as it goes over the wire. `body` is off for HEAD."""
    lines = [f"HTTP/1.1 {answer.status} {HTTPStatus(answer.status).phrase}"]
    # The page counts the minutes of a match by this clock, because a phone's own may be wrong.
    headers = {**ALWAYS, "Date": formatdate(usegmt=True), **answer.headers, "Content-Length": str(len(answer.body)), "Connection": "close" if close else "keep-alive"}
    if answer.status == 304:
        del headers["Content-Length"]
    lines += [f"{name}: {value}" for name, value in headers.items()]
    return "\r\n".join(lines).encode("latin-1") + b"\r\n\r\n" + (answer.body if body else b"")
