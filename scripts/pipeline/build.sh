#!/bin/sh
# Builds the image and puts it into the registry without a name, so nobody gets it before it is tested.
#
#   IMAGE=ghcr.io/OWNER/warhost COMMIT=... VERSION=1.30 UPSTREAM=sha256:... sh scripts/pipeline/build.sh FOLDER
#
# FOLDER holds the files of COMMIT. Prints the image as name@digest, for the tests and for publish.py.
# FRESH=true ignores the layers of earlier builds.
set -eu

folder=$1
facts=$(mktemp)
created=$(date -u +%Y-%m-%dT%H:%M:%SZ)

# Building on the exact image of Eugen that the plan has seen, also when he publishes another one in between.
# The two images that are out lend their layers, so a change of ours gives a small download instead of a new Python.
# Their layers end with Eugen's next image, because everything is built on top of it.
if [ "${FRESH:-false}" = true ]; then
  set -- --no-cache
else
  set -- --cache-from "type=registry,ref=${IMAGE}:dev" --cache-from "type=registry,ref=${IMAGE}:latest"
fi
docker buildx build "$@" \
  --platform linux/amd64 --provenance=false --sbom=false \
  --build-context "eugensystems/warno:latest=docker-image://docker.io/eugensystems/warno@${UPSTREAM}" \
  --build-arg "UPSTREAM_DIGEST=${UPSTREAM}" --build-arg "WARHOST_VERSION=${VERSION}" \
  --label "org.opencontainers.image.revision=${COMMIT}" \
  --label "org.opencontainers.image.version=${VERSION}" \
  --label "org.opencontainers.image.created=${created}" \
  --cache-to type=inline \
  --output "type=image,name=${IMAGE},push=true,push-by-digest=true,name-canonical=true" \
  --metadata-file "$facts" "$folder" >&2

digest=$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["containerimage.digest"])' "$facts")
if [ -n "${GITHUB_OUTPUT:-}" ]; then
  printf 'digest=%s\ntested=%s@%s\n' "$digest" "$IMAGE" "$digest" >> "$GITHUB_OUTPUT"
fi
printf '%s@%s\n' "$IMAGE" "$digest"
