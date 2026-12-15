import { FormEvent, useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { api } from "../../api/client";
import type { KnowledgeItem, KnowledgeSource, Paginated } from "../../types";

export function KnowledgePage() {
  const { brandId } = useParams();
  const [items, setItems] = useState<KnowledgeItem[]>([]);
  const [sources, setSources] = useState<KnowledgeSource[]>([]);
  const [title, setTitle] = useState("");
  const [content, setContent] = useState("");
  const [type, setType] = useState("faq");
  const [url, setUrl] = useState("");
  const [sourceUrl, setSourceUrl] = useState("");
  const [sourceKind, setSourceKind] = useState("website");
  const [filter, setFilter] = useState<"all" | "unapproved" | "proposed" | "approved">("all");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);

  async function load() {
    if (!brandId) return;
    const qs = filter === "all" ? "" : `?approval_status=${filter}`;
    const [data, src] = await Promise.all([
      api<Paginated<KnowledgeItem>>(`/api/brands/${brandId}/knowledge${qs}`),
      api<KnowledgeSource[]>(`/api/brands/${brandId}/knowledge/sources`),
    ]);
    setItems(data.items);
    setSources(src);
  }

  useEffect(() => {
    void load();
  }, [brandId, filter]);

  async function createManual(e: FormEvent) {
    e.preventDefault();
    if (!brandId) return;
    await api(`/api/brands/${brandId}/knowledge`, {
      method: "POST",
      body: JSON.stringify({
        title,
        content,
        knowledge_type: type,
        approval_status: "unapproved",
      }),
    });
    setTitle("");
    setContent("");
    await load();
  }

  async function importUrl(e: FormEvent) {
    e.preventDefault();
    if (!brandId) return;
    const form = new FormData();
    form.append("url", url);
    form.append("refresh_daily", "true");
    await api(`/api/brands/${brandId}/knowledge/from-url`, { method: "POST", body: form });
    setUrl("");
    setFilter("unapproved");
    await load();
  }

  async function registerSource(e: FormEvent) {
    e.preventDefault();
    if (!brandId) return;
    setBusy(true);
    try {
      await api(`/api/brands/${brandId}/knowledge/sources`, {
        method: "POST",
        body: JSON.stringify({
          url: sourceUrl,
          kind: sourceKind,
          label: sourceUrl,
          refresh_daily: sourceKind === "website",
        }),
      });
      setSourceUrl("");
      setMessage("Source registered. Website sources can be synced; Instagram stays awaiting Meta.");
      await load();
    } finally {
      setBusy(false);
    }
  }

  async function syncSource(id: string) {
    if (!brandId) return;
    setBusy(true);
    try {
      const result = await api<{ status: string; message?: string; created?: number; changed_needs_approval?: number }>(
        `/api/brands/${brandId}/knowledge/sources/${id}/sync`,
        { method: "POST" },
      );
      if (result.status === "awaiting_meta") {
        setMessage(result.message || "Instagram extraction awaits official Meta integration.");
      } else {
        setMessage(
          `Sync complete: ${result.created ?? 0} new, ${result.changed_needs_approval ?? 0} changed (pending approval).`,
        );
        setFilter("unapproved");
      }
      await load();
    } finally {
      setBusy(false);
    }
  }

  async function refreshDaily() {
    if (!brandId) return;
    setBusy(true);
    try {
      await api(`/api/brands/${brandId}/knowledge/refresh-daily`, { method: "POST" });
      setMessage("Daily refresh ran. New or changed items need approval before AI can use them.");
      await load();
    } finally {
      setBusy(false);
    }
  }

  async function uploadFile(file: File) {
    if (!brandId) return;
    const form = new FormData();
    form.append("file", file);
    await api(`/api/brands/${brandId}/knowledge/upload`, { method: "POST", body: form });
    await load();
  }

  async function approve(id: string) {
    if (!brandId) return;
    await api(`/api/brands/${brandId}/knowledge/${id}/approve`, { method: "POST" });
    await load();
  }

  async function refreshItem(id: string) {
    if (!brandId) return;
    setBusy(true);
    try {
      const result = await api<{ status: string }>(`/api/brands/${brandId}/knowledge/${id}/refresh`, {
        method: "POST",
      });
      setMessage(`Item refresh: ${result.status}. Changed content requires re-approval.`);
      await load();
    } finally {
      setBusy(false);
    }
  }

  async function remove(id: string) {
    if (!brandId) return;
    await api(`/api/brands/${brandId}/knowledge/${id}`, { method: "DELETE" });
    await load();
  }

  return (
    <div>
      <div className="panel">
        <h2>Knowledge Centre</h2>
        <p>
          Brand-only knowledge. URL extracts and refreshes start unapproved or proposed. Groq only
          retrieves approved items.
        </p>
        {message ? (
          <p className="meta" style={{ color: "var(--text-muted)" }}>
            {message}
          </p>
        ) : null}
        <form onSubmit={(e) => void createManual(e)}>
          <div className="field">
            <label htmlFor="title">Title</label>
            <input id="title" value={title} onChange={(e) => setTitle(e.target.value)} required />
          </div>
          <div className="field">
            <label htmlFor="type">Type</label>
            <select id="type" value={type} onChange={(e) => setType(e.target.value)}>
              <option value="faq">FAQ</option>
              <option value="product">Product</option>
              <option value="policy">Policy</option>
              <option value="manual">Manual</option>
              <option value="example">Example</option>
            </select>
          </div>
          <div className="field">
            <label htmlFor="content">Content</label>
            <textarea id="content" value={content} onChange={(e) => setContent(e.target.value)} required />
          </div>
          <button className="btn" type="submit">
            Add knowledge
          </button>
        </form>
      </div>

      <div className="panel">
        <h2>Knowledge sources</h2>
        <p>
          Register a website URL to discover and extract pages, or Instagram for later Meta
          integration. Instagram sync does not scrape without Meta access.
        </p>
        <form onSubmit={(e) => void registerSource(e)}>
          <div className="field">
            <label htmlFor="source-url">Source URL</label>
            <input
              id="source-url"
              value={sourceUrl}
              onChange={(e) => setSourceUrl(e.target.value)}
              placeholder="https://example.com/"
              required
            />
          </div>
          <div className="field">
            <label htmlFor="source-kind">Kind</label>
            <select id="source-kind" value={sourceKind} onChange={(e) => setSourceKind(e.target.value)}>
              <option value="website">Website</option>
              <option value="instagram">Instagram</option>
              <option value="other">Other</option>
            </select>
          </div>
          <div className="row-actions">
            <button className="btn secondary" type="submit" disabled={busy}>
              Register source
            </button>
            <button className="btn secondary" type="button" disabled={busy} onClick={() => void refreshDaily()}>
              Run daily refresh now
            </button>
          </div>
        </form>
        {sources.length === 0 ? (
          <div className="empty">No sources registered yet.</div>
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th>Label / URL</th>
                <th>Kind</th>
                <th>Status</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              {sources.map((s) => (
                <tr key={s.id}>
                  <td>
                    <strong>{s.label || s.url}</strong>
                    <div className="meta" style={{ color: "var(--text-muted)", fontSize: "0.85rem" }}>
                      {s.url}
                    </div>
                  </td>
                  <td>{s.kind}</td>
                  <td>
                    <span className={`badge ${s.status}`}>{s.status}</span>
                  </td>
                  <td className="row-actions">
                    <button
                      className="btn secondary"
                      type="button"
                      disabled={busy}
                      onClick={() => void syncSource(s.id)}
                    >
                      {s.kind === "instagram" || s.status === "awaiting_meta" ? "Check status" : "Sync / extract"}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      <div className="panel">
        <h2>Import from URL</h2>
        <form onSubmit={(e) => void importUrl(e)}>
          <div className="field">
            <label htmlFor="url">URL</label>
            <input id="url" value={url} onChange={(e) => setUrl(e.target.value)} required />
          </div>
          <button className="btn secondary" type="submit">
            Extract & import
          </button>
        </form>
      </div>

      <div className="panel">
        <h2>Upload PDF / document</h2>
        <input
          type="file"
          accept=".pdf,.txt,.md,.csv"
          onChange={(e) => {
            const f = e.target.files?.[0];
            if (f) void uploadFile(f);
          }}
        />
      </div>

      <div className="panel">
        <div className="row-actions" style={{ justifyContent: "space-between", marginBottom: "0.75rem" }}>
          <h2 style={{ margin: 0 }}>Items</h2>
          <select value={filter} onChange={(e) => setFilter(e.target.value as typeof filter)}>
            <option value="all">All</option>
            <option value="unapproved">Unapproved</option>
            <option value="proposed">Proposed (refresh changes)</option>
            <option value="approved">Approved</option>
          </select>
        </div>
        {items.length === 0 ? (
          <div className="empty">No knowledge yet for this brand.</div>
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th>Title</th>
                <th>Type</th>
                <th>Status</th>
                <th>Conflicts</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              {items.map((k) => (
                <tr key={k.id}>
                  <td>
                    <strong>{k.title}</strong>
                    <div className="meta" style={{ color: "var(--text-muted)", fontSize: "0.85rem" }}>
                      {k.content.slice(0, 120)}
                      {k.content.length > 120 ? "…" : ""}
                    </div>
                    {k.source_url ? (
                      <div className="meta" style={{ color: "var(--text-muted)", fontSize: "0.8rem" }}>
                        {k.source_url}
                      </div>
                    ) : null}
                  </td>
                  <td>{k.knowledge_type}</td>
                  <td>
                    <span className={`badge ${k.approval_status}`}>{k.approval_status}</span>
                  </td>
                  <td>
                    {k.conflict_flag ? (
                      <span className="badge danger" title={k.conflict_notes || ""}>
                        flagged
                      </span>
                    ) : (
                      "—"
                    )}
                  </td>
                  <td className="row-actions">
                    {k.approval_status !== "approved" ? (
                      <button className="btn secondary" type="button" onClick={() => void approve(k.id)}>
                        Approve
                      </button>
                    ) : null}
                    {k.source_url ? (
                      <button
                        className="btn secondary"
                        type="button"
                        disabled={busy}
                        onClick={() => void refreshItem(k.id)}
                      >
                        Refresh
                      </button>
                    ) : null}
                    <button className="btn danger" type="button" onClick={() => void remove(k.id)}>
                      Delete
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}
