#!/usr/bin/env bash
# Rehearses the TA's M3 Docker gate from the exported .tar files (#195).
#
#   scripts/dry-run-release.sh [release-dir] [--keep]
#
#   release-dir  folder holding backend-m3.tar, frontend-m3.tar and docker-compose.yml,
#                as made by scripts/export-images.sh. Default: ./release
#   --keep       leave the containers running afterwards so you can click through the demo
#
# What it does, as close to a clean machine as one Docker host allows:
#   1. deletes the local cosc310-food-*:m3 images, so only the .tar files can provide them
#   2. copies just the two .tar files and docker-compose.yml into an empty folder
#   3. docker load + docker compose up -d there, exactly as the TA's instructions say
#   4. signs in as every demo role through the frontend (nginx -> backend) and walks the
#      main flows, checking status codes
#   5. restarts without -v and checks the new order survived, then tears everything down
#
# Uses ports 18080/18000 (override with FRONTEND_PORT/BACKEND_PORT) and the compose project
# "m3-dry-run", so it does not touch a demo you already have running on 8080/8000.
# Needs docker, curl and python3 on the machine running the check (the app itself needs
# only Docker). Exits non-zero on the first failed check.
set -euo pipefail

REL="release"; KEEP=0
for arg in "$@"; do
  case "$arg" in
    --keep) KEEP=1 ;;
    *) REL="$arg" ;;
  esac
done
REL="$(cd "$REL" && pwd)"
export FRONTEND_PORT="${FRONTEND_PORT:-18080}" BACKEND_PORT="${BACKEND_PORT:-18000}"
WEB="http://localhost:$FRONTEND_PORT"
API="http://localhost:$BACKEND_PORT"
PROJECT=m3-dry-run
PASSWORD='Password123!'
PASSED=0

for f in backend-m3.tar frontend-m3.tar docker-compose.yml; do
  [[ -f "$REL/$f" ]] || { echo "error: $REL/$f not found (run scripts/export-images.sh first)" >&2; exit 1; }
done

STAGE="$(mktemp -d)"
compose() { docker compose -p "$PROJECT" --project-directory "$STAGE" -f "$STAGE/docker-compose.yml" "$@"; }
finish() {
  status=$?
  if (( status != 0 )); then
    echo; echo "!! DRY RUN FAILED. Last backend and frontend logs:"
    compose logs --tail 30 2>/dev/null || true
  fi
  if (( KEEP == 0 || status != 0 )); then
    compose down -v --remove-orphans >/dev/null 2>&1 || true
    rm -rf "$STAGE"
  else
    echo "Left running: $WEB (stop with: docker compose -p $PROJECT --project-directory $STAGE down -v)"
  fi
}
trap finish EXIT

fail() { echo "  FAIL  $*" >&2; exit 1; }
ok() { echo "  ok    $*"; PASSED=$((PASSED + 1)); }

# request METHOD URL [TOKEN] [JSON-BODY] -> sets CODE and BODY
request() {
  # curl writes no file when the server refuses the connection (normal while the stack is
  # starting), so create the file first or the cat below fails under set -e.
  : > "$STAGE/body"
  local args=(-s -o "$STAGE/body" -w '%{http_code}' -X "$1" "$2")
  [[ -n "${3:-}" ]] && args+=(-H "Authorization: Bearer $3")
  [[ -n "${4:-}" ]] && args+=(-H 'Content-Type: application/json' -d "$4")
  CODE="$(curl "${args[@]}")" || CODE=000
  BODY="$(cat "$STAGE/body")"
}
# expect CODE-LIST DESCRIPTION METHOD URL [TOKEN] [BODY], e.g. expect "401|403" "..." POST ...
expect() {
  local want="$1" what="$2"; shift 2
  request "$@"
  [[ "$CODE" =~ ^($want)$ ]] || fail "$what: expected $want, got $CODE: ${BODY:0:200}"
  ok "$what ($CODE)"
}
json() { python3 -c "import json,sys; d=json.load(sys.stdin); print(eval(sys.argv[1], {}, {'d': d}))" "$1" <<<"$BODY"; }

wait_until_up() {
  for _ in $(seq 1 60); do
    request GET "$WEB/health"
    [[ "$CODE" == 200 ]] && return 0
    sleep 2
  done
  fail "frontend did not answer /health within 120s"
}

sign_in() {
  expect 200 "sign in as $1" POST "$WEB/auth/login" "" "{\"email\":\"$1\",\"password\":\"$PASSWORD\"}"
  TOKEN="$(json "d['token']")"
}

echo "==> 1. Removing local m3 images so only the .tar files can provide them"
compose down -v --remove-orphans >/dev/null 2>&1 || true
docker image rm -f cosc310-food-backend:m3 cosc310-food-frontend:m3 >/dev/null 2>&1 || true

echo "==> 2. Staging only the TA's three files in $STAGE"
cp "$REL/backend-m3.tar" "$REL/frontend-m3.tar" "$REL/docker-compose.yml" "$STAGE/"

echo "==> 3. docker load + docker compose up -d"
docker load -i "$STAGE/backend-m3.tar"
docker load -i "$STAGE/frontend-m3.tar"
compose up -d --wait 2>/dev/null || compose up -d
wait_until_up

echo "==> 4. Checking every role through the frontend at $WEB"
echo "-- pages and API docs"
for page in / /account /orders /owner /restaurant-orders /driver /admin /static/api.js; do expect 200 "GET $page" GET "$WEB$page"; done
expect 200 "backend /docs" GET "$API/docs"
expect 200 "list restaurants" GET "$WEB/restaurants"
[[ "$(json 'len(d)')" -ge 1 ]] || fail "no restaurants in the demo data"
expect 200 "Spice Garden menu" GET "$WEB/restaurants/2/menu"

echo "-- deactivated customer"
expect "401|403" "carol (deactivated) is refused" POST "$WEB/auth/login" "" \
  "{\"email\":\"carol@foodapp.test\",\"password\":\"$PASSWORD\"}"

echo "-- customer: cart and checkout"
sign_in alice@foodapp.test; ALICE="$TOKEN"
expect 200 "alice's order history" GET "$WEB/customers/me/orders" "$ALICE"
expect "200|201" "add Butter Chicken x2 to cart" POST "$WEB/cart/items" "$ALICE" '{"menu_item_id":4,"quantity":2}'
expect 200 "view cart" GET "$WEB/cart" "$ALICE"
expect 201 "check out" POST "$WEB/checkout" "$ALICE"
ORDER_ID="$(json "d['id']")"
expect 200 "alice views new order $ORDER_ID" GET "$WEB/orders/$ORDER_ID" "$ALICE"
expect 403 "alice cannot list a restaurant's orders" GET "$WEB/restaurants/2/orders" "$ALICE"

echo "-- restaurant owners"
sign_in owner2@foodapp.test; OWNER2="$TOKEN"
expect 200 "owner2 lists Spice Garden orders" GET "$WEB/restaurants/2/orders" "$OWNER2"
[[ "$(json "d[0]['id']")" == "$ORDER_ID" ]] || fail "owner2 does not see alice's new order first"
ok "owner2 sees alice's new order $ORDER_ID first"
sign_in owner1@foodapp.test; OWNER1="$TOKEN"
expect 200 "owner1 reprices Kung Pao Chicken" PATCH "$WEB/restaurants/1/menu/items/1" "$OWNER1" '{"price":16.25}'
expect 200 "owner1 makes Spring Rolls unavailable" PATCH "$WEB/restaurants/1/menu/items/2" "$OWNER1" '{"is_available":false}'
expect 403 "owner1 cannot change Spice Garden's menu" PATCH "$WEB/restaurants/2/menu/items/4" "$OWNER1" '{"price":1}'
expect 403 "owner1 cannot view alice's Spice Garden order" GET "$WEB/orders/$ORDER_ID" "$OWNER1"
expect 409 "alice cannot add the now-unavailable item" POST "$WEB/cart/items" "$ALICE" '{"menu_item_id":2,"quantity":1}'

echo "-- admin"
sign_in admin@foodapp.test; ADMIN="$TOKEN"
expect 200 "admin views customer 4" GET "$WEB/customers/4" "$ADMIN"
expect 200 "admin lists customer 4's orders" GET "$WEB/customers/4/orders" "$ADMIN"
expect 200 "admin lists any restaurant's orders" GET "$WEB/restaurants/1/orders" "$ADMIN"
expect 200 "sign out" POST "$WEB/auth/logout" "$ADMIN"
expect 401 "token is rejected after sign-out" GET "$WEB/customers/4" "$ADMIN"

echo "==> 5. Restarting without -v: data must survive"
compose down
compose up -d --wait 2>/dev/null || compose up -d
wait_until_up
expect 200 "alice's session survived the restart" GET "$WEB/orders/$ORDER_ID" "$ALICE"

echo
echo "DRY RUN PASSED: $PASSED checks against $(cd "$REL" && grep '^commit:' MANIFEST.txt 2>/dev/null || echo 'images in '"$REL")"
