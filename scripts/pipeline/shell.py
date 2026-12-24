"""Running git, docker and gh, and telling the workflow what came out."""
import os
import subprocess
import sys
import time

# Seconds before the second and third try. A registry or GitHub that is away for a moment must not cost a release.
WAITS = [float(text) for text in os.environ.get("PIPELINE_WAITS", "5 20").split()]


class Problem(Exception):
    """Something the pipeline cannot work around. The text is for the person who opens the run."""


def run(*command, **options):
    return subprocess.run(command, capture_output=True, text=True, **options)


def must(*command, **options):
    done = run(*command, **options)
    if done.returncode != 0:
        raise Problem(f"{' '.join(command[:4])} failed: {(done.stderr or done.stdout).strip()[-600:]}")
    return done.stdout.strip()


def patiently(*command, missing=None):
    """The output, or None when the answer ends in `missing`. Anything else that fails is tried three times."""
    for wait in [*WAITS, None]:
        done = run(*command)
        if done.returncode == 0:
            return done.stdout.strip()
        said = (done.stderr or done.stdout).strip()
        if missing and missing(said):
            return None
        if wait is None:
            raise Problem(f"{' '.join(command[:4])} failed three times: {said[-600:]}")
        time.sleep(wait)


def git(*args, cwd=None):
    return must("git", *args, cwd=cwd)


def older(first, second):
    """Whether the commit `first` lies strictly before `second`. A commit this clone does not know is never older."""
    if not first or not second or first == second:
        return False
    return run("git", "merge-base", "--is-ancestor", first, second).returncode == 0


def output(**values):
    """For the next job. Without a runner the values only appear in the log."""
    lines = []
    for name, value in values.items():
        text = str(value).lower() if isinstance(value, bool) else str(value or "")
        if "\n" in text:
            raise Problem(f"{name} has more than one line")
        lines.append(f"{name}={text}\n")
    sys.stdout.write("".join(lines))
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as file:
            file.writelines(lines)


def summary(text):
    print(text)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as file:
            file.write(text + "\n\n")


def main(function):
    try:
        function()
    except (Problem, ValueError) as problem:
        text = str(problem)
        print("::error::" + text.replace("%", "%25").replace("\n", "%0A"))
        sys.exit(1)
