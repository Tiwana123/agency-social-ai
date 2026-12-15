import { FormEvent, useEffect, useState } from "react";
import { api } from "../api/client";
import type { Brand, Conversation, Message, Paginated } from "../types";

function deliveryLabel(m: Message): string | null {
  const meta = m.meta || {};
  const labeled = meta.delivery_label;
  if (typeof labeled === "string" && labeled) return labeled;
  const send = meta.send as { status?: string; reason?: string } | undefined;
  if (!send?.status) return null;
  if (send.status === "demo_local") {
    return "Stored locally (demo — Meta not called)";
  }
  if (send.status === "poc_local") {
    return "Stored locally (POC — Meta not connected)";
  }
  if (send.status === "queued_local") {
    return `Stored locally — not sent to Meta${send.reason ? `: ${send.reason}` : ""}`;
  }
  if (send.status === "sent" || send.status?.startsWith("sent_")) {
    return "Delivered via Meta";
  }
  return `Delivery: ${send.status}`;
}

export function InboxPage() {
  const [brands, setBrands] = useState<Brand[]>([]);
  const [brandId, setBrandId] = useState("");
  const [unread, setUnread] = useState<string>("");
  const [unanswered, setUnanswered] = useState<string>("");
  const [items, setItems] = useState<Conversation[]>([]);
  const [selected, setSelected] = useState<Conversation | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [reply, setReply] = useState("");
  const [aiBusy, setAiBusy] = useState(false);
  const [aiNote, setAiNote] = useState("");

  async function loadInbox() {
    const params = new URLSearchParams();
    if (brandId) params.set("brand_id", brandId);
    if (unread) params.set("unread", unread);
    if (unanswered) params.set("unanswered", unanswered);
    const data = await api<Paginated<Conversation>>(`/api/inbox?${params}`);
    setItems(data.items);
  }

  useEffect(() => {
    void api<{ items: Brand[] }>("/api/brands").then((r) => setBrands(r.items));
  }, []);

  useEffect(() => {
    void loadInbox();
  }, [brandId, unread, unanswered]);

  async function openConversation(c: Conversation) {
    setSelected(c);
    setAiNote("");
    const data = await api<Paginated<Message>>(`/api/conversations/${c.id}/messages`);
    setMessages(data.items);
  }

  async function sendReply(e: FormEvent) {
    e.preventDefault();
    if (!selected || !reply.trim()) return;
    await api(`/api/conversations/${selected.id}/reply`, {
      method: "POST",
      body: JSON.stringify({ body: reply }),
    });
    setReply("");
    await openConversation(selected);
    await loadInbox();
  }

  async function toggleTakeover(enabled: boolean) {
    if (!selected) return;
    const updated = await api<Conversation>(`/api/conversations/${selected.id}/takeover`, {
      method: "POST",
      body: JSON.stringify({ human_takeover: enabled }),
    });
    setSelected(updated);
    await loadInbox();
  }

  async function runAi() {
    if (!selected) return;
    setAiBusy(true);
    setAiNote("");
    try {
      const outcome = await api<Record<string, unknown>>(`/api/conversations/${selected.id}/process-ai`, {
        method: "POST",
        body: JSON.stringify({ force: true }),
      });
      const status = String(outcome.status || "");
      const delivery = outcome.delivery_label ? ` — ${outcome.delivery_label}` : "";
      setAiNote(`AI result: ${status}${delivery}`);
      await openConversation(selected);
      await loadInbox();
    } catch (err) {
      setAiNote(err instanceof Error ? err.message : "AI process failed");
    } finally {
      setAiBusy(false);
    }
  }

  return (
    <div>
      <div className="page-header">
        <div>
          <h1>Unified Inbox</h1>
          <p>Instagram DMs, Facebook Messenger, and comments — filterable, brand-isolated.</p>
        </div>
      </div>

      <div className="panel">
        <div className="row-actions" style={{ marginBottom: "1rem" }}>
          <select
            className="filter-select"
            aria-label="Filter by brand"
            value={brandId}
            onChange={(e) => setBrandId(e.target.value)}
          >
            <option value="">All brands</option>
            {brands.map((b) => (
              <option key={b.id} value={b.id}>
                {b.name}
              </option>
            ))}
          </select>
          <select
            className="filter-select"
            aria-label="Filter by unread"
            value={unread}
            onChange={(e) => setUnread(e.target.value)}
          >
            <option value="">Unread: any</option>
            <option value="true">Unread only</option>
            <option value="false">Read</option>
          </select>
          <select
            className="filter-select"
            aria-label="Filter by unanswered"
            value={unanswered}
            onChange={(e) => setUnanswered(e.target.value)}
          >
            <option value="">Unanswered: any</option>
            <option value="true">Unanswered only</option>
            <option value="false">Answered</option>
          </select>
        </div>

        <div className="split">
          <div>
            {items.length === 0 ? (
              <div className="empty">No conversations yet. Use demo brands or connect Meta.</div>
            ) : (
              items.map((c) => (
                <button
                  key={c.id}
                  className={`list-item ${selected?.id === c.id ? "active" : ""}`}
                  onClick={() => void openConversation(c)}
                  type="button"
                  style={{ width: "100%", textAlign: "left", background: "transparent" }}
                >
                  <strong>{c.customer_name || c.customer_username || c.customer_key}</strong>
                  <div className="meta">
                    {c.channel} · {c.is_unread ? "unread" : "read"} ·{" "}
                    {c.is_unanswered ? "unanswered" : "answered"}
                    {c.human_takeover ? " · takeover" : ""}
                    {c.automation_paused ? " · AI paused" : ""}
                  </div>
                </button>
              ))
            )}
          </div>
          <div>
            {!selected ? (
              <div className="empty">Select a conversation</div>
            ) : (
              <>
                <div className="row-actions" style={{ marginBottom: "1rem" }}>
                  <button className="btn secondary" type="button" onClick={() => void toggleTakeover(true)}>
                    Human takeover
                  </button>
                  <button className="btn secondary" type="button" onClick={() => void toggleTakeover(false)}>
                    Resume automation
                  </button>
                  <button className="btn" type="button" disabled={aiBusy} onClick={() => void runAi()}>
                    {aiBusy ? "Running AI…" : "Run AI now"}
                  </button>
                </div>
                {aiNote ? <p style={{ color: "var(--accent)", marginBottom: "0.75rem" }}>{aiNote}</p> : null}
                <div style={{ maxHeight: 360, overflow: "auto", marginBottom: "1rem" }}>
                  {messages.map((m) => {
                    const delivery = deliveryLabel(m);
                    return (
                      <div
                        key={m.id}
                        className={`message-bubble ${m.direction === "outbound" ? "outbound" : ""}`}
                      >
                        <div className="who">
                          {m.sender} · {new Date(m.created_at).toLocaleString()}
                          {m.classification ? ` · ${m.classification}` : ""}
                          {m.confidence != null ? ` · conf ${m.confidence.toFixed(2)}` : ""}
                          {m.is_hidden_comment ? " · hidden" : ""}
                        </div>
                        {m.body}
                        {delivery ? (
                          <div className="meta" style={{ marginTop: "0.35rem" }}>
                            {delivery}
                          </div>
                        ) : null}
                      </div>
                    );
                  })}
                </div>
                <form onSubmit={(e) => void sendReply(e)}>
                  <div className="field">
                    <label htmlFor="reply">Reply as human</label>
                    <textarea
                      id="reply"
                      value={reply}
                      onChange={(e) => setReply(e.target.value)}
                      required
                    />
                  </div>
                  <button className="btn" type="submit">
                    Send reply
                  </button>
                </form>
              </>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
