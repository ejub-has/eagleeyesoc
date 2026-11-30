# Eagle Eye QA test cases

The test catalog for the `eagle-eye-qa` subagent (`.claude/agents/eagle-eye-qa.md`). Every run
executes ENV, STA and REG, then the feature cases for the change under test, the catalog cases
its impact map selects, the UX suite for touched pages, and the STR cases for its depth.

## Conventions

- **IDs** are stable. Reports cite them (`BRD-05 failed`). New feature cases use
  `FEAT-<pr or branch>-NN` (template below). Never renumber; retire a case by marking it
  *Retired* with the reason.
- **P1** runs at every depth; **P2** at `standard` and `full`; **P3** at `full` only.
- **Method**: `auto` (existing suite or command), `spec` (a Playwright spec the agent writes in
  `e2e/qa/`), `api` (HTTP calls with the QA token or a signed-in session), `visual` (screenshots
  the agent opens and judges), `code` (reading the source).
- **Limits** come from `bash qa/resources.sh tier`. Values in `{BRACES}` are tier keys, e.g.
  `{PW_WORKERS}`. Never exceed them, even when a case would finish faster.
- **Data** is synthetic only: `example.test` domains, `qa-` prefixes, no real tenants, users,
  hostnames or alert content. Connectors get dummy credentials and are never pointed at a
  real directory, EDR or workspace.
- **Accounts**: create users per test with `createUser(request, groups)` and `signIn(page, user)`
  from `e2e/tests/identity.ts` (handles TOTP enrollment). Groups are
  `casemgr-<tenant>-<role>`: tenants `detect-respond`, `insider-threat`; roles `admin`,
  `ir_lead`, `analyst`, `legal`, `executive`, `auditor`; flags `restricted_case`, `malware:read`.
- **Request shapes** come from `backend/openapi.json` of the ref under test.
- **QA compose** means `docker compose -p casemgr-qa -f <worktree>/deploy/compose.yaml`; always
  pass both flags. The developer's own stack (project `casemgr`) is only ever stopped and started.
- **Thresholds** not taken from a requirement (NFR-02, NFR-04, NFR-09) are QA baselines. Missing
  one is a Performance finding (S3); record the measured value so the baseline can be tuned.
- A case **passes** only when every expected result holds. Anything that holds but would
  confuse a SOC analyst is still filed as an **Unclear** finding.

## Feature case template

Write one case per claim in the PR description, commit messages, and docs the change touches.
A claim is anything a user could check: a control, a behavior, a limit, a permission, a message.

```
### FEAT-<ref>-NN <claim in a few words>
- Claim: "<quoted or paraphrased from PR/docs, with source>"
- Pre: <stack, role, data>
- Steps: 1. ... 2. ...
- Expect: <observable result, including persistence after reload and audit/timeline entries>
- Negative: <the same action by a role that must not do it, or with invalid input>
- Method: spec | api | visual   Priority: P1 | P2
```

Every feature also gets: one **negative** case (wrong role, invalid input, or the gate that
should refuse), one **persistence** check (reload and a second browser context), one
**concurrency** check when it changes shared data, and the UX suite for each page it touches.

## Impact map

| Changed path | Run |
| --- | --- |
| `backend/app/workflows.py`, `actions.py`, `jobs/workflows.py`, `integrations/`, `connectors.py`, `routers/workflows.py`, `routers/connectors.py` | WFE, CON, SEC, STR-02, STR-06 |
| `frontend/src/workflows/` | WFD, UX (Workflows, Designer, Run log) |
| `backend/app/cases.py`, `routers/cases.py`, `tasks.py`, `sla.py` | BRD, SEC, STR-01, STR-03 |
| `frontend/src/cases/` | BRD, VER, UX (Cases list, Board, Case panel) |
| `routers/intake.py`, `triage.py`, `frontend/src/TriagePage.tsx` | WFE-01..03, STR-01, UX (Triage) |
| `search.py`, `observables.py`, `observable_store.py` | VER, STR-03 |
| `backend/migrations/` | MIG |
| `frontend/src/shell/`, `index.css`, `theme.ts`, `App.tsx` | THM, full UX suite |
| `frontend/src/settings/` | CON, UX (Settings) |
| `auth.py`, `idp.py`, `rls.py`, `routers/tokens.py` | SEC (all), REG-03 auth spec first |
| `deploy/`, `infra/` | STA-07 only; kind and Azure stay with CI and the Infra workflow |
| Docs only | DOC |

## Quality gate (feature PRs)

A feature PR opens only when the `standard` run's `result.json` meets every limit below.
Dependency, docs and CI-only PRs skip the gate. `null` means the depth or impact map did not
select the case; a `null` is never a pass for a case the impact map selected.

| Measure (`result.json` key) | Source | Limit |
| --- | --- | --- |
| `regression_failures` | REG-01, REG-02, REG-03 (after the one rerun) | 0 |
| `backend_coverage_pct` | REG-01 | 90 or more |
| `feat_p1.pass` / `feat_p1.total` | P1 FEAT cases for the change | all pass, total at least 1 |
| `findings_introduced.S1`, `.S2` | findings caused by the change | 0 |
| `axe_serious_critical` | UX-04 on touched pages | 0 |
| `console_errors`, `unexpected_http_errors` | UX-11 on touched pages | 0 |
| `ingest_p95_ms`, `ingest_failed_rate` | STR-01 | under 1000, under 0.001 |
| `workflow_runs_stuck`, `duplicate_steps` | STR-02 | 0 |
| `case_view_p95_ms`, `search_p95_ms` | STR-03 | under 2000, under 3000 |
| `container_restarts` | all STR cases | 0 |

A finding counts as **introduced** when its likely cause is in code the diff changes or the
behavior is new in the diff; otherwise it is **pre-existing**, still reported, and does not
block the gate. Each finding states which and why in one line.

---

## ENV: preflight (every run)

### ENV-01 Resource tier recorded (P1, auto)
- Steps: `bash qa/resources.sh tier`; `bash qa/resources.sh check`; `df -h /`.
- Expect: tier S or M printed; check passes; at least 10 GB disk free. Record all values in the
  report header. Below 10 GB disk: stop and report (do not prune anything).

### ENV-02 Docker and tools present (P1, auto)
- Steps: `docker version`, `docker compose version`, `uv --version`, `node --version`,
  `gh --version` (optional).
- Expect: Docker with Compose v2 available (codespace mode). Without Docker, switch to host UI mode
  (agent file) and mark Docker-dependent suites *Not run*.

### ENV-03 Ref under test isolated (P1, auto)
- Steps: for a PR or branch, `git fetch origin`, then `git worktree add --detach <wt> <ref>`;
  for `working tree`, test in place and record `git status --short`.
- Expect: the developer's checkout is untouched; SHA recorded.

### ENV-04 Developer stack parked (P1, auto)
- Steps: `docker compose -f deploy/compose.yaml ps --status running`; if anything runs, record
  it and `docker compose -f deploy/compose.yaml stop`.
- Expect: ports 8080, 8000, 8180, 10000, 8025, 5432 free (`ss -ltn`). Dev data volumes untouched.

### ENV-05 Resource watcher running (P1, auto)
- Steps: start `bash qa/resources.sh watch` in the background.
- Expect: a row lands in `qa/out/resources.csv` every 15 s until teardown.

## STA: static checks (stack down; one at a time)

### STA-01 Backend lint and types (P1, auto)
- Steps: in `backend/`: `uv sync --locked`, `uv run ruff check .`, `uv run ruff format --check .`,
  `uv run pyright`.
- Expect: all exit 0 (same as CI).

### STA-02 Frontend lint, types, API types (P1, auto)
- Steps: in `frontend/`: `npm ci`, `npm run gen:api`, `git diff --exit-code src/api/schema.d.ts`,
  `npm run lint`, `npm run typecheck`.
- Expect: all exit 0; generated types match `openapi.json`.

### STA-03 OpenAPI current (P1, auto)
- Steps: after REG-01, `git diff --exit-code backend/openapi.json`.
- Expect: no diff. A diff means a route or model changed without regenerating the spec.

### STA-04 Branding (P2, auto + visual)
- Steps: grep the diff's user-facing strings (TSX text, page titles, emails, report templates,
  error messages); check page titles, report PDF/DOCX headers and notification emails during
  later suites.
- Expect: the product shows as "Eagle Eye" everywhere visible. Internal identifiers (`casemgr`,
  `CASEMGR_`, `casemgr-<tenant>-<role>`) are expected and correct.

### STA-05 Secrets and real data hygiene (P1, auto)
- Steps: scan the diff (`git diff origin/main...<ref>`) for GUIDs next to tenant/client wording,
  `xoxp-`/`xoxb-`, `-----BEGIN`, `AccountKey=` other than the public Azurite key,
  `.onmicrosoft.com`, real-looking hostnames or email domains other than `example.test`/`example.com`.
- Expect: none. Any hit is an S1 Security finding (repo is public).

### STA-06 Changed code is tested (P2, auto + code)
- Steps: from REG-01's coverage report, list uncovered lines in changed backend files; list
  changed frontend components without a matching `.test.tsx`; list new routes with no test.
- Expect: changed logic is covered. Gaps become Test gap findings (S3) naming file and lines.

### STA-07 Charts still render (P3, auto; only when `deploy/` changed)
- Steps: the `charts` job commands from `.github/workflows/ci.yml` (`helm lint`, `helm template`).
- Expect: exit 0. Needs `helm`; if missing, *Not run* (CI covers it).

### CODE-01 Changed code reads clearly (P2, code)
- Steps: read every changed source file. For each function and component, compare name,
  docstring/comments and behavior; look for silent `except`/`catch`, swallowed errors, magic
  numbers, unclear status values, user-facing messages that do not say what to do next.
- Expect: behavior matches its description. Mismatches and unclear logic are Unclear (code)
  findings with file:line and one sentence on what is unclear.

## REG: regression (existing suites)

### REG-01 Backend tests (P1, auto; QA stack down)
- Steps: in `backend/`: `uv run pytest` (testcontainers starts its own Postgres and Azurite).
- Expect: all pass; coverage at least 90%. Record duration and the slowest 10 (`--durations=10`).

### REG-02 Frontend unit tests (P1, auto)
- Steps: in `frontend/`: `npx vitest run --maxWorkers={VITEST_WORKERS}`.
- Expect: all pass.

### REG-03 End-to-end suite (P1, auto; QA stack up)
- Steps: in `e2e/`: `npm ci`; `npx playwright install chromium` (add `--with-deps` once if
  libraries are missing); `COMPOSE_PROJECT_NAME=casemgr-qa npx playwright test --workers={PW_WORKERS}`.
- Expect: all pass. A failure is rerun once alone (`-g "<title>" --workers=1 --trace on`):
  passes on rerun = Flaky finding (S3); fails again = Bug, with the trace.

## FEAT backlog: shipped features with no end-to-end coverage yet

These came in with PRs #23 to #30 and have unit tests only. Run them in every `standard` and
`full` run until equivalent specs land in `e2e/tests/`.

### Cases Board (#29)

#### BRD-01 List and Board toggle (P1, spec)
- Pre: tenant admin signed in; at least 3 cases in different states.
- Steps: 1. Cases, choose Board. 2. Reload. 3. Choose List.
- Expect: Board shows one column per state; the choice survives reload (stored per browser);
  List returns with the same filters applied.

#### BRD-02 Columns follow the configured lifecycle (P2, spec)
- Steps: 1. Settings, lifecycle states: add a state "QA Hold" after Triage, save. 2. Board.
- Expect: columns in workflow order including "QA Hold"; each header shows the state name and
  a count equal to the cards in it.

#### BRD-03 Drag a card to another state (P1, spec)
- Steps: 1. Drag case #N from New to Triage with `locator.dragTo()`. 2. Reload. 3. Open the case.
- Expect: the card stays in Triage after reload; the case timeline and audit log show the state
  change by this user; SLA label updates if the new state stops an SLA clock.

#### BRD-04 Move with the keyboard (P1, spec)
- Steps: 1. Tab to case #N's "Move #N to" control. 2. Choose Analysis with the keyboard only.
- Expect: same result as BRD-03; focus lands somewhere predictable (the moved card or the
  control), never the top of the page.

#### BRD-05 Closing gate refuses a premature close (P1, spec)
- Pre: case with an open task and empty post-incident review.
- Steps: drag it to Closed.
- Expect: the move is refused; the card returns to its column without a reload; the message
  names what is missing (open tasks, review fields) in plain language. No partial state change.

#### BRD-06 Filters apply to the board (P1, spec)
- Steps: filter by text, by `#number`, by severity, by assignee, by tag; combine two; clear all.
- Expect: board and list show the same cases for the same filters; combined filters narrow
  (AND); clearing restores all; zero matches shows a clear empty state, not empty columns only.

#### BRD-07 Case panel over the board (P2, spec)
- Steps: open a card; use Back, then reopen and use Close, then reopen and press Escape.
- Expect: the panel opens over the board; every exit returns to the board with filters and
  scroll position kept; browser Back behaves the same.

#### BRD-08 Read-only roles cannot move cases (P1, spec + api)
- Steps: sign in as `auditor`, then `executive`; try to drag; PATCH the state through the API
  with that session.
- Expect: cards are not draggable and no move control is offered; the API returns 403.

#### BRD-09 Two people move the same case (P2, spec)
- Steps: contexts A and B on the board; A moves #N to Triage; B (stale) moves #N to Closed.
- Expect: B's move is either applied with the gate still enforced or refused with a clear
  message; both boards agree after refetch; the timeline shows each change once.

#### BRD-10 Board with more cases than one page (P2, spec)
- Pre: `{BOARD_CASES}` open cases (STR-01 data or a burst with `ALERTS={BOARD_CASES}`).
- Steps: open the board; compare column counts with `GET /cases` totals per state; scroll.
- Expect: counts are true totals or the board says that it shows only the newest cases
  (the list API returns 100 by default). Silent truncation is an Unclear finding (S2).
  First render under 2 s; no long task over 200 ms while dragging.

### Workflow designer (#30)

#### WFD-01 Diagram shows trigger, steps and exit (P1, spec + visual)
- Pre: tenant admin; the password-spray example from `docs/workflows.md` created through the API.
- Steps: Workflows tab; open the workflow.
- Expect: list shows a small flow per workflow; the designer shows Trigger, three steps in order
  joined by arrows, and Exit "Run complete"; an Approval gate on the arrows into steps 2 and 3.

#### WFD-02 Insert a step on an arrow (P1, spec)
- Steps: select "+" between steps 1 and 2; pick "Add a note" from the Case group.
- Expect: catalog grouped by product (Case, Entra ID, Intune, CrowdStrike, Google Workspace,
  Slack, webhooks); new step appears at that position; inspector opens on it; "Unsaved changes".

#### WFD-03 Edit in the inspector and save (P1, spec)
- Steps: change the trigger title text, add a condition, change a step input, mode and on-error;
  Save; reload.
- Expect: every change persists; "Unsaved changes" clears after Save; Save is disabled when
  nothing changed.

#### WFD-04 Change actions default to approval (P2, spec)
- Steps: insert each action marked Change in `docs/workflows.md`.
- Expect: each defaults to approval mode and shows the gate; Case and Read actions default to auto.

#### WFD-05 Leaving with unsaved changes (P1, spec)
- Steps: edit a step, do not save; click Back to workflows; then repeat and click another rail item;
  then repeat and reload the page.
- Expect: the user is warned or the draft is kept. Losing edits silently is a Bug (S2).

#### WFD-06 Run workflow on a case (P1, spec)
- Steps: 1. Run workflow, enter an existing case number. 2. Repeat with unsaved edits present.
  3. Enter a number that does not exist, then text. 4. Enter a closed case.
- Expect: 1 starts a run and says where to watch it; 2 makes clear that the saved version runs;
  3 shows specific, plain errors and starts nothing; 4 is either refused with a reason or runs:
  record which, and file Unclear if the screen does not say.

#### WFD-07 Run log replay (P1, spec)
- Steps: after WFD-06, open Run log; select the run; select each step.
- Expect: each step shows status (done, waiting for approval, failed, skipped), its resolved
  inputs and its result or error on the same diagram; newest run first.

#### WFD-08 Explain matches the workflow (P2, spec)
- Steps: More workflow actions, Explain workflow.
- Expect: the text names the trigger parts and every step in order with its mode, and nothing
  that is not configured. Close explanation and Escape both close it.

#### WFD-09 Export as JSON (P2, spec)
- Steps: export; parse the download.
- Expect: valid JSON equal to `GET /workflows` for this workflow; no connector secrets or tokens.

#### WFD-10 Delete only workflows that never ran (P1, spec + api)
- Steps: delete a never-run workflow; try to delete one with runs (UI and API).
- Expect: first is deleted after a confirmation naming it; second is refused with a message that
  points to Disable; API returns a 4xx with the same reason.

#### WFD-11 Zoom (P3, spec + visual)
- Steps: zoom out to the minimum, in to the maximum, reset; select a step at each end.
- Expect: buttons disable at the limits; percentage shown; nodes stay clickable; a tall
  workflow scrolls instead of clipping.

#### WFD-12 Viewers cannot edit (P1, spec + api)
- Steps: sign in as `analyst`; open the designer; try PUT and DELETE through the API.
- Expect: diagram and run log visible; no Save, insert or delete controls (or disabled with a
  reason); API returns 403.

#### WFD-13 Keyboard-only designer (P2, spec)
- Steps: from the Workflows tab, use only Tab, Shift+Tab, Enter, Space, Escape to open a
  workflow, select each node, insert a step, save, open and close the menu.
- Expect: every control reachable in a sensible order with a visible focus ring; no trap.

### Workflow engine and runbooks (#25 to #28)

#### WFE-01 Matching alert starts exactly one run (P1, api)
- Pre: password-spray workflow enabled; QA token.
- Steps: POST `webhooks/entra_id_protection?template=bec&id_field=id` with
  `{"id":"qa-1","title":"Password spray","riskEventType":"passwordSpray","userPrincipalName":"qa.user@example.test"}`;
  POST a second alert with `riskEventType` `unfamiliarFeatures`.
- Expect: first opens a case with one run (note step done, step 2 waiting for approval, step 3
  not started); second starts no run.

#### WFE-02 One run per alert (P1, api)
- Steps: resend the WFE-01 alert with the same `id`.
- Expect: response says duplicate; still one run on the case.

#### WFE-03 Triage alerts start runs only when promoted (P2, api + spec)
- Steps: send a matching alert with `triage=true`; check runs; promote it from Triage; send
  another and dismiss it.
- Expect: no run while queued; one run after promotion; none for the dismissed alert.

#### WFE-04 Placeholders and required inputs (P1, api)
- Steps: workflow with a note `{{alert.payload.userPrincipalName}} on {{case.number}}` and a
  step whose required input is `{{alert.payload.missing}}`.
- Expect: the note has the real values; the missing field fills in empty and the required-input
  step fails with a message naming the input.

#### WFE-05 Approve and reject (P1, spec)
- Steps: as `analyst` approve step 2 of a run; on another run reject step 2.
- Expect: approve runs the step (it fails cleanly with no connector, see WFE-06); reject
  cancels the run and later steps never run; both appear on the case timeline and audit log
  with the user's name.

#### WFE-06 Missing or failing connector (P1, api)
- Steps: run an Entra ID step with no connector; set on-error to continue and repeat.
- Expect: the step fails with a message naming the missing connector; `stop` ends the run,
  `continue` moves to the next step.

#### WFE-07 Webhook action refuses unsafe targets (P1, api)
- Steps: webhook step to `http://example.com`, `https://127.0.0.1`, `https://10.0.0.5`,
  `https://169.254.169.254/latest/meta-data`, `https://localhost`, `https://[::1]`,
  `https://backend:8000` (compose service name).
- Expect: every one fails before any request leaves, with a clear reason. Any request reaching
  the target is an S1 Security finding (SSRF).

#### WFE-08 Cancel a run (P2, api)
- Steps: cancel a run with a step waiting for approval.
- Expect: run cancelled; waiting steps never execute; timeline records the cancel.

#### WFE-09 Worker restart mid-run (P2, auto + api)
- Steps: queue 20 runs with auto steps; `QA compose restart worker` while they execute.
- Expect: all runs finish; no step runs twice (one note per run).

#### WFE-10 Two workers (P3, auto; tier M only)
- Steps: `QA compose up -d --scale worker=2 worker`; STR-02 with half the alerts.
- Expect: no duplicate step executions; total time shorter or equal.

### Connectors (#28)

#### CON-01 Secrets are write-only (P1, spec + api)
- Steps: as tenant admin add one connector of each kind with dummy values; reload; inspect every
  `connectors` response body and the page HTML.
- Expect: the secret never appears after save (UI or API); editing without re-entering the
  secret keeps it.

#### CON-02 Test with bad credentials (P2, spec)
- Steps: Test each dummy connector.
- Expect: a plain failure message within 30 s, no stack trace, no secret echoed, nothing changed.

#### CON-03 Only tenant admins manage connectors (P1, api)
- Steps: as `analyst` and `ir_lead`, GET, POST, PUT, DELETE connectors.
- Expect: 403 for all writes; Settings, Connectors not shown.

### Observable verdicts (#24)

#### VER-01 Set and see a verdict (P2, spec)
- Steps: on an observable, set malicious with confidence and expiry; open it from another case.
- Expect: verdict pill on both cases and the observable page with who and when; expiry shown.

### Theme on profile (#23)

#### THM-01 Theme follows the user (P2, spec)
- Steps: in context A choose Dark; open context B (fresh browser) as the same user.
- Expect: B shows Dark; System follows `emulateMedia({ colorScheme })`.

## MIG: migrations (only when `backend/migrations/` changed)

### MIG-01 Upgrade keeps existing data (P1, auto + api)
- Steps: 1. QA stack at `origin/main`; create data through the API and REG-03's specs
  (cases, tasks, evidence, workflow with runs). 2. Rebuild the stack from the ref under test on
  the same volumes (`migrate` runs `alembic upgrade head`). 3. Re-read the data; run REG-03 smoke.
- Expect: migration succeeds; every record readable and unchanged; app works.

## STR: integration and stress (bounded by tier; resource watcher on)

Before each STR case: `bash qa/resources.sh check`. Abort the case (and file a Performance
finding) if available memory stays under `{FLOOR_MB}` for 60 s, swap use grows by more than
512 MB, any container restarts or is OOM-killed
(`docker inspect -f '{{.Name}} {{.RestartCount}} {{.State.OOMKilled}}'`), or the 1-minute load
stays above 2x `{CORES}` for 2 minutes. k6 always runs in Docker with
`--memory {K6_MEMORY} --cpus {K6_CPUS} --network host`.

### STR-01 Alert ingest burst (P1, auto)
- Steps: `qa/k6-ingest.js` with `ALERTS={INGEST_ALERTS} RATE={INGEST_RATE}`; then count
  alerts and cases for the run id (`alert_id` prefix) in the QA database
  (`QA compose exec -T postgres psql -U casemgr -d casemgr`) and spot-check through the API.
- Expect: k6 thresholds pass (p95 under 1 s, no failed requests); alerts received equal alerts
  sent; no backend error log lines.

### STR-02 Workflow storm (P1, auto)
- Pre: workflow triggered by source `qa_burst`, condition `payload.riskEventType` equals
  `qaBurst`, two auto Case steps (note, task).
- Steps: STR-01 with that source; poll `workflow-runs` every 15 s.
- Expect: one run per alert; all complete within 5 min (S) or 3 min (M) after the last alert;
  zero runs stuck queued or running; exactly one note and one task per case.

### STR-03 Case view and search latency, scaled (P2, auto)
- Steps: seed the QA database with `loadtest/seed.sql` through `QA compose exec -T postgres psql`
  (`-v cases={SEED_CASES} -v observables={SEED_OBSERVABLES} -v token=<new secret>`; not the
  QA token's secret, token hashes are unique). Read the first seeded case number from the
  database. Run a copy of `loadtest/k6.js` in `qa/out/` with the scenario rates set to
  `{CASE_VIEW_RATE}` and `{SEARCH_RATE}`, `TOKEN`, `FIRST_CASE`, `CASES={SEED_CASES}`,
  `OBSERVABLES={SEED_OBSERVABLES}` and `DURATION={LOAD_DURATION}`.
- Expect: case view p95 under 2 s, search p95 under 3 s, checks over 99%. Report as a scaled
  run; it is not NFR-02 evidence (that needs staging hardware).

### STR-04 UI under load (P2, spec)
- Steps: run STR-01 at half rate while `{UI_SESSIONS}` Playwright contexts (one worker each, up
  to `{PW_WORKERS}` at a time) open the board, move cases, open the designer and save a step.
- Expect: every UI action succeeds; no console errors; actions finish within 3 s each.

### STR-05 Soak (P3, auto)
- Steps: STR-01 at 1 alert/s plus STR-03 at a quarter of the tier rates for `{SOAK_MINUTES}` minutes.
- Expect: backend and worker memory grow less than 20% from minute 2 to the end; no restarts;
  no error log lines; latency stable.

### STR-06 Recovery (P2, auto)
- Steps: during STR-02, `QA compose restart backend`, wait for healthy, then `QA compose restart worker`.
- Expect: k6 errors only during the restart window; every alert accepted after it; every run
  completes; the UI shows a readable error during the outage, never a blank screen.

## UX: design, motion and clarity

Run for every page the change touches (`standard`) or all pages (`full`). Pages: Cases list,
Cases board, Case panel (each tab), Dashboard, Triage, Workflows list, Designer, Run log,
Search, Observable, Settings (each section), sign-in.

### UX-01 Screenshot matrix (P1, spec + visual)
- Steps: full-page screenshots per page at 1440x900 and 1280x720 in light and dark, plus
  390x844 (incident commander view, NFR-04) in dark; open at most `{SCREENSHOTS_TO_VIEW}`,
  touched pages first.
- Expect: no overlapping, clipped or truncated text; no horizontal scroll at 1280 wide; aligned
  spacing; consistent buttons; readable at 390 wide (content may stack, nothing hidden).

### UX-02 Navigation is predictable (P1, spec)
- Steps: visit every rail item; expand and collapse the rail; use browser Back and Forward.
- Expect: active item highlighted; page heading matches the rail label; rail state remembered;
  Back returns to the previous view, including an open case panel.

### UX-03 Keyboard and focus (P1, spec)
- Steps: Tab through each page; open and close overlays with Enter and Escape.
- Expect: logical order; visible focus in both themes; no traps outside modals; focus returns to
  the opener after an overlay closes.

### UX-04 Accessibility scan (P2, spec)
- Steps: `npm i --no-save @axe-core/playwright` in the worktree `e2e/`; scan each page in
  light and dark.
- Expect: no serious or critical violations (WCAG 2.1 AA, NFR-04). Report each rule once with
  the affected selectors.

### UX-05 Motion is smooth and purposeful (P2, spec + visual)
- Steps: for panel open and close, rail expand, board drag, designer zoom: capture 5 frames
  across the transition; record long tasks (`PerformanceObserver` `longtask`) and layout shift
  (`layout-shift`); repeat with `emulateMedia({ reducedMotion: 'reduce' })`.
- Expect: transitions finish within 300 ms; no long task over 100 ms during them; CLS under
  0.1 on page load; no content jump when data arrives; reduced motion removes non-essential
  animation.

### UX-06 Every action gives feedback (P1, spec)
- Steps: for each action the change adds, observe loading, success and failure (force failure
  with `page.route` returning 500 or 409).
- Expect: a busy state during the request; confirmation on success; on failure a plain message
  saying what happened and what to do. Raw JSON, stack traces or bare status codes are Bugs (S3).

### UX-07 Empty states (P2, spec)
- Steps: open each page in a fresh tenant with no data (create one as platform admin or use
  `insider-threat` before seeding).
- Expect: each page says what belongs there and how to add it.

### UX-08 Words mean one thing (P2, visual + code)
- Steps: list the nouns and verbs on touched pages (case, alert, run, workflow, runbook,
  playbook, task, step, approve, dismiss).
- Expect: one term per concept across pages and docs. In particular, the difference between
  Settings playbooks (task lists for case types) and Workflows (automated runbooks) is clear on
  both screens; if not, file Unclear (S3).

### UX-09 Dangerous actions are explicit (P1, spec)
- Steps: delete workflow, approve a Change step, reject, cancel run, delete connector, revoke token.
- Expect: confirmation names the target and the effect outside Eagle Eye; destructive buttons
  look destructive; Cancel is the default focus.

### UX-10 Times in the user's time zone (P2, spec)
- Steps: same case viewed with `timezoneId` `America/New_York` and `UTC`.
- Expect: displayed times differ by the offset; stored values (API) are UTC (NFR-09).

### UX-11 Console and network hygiene (P1, spec)
- Steps: collect console messages and failed requests during every spec; leave each page idle
  60 s and count API requests.
- Expect: no console errors; no unexpected 4xx/5xx; idle pages poll at a steady low rate (report
  requests per minute per page).

## SEC: security checks for changed areas

### SEC-01 Tenant isolation (P1, api)
- Steps: a `detect-respond` admin requests `insider-threat` cases, workflows, runs and
  connectors by URL and by id.
- Expect: 403 or 404, never data.

### SEC-02 Role matrix for new or changed routes (P1, api)
- Steps: call each new or changed route as unauthenticated, API token with the wrong scope,
  `auditor`, `analyst`, `ir_lead`, `admin`.
- Expect: results match `ROLE_PERMISSIONS` in `backend/app/auth.py` and the route's `require(...)`.

### SEC-03 Stored input renders as text (P1, spec)
- Steps: put `<img src=x onerror=alert(1)>` and `**bold** [x](javascript:alert(1))` in a case
  title, tag, workflow name, note step, alert title; view board, list, designer, Explain, run
  log, timeline, notes.
- Expect: shown as text (Markdown rendered safely in notes); no dialog; no `javascript:` link.

### SEC-04 Changes are audited (P2, api)
- Steps: for each state-changing action in the change, read `audit_log` in the QA database.
- Expect: one row per action with the actor.

## DOC: documentation matches behavior

### DOC-01 Claims hold (P2, code + spec)
- Steps: list every claim in docs the change touches (`README.md`, `docs/*.md`) and in the PR
  description; map each to a case above or a FEAT case.
- Expect: each claim verified. Wrong docs are Docs findings (S3); behavior missing from docs
  that a user needs is Unclear (S3).
