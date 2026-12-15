import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "../../api/client";
import type { Conversation, Paginated } from "../../types";

export function BrandConversationsPage() {
  const { brandId } = useParams();
  const [items, setItems] = useState<Conversation[]>([]);

  useEffect(() => {
    if (!brandId) return;
    void api<Paginated<Conversation>>(`/api/brands/${brandId}/conversations`).then((r) =>
      setItems(r.items)
    );
  }, [brandId]);

  return (
    <div className="panel">
      <h2>Conversations</h2>
      <p>
        Brand-scoped only. Open the <Link to="/inbox">Unified Inbox</Link> with this brand filter for
        replies and takeover.
      </p>
      {items.length === 0 ? (
        <div className="empty">No conversations for this brand yet.</div>
      ) : (
        <table className="table">
          <thead>
            <tr>
              <th>Customer</th>
              <th>Channel</th>
              <th>Flags</th>
              <th>Last message</th>
            </tr>
          </thead>
          <tbody>
            {items.map((c) => (
              <tr key={c.id}>
                <td>{c.customer_name || c.customer_username || c.customer_key}</td>
                <td>{c.channel}</td>
                <td>
                  {c.is_unread ? "unread " : ""}
                  {c.is_unanswered ? "unanswered " : ""}
                  {c.human_takeover ? "takeover" : ""}
                </td>
                <td>{c.last_message_at ? new Date(c.last_message_at).toLocaleString() : "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
