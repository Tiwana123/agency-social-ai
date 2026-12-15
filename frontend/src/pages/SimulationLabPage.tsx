import { FormEvent, useEffect, useMemo, useState } from "react";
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
  ai?: {
    status?: string;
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
  };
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
  results: {
    scenario_id: string;
    label: string;
    expect: string;
    ok: boolean;
    error?: string;
    result?: TurnResult;
  }[];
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

export function SimulationLabPage() {
  const [brands, setBrands] = useState<SimBrand[]>([]);
  const [brandId, setBrandId] = useState("");
  const [scenarios, setScenarios] = useState<Scenario[]>([]);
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

  async function load() {
    const [b, s] = await Promise.all([
      api<{ items: SimBrand[] }>("/api/simulation/brands"),
      api<{ scenarios: Scenario[] }>("/api/simulation/scenarios"),
    ]);
    setBrands(b.items);
    setScenarios(s.scenarios);
    if (!brandId) {
      const derien = b.items.find((x) => x.slug === "de-rien-skincare") || b.items[0];
      if (derien) setBrandId(derien.id);
    }
  }

  useEffect(() => {
    void load().catch((err) => setError(err instanceof Error ? err.message : "Failed to load"));
  }, []);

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
    } catch (err) {
      setError(err instanceof Error ? err.message : "Suite failed");
    } finally {
      setBusy(false);
    }
  }

  const ai = lastTurn?.ai;

  return (
    <div>
      <div className="panel">
        <h1 style={{ fontFamily: "var(--font-display)", marginTop: 0 }}>Simulation Lab</h1>
        <p>
          Inject simulated Instagram/Facebook DMs and comments for POC/demo brands, run real Groq,
          and inspect decisions. <strong>Meta is never called.</strong> Delivery is always local
          (`poc_local` / `demo_local`).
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
        </div>
        {prepareNote ? (
          <p className="meta" style={{ color: "var(--text-muted)", marginTop: "0.75rem" }}>
            {prepareNote}
          </p>
        ) : null}
        {error ? <p style={{ color: "var(--danger)" }}>{error}</p> : null}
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
          <button className="btn" type="submit" disabled={busy || !brandId}>
            {busy ? "Running…" : "Inject + run AI"}
          </button>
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
              disabled={busy || !brandId}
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
            <span className="badge danger">SIMULATED</span>{" "}
            <span className="badge">{lastTurn.meta_called ? "Meta called" : "Meta not called"}</span>
          </p>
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
                <td>AI status</td>
                <td>
                  <span className={`badge ${ai?.status || ""}`}>{ai?.status || "—"}</span>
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
                <td>Generated response</td>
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
            {lastTurn.conversation_id ? (
              <Link className="btn secondary" to="/inbox">
                Open Unified Inbox
              </Link>
            ) : null}
            {lastTurn.processed_conversation_id &&
            lastTurn.processed_conversation_id !== lastTurn.conversation_id ? (
              <span className="meta" style={{ color: "var(--text-muted)" }}>
                AI processed linked DM {lastTurn.processed_conversation_id}
              </span>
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
            Ran {suite.total} scenarios — {suite.passed} completed without transport errors,{" "}
            {suite.failed} failed. All delivery remains simulated.
          </p>
          <table className="table">
            <thead>
              <tr>
                <th>Scenario</th>
                <th>Expect</th>
                <th>Status</th>
                <th>Intent</th>
                <th>Response / reason</th>
              </tr>
            </thead>
            <tbody>
              {suite.results.map((r) => (
                <tr key={r.scenario_id}>
                  <td>{r.label}</td>
                  <td style={{ color: "var(--text-muted)", fontSize: "0.9rem" }}>{r.expect}</td>
                  <td>
                    {r.ok ? (
                      <span className={`badge ${r.result?.ai?.status || "approved"}`}>
                        {r.result?.ai?.status || "ok"}
                      </span>
                    ) : (
                      <span className="badge danger">error</span>
                    )}
                  </td>
                  <td>{intentLabel(r.result?.ai?.delivery_intent)}</td>
                  <td style={{ whiteSpace: "pre-wrap", fontSize: "0.9rem" }}>
                    {r.error ||
                      r.result?.ai?.generated_response ||
                      r.result?.ai?.reason ||
                      r.result?.decision_summary ||
                      "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
    </div>
  );
}
