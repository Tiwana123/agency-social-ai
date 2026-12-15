import { FormEvent, useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "../api/client";
import type { Brand } from "../types";

export function BrandsPage() {
  const [items, setItems] = useState<Brand[]>([]);
  const [name, setName] = useState("");
  const [website, setWebsite] = useState("");
  const [error, setError] = useState("");
  const [params] = useSearchParams();
  const metaError = params.get("meta_error");

  async function load() {
    const data = await api<{ items: Brand[] }>("/api/brands");
    setItems(data.items);
  }

  useEffect(() => {
    void load();
  }, []);

  async function createBrand(e: FormEvent) {
    e.preventDefault();
    setError("");
    try {
      const brand = await api<Brand>("/api/brands", {
        method: "POST",
        body: JSON.stringify({ name, website_url: website || null }),
      });
      setName("");
      setWebsite("");
      await load();
      window.location.href = `/brands/${brand.id}/social-accounts`;
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create brand");
    }
  }

  async function pause(id: string) {
    await api(`/api/brands/${id}/pause`, { method: "POST" });
    await load();
  }

  async function resume(id: string) {
    await api(`/api/brands/${id}/resume`, { method: "POST" });
    await load();
  }

  return (
    <div>
      <div className="page-header">
        <div>
          <h1>Brands</h1>
          <p>
            Add client brands from the dashboard. Draft and incomplete setups are fine — connect Meta when
            ready.
          </p>
        </div>
      </div>

      {metaError ? <div className="error">Meta OAuth error: {metaError}</div> : null}

      <div className="panel">
        <div className="panel-title">
          <h2>Add brand</h2>
        </div>
        {error ? <div className="error">{error}</div> : null}
        <form onSubmit={(e) => void createBrand(e)}>
          <div className="field">
            <label htmlFor="name">Brand name</label>
            <input id="name" value={name} onChange={(e) => setName(e.target.value)} required />
          </div>
          <div className="field">
            <label htmlFor="website">Website (optional)</label>
            <input
              id="website"
              value={website}
              onChange={(e) => setWebsite(e.target.value)}
              placeholder="https://"
            />
          </div>
          <button className="btn" type="submit">
            Create brand
          </button>
        </form>
      </div>

      <div className="panel">
        <div className="panel-title">
          <h2>All brands</h2>
        </div>
        {items.length === 0 ? (
          <div className="empty">Empty brand list — create one above to begin first-run onboarding.</div>
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th>Name</th>
                <th>Status</th>
                <th>Setup</th>
                <th>Accounts</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {items.map((b) => (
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
                  <td>
                    {b.is_demo ? "Demo sample" : b.setup_complete ? "Complete" : "Incomplete"}
                  </td>
                  <td>{b.social_account_count}</td>
                  <td className="row-actions">
                    <Link className="btn secondary" to={`/brands/${b.id}/social-accounts`}>
                      Connect
                    </Link>
                    {b.status === "paused" ? (
                      <button className="btn secondary" type="button" onClick={() => void resume(b.id)}>
                        Resume
                      </button>
                    ) : (
                      <button className="btn secondary" type="button" onClick={() => void pause(b.id)}>
                        Pause
                      </button>
                    )}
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
