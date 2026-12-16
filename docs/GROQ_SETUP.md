# Groq free-tier setup (secure)

Live AI uses Groq’s OpenAI-compatible Chat Completions API as the primary provider.
Optional free-tier Gemini backup is documented in [GEMINI_SETUP.md](./GEMINI_SETUP.md) (`AI_FALLBACK_PROVIDER=gemini`). No paid billing or auto-upgrade is enabled.

## Where to put your API key (do not paste it into chat)

1. On the machine that runs the backend, open the **gitignored** file at the **repo root**:

   ```text
   /path/to/agency-social-ai/.env
   ```

2. Set these lines (keep the key only in this file):

   ```env
   AI_PROVIDER=groq
   AI_API_KEY=your_groq_api_key_here
   AI_MODEL=openai/gpt-oss-20b
   AI_TIMEOUT_SECONDS=45
   AI_MAX_REQUESTS_PER_MINUTE=25
   ```

3. Save the file. **Never commit `.env`.** It is listed in `.gitignore`.

4. Restart the API and worker so settings reload:

   ```bash
   # stop existing uvicorn + arq, then:
   cd backend
   source .venv/bin/activate
   uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
   # other terminal:
   arq app.workers.settings.WorkerSettings
   ```

5. Confirm in the app: **Settings → Connection status → AI** shows `groq` and “live provider (key configured)”.

Default free chat model: `openai/gpt-oss-20b`. If Groq returns `model_not_found`, list models with your key (`GET https://api.groq.com/openai/v1/models`) and set `AI_MODEL` to an available chat model.

## What happens without a key

- `AI_PROVIDER=demo` → local heuristic adapter (no network).
- `AI_PROVIDER=groq` without `AI_API_KEY` → automation **escalates** (does not invent replies).

## Free-tier protection

- Local RPM cap (`AI_MAX_REQUESTS_PER_MINUTE`).
- HTTP 429 / timeouts → escalate + keep messages for humans.
- Demo brands never call Meta; delivery is labeled “demo — Meta not called”.

## Live tests (after key is in `.env`)

```bash
cd backend
source .venv/bin/activate
set -a && source ../.env && set +a
pytest tests/test_groq_live.py -v
```
