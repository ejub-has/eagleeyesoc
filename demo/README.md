# Eagle Eye demo kit

A fictional company (Halbrook Industries) with 100 incidents of history, a live triage queue, seven workflows, and scripts to fire live alerts on stage. Everything is synthetic: reserved domains (`.example`, `.test`), documentation IP ranges (203.0.113.0/24, 198.51.100.0/24) plus random private 10.x addresses, invented people and hosts. It is safe to share.

## What you get

| Item | Count | Notes |
|---|---|---|
| Cases | 100 | 63 closed (35 true positive, 17 false positive, 9 benign, 2 duplicate) and 37 open in every state |
| Case types | 7 | Endpoint and ransomware 26, phishing 22, account compromise 18, vulnerability 12, data exposure 10, insider 6, DDoS 6 |
| Alerts | 122 on cases, 13 in the triage queue | 9 waiting, 4 already dismissed |
| Per case | | Timeline with ATT&CK milestones, notes (some edited), comments, playbook tasks with dependencies, observables with verdicts, assets |
| Evidence | 47 references | Hash-chained chain of custody; no files, only references |
| Post-incident reviews | 38 | 76 follow-up actions, some overdue |
| Regulatory | 11 clocks, 3 materiality decisions, 10 disclosures | One GDPR and one US state clock in warning |
| Workflows | 7 (6 enabled), 55 runs | Succeeded, waiting for approval, rejected, and failed examples |
| Users | 8 analysts | Owners and authors only; they cannot sign in |

All times are relative to the moment you load, so the data always looks recent. Reload before each demo (below).

## Load it

Run from a Codespace (or any machine with Docker Compose and Python 3), at the repo root:

```sh
docker compose -f deploy/compose.yaml up --build -d --wait
demo/load.sh
```

`load.sh` generates the data, loads it into the `detect-respond` tenant, creates a 7-day replay token (saved in `demo/out/token.txt`), and prints the featured cases. Sign in at http://localhost:8080 (in a Codespace, open port 8080 from the Ports tab) as `admin` / `admin`.

| Command | Effect |
|---|---|
| `demo/load.sh --reset` | Remove the demo cases (and any cases made by `replay.sh`), then load fresh. Run before every demo |
| `demo/load.sh --remove` | Remove the demo cases and stop |
| `TENANT=insider-threat demo/load.sh` | Load into another tenant. Use the same `TENANT` with `--reset` and `--remove` |

Case numbers keep counting up after a reset, so the demo cases are not always #1 to #100.

## Ten-minute walkthrough

1. **Dashboard (1 min).** Open cases by severity, state, SLA status and age; SLA compliance; notification deadlines; mean time to detect, acknowledge, contain and resolve. Point out the unacknowledged new cases and the two deadlines in warning.
2. **Cases (1 min).** List, then Board. Filter to open cases and sort by priority. Tags such as `ransomware`, `bec`, `insider` and `campaign:*` group related work.
3. **Active ransomware case (2 min).** Search for "Ransomware encryption activity" and open the open one (critical, containment, major incident). Show the plan tasks that depend on each other, the timeline with milestones, the ATT&CK tactics, the observables with verdicts, the workflow run that contained the host after approval, and the evidence reference with its chain of custody.
4. **Triage (1 min).** Nine waiting alerts. Several list "matches" with open cases because they share an indicator with one (the phishing alert matches the campaign case, the Cobalt Strike alert matches the open beacon case). Promote one, merge one into an open case, dismiss one with a reason.
5. **Workflows and approvals (2 min).** Open the Cobalt Strike case in analysis (a run is waiting at "Contain the host") or the password spray case in state new. Show the Workflow runs panel, then Approve or Reject. Open Workflows to show the designer and "Run log".
6. **Regulatory (1 min).** Search for "Customer data emailed to the wrong external recipient" and open the one in analysis: a GDPR clock inside its warning window. Then open the closed ransomware case for a materiality decision, CIRCIA and SEC clocks, and the filed disclosures.
7. **Close-out (1 min).** Open a closed true positive: the post-incident review (root cause, what went well and poorly, actions with owners) and Reports.
8. **Insider case (1 min, optional).** The six insider cases are restricted, so `admin` does not see them. In Keycloak (http://localhost:8180, admin/admin, realm `casemgr`) add `admin` to the group `casemgr-detect-respond-restricted_case`, sign out and back in. Show the red TLP, legal hold, and the privileged note.

## Live alerts

`demo/replay.sh <scenario>` sends a fresh alert through the API using the token from `load.sh`. Each call creates a new case, so run it as many times as you like.

| Scenario | What happens |
|---|---|
| `gate` | Alert from `demo_lab`. The "Demo: approval gate" workflow adds a note, then waits for approval before it adds a task. Works with no connector, so it is the safest approval demo |
| `phish` | Reported phishing. "Phishing: first response" runs to completion by itself: note, task, timeline event |
| `spray` | Password spray. Opens a case, the workflow waits at "Require a password change" |
| `edr` | Critical ransomware detection. Opens a case, the workflow waits at "Contain the host" |
| `triage` | Phishing alert that waits in the Triage queue |
| `group` | Two alerts for one host: the second joins the first one's case |
| `all` | Every scenario above |

Approving a step that calls Entra ID, CrowdStrike or Slack needs a configured connector (Settings). Without one the step fails with an error and the run stops, which is a useful way to show failure handling. The `gate` scenario needs no connector.

## How the data is made

`demo/generate.py` (Python standard library only) builds everything from `demo/scenarios.py`, which holds the incident types, people and infrastructure. The output is deterministic and goes to `demo/out/` (not committed): `seed.sql`, `reset.sql`, `token.sql`, `cases.csv` (a readable list of all 100 cases) and `alerts/*.json` (the live payloads). To change the story, edit `scenarios.py` or the case plan in `generate.py` and run `demo/load.sh --reset`.

The history is written straight into the database, as `loadtest/seed.sql` does, so past events carry realistic timestamps. Live actions after loading behave normally.

## Limits

- Seeded history has no audit-log entries, because the audit log is append-only and hash-chained. Audit views show only what happens after loading.
- Evidence items are references with a valid custody chain, not files, so there is nothing to download.
- SLA states are computed at view time from the loaded timestamps. A case close to its target at load will be breached a few hours later. Reload before each demo.
- Workflow definitions are kept by `--reset` (only their runs on demo cases are removed). The loader updates them in place.

## Troubleshooting

| Message | Fix |
|---|---|
| `The postgres service is not running` | `docker compose -f deploy/compose.yaml up -d --wait` |
| `demo cases already exist` | `demo/load.sh --reset` |
| `tenant not found` | Set `TENANT` to an existing slug (`detect-respond` or `insider-threat`) |
| `replay.sh`: 401 or 403 | The token expired or came from another database. Run `demo/load.sh --reset` for a new one |
| Insider cases missing | Grant the `restricted_case` flag (walkthrough step 8) |
