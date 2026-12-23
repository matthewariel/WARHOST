#!/bin/sh
# Start script of the one-time image at the old name ghcr.io/suchamoneypit/warhost.
# It prints where WARHOST moved, then starts WARHOST as usual.
cat << 'MSG'
==============================================================
WARHOST has moved. This image name gets no more updates.
New image: ghcr.io/matthewariel/warhost:latest
To fix: Unraid Docker tab -> click this container's icon -> Edit
-> Repository -> ghcr.io/matthewariel/warhost:latest -> Apply.
Your settings folder and lobby stay as they are.
==============================================================
MSG
exec /server/entrypoint-unraid.sh "$@"
