import { useEffect, useState } from "react";
import { NavLink, Outlet, useParams } from "react-router-dom";
import { api } from "../api/client";
import type { Brand } from "../types";

export function BrandLayout() {
  const { brandId } = useParams();
  const [brand, setBrand] = useState<Brand | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!brandId) return;
    void api<Brand>(`/api/brands/${brandId}`)
      .then(setBrand)
      .catch((e: Error) => setError(e.message));
  }, [brandId]);

  const base = `/brands/${brandId}`;
  const tabs = [
    { to: base, label: "Overview", end: true },
    { to: `${base}/social-accounts`, label: "Social Accounts" },
    { to: `${base}/personality`, label: "AI Personality" },
    { to: `${base}/knowledge`, label: "Knowledge Centre" },
    { to: `${base}/automation`, label: "Automation" },
    { to: `${base}/conversations`, label: "Conversations" },
    { to: `${base}/history`, label: "History" },
    { to: `${base}/settings`, label: "Settings" },
  ];

  return (
    <div>
      <div className="page-header">
        <div>
          <h1>{brand?.name || "Brand"}</h1>
          <p>
            {brand ? (
              <>
                <span className={`badge ${brand.status}`}>{brand.status}</span>{" "}
                {brand.is_demo ? <span className="badge draft">DEMO</span> : null}{" "}
                {brand.is_demo
                  ? "Fictional sample brand — safe to explore. Remove all demos in Settings when ready for real clients."
                  : "Workspace for this brand only — knowledge and memory stay isolated."}
              </>
            ) : (
              "Loading brand workspace…"
            )}
          </p>
        </div>
        <NavLink className="btn secondary" to="/brands">
          All brands
        </NavLink>
      </div>
      {error ? <div className="error">{error}</div> : null}
      <div className="tabs">
        {tabs.map((t) => (
          <NavLink
            key={t.to}
            to={t.to}
            end={t.end}
            className={({ isActive }) => (isActive ? "active" : undefined)}
          >
            {t.label}
          </NavLink>
        ))}
      </div>
      <Outlet context={{ brand, setBrand }} />
    </div>
  );
}
