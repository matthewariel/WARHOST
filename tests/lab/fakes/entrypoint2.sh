#!/bin/sh
# Takes the place of Eugen's entrypoint2.sh for checks about players.
cd settings || exit 1
exec python3 /lab-stub/game_stub.py -listenport="$EXPOSEDPORT" "$@"
