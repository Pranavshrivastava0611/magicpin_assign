# Vera | magicpin challenge

Run `python3 bot.py` with Python 3.11 or newer. The service listens on `http://127.0.0.1:8080` and needs no API keys or packages. Import `compose(category, merchant, trigger, customer=None)` for offline use.

## How it works

The composer selects a message by trigger, retrieves cited digest entries by ID, and uses active offers, business metrics and language preferences. It keeps customer messages in the business’s voice. For example, a cleaning recall offers supplied slots, while a refill reminder omits medicine names. Missing details lead to a question or a more general draft. The 30 required rows include draft-only examples where consent is insufficient. The service suppresses those sends.

The HTTP service accepts versioned context replacements, prioritizes urgent triggers, limits each tick to 20 actions and spaces proactive messages to each recipient by 24 hours. Template names follow `vera_<kind>_v1` with a simulated `{{1}}, {{2}}` greeting and body. An accepted proposal returns its corresponding draft, quote or checklist. Replies can also pause or end a conversation. No external bookings, payments or WhatsApp sends occur.

## Reproduce the submission

Run from this folder. The commands use the included dataset folder by default. For a standalone clone, set DATA to the supplied challenge dataset directory first.

```sh
DATA="${DATA:-./dataset}"
OUT="$(mktemp -d)"
python3 "$DATA/generate_dataset.py" --seed-dir "$DATA" --out "$OUT"
python3 bot.py "$OUT"
python3 -B verify.py "$OUT"
python3 -B test_regressions.py "$DATA"
```

The generator creates the canonical pairs. The final two commands check all 100 triggers, the 30 rows, the HTTP lifecycle and 29 regression cases. The supplied simulator uses wall time, so replay the synthetic data with an April 26, 2026 tick. Expired triggers correctly produce no actions.

## Deployment and tradeoffs

Use the Dockerfile on a single always-on instance behind HTTPS. Set TEAM_NAME, TEAM_MEMBERS (comma-separated), CONTACT_EMAIL and SUBMITTED_AT before judging. The host can override PORT. Probe GET /v1/healthz and /v1/metadata. POST /v1/context, /v1/tick and /v1/reply drive evaluation. POST /v1/teardown clears memory. Stop the instance after judging.

Rules keep latency and cost predictable but have limited coverage of unfamiliar phrasing. State is process-local and resets on restart. A live availability feed, verified offer eligibility, complete consent records and dated trigger details would improve accuracy. All example health and compliance content comes from synthetic challenge data.

## Vercel

Import the GitHub repository with the root directory set to `.` and the Flask preset. The public entrypoint is `app.py`. Set the team variables above in project settings. Check the production URL at `/v1/healthz` and submit the base URL. The API is unauthenticated, including teardown. Use synthetic data only.

Vercel can run multiple instances and recycle them. Each instance has separate memory. A successful health check does not guarantee conversation continuity. For a scored run requiring uninterrupted state, use the single-instance Docker option or configure an approved shared store first.
