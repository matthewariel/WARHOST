# AI workflow: Cursor and Claude Code

This repository is worked on with two tools: Cursor's Agent and Claude Code (the extension inside Cursor, or the `claude` CLI). Both read the same instruction files, so there is one copy of each rule, subagent, and command. Format facts come from Cursor's [rules](https://cursor.com/docs/rules.md), [subagents](https://cursor.com/docs/subagents.md), and [skills](https://cursor.com/docs/skills.md) pages and from `claude --help` (Claude Code 2.1.287 and 2.1.296).

## Who does what

- **Cursor** plans (Plan mode), previews the WebUI with Design Mode (`/webui`), reviews, and commits on `dev`. It can also use non-Claude models, which gives a genuinely different second opinion.
- **Claude Code** implements a Cursor plan (`/implement-plan <path>`), takes a focused bug, and runs reviews Cursor hands it. It never commits, pushes, or merges; `.claude/settings.json` denies those commands.
- One tool edits the working tree at a time. The next one starts from `git status` and `git diff`.

## Files

| Path | Read by | Purpose |
| --- | --- | --- |
| `CLAUDE.md` | Both, every chat | Project facts, protected values, secrets, tool roles, subagent triggers, the check command |
| `.claude/agents/*.md` | Both | Subagents: `reviewer`, `warno-researcher`, `credential-reviewer`, `workshop-mod-reader` |
| `.claude/skills/*/SKILL.md` | Both | Slash commands, run only when typed (`disable-model-invocation: true`) |
| `.claude/settings.json` | Claude Code | Denies commit, push, merge, rebase, hard reset, and tag |
| `.cursor/rules/cursor-to-claude.mdc` | Cursor, every chat | When Cursor hands work to Claude, on which model, and how often |
| `.cursor/rules/unraid-template.mdc` | Cursor, when a template or wrapper file is open | Short Unraid template conventions |
| `.cursor/commands/webui.md`, `ask-claude.md` | Cursor | Commands that need Cursor's browser or call Claude |
| `scripts/ask_claude.sh` | Cursor agents | Runs `claude -p` in `review` (read-only) or `edit` mode and logs the call |
| `docs/PROJECT-MAP.md` | Both, first | What each file does and where each topic is documented |

## Commands

| Command | Use it when |
| --- | --- |
| `/implement-feature <what>` | A change to code, template, or docs that should end with the check and updated docs |
| `/implement-plan <path>` | Claude Code implements a plan Cursor wrote (`~/.cursor/plans/` or `.cursor/plans/`) |
| `/review-and-verify` | Before committing a batch. Runs `reviewer`; from Cursor it also asks Claude in parallel |
| `/slop-review` | A rare, long review of everything that ships. Start a new Cursor chat on your strongest model; Claude Opus reviews in parallel |
| `/credential-review` | An adversarial review of the Eugen login and key handling |
| `/workshop-mods` | Compare the local Steam Workshop library with the README |
| `/unraid-script` | Print the Unraid terminal commands for `main`, `dev`, and a clean slate |
| `/publish` | Cursor only, on an explicit request: merge `dev` into `main` |
| `/project-help` | You are unsure which workflow fits a task |
| `/webui` | Cursor only: serve this checkout's WebUI beside the chat |
| `/ask-claude <task>` | Cursor only: hand one task from the policy file to Claude by hand |

## Cursor calling Claude

`.cursor/rules/cursor-to-claude.mdc` has a settings block. Each task has `when` (`auto`, `ask`, `suggest`, `off`), a model, an effort (`low`, `medium`, `high`, `xhigh`, `max`), a mode, and a turn limit, and per-chat limits cap Sonnet and Opus calls. The defaults:

- A bug whose first fix fails goes to Sonnet for a root-cause read, at most twice per chat.
- `/review-and-verify` and each new plan get a Sonnet second look.
- `/slop-review` runs Opus in the background, independent of Cursor's own pass, and the two reports are merged.
- Claude implementing a whole plan is off; do that in the Claude Code panel.

Each call appends one line to `.cursor/claude-calls.log` (gitignored) with the task, model, effort, duration, turns, tokens, and session id. `claude --resume <session id>` opens that call in Claude Code to continue it. A call starts with about 11k tokens of Claude's own context before it reads a file.

One-time setup: run `claude install` from the extension's binary so `~/.local/bin/claude` exists (the wrapper falls back to the extension's copy when it does not), and open Claude Code once in this folder and accept the trust prompt so `.claude/settings.json` allow rules apply.

## Keeping token use down

- Start a new chat per task. Durable knowledge is in `docs/` and git, not in the chat. In Claude Code, `/clear` between tasks.
- `CLAUDE.md` says what agents read first, and when a subagent is worth it.
- Keep Claude Code on Sonnet by default. Use Opus for `/slop-review` or a hard bug; it uses the Pro limit much faster.
- When behavior changes, update `docs/ARCHITECTURE.md` and add a `docs/DECISIONS.md` entry and index line in the same change.

## Clean slate on Unraid

`/unraid-script` also prints a command that removes `WARHOST` and `WARHOST-dev` from Unraid, with their template files and their settings folders. Those folders hold the login and key. The 2026-10-10 entry "Branch templates keep separate flash names" in [DECISIONS.md](DECISIONS.md) says what it leaves alone. A folder of the old account, `/boot/config/plugins/community.applications/private/suchamoneypit/`, is not removed. Delete it if it is still there.

## Publishing the image

`/publish` is the procedure from `dev` to `main`, and [RELEASING.md](RELEASING.md) says what the push starts. A fork does this once, when the files are on `main`:

1. In the GitHub repository settings, enable Issues.
2. Under Actions, allow GitHub Actions. Each job asks for the rights it needs. The secret `RELEASE_TOKEN` has to belong to the account in `OWNER` in `scripts/pipeline/github.py`. Without the secret, releases are published as `github-actions`.
3. Run the **Rebuild WARHOST image** workflow.
4. Open the package `warhost` and set its visibility to Public. Unraid cannot pull a private package.

Then install the template on Unraid and go through [what only a person can check](TESTING.md#what-only-a-person-can-check). A first submission to Community Apps is described in the [template guide](UNRAID-TEMPLATE-GUIDE.md#community-applications-submission).

## Reusing this setup

Generic, ready to copy into another game-server template repository: `.cursor/rules/unraid-template.mdc`, `.claude/agents/reviewer.md` (replace its project specifics), the skills except `credential-review` and `workshop-mods` (replace the project-specifics section of `slop-review`), `scripts/ask_claude.sh`, `.cursor/rules/cursor-to-claude.mdc`, `docs/UNRAID-TEMPLATE-GUIDE.md`, and `scripts/print_template_fetch.sh`. `CLAUDE.md` mixes the workflow with WARNO facts; keep its structure and replace the facts.
