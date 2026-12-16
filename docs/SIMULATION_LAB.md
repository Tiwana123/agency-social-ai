# Simulation Lab (pre-Meta)

Usable Instagram/Facebook testing console for POC/demo brands. **Meta is never called.**

## Open it

In the app nav: **Simulation Lab** (`/simulation-lab`).

1. Click **Prepare De Rien (approve knowledge)** (or Reseed + approve).
2. Run a preset scenario, type a custom DM/comment, or **Run full scenario suite**.
3. Inspect the decision trace: inbound → AI status → delivery intent → response → knowledge used.

## What it covers

| Flow | How |
|------|-----|
| IG/FB DMs | Inject + Groq reply → `private_dm` / `poc_local` |
| Public comments | Inject comment → public reply intent (or moderation) |
| Keyword comment→DM | Comment with keyword (e.g. `price`) opens simulated private DM |
| Spam moderation | Keyword hide locally (`poc_local`) — AI skipped |
| Escalation | Complaints, pregnancy/medical, order IDs, provider errors |
| Human takeover | Takeover in Inbox; lab preserves takeover when appending |
| Knowledge | Only **approved** Knowledge Centre items retrieved |
| Memory | Customer memory before/after shown on each turn |

## Groq free-tier limits (why suites rate-limit quickly)

Configured model: `openai/gpt-oss-20b` via `AI_PROVIDER=groq`.
Optional free-tier backup: `AI_FALLBACK_PROVIDER=gemini` + `GEMINI_API_KEY` (see `docs/GEMINI_SETUP.md`).

End-to-end customer journey (implemented / simulated / pending): [WORKFLOW.md](./WORKFLOW.md) and in-app **Workflow**.

Published Free Plan ceilings for that model (org-wide): **10 RPM · 100 RPD · 8K TPM · 200K TPD**.

Local safety cap (`AI_MAX_REQUESTS_PER_MINUTE`) is set to **8** (under Groq’s 10 RPM). Hitting provider RPD/RPM/TPM returns 429 → outcome `rate_limited` with a holding message — **answers are never invented**.

The lab shows quota state (`GET /api/simulation/ai-status`) and separates:

- `ai_reply` — real Groq reply
- `escalated` — policy/safety escalate (not quota)
- `rate_limited` — quota blocked

Use **Retry last AI turn** / `POST /api/simulation/retry` when the timer clears.

## API

- `GET /api/simulation/scenarios`
- `GET /api/simulation/brands`
- `GET /api/simulation/ai-status` — model + quota snapshot
- `POST /api/simulation/prepare-derien` `{ reseed, approve_pending_knowledge }`
- `POST /api/simulation/inject` — custom message (+ optional `run_ai`)
- `POST /api/simulation/retry` — re-run AI on an existing conversation (blocked while rate-limited)
- `POST /api/simulation/run-suite` — all presets

Every response includes `simulated: true`, `meta_called: false`, and delivery labels that say Meta was not contacted.
