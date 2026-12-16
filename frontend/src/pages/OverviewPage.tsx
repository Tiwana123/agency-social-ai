import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import type { Brand } from "../types";

interface Overview {
  brands_total: number;
  brands_active: number;
  brands_paused: number;
  brands_draft: number;
  social_accounts: number;
  unread_conversations: number;
  unanswered_conversations: number;
  open_escalations: number;
  messages_total: number;
}

export function OverviewPage() {
  const [data, setData] = useState<Overview | null>(null);
  const [brands, setBrands] = useState<Brand[]>([]);

  useEffect(() => {
    void api<Overview>("/api/overview").then(setData);
    void api<{ items: Brand[] }>("/api/brands").then((r) => setBrands(r.items));
  }, []);

  return (
    <div>
      <div className="page-header">
        <div>
          <h1>Overview</h1>
          <p>Agency-wide pulse across all brands. Unread and unanswered are tracked separately.</p>
        </div>
        <div className="row-actions">
          <Link className="btn secondary" to="/workflow">
            Customer journey
          </Link>
          <Link className="btn" to="/brands">
            Add or manage brands
          </Link>
        </div>
      </div>

      <div className="stats-grid">
        {[
          ["Brands", data?.brands_total],
          ["Active", data?.brands_active],
          ["Unread", data?.unread_conversations],
          ["Unanswered", data?.unanswered_conversations],
          ["Escalations", data?.open_escalations],
          ["Messages", data?.messages_total],
        ].map(([label, value], i) => (
          <div className="stat" key={String(label)} style={{ animationDelay: `${i * 40}ms` }}>
            <div className="label">{label}</div>
            <div className="value">{value ?? "—"}</div>
          </div>
        ))}
      </div>

      <div className="panel">
        <div className="panel-title">
          <h2>Brands</h2>
        </div>
        {brands.length === 0 ? (
          <div className="empty">
            <p>No brands yet. Create your first brand to start onboarding Facebook + Instagram.</p>
            <Link className="btn" to="/brands">
              Create first brand
            </Link>
          </div>
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th>Name</th>
                <th>Status</th>
                <th>Accounts</th>
                <th>Automation</th>
              </tr>
            </thead>
            <tbody>
              {brands.map((b) => (
                <tr key={b.id}>
                  <td>
                    <Link to={`/brands/${b.id}`}>{b.name}</Link>
                    {b.is_demo ? (
                      <>
                        {" "}
                        <span className="badge draft">DEMO</span>
                      </>
                    ) : null}
                  </td>
                  <td>
                    <span className={`badge ${b.status}`}>{b.status}</span>
                  </td>
                  <td>{b.social_account_count}</td>
                  <td>{b.automation_enabled ? "On" : "Off"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}
