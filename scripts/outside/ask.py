"""Asks everything outside of WARHOST that can change by itself, and writes the answers into one file.

  IMAGE=ghcr.io/OWNER/warhost@sha256:... python3 scripts/outside/ask.py FACTS [FOLDER]

Steam is asked by the image that is out, with its own code. FOLDER is a second copy of the repository (dev). Its mods are asked
for as well, and its tools count: what is new there already needs nobody to do anything. An answer that does not come is asked for again after ten minutes, and after another half an hour.
What is missing then stands in FACTS as missing. This ends with an error only when FACTS cannot be written.
"""
import http.client
import json
import os
import pathlib
import re
import sys
import time
import urllib.request
import uuid

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "pipeline"), str(HERE)]
import lists  # noqa: E402
from shell import Problem, main, must, patiently, run, summary  # noqa: E402

ROOT = HERE.parent.parent
WAITS = [float(text) for text in os.environ.get("OUTSIDE_WAITS", "600 1800").split()]
NEWS = "https://api.steampowered.com/ISteamNews/GetNewsForApp/v2/?appid=1611600&count=60&maxlength=200&feeds=steam_community_announcements"
NPM = "https://registry.npmjs.org/"
DOWNLOADER = "SteamRE/DepotDownloader"
WHOLE = 1800  # seconds for one round of questions inside the image
# Eugen's server and the script that starts it are an empty file in this container, and nobody can put them back: it runs
# without any rights, in a network of its own without an open port. So it has no program that knows Eugen's address.
SHUT = ["/server/warno-server", "/server/entrypoint2.sh"]


def fetch(url):
    request = urllib.request.Request(url, headers={"User-Agent": "warhost-weekly-look"})
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.load(response)


def inside(image, mods, packs):
    """One round of questions, asked by scripts/outside/inside.py in the image."""
    network = f"warhost-outside-{uuid.uuid4().hex[:8]}"
    must("docker", "network", "create", "--label", "scope=warhost-outside", network)
    try:
        shut = [part for path in SHUT for part in ("--volume", f"/dev/null:{path}:ro")]
        done = run("docker", "run", "--rm", "--init", "--interactive", "--name", network, "--network", network, "--label", "scope=warhost-outside",
                   "--user", "warhost-web", "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--read-only", "--tmpfs", "/tmp:mode=1777",
                   "--memory", "2g", "--workdir", "/tmp", "--env", "HOME=/tmp", *shut, "--entrypoint", "timeout", image, str(WHOLE), "python3", "-B", "-",
                   "--mods", *mods, "--packs", *packs, input=(HERE / "inside.py").read_text(encoding="utf-8"))
    finally:
        run("docker", "network", "rm", network)
    last = done.stdout.strip().rpartition("\n")[2]
    try:
        return json.loads(last)
    except ValueError:
        said = (done.stderr or done.stdout).strip()[-400:]
        return {"mods": {}, "maps": {}, "problem": f"The question inside the image ended with status {done.returncode}: {said}"}


def complete(mod):
    return bool(mod.get("version") and mod.get("built_for"))


def steam(image, ids):
    """{"mods", "maps", "problem"}. Only what is still missing is asked for again."""
    found = {"mods": {}, "maps": {}, "problem": ""}
    for wait in [*WAITS, None]:
        # One mod that hangs uses up the time of all behind it. So whatever nobody got to is first the next time.
        mods = sorted((mod for mod in ids if not complete(found["mods"].get(mod, {}))), key=lambda mod: found["mods"].get(mod, {}).get("asked", False))
        packs = [mod for mod in ids if "setups" not in found["maps"].get(mod, {}) and found["mods"].get(mod, {"shown": True})["shown"]]
        answer = {"mods": {}, "maps": {}, "problem": "", **(asked(inside, image, mods, packs) if mods or packs else {})}
        found["mods"].update(answer["mods"])
        found["maps"].update(answer["maps"])
        found["problem"] = answer["problem"]
        packs = [mod for mod in packs if "setups" not in found["maps"].get(mod, {}) and found["mods"].get(mod, {"shown": True})["shown"]]
        if wait is None or not packs and not found["problem"] and all(complete(found["mods"].get(mod, {})) for mod in ids):
            return found
        print(f"Not everything answered. Asking again in {wait / 60:g} minutes.", flush=True)
        time.sleep(wait)


def newest_game(news):
    """The newest version among Eugen's patch notes. Their titles have it: "v217301: Patch Notes"."""
    found = []
    for item in news["appnews"]["newsitems"]:
        number = re.search(r"\bv\.? ?(\d{5,7})\b", item["title"]) or re.match(r"\W*Update (\d{5,7})\b", item["contents"])
        if number:
            found.append((int(number[1]), item["date"], item["title"], item["url"]))
    if not found:
        raise Problem("no post in Steam's news feed names a version of WARNO")
    # Some hot fixes keep the number. The first post with it says what changed.
    number = max(found)[0]
    _, date, title, url = min(entry for entry in found if entry[0] == number)
    if not re.fullmatch(r"https://[\w.-]+/[\w./-]+", url):
        raise Problem(f"the news feed has an odd address: {url[:100]}")
    return {"version": str(number), "date": day(date), "title": title[:120], "url": url}


def day(seconds):
    return time.strftime("%Y-%m-%d", time.gmtime(seconds))


def on_github(path):
    # Not without signing in: GitHub's machines share an address, and its limit is always used up.
    return json.loads(patiently("gh", "api", path))


def downloader(_, ours):
    newest = on_github(f"repos/{DOWNLOADER}/releases/latest")
    return {"since": on_github(f"repos/{DOWNLOADER}/releases/tags/DepotDownloader_{ours}")["published_at"][:10], "newest": newest["tag_name"].removeprefix("DepotDownloader_"),
            "digest": next((asset.get("digest") or "" for asset in newest["assets"] if asset["name"] == "DepotDownloader-linux-x64.zip"), "")}


def package(name, ours):
    about = fetch(NPM + name)
    return {"since": about["time"][ours][:10], "newest": about["dist-tags"]["latest"]}


def action(name, ours):
    return {"since": on_github(f"repos/{name}/releases/tags/v{ours}")["published_at"][:10], "newest": on_github(f"repos/{name}/releases/latest")["tag_name"].removeprefix("v")}


def tools(root):
    """[{name, ours, where, since, newest}] for everything the repository pins, `since` being the day our version came out.
    One that nobody answered for has a `problem` instead of the last two."""
    root = pathlib.Path(root)
    pinned = [("DepotDownloader", re.search(r"DEPOTDOWNLOADER_VERSION=(\S+)", (root / "Dockerfile").read_text())[1], "Dockerfile", downloader)]
    pinned += [(name, version, "tests/ui/package.json", package) for name, version in json.loads((root / "tests/ui/package.json").read_text())["dependencies"].items()]
    used = {found for path in (root / ".github/workflows").glob("*.yml") for found in re.findall(r"uses: ([\w-]+/[\w-]+)\S*@[0-9a-f]{40}\s+# v(\S+)", path.read_text())}
    pinned += [(name, version, ".github/workflows", action) for name, version in sorted(used)]
    return [{"name": name, "ours": ours, "where": where, **asked(question, name, ours)} for name, ours, where, question in pinned]


def asked(question, *args):
    """The answer, or {"problem": why there is none}."""
    try:
        return question(*args)
    except (Problem, OSError, http.client.HTTPException, ValueError, KeyError, TypeError, IndexError, AttributeError) as problem:
        return {"problem": f"{type(problem).__name__}: {problem}"[:600]}


def news():
    for wait in [5, 30, None]:
        found = asked(lambda: newest_game(fetch(NEWS)))
        if "problem" not in found or wait is None:
            return found
        time.sleep(wait if WAITS and WAITS[-1] else 0)


def from_arguments():
    facts, folders = pathlib.Path(sys.argv[1]), [ROOT, *sys.argv[2:]]
    ids = list(dict.fromkeys(mod for folder in folders for mod in lists.read(folder).mods))
    found = {"day": day(time.time()), "game": news(), "tools": asked(tools, folders[-1])}
    image = os.environ.get("IMAGE", "")
    found["steam"] = steam(image, ids) if image else {"mods": {}, "maps": {}, "problem": "The image that is out is from before WARHOST 1.30."}
    facts.parent.mkdir(parents=True, exist_ok=True)
    facts.write_text(json.dumps(found, indent=1) + "\n", encoding="utf-8")
    lines = [f"- WARNO: {found['game'].get('version') or found['game']['problem']}"]
    for mod in ids:
        about, maps = found["steam"]["mods"].get(mod, {}), found["steam"]["maps"].get(mod, {})
        lines.append(f"- {mod} {about.get('title', '')}: version {about.get('version') or '?'} for WARNO {about.get('built_for') or '?'}, "
                     f"{len(maps['setups']) if 'setups' in maps else 'no list of'} setups. {about.get('problem', '')}")
    tools_found = found["tools"] if isinstance(found["tools"], list) else []
    lines += [f"- {tool['name']} {tool['ours']}" + (f": {tool['problem']}" if "problem" in tool else f" of {tool['since']}, newest is {tool['newest']}") for tool in tools_found]
    lines += [f"- Not answered: {part['problem']}" for part in (found["steam"], found["tools"]) if isinstance(part, dict) and part.get("problem")]
    summary("\n".join(["**What Steam, npm and GitHub say**", "", *lines]))


if __name__ == "__main__":
    main(from_arguments)
