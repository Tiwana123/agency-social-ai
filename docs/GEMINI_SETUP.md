# Gemini free-tier backup (secure)

Google Gemini is an optional **backup** AI provider. Groq stays the primary provider unless you set `AI_PROVIDER=gemini`.

This integration uses Gemini’s **free tier** via the OpenAI-compatible endpoint. It does **not** enable paid billing, add a payment method, or auto-upgrade plans.

## Where to put your API key (do not paste it into chat)

1. Create a free API key at [Google AI Studio](https://aistudio.google.com/apikey).

2. On the machine that runs the backend, open the **gitignored** file at the **repo root**:

   ```text
   /path/to/agency-social-ai/.env
   ```

3. Keep your existing Groq lines, and add:

   ```env
   AI_PROVIDER=groq
   AI_API_KEY=your_existing_groq_key
   AI_MODEL=openai/gpt-oss-20b

   AI_FALLBACK_PROVIDER=gemini
   GEMINI_API_KEY=your_gemini_api_key_here
   GEMINI_MODEL=gemini-3.5-flash-lite
   ```

4. Save the file. **Never commit `.env`.** Never put the key in the frontend or GitHub.

5. Restart the API (and worker if running) so settings reload.

## Provider selection

| Goal | Config |
| --- | --- |
| Groq primary, Gemini backup on rate-limit/outage | `AI_PROVIDER=groq` + `AI_FALLBACK_PROVIDER=gemini` + both keys |
| Gemini only | `AI_PROVIDER=gemini` + `GEMINI_API_KEY` (set `AI_FALLBACK_PROVIDER=none`) |
| No live AI | `AI_PROVIDER=demo` |

## What stays unchanged

Brand isolation, approved-knowledge retrieval, brand personalities, customer memory, and escalation rules are unchanged. Failover only swaps the model HTTP call **once** inside the adapter before any outbound message is stored — so customer messages are not lost or duplicated.

## Free-tier notes

- Default backup model: `gemini-3.5-flash-lite` (free-tier eligible for new AI Studio keys; override with `GEMINI_MODEL` if Google renames models).
- Local RPM cap (`AI_MAX_REQUESTS_PER_MINUTE`) still applies per provider.
- If both providers are rate-limited or misconfigured, automation escalates with a holding message and does not invent answers.

## Live tests (after key is in `.env`)

```bash
cd backend
source .venv/bin/activate
set -a && source ../.env && set +a
pytest tests/test_gemini_live.py -v
pytest tests/test_gemini_failover.py -v
```
