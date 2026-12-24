"""What the registry has under a name, and moving a name to another image. No image is downloaded for it."""
import dataclasses
import json

from shell import Problem, patiently


@dataclasses.dataclass
class Image:
    digest: str
    commit: str = ""     # what WARHOST was built from. Images before 1.30 do not say
    version: str = ""
    created: str = ""    # when it was built, 2026-12-24T06:17:00Z
    upstream: str = ""   # the digest of Eugen's image below it


def look(ref):
    """The image under this name, or None when the registry has no such name. A registry that is away is an error."""
    text = patiently("docker", "buildx", "imagetools", "inspect", ref, "--format", "{{json .}}",
                     missing=lambda said: said.endswith(": not found"))
    if text is None:
        return None
    facts = json.loads(text)
    labels = facts.get("image", {}).get("config", {}).get("Labels") or {}
    label = lambda name: labels.get("org.opencontainers.image." + name, "")
    return Image(facts["manifest"]["digest"], label("revision"), label("version"), label("created"),
                 labels.get("warno.upstream.digest", ""))


def point(name, tag, digest):
    """Lets name:tag be exactly this image. Only the name moves, the image is not built or packed again."""
    patiently("docker", "buildx", "imagetools", "create", "--prefer-index=false", "--tag", f"{name}:{tag}", f"{name}@{digest}")
    now = look(f"{name}:{tag}")
    if now is None or now.digest != digest:
        raise Problem(f"{name}:{tag} is {now and now.digest} after it was moved to {digest}")
    print(f"{name}:{tag} is {digest}")
