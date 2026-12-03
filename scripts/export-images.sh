#!/usr/bin/env bash
# Builds both M3 images from one commit and saves them as the .tar files the TA loads (#195).
#
#   scripts/export-images.sh [git-ref] [output-dir]
#
#   git-ref     tag, branch or SHA to build. Default: m3-release
#   output-dir  where the .tar files go. Default: ./release
#
# It builds from a clean `git worktree` of the ref, so uncommitted changes in your checkout
# never end up in the images. Then run scripts/dry-run-release.sh on the output folder.
set -euo pipefail

REF="${1:-m3-release}"
OUT="$(mkdir -p "${2:-release}" && cd "${2:-release}" && pwd)"
ROOT="$(git rev-parse --show-toplevel)"

SHA="$(git -C "$ROOT" rev-parse --verify "${REF}^{commit}")" || {
  echo "error: '$REF' is not a commit in this repository (did you git fetch --tags?)" >&2
  exit 1
}

WORK="$(mktemp -d)"
cleanup() { git -C "$ROOT" worktree remove --force "$WORK/src" >/dev/null 2>&1 || true; rm -rf "$WORK"; }
trap cleanup EXIT

echo "==> Checking out $REF ($SHA) into a clean worktree"
git -C "$ROOT" worktree add --detach --quiet "$WORK/src" "$SHA"

echo "==> Building images (linux/amd64)"
docker compose --project-directory "$WORK/src" \
  -f "$WORK/src/docker-compose.yml" -f "$WORK/src/docker-compose.build.yml" build

echo "==> Saving images to $OUT"
docker save -o "$OUT/backend-m3.tar" cosc310-food-backend:m3
docker save -o "$OUT/frontend-m3.tar" cosc310-food-frontend:m3
cp "$WORK/src/docker-compose.yml" "$OUT/docker-compose.yml"

# A record of exactly what was exported, for the Canvas PDF and the GitHub Release (#197).
{
  echo "ref: $REF"
  echo "commit: $SHA"
  echo "built: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  for image in cosc310-food-backend:m3 cosc310-food-frontend:m3; do
    echo "image $image: $(docker image inspect --format '{{.Id}} {{.Os}}/{{.Architecture}}' "$image")"
  done
  (cd "$OUT" && shasum -a 256 backend-m3.tar frontend-m3.tar docker-compose.yml) | sed 's/^/sha256 /'
} > "$OUT/MANIFEST.txt"

echo
cat "$OUT/MANIFEST.txt"
ls -lh "$OUT"
echo
echo "Next: scripts/dry-run-release.sh $OUT"
