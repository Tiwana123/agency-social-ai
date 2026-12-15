# De Rien Skincare — single-brand POC

Primary test brand for A-clan Social AI before Meta connect.

- Website: https://derien.pk/
- Instagram: https://www.instagram.com/derien.pk/
- Slug: `de-rien-skincare` (`is_demo=false`, `settings.poc_simulated=true`)

## What was imported

Approved Knowledge Centre items from the public Shopify storefront:

- Product catalogue (prices in PKR + URLs + published details)
- Bundles where listed
- Shipping policy (free shipping over Rs. 5000; 2–4 day note; tracking email)
- Homepage banners
- Refund/return policy text
- Safety boundaries (no medical advice)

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

## Demo flow

1. Ensure `AI_PROVIDER=groq` + `AI_API_KEY` in `.env`.
2. Open Inbox → filter De Rien Skincare.
3. Select a simulated DM → **Run AI now**.
4. Confirm delivery label: **POC — Meta not connected**.
5. Test Human takeover / Resume automation.
6. Edit knowledge or personality in the brand screens — no code deploy required for content updates.
