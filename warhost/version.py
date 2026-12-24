"""Which WARHOST this is. The image gets the number when it is built (Dockerfile, WARHOST_VERSION)."""
import os

from warhost import folder


def running():
    return (folder.read_text(os.path.join(os.path.dirname(os.path.abspath(__file__)), "version.txt")) or "").strip() or "development build"
