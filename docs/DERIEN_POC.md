# De Rien Skincare — single-brand POC

Primary test brand for A-clan Social AI before Meta connect.

- Website: https://derien.pk/
- Instagram: https://www.instagram.com/derien.pk/
- Slug: `de-rien-skincare` (`is_demo=false`, `settings.poc_simulated=true`)

## Knowledge (dynamic, approval-gated)

Website content is **not** hardcoded in `derien_seed.py`. On seed:

1. Registers **website** Knowledge Centre source (`https://derien.pk/`, active, daily refresh).
2. Registers **Instagram** source (`@derien.pk`, status `awaiting_meta`) — no fake Instagram scrape.
3. Discovers policy + product pages from the public storefront (sitemap / known policy paths).
4. Extracts page text (Shopify product `.js` JSON when available) into `knowledge_items`.
5. Leaves extracted items **unapproved** until a human approves them in Knowledge Centre.
6. Seeds only a manual **Safety & medical boundaries** item as approved.

Daily ARQ cron + **Run daily refresh now** / per-source **Sync** re-extract URLs. Changed content moves to `proposed` / `unapproved` and is removed from the AI retrieval set until re-approved.

Groq (and the demo adapter) retrieve **approved** knowledge only, ranked per conversation.

Personality: **De Rien Care Guide** — editable under Brands → De Rien → Personality.

Dummy Instagram/Facebook accounts are present **without Meta tokens**. Outbound AI/human replies are stored as `poc_local` (never claimed as Meta delivery).

## Needs brand confirmation (do not invent)

1. **Return window conflict:** homepage “3 days”, shipping policy “1 day”, refund policy “30 days” + beauty/personal-care exclusion language.
2. Empty About page — no approved brand story.
3. Incomplete INCI/usage on some products (haircare, some creams).
4. Retinol strength % not published on scraped product page.
5. COD / city coverage details beyond free-shipping threshold.
6. Preferred public support inbox: `info@derien.pk` vs `deriensocialmedia@gmail.com`.

## Seed / reseed

```bash
# Automatic on boot when SEED_DERIEN_POC=true
# Or in Settings UI: De Rien Skincare POC → Seed / Reseed
curl -b cookies -X POST http://127.0.0.1:8000/api/settings/derien-poc/reseed
```

After seed, open Knowledge Centre → approve extracted items (or filter Unapproved → Approve).

## Demo flow

1. Ensure `AI_PROVIDER=groq` + `AI_API_KEY` in `.env`.
2. Seed/reseed De Rien; approve website knowledge in Knowledge Centre.
3. Open Inbox → filter De Rien Skincare.
4. Select a simulated DM → **Run AI now**.
5. Confirm delivery label: **POC — Meta not connected**.
6. Test Human takeover / Resume automation.
7. Sync website source or run daily refresh — changed pages appear as proposed until approved.
