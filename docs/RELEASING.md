# From a push to an image

`.github/workflows/rebuild-image.yml` does it, with the scripts in `scripts/pipeline/`. An image is built once, tested, and only then gets a name that servers follow. When anything fails, `:dev` and `:latest` stay where they are.

```text
plan ----> build -------------------> dev: the short tests -> publish (:dev)
  what is    into the registry,        main: the full suite -> release (tag, GitHub release, :latest) -> demo
  there to   without a name            on exactly that image
  do         checks: scripts/check_repo.sh, beside build and tests
```

- **A push to `dev`** has to pass the short tests (`quick.yml`), a few minutes. So a small change can be tried right away, and `:dev` can have a fault that the full suite would have found. When Eugen has a new image that `:dev` is not built on yet, the push gets the full suite instead.
- **Before a push to `main`** run the full suite on `dev` once for everything together: `gh workflow run lab.yml --ref dev`, or Actions, Test lab, Run workflow, branch `dev`. The push to `main` runs it again on the image that is released.
- **A new image of Eugen and the monthly build** always go through the full suite, for `:dev` too.

- `dev` gives `:dev`. `main` gives a release, when something changed that a host runs or sees in Unraid (`scripts/release_scope.py`). Push `main` only after the owner's yes.
- **The Unraid form is out as soon as it is on `main`**, the image only when the full suite has passed, 15 to 60 minutes later. Whoever installs WARHOST in between gets the new form with the old image. So stay with the run until `:latest` has moved. What to do when it is red: `.claude/skills/publish/SKILL.md`.
- Once a day the run asks whether Eugen has a new image. If so, it builds the code that is out now on it, not what waits on the branch. The number stays.
- When the image that is out is 30 days old, the daily run builds the same code again without the layers of before, for Debian's security fixes, also in the packages of Eugen's image. It is tested like everything else, and the number stays.
- Once a week another run looks for what changes outside: map packs, WARNO, browsers, tools. It never moves an image. See [TESTING.md](TESTING.md#the-weekly-look-at-the-outside-world).

## The names of an image

| Name | Moves |
| --- | --- |
| `:latest`, `:dev` | with every image that passed |
| `:1.30` | when Eugen has a new image, and once a month for Debian's fixes: still WARHOST 1.30, on newer ground |
| `:1.30-20261224` | never. The second image of one day is `:1.30-20261224-2` |

To go back, set Repository in Unraid to such a name, and back to `:latest` later. A container on a fixed name gets no updates. `:1.22` and older run one server per container and do not look up the public address, so Settings Folder has to go back to that of one server and Public WAN IP has to be filled in, both in the same step, see [INSTALL-UNRAID.md](INSTALL-UNRAID.md#going-back).

## What happens when

Each line but the last two is a test in `tests/pipeline_test.py`.

| Case | Built and tested | Afterwards |
| --- | --- | --- |
| Push to `dev`, the image changes | yes, with the short tests | `:dev` moves |
| The same, and Eugen has a new image | yes, with the full suite | `:dev` moves, and a red one leaves it and the issue as they are |
| Push to `dev`, only docs | no | nothing |
| Push to `dev`, only tests, the pipeline, or workflows | the short tests run on the `:dev` that is out | `:dev` stays |
| Push to `dev` while an older one is still running | yes, one after the other | those in between are left out, the newest gets `:dev` |
| Push to `main`, product change | yes | draft, `:1.30-20261224`, `:1.30`, git tag and public release, `:latest`, in this order. Then the demo |
| Push to `main`, only the Unraid form, `VERSION`, or the license | yes | the same. The release needs an image with its number |
| Push to `main`, only README, docs, tests, or workflows | no | nothing |
| Push to `main` without words in `scripts/release_notes.py` | no, the plan stops | nothing |
| The tests or the checks are red after a push | yes | nothing moves, there is no tag and no release. The next push to `main` gets the same number |
| Daily run, Eugen's image is the same and ours is younger than 30 days | no | nothing. An open issue is closed |
| Daily run, new image of Eugen | yes | `:latest`, `:1.30` and a new fixed name. No new release. The same for `:dev` |
| Daily run, new image of Eugen, red | yes, again every day | nothing moves. One issue says what broke. It is brought up to date every day and closed when it passes |
| Daily run, our image is 30 days old | yes, with fresh Debian packages | `:latest`, `:1.30` and a new fixed name. No new release. The same for `:dev` |
| Daily run, our image is 30 days old, red | yes, again every day | nothing moves. The same issue as for a new image of Eugen, with other words |
| Daily run while a release is red on `main` | yes, the code of the last release | as above. The red release waits for its repair |
| Daily run while `:latest` is still 1.22 | no, its tests do not fit this lab | nothing, until 1.30 is out |
| The registry is away | three tries | the run fails, nothing moves |
| The registry or GitHub goes away in the middle of a release | done already | `:latest` stays. **Re-run failed jobs** finishes the rest with the same image |
| An old run is started again | no, or its image is refused | an older commit never replaces a newer one, nor an older build of the same commit |
| **Run workflow** by hand | when something is new, or `force` is on | as after a push, otherwise as the daily run |
| Two runs on one branch at once | one after the other | GitHub's `queue: max` keeps every waiting run |
| A work branch, or a pull request from a fork | the lab on an image of its own, without any secret | nothing is published |

## What it may do

Each job has only the rights it needs, and the test lab has none but reading. The lab pulls the image without signing in, as a server does. The release is published with the `RELEASE_TOKEN` secret, which has to belong to `matthewariel`; without the secret it is published as `github-actions`. Without it GitHub may also refuse to publish a draft when the workflow files on `main` have changed since its commit. Then publish the draft by hand on the Releases page and press **Re-run failed jobs**. Only GitHub's own actions are used, each pinned to a commit.

GitHub turns a schedule off in a public repository after [60 days without activity](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule). The daily run turns itself and the weekly look on again each day, which starts that count anew. This is how [keepalive tools](https://github.com/PhrozenByte/gh-workflow-immortality) do it; GitHub's documentation does not promise it.

## The demo

`.github/workflows/pages.yml` calls `python3 scripts/build_demo.py FOLDER` from the newest release and puts the folder on GitHub Pages. While Pages is off it does nothing. To turn it on: Settings, Pages, Source: GitHub Actions. Then Actions, Demo, Run workflow, or wait for the next release.

## While you are away

These come by themselves. Each issue is assigned to you, so GitHub sends a mail. It says what happened, who notices, how urgent it is, and what to paste to Claude Code.

| What comes | From | What you do |
| --- | --- | --- |
| An issue that an image does not pass its tests | the daily run | read it. Servers keep the last good image |
| An issue with the label `outside-world` | the weekly look | read it, or close it: then it comes back only with something new, or when it was over and begins again |
| A pull request "The lists of maps and mods, as Steam has them now" into `dev` | the weekly look | merge it when its checks are green, and publish (`/publish` in Cursor) when you like. New maps show a sketch until somebody draws them |
| A pull request of Dependabot into `dev` | once a month, for GitHub's actions and the packages in `tests/ui` | merge it when its checks are green |

For the pull request with the lists, turn this on once: Settings, Actions, General, Workflow permissions, **Allow GitHub Actions to create and approve pull requests**. Without it the script pushes the branch `lists-from-steam`, and the issue has a link that opens the pull request with one click.

## Checking a change to the pipeline

```sh
python3 tests/pipeline_test.py
actionlint -ignore 'unexpected key "queue"'
```

`scripts/check_repo.sh` runs the first one. actionlint 1.7.12 [does not know `queue` yet](https://github.com/rhysd/actionlint/issues/657). The same cases with real builds and a real registry:

```sh
docker run -d --name warhost-registry --label scope=warhost-pipeline -p 127.0.0.1:5999:5000 registry:2
docker buildx create --name warhost-pipeline --driver docker-container --driver-opt network=host --use
python3 tests/pipeline_test.py --registry localhost:5999/warhost
docker buildx rm warhost-pipeline
docker rm -f -v warhost-registry
```
