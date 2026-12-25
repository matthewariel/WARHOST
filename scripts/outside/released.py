"""Names the image that is out, and the commit whose tests fit it. IMAGE=ghcr.io/OWNER/warhost python3 scripts/outside/released.py"""
import os
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "pipeline"))
import plan  # noqa: E402
from registry import look  # noqa: E402
from shell import Problem, git, main, output, summary  # noqa: E402


def from_environment():
    name = os.environ["IMAGE"]
    image = look(f"{name}:latest")
    if image is None:
        raise Problem(f"{name}:latest is not there")
    head = git("rev-parse", "HEAD")
    if not image.commit:
        summary("The image that is out is from before WARHOST 1.30, so it has none of the code that is asked here.")
        return output(image="", commit=head, version="")
    # Tests that were repaired since the release count, as long as they are about the same product.
    commit = head if plan.same_image(image.commit, head) else image.commit
    summary(f"`:latest` is WARHOST {image.version}, built on {image.created[:10]} from {image.commit[:7]}, and is tested with {commit[:7]}.")
    return output(image=f"{name}@{image.digest}", commit=commit, version=image.version)


if __name__ == "__main__":
    main(from_environment)
