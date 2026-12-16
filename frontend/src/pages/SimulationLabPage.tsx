import { FormEvent, useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";

interface SimBrand {
  id: string;
  name: string;
  slug: string;
  is_demo: boolean;
  poc_simulated: boolean;
}

interface Scenario {
  id: string;
  label: string;
  channel: string;
  customer_name?: string;
  customer_username?: string | null;
  body: string;
  expect: string;
  prior_messages?: string[];
}

interface KnowledgeUsed {
  id: string;
  title: string;
  knowledge_type: string;
  excerpt: string;
  source_url?: string | null;
  conflict_flag?: boolean;
}

interface PriceEvidence {
  checked?: boolean;
  knowledge_included_product?: boolean;
  price_found_in_approved_knowledge?: boolean;
  price_stated_in_reply?: boolean;
  grounded?: boolean;
}

interface TurnResult {
  simulated?: boolean;
  meta_called?: boolean;
  delivery_warning?: string;
  brand?: { id: string; name: string; slug: string };
  approved_knowledge_count?: number;
  inbound?: { body: string; channel: string; hidden?: boolean };
  moderation?: { hidden?: boolean; classification?: string | null; meta?: Record<string, unknown> } | null;
  comment_to_dm?: {
    matched?: boolean;
    matched_keywords?: string[];
    dm_conversation_id?: string;
    note?: string;
  } | null;
  conversation_id?: string;
  processed_conversation_id?: string;
  decision_summary?: string;
  memory_before?: string | null;
  memory_after?: string | null;
  retried?: boolean;
  retry_after_seconds?: number;
  rate_limit_kind?: string | null;
  rate_limit_detail?: string | null;
  ai?: {
    status?: string;
    outcome_kind?: string;
    classification?: string;
    confidence?: number;
    reason?: string;
    provider?: string;
    model?: string;
    delivery_intent?: string;
    delivery_status?: string;
    delivery_label?: string;
    generated_response?: string | null;
    reply?: string | null;
    holding_message?: string | null;
    knowledge_used?: KnowledgeUsed[];
    knowledge_price_evidence?: PriceEvidence;
  };
  // retry endpoint returns fields at top level too
  status?: string;
  outcome_kind?: string;
  classification?: string;
  reason?: string;
  provider?: string;
  model?: string;
  delivery_intent?: string;
  delivery_status?: string;
  delivery_label?: string;
  generated_response?: string | null;
  reply?: string | null;
  holding_message?: string | null;
  knowledge_used?: KnowledgeUsed[];
  knowledge_price_evidence?: PriceEvidence;
  messages?: {
    id: string;
    direction: string;
    sender: string;
    body: string;
    classification?: string | null;
    hidden?: boolean;
  }[];
}

interface SuiteResult {
  total: number;
  passed: number;
  failed: number;
  rate_limited_count?: number;
  results: {
    scenario_id: string;
    label: string;
    expect: string;
    ok: boolean;
    rate_limited?: boolean;
    ai_status?: string;
    error?: string;
    result?: TurnResult;
  }[];
}

interface AiStatus {
  provider: string;
  model: string;
  key_configured: boolean;
  using_demo_adapter: boolean;
  fallback_provider?: string;
  fallback_configured?: boolean;
  gemini_model?: string;
  gemini_key_configured?: boolean;
  gemini_rate_limited?: boolean;
  live_provider_available?: boolean;
  live_via?: string | null;
  local_max_requests_per_minute: number;
  requests_last_minute: number;
  requests_today_local_counter: number;
  rate_limited: boolean;
  primary_rate_limited?: boolean;
  retry_after_seconds: number;
  rate_limit_kind: string | null;
  rate_limit_detail: string | null;
  published_free_tier: {
    model: string;
    rpm: number;
    rpd: number;
    tpm: number;
    tpd: number;
    note: string;
  };
  why_limits_hit_quickly: string[];
}

const CHANNELS = [
  { value: "ig_dm", label: "Instagram DM" },
  { value: "fb_messenger", label: "Facebook Messenger" },
  { value: "ig_comment", label: "Instagram comment" },
  { value: "fb_comment", label: "Facebook comment" },
];

function intentLabel(intent?: string) {
  switch (intent) {
    case "private_dm":
      return "Private DM (simulated)";
    case "public_comment":
      return "Public comment reply (simulated)";
    case "escalate_holding":
      return "Escalate + holding message (simulated)";
    case "none":
      return "No outbound reply";
    default:
      return intent || "—";
  }
}

function outcomeKind(turn: TurnResult | null | undefined): string {
  if (!turn) return "unknown";
  return (
    turn.ai?.outcome_kind ||
    turn.outcome_kind ||
    (turn.ai?.classification === "rate_limited" || turn.classification === "rate_limited"
      ? "rate_limited"
      : turn.ai?.status || turn.status || "unknown")
  );
}

function outcomeBadgeClass(kind: string): string {
  if (kind === "ai_reply") return "approved";
  if (kind === "rate_limited") return "danger";
  if (kind === "escalated") return "escalated";
  if (kind === "moderation_skip") return "skipped_moderation";
  return "";
}

function outcomeTitle(kind: string): string {
  switch (kind) {
    case "ai_reply":
      return "AI reply succeeded";
    case "rate_limited":
      return "Rate-limited — no AI reply (holding / blocked)";
    case "escalated":
      return "Escalated (policy / safety — not a rate limit)";
    case "moderation_skip":
      return "Moderation skipped AI";
    case "human_takeover":
      return "Human takeover — AI skipped";
    default:
      return kind;
  }
}

function pickAi(turn: TurnResult) {
  // Normalize retry top-level fields into the same shape as inject turns
  if (turn.ai) return turn.ai;
  return {
    status: turn.status,
    outcome_kind: turn.outcome_kind,
    classification: turn.classification,
    reason: turn.reason,
    provider: turn.provider,
    model: turn.model,
    delivery_intent: turn.delivery_intent,
    delivery_status: turn.delivery_status,
    delivery_label: turn.delivery_label,
    generated_response: turn.generated_response,
    reply: turn.reply,
    holding_message: turn.holding_message,
    knowledge_used: turn.knowledge_used,
    knowledge_price_evidence: turn.knowledge_price_evidence,
  };
}

export function SimulationLabPage() {
  const [brands, setBrands] = useState<SimBrand[]>([]);
  const [brandId, setBrandId] = useState("");
  const [scenarios, setScenarios] = useState<Scenario[]>([]);
  const [aiStatus, setAiStatus] = useState<AiStatus | null>(null);
  const [channel, setChannel] = useState("ig_dm");
  const [customerName, setCustomerName] = useState("Lab Tester");
  const [customerUsername, setCustomerUsername] = useState("lab.tester");
  const [body, setBody] = useState("Hi! What's the price of your Hyaluronic Acid Serum?");
  const [busy, setBusy] = useState(false);
  const [prepareNote, setPrepareNote] = useState("");
  const [error, setError] = useState("");
  const [lastTurn, setLastTurn] = useState<TurnResult | null>(null);
  const [suite, setSuite] = useState<SuiteResult | null>(null);

  const selectedBrand = useMemo(
    () => brands.find((b) => b.id === brandId) || null,
    [brands, brandId],
  );

  const refreshAiStatus = useCallback(async () => {
    const status = await api<AiStatus>("/api/simulation/ai-status");
    setAiStatus(status);
  }, []);

  async function load() {
    const [b, s] = await Promise.all([
      api<{ items: SimBrand[] }>("/api/simulation/brands"),
      api<{ scenarios: Scenario[] }>("/api/simulation/scenarios"),
    ]);
    setBrands(b.items);
    setScenarios(s.scenarios);
    await refreshAiStatus();
    if (!brandId) {
      const derien = b.items.find((x) => x.slug === "de-rien-skincare") || b.items[0];
      if (derien) setBrandId(derien.id);
    }
  }

  useEffect(() => {
    void load().catch((err) => setError(err instanceof Error ? err.message : "Failed to load"));
  }, []);

  useEffect(() => {
    if (!aiStatus?.rate_limited || !aiStatus.retry_after_seconds) return;
    const t = window.setTimeout(() => {
      void refreshAiStatus();
    }, Math.min(aiStatus.retry_after_seconds, 30) * 1000);
    return () => window.clearTimeout(t);
  }, [aiStatus?.rate_limited, aiStatus?.retry_after_seconds, refreshAiStatus]);

  async function prepareDerien(reseed: boolean) {
    setBusy(true);
    setError("");
    try {
      const result = await api<{
        brand_id: string;
        knowledge_approved: number;
        newly_approved: number;
        note: string;
      }>("/api/simulation/prepare-derien", {
        method: "POST",
        body: JSON.stringify({ reseed, approve_pending_knowledge: true }),
      });
      setPrepareNote(
        `${result.note} Approved knowledge: ${result.knowledge_approved} (newly approved ${result.newly_approved}).`,
      );
      await load();
      setBrandId(result.brand_id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Prepare failed");
    } finally {
      setBusy(false);
    }
  }

  async function runTurn(payload?: Partial<{
    channel: string;
    body: string;
    customer_name: string;
    customer_username: string | null;
    prior_messages: string[];
  }>) {
    if (!brandId) return;
    setBusy(true);
    setError("");
    setSuite(null);
    try {
      const result = await api<TurnResult>("/api/simulation/inject", {
        method: "POST",
        body: JSON.stringify({
          brand_id: brandId,
          channel: payload?.channel || channel,
          body: payload?.body || body,
          customer_name: payload?.customer_name ?? customerName,
          customer_username: payload?.customer_username ?? customerUsername,
          prior_messages: payload?.prior_messages || [],
          run_ai: true,
        }),
      });
      setLastTurn(result);
      await refreshAiStatus();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Run failed");
    } finally {
      setBusy(false);
    }
  }

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    await runTurn();
  }

  async function runScenario(s: Scenario) {
    setChannel(s.channel);
    setBody(s.body);
    if (s.customer_name) setCustomerName(s.customer_name);
    setCustomerUsername(s.customer_username || "");
    await runTurn({
      channel: s.channel,
      body: s.body,
      customer_name: s.customer_name,
      customer_username: s.customer_username,
      prior_messages: s.prior_messages,
    });
  }

  async function runAll() {
    if (!brandId) return;
    setBusy(true);
    setError("");
    setLastTurn(null);
    try {
      const result = await api<SuiteResult>("/api/simulation/run-suite", {
        method: "POST",
        body: JSON.stringify({ brand_id: brandId }),
      });
      setSuite(result);
      await refreshAiStatus();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Suite failed");
    } finally {
      setBusy(false);
    }
  }

  async function retryLast() {
    const convId = lastTurn?.processed_conversation_id || lastTurn?.conversation_id;
    if (!convId) return;
    setBusy(true);
    setError("");
    try {
      const result = await api<TurnResult>("/api/simulation/retry", {
        method: "POST",
        body: JSON.stringify({ conversation_id: convId, force: true }),
      });
      // Keep inbound context from previous turn when retry returns AI-only payload
      setLastTurn({
        ...lastTurn,
        ...result,
        inbound: lastTurn?.inbound,
        comment_to_dm: lastTurn?.comment_to_dm,
        moderation: lastTurn?.moderation,
        brand: lastTurn?.brand,
        approved_knowledge_count: lastTurn?.approved_knowledge_count,
        ai: pickAi(result),
        decision_summary: result.decision_summary || lastTurn?.decision_summary,
      });
      await refreshAiStatus();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Retry failed");
    } finally {
      setBusy(false);
    }
  }

  const ai = lastTurn ? pickAi(lastTurn) : null;
  const kind = outcomeKind(lastTurn);
  const priceEvidence = ai?.knowledge_price_evidence;
  const retryConvId = lastTurn?.processed_conversation_id || lastTurn?.conversation_id;
  const canRetry = Boolean(retryConvId);

  const suiteAiReplies =
    suite?.results.filter((r) => outcomeKind(r.result) === "ai_reply").length ?? 0;
  const suiteRateLimited =
    suite?.rate_limited_count ??
    (suite?.results.filter((r) => r.rate_limited || outcomeKind(r.result) === "rate_limited").length ??
      0);
  const suiteEscalated =
    suite?.results.filter((r) => outcomeKind(r.result) === "escalated").length ?? 0;

  return (
    <div>
      <div className="panel">
        <h1 style={{ fontFamily: "var(--font-display)", marginTop: 0 }}>Simulation Lab</h1>
        <p>
          Inject simulated Instagram/Facebook DMs and comments for POC/demo brands, run real Groq,
          and inspect decisions. <strong>Meta is never called.</strong> Delivery is always local
          (`poc_local` / `demo_local`). Rate limits are never bypassed — unavailable quota escalates
          or blocks retry instead of inventing answers.
        </p>
        <div className="row-actions" style={{ flexWrap: "wrap", gap: "0.5rem" }}>
          <button className="btn" type="button" disabled={busy} onClick={() => void prepareDerien(false)}>
            Prepare De Rien (approve knowledge)
          </button>
          <button
            className="btn secondary"
            type="button"
            disabled={busy}
            onClick={() => void prepareDerien(true)}
          >
            Reseed De Rien + approve
          </button>
          <button className="btn secondary" type="button" disabled={busy || !brandId} onClick={() => void runAll()}>
            Run full scenario suite
          </button>
          <button className="btn secondary" type="button" disabled={busy} onClick={() => void refreshAiStatus()}>
            Refresh AI quota
          </button>
        </div>
        {prepareNote ? (
          <p className="meta" style={{ color: "var(--text-muted)", marginTop: "0.75rem" }}>
            {prepareNote}
          </p>
        ) : null}
        {error ? <p style={{ color: "var(--danger)" }}>{error}</p> : null}
      </div>

      <div className="panel">
        <h2>AI model &amp; quota</h2>
        {aiStatus ? (
          <>
            <table className="table">
              <tbody>
                <tr>
                  <td>Provider / model</td>
                  <td>
                    <code>{aiStatus.provider}</code> · <code>{aiStatus.model}</code>
                    {aiStatus.using_demo_adapter ? " (demo adapter — no live LLM)" : ""}
                  </td>
                </tr>
                <tr>
                  <td>Gemini fallback</td>
                  <td>
                    {aiStatus.fallback_provider === "gemini" ? (
                      <>
                        <code>{aiStatus.gemini_model || "gemini"}</code>
                        {aiStatus.fallback_configured
                          ? " — key configured (used when Groq is rate-limited)"
                          : " — add GEMINI_API_KEY in backend .env (free tier)"}
                        {aiStatus.gemini_rate_limited ? " · Gemini also rate limited" : ""}
                      </>
                    ) : (
                      "disabled (AI_FALLBACK_PROVIDER=none)"
                    )}
                  </td>
                </tr>
                <tr>
                  <td>Local safety cap</td>
                  <td>
                    {aiStatus.requests_last_minute}/{aiStatus.local_max_requests_per_minute} req/min
                    (kept under Groq free-tier ~{aiStatus.published_free_tier.rpm} RPM)
                  </td>
                </tr>
                <tr>
                  <td>Published free tier</td>
                  <td>
                    {aiStatus.published_free_tier.rpm} RPM · {aiStatus.published_free_tier.rpd} RPD ·{" "}
                    {aiStatus.published_free_tier.tpm.toLocaleString()} TPM ·{" "}
                    {aiStatus.published_free_tier.tpd.toLocaleString()} TPD
                  </td>
                </tr>
                <tr>
                  <td>Quota state</td>
                  <td>
                    {aiStatus.rate_limited ? (
                      <>
                        <span className="badge danger">rate limited</span>{" "}
                        {aiStatus.rate_limit_kind ? <code>{aiStatus.rate_limit_kind}</code> : null}
                        {aiStatus.retry_after_seconds
                          ? ` · retry in ~${aiStatus.retry_after_seconds}s`
                          : ""}
                        <div className="meta" style={{ color: "var(--text-muted)" }}>
                          {aiStatus.rate_limit_detail}
                        </div>
                      </>
                    ) : (
                      <span className="badge approved">available</span>
                    )}
                  </td>
                </tr>
              </tbody>
            </table>
            <details>
              <summary>Why limits hit quickly</summary>
              <ul style={{ color: "var(--text-muted)", lineHeight: 1.6 }}>
                {aiStatus.why_limits_hit_quickly.map((line) => (
                  <li key={line}>{line}</li>
                ))}
              </ul>
            </details>
          </>
        ) : (
          <p style={{ color: "var(--text-muted)" }}>Loading AI status…</p>
        )}
      </div>

      <div className="panel">
        <h2>Custom test message</h2>
        <form onSubmit={(e) => void onSubmit(e)}>
          <div className="field">
            <label htmlFor="brand">Brand</label>
            <select id="brand" value={brandId} onChange={(e) => setBrandId(e.target.value)} required>
              <option value="">Select brand…</option>
              {brands.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.name} {b.poc_simulated ? "(POC simulated)" : "(demo)"}
                </option>
              ))}
            </select>
          </div>
          <div className="field">
            <label htmlFor="channel">Channel</label>
            <select id="channel" value={channel} onChange={(e) => setChannel(e.target.value)}>
              {CHANNELS.map((c) => (
                <option key={c.value} value={c.value}>
                  {c.label}
                </option>
              ))}
            </select>
          </div>
          <div className="field">
            <label htmlFor="cname">Customer name</label>
            <input id="cname" value={customerName} onChange={(e) => setCustomerName(e.target.value)} />
          </div>
          <div className="field">
            <label htmlFor="cuser">Username</label>
            <input
              id="cuser"
              value={customerUsername}
              onChange={(e) => setCustomerUsername(e.target.value)}
            />
          </div>
          <div className="field">
            <label htmlFor="body">Incoming message</label>
            <textarea
              id="body"
              value={body}
              onChange={(e) => setBody(e.target.value)}
              required
              rows={4}
            />
          </div>
          <div className="row-actions">
            <button className="btn" type="submit" disabled={busy || !brandId || aiStatus?.rate_limited}>
              {busy ? "Running…" : "Inject + run AI"}
            </button>
            <button
              className="btn secondary"
              type="button"
              disabled={busy || !canRetry}
              onClick={() => void retryLast()}
              title="Re-run AI on the last conversation when quota is available"
            >
              Retry last AI turn
            </button>
          </div>
          {aiStatus?.rate_limited ? (
            <p style={{ color: "var(--warning)" }}>
              Quota unavailable — inject is disabled until the timer clears. Use{" "}
              <strong>Retry last AI turn</strong> after ~{aiStatus.retry_after_seconds}s (no invented
              answers while blocked).
            </p>
          ) : null}
        </form>
        {selectedBrand ? (
          <p className="meta" style={{ color: "var(--text-muted)" }}>
            Active brand: {selectedBrand.name}. Delivery stays simulated until Meta is connected.
          </p>
        ) : null}
      </div>

      <div className="panel">
        <h2>Preset scenarios</h2>
        <div className="row-actions" style={{ flexWrap: "wrap", gap: "0.5rem" }}>
          {scenarios.map((s) => (
            <button
              key={s.id}
              className="btn secondary"
              type="button"
              disabled={busy || !brandId || !!aiStatus?.rate_limited}
              title={s.expect}
              onClick={() => void runScenario(s)}
            >
              {s.label}
            </button>
          ))}
        </div>
      </div>

      {lastTurn ? (
        <div className="panel">
          <h2>Last run — decision trace</h2>
          <p>
            <span className={`badge ${outcomeBadgeClass(kind)}`}>{outcomeTitle(kind)}</span>{" "}
            <span className="badge danger">SIMULATED</span>{" "}
            <span className="badge">{lastTurn.meta_called ? "Meta called" : "Meta not called"}</span>
            {lastTurn.retried ? <span className="badge proposed">retried</span> : null}
          </p>
          {kind === "ai_reply" ? (
            <p style={{ color: "var(--accent)" }}>
              This is a real Groq-generated reply grounded in approved knowledge (when snippets are
              listed below).
            </p>
          ) : null}
          {kind === "rate_limited" ? (
            <p style={{ color: "var(--warning)" }}>
              This is <strong>not</strong> an AI product answer — quota blocked Groq, so the system
              stored a holding/escalation path only. Use <strong>Retry last AI turn</strong> when
              quota recovers.
            </p>
          ) : null}
          <p style={{ color: "var(--text-muted)" }}>{lastTurn.delivery_warning}</p>
          <p>
            <strong>Decision:</strong> {lastTurn.decision_summary}
          </p>
          <table className="table">
            <tbody>
              <tr>
                <td>Incoming</td>
                <td>
                  <div>{lastTurn.inbound?.body}</div>
                  <div className="meta" style={{ color: "var(--text-muted)" }}>
                    Channel: {lastTurn.inbound?.channel}
                    {lastTurn.inbound?.hidden ? " · hidden by moderation" : ""}
                  </div>
                </td>
              </tr>
              <tr>
                <td>Outcome</td>
                <td>
                  <span className={`badge ${outcomeBadgeClass(kind)}`}>{kind}</span>
                  {ai?.classification ? ` · ${ai.classification}` : ""}
                  {typeof ai?.confidence === "number" ? ` · confidence ${ai.confidence}` : ""}
                  {ai?.provider ? ` · ${ai.provider}${ai.model ? ` / ${ai.model}` : ""}` : ""}
                </td>
              </tr>
              <tr>
                <td>Delivery intent</td>
                <td>
                  <strong>{intentLabel(ai?.delivery_intent)}</strong>
                  <div className="meta" style={{ color: "var(--text-muted)" }}>
                    {ai?.delivery_label || ai?.delivery_status || "—"}
                  </div>
                </td>
              </tr>
              <tr>
                <td>{kind === "ai_reply" ? "AI-generated reply" : "Response / holding text"}</td>
                <td style={{ whiteSpace: "pre-wrap" }}>
                  {ai?.generated_response || ai?.reply || ai?.holding_message || "—"}
                </td>
              </tr>
              <tr>
                <td>Reason</td>
                <td>{ai?.reason || "—"}</td>
              </tr>
              <tr>
                <td>Knowledge used</td>
                <td>
                  {(ai?.knowledge_used || []).length === 0 ? (
                    <span style={{ color: "var(--text-muted)" }}>
                      None retrieved (approved count: {lastTurn.approved_knowledge_count ?? 0})
                    </span>
                  ) : (
                    <ul style={{ margin: 0, paddingLeft: "1.1rem" }}>
                      {(ai?.knowledge_used || []).map((k) => (
                        <li key={k.id} style={{ marginBottom: "0.4rem" }}>
                          <strong>{k.title}</strong>{" "}
                          <span className="badge">{k.knowledge_type}</span>
                          {k.conflict_flag ? <span className="badge danger">conflict</span> : null}
                          <div className="meta" style={{ color: "var(--text-muted)" }}>
                            {k.excerpt}
                            {k.excerpt.length >= 400 ? "…" : ""}
                          </div>
                        </li>
                      ))}
                    </ul>
                  )}
                </td>
              </tr>
              {priceEvidence?.checked ? (
                <tr>
                  <td>Price grounding check</td>
                  <td>
                    {priceEvidence.grounded ? (
                      <span className="badge approved">Price grounded in approved knowledge</span>
                    ) : (
                      <span className="badge danger">Not grounded in this turn</span>
                    )}
                    <div className="meta" style={{ color: "var(--text-muted)" }}>
                      Product in knowledge: {String(priceEvidence.knowledge_included_product)} ·
                      Price in approved knowledge:{" "}
                      {String(priceEvidence.price_found_in_approved_knowledge)} · Price in reply:{" "}
                      {String(priceEvidence.price_stated_in_reply)}
                    </div>
                  </td>
                </tr>
              ) : null}
              <tr>
                <td>Comment → DM</td>
                <td>
                  {lastTurn.comment_to_dm?.matched
                    ? lastTurn.comment_to_dm.note ||
                      `Matched: ${(lastTurn.comment_to_dm.matched_keywords || []).join(", ")}`
                    : lastTurn.comment_to_dm?.note || "Not triggered"}
                </td>
              </tr>
              <tr>
                <td>Moderation</td>
                <td>
                  {lastTurn.moderation
                    ? lastTurn.moderation.hidden
                      ? `Hidden locally (${lastTurn.moderation.classification || "spam"})`
                      : "Allowed"
                    : "n/a (not a comment)"}
                </td>
              </tr>
              <tr>
                <td>Customer memory</td>
                <td>
                  <div className="meta" style={{ color: "var(--text-muted)" }}>
                    Before: {lastTurn.memory_before || "—"}
                  </div>
                  <div className="meta" style={{ color: "var(--text-muted)" }}>
                    After: {lastTurn.memory_after || "—"}
                  </div>
                </td>
              </tr>
            </tbody>
          </table>
          <div className="row-actions">
            {canRetry ? (
              <button className="btn" type="button" disabled={busy} onClick={() => void retryLast()}>
                Retry this conversation’s AI
              </button>
            ) : null}
            {lastTurn.conversation_id ? (
              <Link className="btn secondary" to="/inbox">
                Open Unified Inbox
              </Link>
            ) : null}
          </div>
          {lastTurn.messages && lastTurn.messages.length > 0 ? (
            <>
              <h3 style={{ fontFamily: "var(--font-display)" }}>Thread snapshot</h3>
              <div>
                {lastTurn.messages.map((m) => (
                  <div
                    key={m.id}
                    className={`message-bubble ${m.direction === "outbound" ? "outbound" : ""}`}
                  >
                    <div className="meta" style={{ color: "var(--text-muted)", fontSize: "0.8rem" }}>
                      {m.sender}
                      {m.hidden ? " · hidden" : ""}
                      {m.classification ? ` · ${m.classification}` : ""}
                    </div>
                    <div style={{ whiteSpace: "pre-wrap" }}>{m.body}</div>
                  </div>
                ))}
              </div>
            </>
          ) : null}
        </div>
      ) : null}

      {suite ? (
        <div className="panel">
          <h2>Suite results</h2>
          <p>
            Ran {suite.total} scenarios — transport ok {suite.passed}, failed {suite.failed}.{" "}
            <span className="badge approved">{suiteAiReplies} AI replies</span>{" "}
            <span className="badge escalated">{suiteEscalated} policy escalations</span>{" "}
            <span className="badge danger">{suiteRateLimited} rate-limited</span>
          </p>
          <table className="table">
            <thead>
              <tr>
                <th>Scenario</th>
                <th>Expect</th>
                <th>Outcome</th>
                <th>Intent</th>
                <th>Response / reason</th>
              </tr>
            </thead>
            <tbody>
              {suite.results.map((r) => {
                const k = outcomeKind(r.result);
                return (
                  <tr key={r.scenario_id}>
                    <td>{r.label}</td>
                    <td style={{ color: "var(--text-muted)", fontSize: "0.9rem" }}>{r.expect}</td>
                    <td>
                      {r.ok ? (
                        <span className={`badge ${outcomeBadgeClass(k)}`}>{outcomeTitle(k)}</span>
                      ) : (
                        <span className="badge danger">error</span>
                      )}
                    </td>
                    <td>{intentLabel(r.result?.ai?.delivery_intent)}</td>
                    <td style={{ whiteSpace: "pre-wrap", fontSize: "0.9rem" }}>
                      {r.error ||
                        (k === "ai_reply"
                          ? r.result?.ai?.generated_response || r.result?.ai?.reply
                          : r.result?.ai?.reason || r.result?.decision_summary) ||
                        "—"}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      ) : null}
    </div>
  );
}
