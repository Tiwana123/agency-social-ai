import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { api } from "../../api/client";
import type { ActivityEntry, Paginated } from "../../types";

export function BrandHistoryPage() {
  const { brandId } = useParams();
  const [items, setItems] = useState<ActivityEntry[]>([]);

  useEffect(() => {
    if (!brandId) return;
    void api<Paginated<ActivityEntry>>(`/api/activity?brand_id=${brandId}&limit=100`).then((r) =>
      setItems(r.items)
    );
  }, [brandId]);

  return (
    <div className="panel">
      <h2>History</h2>
      <p>Activity for this brand only.</p>
      {items.length === 0 ? (
        <div className="empty">No history yet.</div>
      ) : (
        <table className="table">
          <thead>
            <tr>
              <th>When</th>
              <th>Action</th>
              <th>Message</th>
            </tr>
          </thead>
          <tbody>
            {items.map((a) => (
              <tr key={a.id}>
                <td>{new Date(a.created_at).toLocaleString()}</td>
                <td>{a.action}</td>
                <td>{a.message}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
