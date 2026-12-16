# Grok Bot as A-clan ops assistant (prepared)

Grok Bot is **not** the customer DM/comment reply engine. Customer replies stay on **Groq → Gemini** inside A-clan automation.

This document describes the **prepared** ops API that a Grok Bot (MCP plugin or routine webhook) can call.

## Auth

In gitignored `.env`:

```env
OPS_API_TOKEN=generate-a-long-random-string
```

Call with:

```http
Authorization: Bearer <OPS_API_TOKEN>
```

or an admin session cookie (same as the dashboard).

## Read tools (safe)

| Endpoint | Purpose |
| --- | --- |
| `GET /api/ops/capabilities` | Machine-readable contract |
| `GET /api/ops/overview` | Brands + open escalations / unanswered / pending knowledge |
| `GET /api/ops/escalations` | Open escalations |
| `GET /api/ops/unanswered` | Unanswered conversations |
| `GET /api/ops/pending-knowledge` | Unapproved / proposed knowledge |
| `GET /api/ops/daily-report` | Last-24h counts + quality flags |
| `GET /api/system/health` | DB / Redis / AI / Meta-prep status (no secrets) |

## Human-gated writes

| Endpoint | Gate |
| --- | --- |
| `POST /api/ops/approve-knowledge` | Body must include `"confirm": true` |

Grok Bot must **not** send customer Instagram/Facebook replies. Use A-clan inbox / Simulation Lab for that.

## What you still must do outside the repo

1. Create/own a Grok Bot with access to call HTTPS tools (MCP remote plugin or routine + HTTP).  
2. Set `OPS_API_TOKEN` and point the Bot at your A-clan base URL.  
3. Keep consequential actions on Ask/confirm.  

`integration_status` remains **`prepared`** until a live Bot credential is configured and a smoke call succeeds.

## Related

- Plan: project store `internal/grok-bot-integration-plan.md`  
- Customer journey: [WORKFLOW.md](./WORKFLOW.md)
