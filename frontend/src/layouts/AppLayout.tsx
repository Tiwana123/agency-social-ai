import { useState } from "react";
import { NavLink, Outlet } from "react-router-dom";
import { useAuth } from "../hooks/useAuth";

const NAV = [
  { to: "/", label: "Overview", end: true },
  { to: "/workflow", label: "Workflow" },
  { to: "/inbox", label: "Unified Inbox" },
  { to: "/simulation-lab", label: "Simulation Lab" },
  { to: "/escalations", label: "Escalations" },
  { to: "/brands", label: "Brands" },
  { to: "/reports", label: "Reports" },
  { to: "/activity", label: "Activity Log" },
  { to: "/settings", label: "Settings" },
];

export function AppLayout() {
  const { admin, logout } = useAuth();
  const [open, setOpen] = useState(false);

  return (
    <div className="app-shell">
      {open ? <div className="backdrop" onClick={() => setOpen(false)} /> : null}
      <aside className={`sidebar ${open ? "open" : ""}`}>
        <div className="brand-mark">
          <div className="logo">A-clan Social AI</div>
          <div className="tag">Multi-brand automation workspace</div>
        </div>
        <nav>
          <ul className="nav-list">
            {NAV.map((item) => (
              <li key={item.to}>
                <NavLink
                  to={item.to}
                  end={item.end}
                  onClick={() => setOpen(false)}
                  className={({ isActive }) => (isActive ? "active" : undefined)}
                >
                  {item.label}
                </NavLink>
              </li>
            ))}
          </ul>
        </nav>
        <div className="sidebar-footer">
          <div>{admin?.email}</div>
          <button className="btn ghost" style={{ marginTop: "0.5rem", paddingLeft: 0 }} onClick={() => void logout()}>
            Sign out
          </button>
        </div>
      </aside>
      <main className="main">
        <button className="btn secondary mobile-nav-toggle" onClick={() => setOpen(true)}>
          Menu
        </button>
        <Outlet />
      </main>
    </div>
  );
}
