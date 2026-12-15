import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "../../api/client";

interface Report {
  conversations: number;
  messages: number;
  ai_replies: number;
  human_replies: number;
  open_escalations: number;
  knowledge_items: number;
  unread: number;
  unanswered: number;
}

export function BrandOverviewPage() {
  const { brandId } = useParams();
  const [report, setReport] = useState<Report | null>(null);

  useEffect(() => {
    if (!brandId) return;
    void api<Report>(`/api/brands/${brandId}/reports`).then(setReport);
  }, [brandId]);

  return (
    <div>
      <div className="stats-grid">
        {[
          ["Unread", report?.unread],
          ["Unanswered", report?.unanswered],
          ["AI replies", report?.ai_replies],
          ["Escalations", report?.open_escalations],
          ["Knowledge", report?.knowledge_items],
          ["Messages", report?.messages],
        ].map(([label, value]) => (
          <div className="stat" key={String(label)}>
            <div className="label">{label}</div>
            <div className="value">{value ?? "—"}</div>
          </div>
        ))}
      </div>
      <div className="panel">
        <h2>Next steps</h2>
        <div className="row-actions">
          <Link className="btn" to={`/brands/${brandId}/social-accounts`}>
            Connect social accounts
          </Link>
          <Link className="btn secondary" to={`/brands/${brandId}/knowledge`}>
            Add knowledge
          </Link>
          <Link className="btn secondary" to={`/brands/${brandId}/personality`}>
            Tune AI personality
          </Link>
        </div>
      </div>
    </div>
  );
}
