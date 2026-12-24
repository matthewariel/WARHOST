"""Started by entrypoint-unraid.sh, which passes its own path and then the container's arguments."""
import os
import sys

# At the end, so that nothing beside this package can take the place of a standard module.
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from warhost import log, supervisor  # noqa: E402

if __name__ == "__main__":
    log.prepare()
    sys.exit(supervisor.main(sys.argv[1], sys.argv[2:]))
