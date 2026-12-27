#!/bin/sh
# Takes the place of Eugen's entrypoint2.sh for checks about players.
cd settings || exit 1
# His script starts ../warno-server from here. With a wrong link only the checks with the real server would notice.
if [ "$(readlink -f ../warno-server)" != /server/warno-server ] || [ ! -x ../warno-server ]; then
  printf 'Fatal error: ../warno-server in %s does not lead to the game server\n' "$(pwd)" >&2
  exit 1
fi
exec python3 /lab-stub/game_stub.py -listenport="$EXPOSEDPORT" "$@"
