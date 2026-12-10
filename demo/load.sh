#!/usr/bin/env bash
# Load the Eagle Eye demo data into the local docker compose stack (run it from a Codespace or any
# machine with docker compose). Needs python3 (standard library only).
#
#   demo/load.sh             generate and load 100 demo cases, workflows, a triage queue, and a replay token
#   demo/load.sh --reset     remove the demo cases first, then load again (use it before every demo)
#   demo/load.sh --remove    remove the demo cases and stop
#
# Options through the environment: TENANT (default detect-respond), COMPOSE_FILE (default deploy/compose.yaml)
set -euo pipefail
cd "$(dirname "$0")/.."

tenant=${TENANT:-detect-respond}
compose=${COMPOSE_FILE:-deploy/compose.yaml}
mode=${1:-load}

psql_run() {
  docker compose -f "$compose" exec -T postgres psql -q -U casemgr -d casemgr -v ON_ERROR_STOP=1 -v tenant="$tenant" "$@"
}

if ! docker compose -f "$compose" ps --status running --services 2>/dev/null | grep -qx postgres; then
  echo "The postgres service is not running. Start the stack first: docker compose -f $compose up -d" >&2
  exit 1
fi

TENANT="$tenant" python3 demo/generate.py

case "$mode" in
  --reset | --remove)
    psql_run -At -f - <demo/out/reset.sql
    [ "$mode" = "--remove" ] && exit 0
    ;;
  load) ;;
  *)
    echo "usage: demo/load.sh [--reset | --remove]" >&2
    exit 2
    ;;
esac

psql_run -f - <demo/out/seed.sql

token="cmt_$(od -An -N24 -tx1 /dev/urandom | tr -d ' \n')"
psql_run -v token="$token" -f - <demo/out/token.sql
printf '%s\n' "$token" >demo/out/token.txt
chmod 600 demo/out/token.txt

echo
echo "Demo data loaded into tenant $tenant. Featured cases (open these first):"
psql_run -At -F '  ' -c "select '  #' || number, state, severity, title from cases where 'featured' = any(tags) order by number"
echo
echo "Replay token (valid 7 days, saved in demo/out/token.txt):"
echo "  $token"
echo "Next: demo/replay.sh to push live alerts, and demo/README.md for the walkthrough."
