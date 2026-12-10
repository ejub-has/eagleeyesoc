#!/usr/bin/env bash
# Push live demo alerts into the running API so workflows, approvals and the triage queue fire on stage.
#
#   demo/replay.sh [scenario] [token]
#
# Scenarios: spray   password spray, starts a workflow that waits for approval (needs an Entra connector to finish)
#            edr     critical ransomware detection, opens a case and starts the host containment workflow
#            phish   reported phishing, the first-response workflow runs to completion by itself
#            gate    alert from demo_lab, the approval-gate workflow (finishes without any connector)
#            triage  phishing alert that waits in the triage queue
#            group   two alerts for the same host: the second joins the first one's case
#            all     every scenario above, one after the other
# The token comes from the second argument, $TOKEN, or demo/out/token.txt (written by demo/load.sh).
# Options through the environment: API (default http://localhost:8000), TENANT (default detect-respond).
set -euo pipefail
cd "$(dirname "$0")"

scenario=${1:-all}
token=${2:-${TOKEN:-}}
[ -z "$token" ] && [ -f out/token.txt ] && token=$(cat out/token.txt)
[ -n "$token" ] || { echo "No token: run demo/load.sh, or pass one as the second argument." >&2; exit 1; }
[ -d out/alerts ] || python3 generate.py >/dev/null
api=${API:-http://localhost:8000}/api/tenants/${TENANT:-detect-respond}/alerts
run=$(date +%s)

send() {
  sed "s/__RUN__/$run/g" "out/alerts/$1.json" |
    curl -fsS -X POST "$api" -H "Authorization: Bearer $token" -H "Content-Type: application/json" --data @-
  echo "   <- $1"
}

case "$scenario" in
  spray | edr | phish | gate | triage) send "$scenario" ;;
  group) send group-1 && send group-2 ;;
  all) for s in phish gate spray edr triage; do send "$s"; done; send group-1; send group-2 ;;
  *) echo "unknown scenario: $scenario (spray, edr, phish, gate, triage, group, all)" >&2; exit 2 ;;
esac
