---
name: publish
description: Publish the accumulated dev work to main (merge, optional VERSION, :latest template image). Cursor only, and only when the user explicitly asks to publish.
disable-model-invocation: true
---

# /publish

Publish the accumulated `dev` work to `main`. Run this only when the user explicitly asks to publish. Claude Code does not run this skill: it never commits, merges, or pushes. In Claude Code, say so and stop.

1. Run `git status --short`. Stop if the tree is dirty or the checkout is not `dev`. Run `sh scripts/check_repo.sh` and stop on a failure. The full suite has to be green on this commit of `dev`: `gh workflow run lab.yml --ref dev`, then `gh run watch`. Pushes to `dev` only run the short tests.
2. Version. If the request names a version, normalize it (`1.0` is `1.00`, `1.3` is `1.30`) into `VERSION`. Otherwise leave `VERSION` unchanged.
3. On `dev`, set `templates/warhost.xml` `<Repository>` to `ghcr.io/matthewariel/warhost:latest`. Do not commit yet.
4. Release scope. Run `python3 scripts/release_scope.py --publish`. This compares the worktree and `origin/main` with the latest version tag. Run it only after step 3. Before that edit the dev template differs from the tagged template, and the command prints `release`.
   - `skip`: this publish does not tag. Do not add a release summary.
   - `release`: run `python3 scripts/next_version.py` and then `python3 scripts/release_notes.py --tag v<that number>`. If it exits 1, add what a host would notice for that tag to `scripts/release_notes.py` (`WRITTEN` and the matching `REQUIRED` phrase) and run it again. Do not merge while it exits 1. Without a summary the plan stops on `main`, and nothing is built.
5. Commit the template, any release summary, and any `VERSION` change as one commit ("Point the published template at the :latest image."), and push `origin/dev`.
6. Check out `main`, merge `dev`, push `origin/main`. Do not force-push.
7. Check out `dev`, set `<Repository>` back to `ghcr.io/matthewariel/warhost:dev`, commit ("Point the dev template back at the :dev image."), and push `origin/dev`.
8. Report the merge commit and what the push triggers. Do not create a tag locally.

What a `main` push triggers (`docs/RELEASING.md` has every case):

- Community Apps reads the template, README, and wording on `main` at once.
- When `scripts/release_scope.py` prints `release`, `.github/workflows/rebuild-image.yml` builds the image, runs the test lab on it, and only then makes the tag and the release and moves `:latest`. That takes most of an hour. A red lab changes nothing for anybody. `skip` builds nothing.
- The number is one minor step past the latest tag, or `VERSION` when that is higher.
- The release is published with the `RELEASE_TOKEN` secret, a fine-grained personal access token for `matthewariel` on this repository: Contents read and write, and Workflows read and write. Without it the release is published as `github-actions`, with a warning.
- Afterwards the demo on GitHub Pages is built from the release, when Pages is on.
