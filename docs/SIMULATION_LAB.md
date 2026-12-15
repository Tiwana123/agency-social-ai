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

## API

- `GET /api/simulation/scenarios`
- `GET /api/simulation/brands`
- `POST /api/simulation/prepare-derien` `{ reseed, approve_pending_knowledge }`
- `POST /api/simulation/inject` — custom message (+ optional `run_ai`)
- `POST /api/simulation/run-suite` — all presets

Every response includes `simulated: true`, `meta_called: false`, and delivery labels that say Meta was not contacted.
