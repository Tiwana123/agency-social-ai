import { FormEvent, useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { api } from "../../api/client";
import type { KnowledgeItem, Paginated } from "../../types";

export function KnowledgePage() {
  const { brandId } = useParams();
  const [items, setItems] = useState<KnowledgeItem[]>([]);
  const [title, setTitle] = useState("");
  const [content, setContent] = useState("");
  const [type, setType] = useState("faq");
  const [url, setUrl] = useState("");

  async function load() {
    if (!brandId) return;
    const data = await api<Paginated<KnowledgeItem>>(`/api/brands/${brandId}/knowledge`);
    setItems(data.items);
  }

  useEffect(() => {
    void load();
  }, [brandId]);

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
    await load();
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

  async function remove(id: string) {
    if (!brandId) return;
    await api(`/api/brands/${brandId}/knowledge/${id}`, { method: "DELETE" });
    await load();
  }

  return (
    <div>
      <div className="panel">
        <h2>Knowledge Centre</h2>
        <p>Brand-only knowledge. AI proposals and imports start unapproved until you approve them.</p>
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
        <h2>Items</h2>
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
