import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { ActivityEntry, Paginated } from "../types";

export function ActivityPage() {
  const [items, setItems] = useState<ActivityEntry[]>([]);

  useEffect(() => {
    void api<Paginated<ActivityEntry>>("/api/activity?limit=100").then((r) => setItems(r.items));
  }, []);

  return (
    <div>
      <div className="page-header">
        <div>
          <h1>Activity Log</h1>
          <p>Audit trail for auth, brands, Meta, automation, knowledge, and settings.</p>
        </div>
      </div>
      <div className="panel">
        {items.length === 0 ? (
          <div className="empty">No activity yet.</div>
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th>When</th>
                <th>Category</th>
                <th>Action</th>
                <th>Message</th>
              </tr>
            </thead>
            <tbody>
              {items.map((a) => (
                <tr key={a.id}>
                  <td>{new Date(a.created_at).toLocaleString()}</td>
                  <td>{a.category}</td>
                  <td>{a.action}</td>
                  <td>{a.message}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}
