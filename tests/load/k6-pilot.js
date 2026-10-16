// Pilot capacity scenario (§15, E09-T02): 100 active clients, ~30 req/s for 15 minutes,
// with household write hot spots. Run against local or staging only, never production.
//
//   TOKENS_FILE=tokens.txt API=http://127.0.0.1:8000 k6 run tests/load/k6-pilot.js
//
// tokens.txt holds one synthetic user's access token per line (see tests/load/README.md).
import http from 'k6/http';
import { check, sleep } from 'k6';
import { SharedArray } from 'k6/data';
import exec from 'k6/execution';

const API = __ENV.API || 'http://127.0.0.1:8000';
const tokens = new SharedArray('tokens', () =>
  open(__ENV.TOKENS_FILE || 'tokens.txt').split('\n').map((t) => t.trim()).filter(Boolean),
);

export const options = {
  scenarios: {
    pilot: {
      executor: 'constant-arrival-rate',
      rate: 30,
      timeUnit: '1s',
      duration: __ENV.DURATION || '15m',
      preAllocatedVUs: 100,
      maxVUs: 150,
    },
  },
  // Proposed SLOs from §15 (server-side, warm): reads p95 < 500 ms, recommendations p95 < 2 s,
  // stock/cook confirmation p95 < 1 s. Errors other than 409/429 must stay under 1%.
  thresholds: {
    'http_req_duration{kind:read}': ['p(95)<500'],
    'http_req_duration{kind:recommend}': ['p(95)<2000'],
    'http_req_duration{kind:write}': ['p(95)<1000'],
    checks: ['rate>0.99'],
  },
};

function headers() {
  const token = tokens[exec.vu.idInTest % tokens.length];
  return {
    Authorization: `Bearer ${token}`,
    'Content-Type': 'application/json',
    'Idempotency-Key': `${exec.vu.idInTest}-${exec.vu.iterationInScenario}-${Date.now()}`,
  };
}

export default function () {
  const roll = Math.random();
  if (roll < 0.15) {
    // Recommendations are rate limited at 10/min/user; 429 is an expected, retryable outcome.
    const r = http.post(`${API}/v1/recommendations`, JSON.stringify({ mode: 'allow_missing' }), {
      headers: headers(),
      tags: { kind: 'recommend' },
    });
    check(r, { 'recommend ok or limited': (x) => x.status === 200 || x.status === 429 });
  } else if (roll < 0.3) {
    // Household write hot spot: re-adding staples is idempotent and contends on the same lots.
    const r = http.get(`${API}/v1/ingredients?q=onion&limit=1`, { tags: { kind: 'read' } });
    const id = r.json()[0]?.id;
    if (id) {
      const w = http.post(`${API}/v1/pantry/items`, JSON.stringify({ items: [{ ingredient_id: id }] }), {
        headers: headers(),
        tags: { kind: 'write' },
      });
      check(w, { 'pantry write ok': (x) => x.status === 200 || x.status === 201 || x.status === 409 });
    }
  } else {
    const paths = ['/v1/me', '/v1/pantry', '/v1/recipes?cuisine=indian', '/v1/me/intake/summary'];
    const r = http.get(`${API}${paths[Math.floor(Math.random() * paths.length)]}`, {
      headers: headers(),
      tags: { kind: 'read' },
    });
    check(r, { 'read ok': (x) => x.status === 200 });
  }
  sleep(0.1);
}
