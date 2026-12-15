import { useEffect, useState } from "react";
import { api } from "../api/client";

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

export function ReportsPage() {
  const [report, setReport] = useState<Report | null>(null);

  useEffect(() => {
    void api<Report>("/api/reports").then(setReport);
  }, []);

  return (
    <div>
      <div className="page-header">
        <div>
          <h1>Reports</h1>
          <p>Agency roll-up. Open a brand workspace for per-brand reports.</p>
        </div>
      </div>
      <div className="stats-grid">
        {[
          ["Conversations", report?.conversations],
          ["Messages", report?.messages],
          ["AI replies", report?.ai_replies],
          ["Human replies", report?.human_replies],
          ["Open escalations", report?.open_escalations],
          ["Knowledge items", report?.knowledge_items],
          ["Unread", report?.unread],
          ["Unanswered", report?.unanswered],
        ].map(([label, value]) => (
          <div className="stat" key={String(label)}>
            <div className="label">{label}</div>
            <div className="value">{value ?? "—"}</div>
          </div>
        ))}
      </div>
    </div>
  );
}
