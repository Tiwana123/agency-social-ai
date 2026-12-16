# Meta integration preparation (not live)

A-clan already implements the Meta connect path. **Live messaging is not claimed** until an authorized Meta Developer App is connected and tested.

## Already in code

| Piece | Location |
| --- | --- |
| OAuth start/callback | `backend/app/api/routes/meta.py`, `services/meta_oauth.py` |
| Webhook verify + signature | `meta.py` + `verify_meta_signature` |
| Inbound upsert + enqueue | `services/webhooks.py` (idempotent on `external_id`) |
| Outbound send / hide | `services/meta_send.py` |
| Encrypted token storage | Fernet via `TOKEN_ENCRYPTION_KEY` |
| Simulated delivery | `demo_local` / `poc_local` when demo or `poc_simulated` |

## Env (gitignored `.env`)

```env
META_APP_ID=
META_APP_SECRET=
META_REDIRECT_URI=https://your-host/api/meta/oauth/callback
META_WEBHOOK_VERIFY_TOKEN=long-random
META_API_VERSION=v21.0
```

## When you have an authorized app

1. Fill env vars; restart API + worker.  
2. Developers console: OAuth redirect + webhook URL `{APP_BASE_URL}/api/meta/webhook`.  
3. App Review / Advanced Access for messaging + comments scopes.  
4. Per brand: Social Accounts → Connect Meta.  
5. Clear `poc_simulated` only after a real send test succeeds.  
6. Keep Simulation Lab for safe regression tests.

## Explicitly not done here

- Creating the Meta Developer App (blocked without authorized access).  
- Live end-to-end Meta traffic tests.  
- Paid hosting.
