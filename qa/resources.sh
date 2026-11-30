#!/usr/bin/env bash
# Resource budget for the eagle-eye-qa agent (.claude/agents/eagle-eye-qa.md, qa/test-cases.md).
# Keeps test runs inside the 2-core/8 GB codespace or a 16 GB PC: one heavy job at a time,
# capped workers, and a memory floor checked before every heavy command.
#
#   bash qa/resources.sh tier    print the tier's limits as KEY=value lines
#   bash qa/resources.sh check   exit 1 when available memory is below the tier's floor
#   bash qa/resources.sh watch [file]   append a sample every 15 s (default qa/out/resources.csv)
#   bash qa/resources.sh hook    PreToolUse hook for the agent's Bash tool (reads the hook JSON on stdin)
set -euo pipefail

QA_PROJECT=casemgr-qa
OUT="$(cd "$(dirname "$0")" && pwd)/out"

# Prints "<total MB> <available MB>". Available includes reclaimable cache.
mem_mb() {
  if [[ -r /proc/meminfo ]]; then
    awk '/^MemTotal:/{t=$2} /^MemAvailable:/{a=$2} END{printf "%d %d\n", t/1024, a/1024}' /proc/meminfo
  elif command -v powershell.exe >/dev/null 2>&1; then
    powershell.exe -NoProfile -Command \
      '$o=Get-CimInstance Win32_OperatingSystem; $p=Get-CimInstance Win32_PerfFormattedData_PerfOS_Memory; "{0} {1}" -f [int]($o.TotalVisibleMemorySize/1024), $p.AvailableMBytes' \
      | tr -d '\r'
  else
    echo "0 0"
  fi
}

cores() { nproc 2>/dev/null || echo "${NUMBER_OF_PROCESSORS:-2}"; }

# Tier S: the default 2-core/8 GB codespace, where the compose stack itself uses about 6 GB.
# Tier M: a 16 GB / i7 PC or a 4-core/16 GB codespace. Larger machines still get tier M.
tier() {
  local total avail c
  read -r total avail < <(mem_mb)
  c=$(cores)
  if (( total <= 10240 || c <= 2 )); then
    cat <<EOF
TIER=S
TOTAL_MB=$total
CORES=$c
FLOOR_MB=750
PW_WORKERS=1
VITEST_WORKERS=1
UI_SESSIONS=2
BOARD_CASES=300
SEED_CASES=5000
SEED_OBSERVABLES=50000
INGEST_ALERTS=300
INGEST_RATE=5
CASE_VIEW_RATE=5
SEARCH_RATE=2
LOAD_DURATION=2m
SOAK_MINUTES=10
K6_MEMORY=384m
K6_CPUS=0.5
SCREENSHOTS_TO_VIEW=20
EOF
  else
    cat <<EOF
TIER=M
TOTAL_MB=$total
CORES=$c
FLOOR_MB=2048
PW_WORKERS=2
VITEST_WORKERS=2
UI_SESSIONS=4
BOARD_CASES=1000
SEED_CASES=50000
SEED_OBSERVABLES=500000
INGEST_ALERTS=1200
INGEST_RATE=10
CASE_VIEW_RATE=20
SEARCH_RATE=5
LOAD_DURATION=5m
SOAK_MINUTES=20
K6_MEMORY=768m
K6_CPUS=1
SCREENSHOTS_TO_VIEW=30
EOF
  fi
}

check() {
  local floor tier_name avail
  floor=$(tier | sed -n 's/^FLOOR_MB=//p')
  tier_name=$(tier | sed -n 's/^TIER=//p')
  read -r _ avail < <(mem_mb)
  if (( avail < floor )); then
    echo "${avail} MB available, below the tier ${tier_name} floor of ${floor} MB." >&2
    return 1
  fi
  echo "ok: ${avail} MB available (tier ${tier_name}, floor ${floor} MB)"
}

watch() {
  local file="${1:-$OUT/resources.csv}" avail swap load top
  mkdir -p "$(dirname "$file")"
  [[ -s $file ]] || echo "time_utc,mem_available_mb,swap_used_mb,load1,containers" > "$file"
  while true; do
    read -r _ avail < <(mem_mb)
    swap=$(awk '/^SwapTotal:/{t=$2} /^SwapFree:/{f=$2} END{printf "%d", (t-f)/1024}' /proc/meminfo 2>/dev/null || echo "")
    load=$(cut -d' ' -f1 /proc/loadavg 2>/dev/null || echo "")
    top=""
    if command -v docker >/dev/null 2>&1; then
      top=$(docker stats --no-stream --format '{{.Name}}={{.MemUsage}}' 2>/dev/null \
        | sed 's| / .*||' | tr '\n' ' ' || true)
    fi
    echo "$(date -u +%FT%TZ),$avail,$swap,$load,\"${top% }\"" >> "$file"
    sleep 15
  done
}

hook() {
  local input cmd
  input=$(cat)
  if command -v jq >/dev/null 2>&1; then
    cmd=$(printf '%s' "$input" | jq -r '.tool_input.command // empty')
  else
    cmd=$(printf '%s' "$input" | sed -n 's/.*"command"[[:space:]]*:[[:space:]]*"\(\([^"\\]\|\\.\)*\)".*/\1/p')
  fi
  [[ -n $cmd ]] || exit 0

  # Global options (-C <dir>, -c <k=v>, --flag[=v]) may come before the subcommand.
  local git_write='(^|[^[:alnum:]_-])git([[:space:]]+-[Cc][[:space:]]+[^[:space:]]+|[[:space:]]+--[a-z-]+(=[^[:space:]]+)?)*[[:space:]]+(push|commit|merge|rebase|reset|stash|clean|checkout|switch|restore|am|apply|cherry-pick|revert)([[:space:]]|$)'
  local gh_write='(^|[^[:alnum:]_-])gh[[:space:]]+(pr|issue|release|repo|workflow|run|label|secret|variable)[[:space:]]+(create|merge|close|reopen|edit|comment|review|delete|run|rerun|cancel|set|ready|lock)'
  local gh_api_write='(^|[^[:alnum:]_-])gh[[:space:]]+api[^;&|]*([[:space:]](-X|--method)[[:space:]]*(POST|PATCH|PUT|DELETE)|[[:space:]](-f|-F|--field|--raw-field|--input)[[:space:]])'
  local docker_wipe='docker[[:space:]]+((system|volume|image|container|builder)[[:space:]]+(prune|rm)|rm[[:space:]]|rmi[[:space:]])'
  local compose_any='docker[[:space:]]+compose|docker-compose'
  local compose_read='(docker[[:space:]]+compose|docker-compose)[^;&|]*[[:space:]](ps|stop|start|logs|config|ls|version|images)([[:space:]]|$)'
  local heavy='playwright[[:space:]]+test|pytest|vitest|npm[[:space:]]+(test|run[[:space:]]+test)|(^|[[:space:]/])k6([[:space:]]|$)|grafana/k6|((docker[[:space:]]+compose|docker-compose)[^;&|]*[[:space:]]up([[:space:]]|$))|docker[[:space:]]+run'

  if [[ $cmd =~ $git_write ]]; then
    echo "Blocked by the QA guard: the QA agent does not change git state. Report findings; the main session commits." >&2
    exit 2
  fi
  if [[ $cmd =~ $gh_write || $cmd =~ $gh_api_write ]]; then
    echo "Blocked by the QA guard: the QA agent only reads from GitHub." >&2
    exit 2
  fi
  if [[ $cmd =~ $docker_wipe ]]; then
    echo "Blocked by the QA guard: no pruning or removing Docker objects. Use 'docker compose -p $QA_PROJECT ... down -v' to remove the QA stack." >&2
    exit 2
  fi
  # Each compose invocation (split on ; & | and newlines) must name the QA project or only read.
  local seg
  while IFS= read -r seg; do
    if [[ $seg =~ $compose_any && $seg != *"$QA_PROJECT"* && ! $seg =~ $compose_read ]]; then
      echo "Blocked by the QA guard: compose commands must target the QA project (-p $QA_PROJECT, or COMPOSE_PROJECT_NAME=$QA_PROJECT in the same command). Only ps, stop, start, logs and config may touch the developer's stack." >&2
      exit 2
    fi
  done < <(printf '%s\n' "$cmd" | sed 's/\\n/\n/g; s/[;&|]/\n/g')
  if [[ $cmd =~ $heavy ]]; then
    local msg
    if ! msg=$(check 2>&1); then
      echo "Blocked by the QA guard: $msg Wait for running work to finish, lower workers, or stop idle services, then retry." >&2
      exit 2
    fi
  fi
  exit 0
}

case "${1:-}" in
  tier) tier ;;
  check) check ;;
  watch) watch "${2:-}" ;;
  hook) hook ;;
  *) sed -n '2,9p' "$0"; exit 64 ;;
esac
