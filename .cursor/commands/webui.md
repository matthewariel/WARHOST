# /webui

Serve this checkout's WebUI with made-up servers and open it beside the chat for Design Mode. No container, no real settings.

1. Report `git branch --show-current`. The page is the files on disk in this working tree, uncommitted edits included.
2. If TCP port 11400 already belongs to this checkout's `tests/fake_engine.py`, restart it, because the page's files are read once at its start. If another process holds 11400, do not kill it; say so and stop.
3. Start the made-up servers from the repository root in the background, so that they outlive the command:

   python3 tests/fake_engine.py --servers 5 --states lobby,stopped,match,failed

   The head of that file lists the states. Do not use a real settings folder, and do not print Eugen logins or dedicated keys.
4. Wait until `http://127.0.0.1:11400/` returns HTTP 200, then open it in the Cursor browser (namespace `cursor-ide-browser`, tool `browser_navigate`) with `position` set to `side`. Reuse the existing tab. Read the tool schema with GetDynamicTools before calling it.
5. Do not stop the servers at the end. Tell the user the URL, the branch name, and that Design Mode is `Ctrl+Shift+D` in that pane.
