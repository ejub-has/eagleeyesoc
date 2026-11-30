// Alert ingest burst for the QA agent (qa/test-cases.md STR-01, STR-02, STR-04).
// Sends ALERTS synthetic alerts at RATE per second through the webhook intake. Each alert has a
// unique id; GROUPS > 0 makes alerts share group keys so they join existing cases.
//   docker run --rm -i --network host --user "$(id -u):$(id -g)" --memory 384m --cpus 0.5 \
//     -v "$PWD/qa:/qa" grafana/k6 run \
//     -e TOKEN=<alerts:write token> -e ALERTS=300 -e RATE=5 -e RUN_ID=str01 \
//     --summary-export /qa/out/<run>/str01-k6.json /qa/k6-ingest.js
import http from 'k6/http'
import { check } from 'k6'
import exec from 'k6/execution'

const BASE = `${__ENV.BASE_URL || 'http://localhost:8000'}/api/tenants/${__ENV.TENANT || 'detect-respond'}`
const ALERTS = Number(__ENV.ALERTS || 300)
const RATE = Number(__ENV.RATE || 5)
const GROUPS = Number(__ENV.GROUPS || 0)
const RUN = __ENV.RUN_ID || `${Date.now()}`
const SOURCE = __ENV.SOURCE || 'qa_burst'
const TEMPLATE = __ENV.TEMPLATE || 'phishing'
const RISK_EVENT = __ENV.RISK_EVENT || 'qaBurst'
const TRIAGE = __ENV.TRIAGE === 'true'

const QUERY = `template=${TEMPLATE}&id_field=alert_id&group_field=group${TRIAGE ? '&triage=true' : ''}`
const PARAMS = {
  headers: { Authorization: `Bearer ${__ENV.TOKEN}`, 'Content-Type': 'application/json' },
  tags: { name: 'webhook' },
}

export const options = {
  scenarios: {
    ingest: {
      executor: 'constant-arrival-rate',
      rate: RATE,
      timeUnit: '1s',
      duration: `${Math.ceil(ALERTS / RATE)}s`,
      preAllocatedVUs: 2 * RATE,
      maxVUs: 4 * RATE,
    },
  },
  thresholds: {
    'http_req_duration{name:webhook}': ['p(95)<1000'],
    http_req_failed: ['rate<0.001'],
    checks: ['rate>0.999'],
  },
}

export default function () {
  const i = exec.scenario.iterationInTest
  if (i >= ALERTS) return
  const body = {
    title: `QA burst ${RUN} alert ${i}`,
    alert_id: `${RUN}-${i}`,
    group: GROUPS > 0 ? `${RUN}-g${i % GROUPS}` : `${RUN}-${i}`,
    riskEventType: RISK_EVENT,
    userPrincipalName: `qa.user${i % 50}@example.test`,
    host: `qa-host-${i % 25}.example.test`,
  }
  const response = http.post(`${BASE}/webhooks/${SOURCE}?${QUERY}`, JSON.stringify(body), PARAMS)
  check(response, { 'accepted (200 or 201)': (r) => r.status === 200 || r.status === 201 })
}
