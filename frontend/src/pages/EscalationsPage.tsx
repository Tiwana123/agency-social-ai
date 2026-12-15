import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import type { Escalation, Paginated } from "../types";

export function EscalationsPage() {
  const [items, setItems] = useState<Escalation[]>([]);

  async function load() {
    const data = await api<Paginated<Escalation>>("/api/escalations");
    setItems(data.items);
  }

  useEffect(() => {
    void load();
  }, []);

  async function resolve(id: string) {
    await api(`/api/escalations/${id}/resolve`, {
      method: "POST",
      body: JSON.stringify({ resolution_notes: "Resolved from dashboard", status: "resolved" }),
    });
    await load();
  }

  return (
    <div>
      <div className="page-header">
        <div>
          <h1>Escalations</h1>
          <p>Items the AI held or flagged for a human. Email notifications fire when SMTP is configured.</p>
        </div>
      </div>
      <div className="panel">
        {items.length === 0 ? (
          <div className="empty">No escalations. Quiet is good.</div>
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th>Status</th>
                <th>Reason</th>
                <th>Brand</th>
                <th>Created</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              {items.map((e) => (
                <tr key={e.id}>
                  <td>
                    <span className={`badge ${e.status}`}>{e.status}</span>
                  </td>
                  <td>{e.reason}</td>
                  <td>
                    <Link to={`/brands/${e.brand_id}`}>{e.brand_id.slice(0, 8)}…</Link>
                  </td>
                  <td>{new Date(e.created_at).toLocaleString()}</td>
                  <td>
                    {e.status === "open" || e.status === "in_progress" ? (
                      <button className="btn secondary" type="button" onClick={() => void resolve(e.id)}>
                        Resolve
                      </button>
                    ) : null}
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
