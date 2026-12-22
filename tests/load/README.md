# Load tests (E09-T02)

`k6-pilot.js` runs the §15 pilot scenario: 100 active clients at about 30 requests/second for
15 minutes, mixing reads, recommendations and household pantry writes, with the proposed SLOs as
k6 thresholds. Use synthetic accounts only, against local or staging — never production.

1. Install k6: `brew install k6`.
2. Create synthetic users and tokens (local Supabase): sign in N test emails with the email-code
   flow (codes arrive in Mailpit at http://127.0.0.1:54324) and write one access token per line to
   `tokens.txt` (git-ignored). Tokens expire after 1 hour.
3. `make load-test` (or `DURATION=2m make load-test` for a quick run).

Results go to stdout; failed thresholds exit non-zero.
