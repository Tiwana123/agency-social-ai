# A-clan Social AI — end-to-end customer journey

Plain-language map of how a customer message moves through the system **as implemented today**.

## Status legend

| Label | Meaning |
| --- | --- |
| **Implemented** | Built and running in the app today |
| **Simulated** | Full logic runs locally (Simulation Lab / demo / De Rien POC) — Meta is **not** called |
| **Pending** | Code path exists, but live Instagram/Facebook delivery needs a connected Meta app + Page/IG |

---

## Big picture (non-technical)

```mermaid
flowchart TD
  A["Customer sends Instagram or Facebook<br/>DM or public comment"] --> B["Message arrives in A-clan"]
  B --> C["Which brand is this?<br/>Brand isolation"]
  C --> D{"Is this a public comment?"}
  D -->|Yes| E["Comment moderation<br/>hide spam or escalate"]
  D -->|No| F["Save to brand inbox"]
  E --> F
  F --> G{"Keyword comment → DM?"}
  G -->|Match| H["Open / continue a private DM thread"]
  G -->|No match| I["Stay on this conversation"]
  H --> J["Safety & automation checks"]
  I --> J
  J --> K{"Human takeover or AI paused?"}
  K -->|Yes| L["Human handles in Unified Inbox<br/>AI does not reply"]
  K -->|No| M["Load approved knowledge only<br/>+ brand personality + customer memory"]
  M --> N["AI drafts a reply<br/>Groq first, Gemini backup"]
  N --> O{"Safe and confident?"}
  O -->|Yes| P["Send or store the AI reply"]
  O -->|No| Q["Holding message + escalate to human"]
  P --> R["Log activity · update memory"]
  Q --> R
  L --> R

  classDef impl fill:#1e3a2f,stroke:#8fb85a,color:#f3eee4
  classDef sim fill:#3a3420,stroke:#f0c674,color:#f3eee4
  classDef pend fill:#2a3038,stroke:#7ec8e3,color:#f3eee4
  class A,B,C,D,E,F,G,H,I,J,K,L,M,N,O,P,Q,R impl
```

---

## Detailed path (what happens at each step)

### 1. Message comes in

| Path | Status | What happens |
| --- | --- | --- |
| Meta webhook (real IG/FB) | **Pending** live traffic | Webhook code identifies the Page → brand, saves the message, queues AI. Needs Meta App + connected accounts. |
| Simulation Lab | **Simulated** | Staff inject a test DM/comment. Same AI path; Meta never called. |
| Demo / De Rien POC brands | **Simulated** delivery | Conversations and AI run for real; outbound is stored locally (`demo_local` / `poc_local`). |

### 2. Brand identification (**Implemented**)

Every message is tied to one brand. Knowledge, personality, memory, and automation settings are loaded **only for that brand** — never mixed across brands.

### 3. Comment moderation (**Implemented** logic · **Simulated** hide on demo/POC)

For public comments (when moderation is on):

1. Fast spam-keyword check  
2. If unclear → AI moderation (same Groq / Gemini setup)  
3. Actions: **allow**, **hide** (never delete), or **escalate**

On demo/POC brands, “hide” is recorded locally. On a connected Meta brand, hide uses the Graph API (**Pending** until Meta is connected).

### 4. Keyword comment → DM (**Implemented** in Simulation Lab · logged in automation)

If a public comment contains a configured keyword (e.g. “price”, “order”):

- A private DM thread is opened or continued  
- AI answers in the DM (not as a noisy public comment when this flow matches)

### 5. Automation gates (**Implemented**)

AI is skipped when any of these are true:

- Human takeover on that conversation  
- Automation paused on that conversation  
- Brand paused / brand automation off  
- Global automation off or emergency shutdown  
- DMs or comments disabled in brand automation settings  
- Short “grouping window” wait (several messages bunched before one reply)

Staff can **take over** and later **resume** AI from the Unified Inbox. Brands can be paused/resumed from Brands.

### 6. Knowledge + personality + memory (**Implemented**)

Before AI writes anything:

- Only **approved** Knowledge Centre items for that brand  
- Brand AI personality / tone rules  
- Short customer memory for that person on that brand  

Unapproved website extracts are never used in replies.

### 7. AI processing (**Implemented**)

1. **Groq** (primary free-tier model) drafts a structured reply  
2. If Groq is rate-limited or unavailable → **Gemini** once (free-tier backup)  
3. Intentional escalations (complaints, medical, etc.) are **not** re-tried on the backup  
4. Customer messages are never deleted; at most one outbound is stored per turn  

### 8. Reply or escalate (**Implemented**)

| Outcome | What the customer / staff see |
| --- | --- |
| Confident AI reply | Message stored; delivery intent = private DM or public/private comment reply |
| Uncertain / unsafe / rate-limited / error | Holding message + open escalation + email notify (if SMTP set) |
| Human takeover | No AI reply; thread waits in inbox |

### 9. Delivery (**Simulated** today for demo/POC · **Pending** live Meta)

| Brand type | Delivery status |
| --- | --- |
| Demo brand | Local only — Meta not called |
| De Rien POC (`poc_simulated`) | Local only until Meta connect |
| Real brand + Meta connected | Graph API send / private reply / public comment reply / hide (**Pending** setup) |

### 10. Logging (**Implemented**)

Activity Log records AI replies, escalations, moderation, simulation runs, takeovers. Customer memory updates after successful AI replies.

---

## Side paths

```mermaid
flowchart LR
  subgraph moderation [Comment moderation]
    C1[Public comment] --> C2{Spam keyword?}
    C2 -->|Yes| C3[Hide locally or via Meta]
    C2 -->|No| C4[AI moderate]
    C4 --> C5[Allow / Hide / Escalate]
  end

  subgraph control [Human control]
    H1[Staff opens conversation] --> H2[Enable human takeover]
    H2 --> H3[AI skipped]
    H3 --> H4[Staff replies manually]
    H4 --> H5[Turn takeover off to resume AI]
  end

  subgraph kill [Agency kill switches]
    K1[Brand automation off] --> K4[No AI]
    K2[Brand paused] --> K4
    K3[Global off / emergency] --> K4
  end
```

---

## What to show stakeholders

1. Open **Workflow** in the app nav (same content, visual).  
2. Use **Simulation Lab** to walk a De Rien DM end-to-end without Meta.  
3. Connect Meta (Settings → Meta setup) when ready for live delivery — the reply brain does not need to be rebuilt.

Related: [Simulation Lab](./SIMULATION_LAB.md) · [De Rien POC](./DERIEN_POC.md) · [Groq setup](./GROQ_SETUP.md) · [Gemini backup](./GEMINI_SETUP.md)
