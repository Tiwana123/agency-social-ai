import { useEffect, useState } from "react";
import { useOutletContext, useParams, useSearchParams } from "react-router-dom";
import { api } from "../../api/client";
import type { Brand, SocialAccount } from "../../types";

interface PendingPage {
  id: string;
  name: string;
  instagram: { id?: string; username?: string; name?: string };
}

export function SocialAccountsPage() {
  const { brandId } = useParams();
  const ctx = useOutletContext<{ brand: Brand | null }>();
  const isDemo = Boolean(ctx.brand?.is_demo);
  const [params] = useSearchParams();
  const pendingId = params.get("pending_id");
  const [accounts, setAccounts] = useState<SocialAccount[]>([]);
  const [metaStatus, setMetaStatus] = useState<{ configured: boolean; redirect_uri: string } | null>(
    null
  );
  const [pages, setPages] = useState<PendingPage[]>([]);
  const [selectedPage, setSelectedPage] = useState("");
  const [includeIg, setIncludeIg] = useState(true);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  async function load() {
    if (!brandId) return;
    setAccounts(await api<SocialAccount[]>(`/api/meta/brands/${brandId}/accounts`));
    setMetaStatus(await api("/api/meta/status"));
  }

  useEffect(() => {
    void load();
  }, [brandId]);

  useEffect(() => {
    if (!brandId || !pendingId) return;
    void api<{ pages: PendingPage[] }>(`/api/meta/brands/${brandId}/oauth/pending/${pendingId}`)
      .then((r) => {
        setPages(r.pages);
        if (r.pages[0]) setSelectedPage(r.pages[0].id);
      })
      .catch((e: Error) => setError(e.message));
  }, [brandId, pendingId]);

  async function startOAuth() {
    if (!brandId) return;
    setError("");
    try {
      const data = await api<{ authorize_url: string }>(`/api/meta/brands/${brandId}/oauth/start`, {
        method: "POST",
      });
      window.location.href = data.authorize_url;
    } catch (e) {
      setError(e instanceof Error ? e.message : "OAuth start failed");
    }
  }

  async function selectAccounts() {
    if (!brandId || !pendingId || !selectedPage) return;
    await api(`/api/meta/brands/${brandId}/oauth/select`, {
      method: "POST",
      body: JSON.stringify({
        pending_id: pendingId,
        page_id: selectedPage,
        include_instagram: includeIg,
      }),
    });
    setMessage("Accounts linked");
    setPages([]);
    await load();
  }

  async function disconnect(accountId: string) {
    if (!brandId) return;
    await api(`/api/meta/brands/${brandId}/accounts/${accountId}/disconnect`, { method: "POST" });
    await load();
  }

  return (
    <div>
      <div className="panel">
        <h2>Meta connection</h2>
        <p>
          One Meta developer app for the whole agency. Tokens are encrypted and stored on the backend
          only. Full click-by-click setup is in Settings → Meta setup.
        </p>
        {isDemo ? (
          <div className="error">
            This is a fictional DEMO brand with simulated accounts. Create a real brand to run Meta
            OAuth, or remove demos in Settings when connecting live clients.
          </div>
        ) : null}
        {metaStatus && !metaStatus.configured ? (
          <div className="error">
            Meta App ID/Secret not configured yet (expected). Set META_APP_ID and META_APP_SECRET when
            ready, with redirect URI <code>{metaStatus.redirect_uri}</code>. Until then, use demo
            brands to test the rest of the app.
          </div>
        ) : null}
        {error ? <div className="error">{error}</div> : null}
        {message ? <p style={{ color: "var(--accent)" }}>{message}</p> : null}
        <button
          className="btn"
          type="button"
          disabled={isDemo}
          onClick={() => void startOAuth()}
        >
          Connect with Meta
        </button>
      </div>

      {pages.length > 0 ? (
        <div className="panel">
          <h2>Select Page / Instagram</h2>
          <div className="field">
            <label htmlFor="page">Facebook Page</label>
            <select id="page" value={selectedPage} onChange={(e) => setSelectedPage(e.target.value)}>
              {pages.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                  {p.instagram?.username ? ` (+ IG @${p.instagram.username})` : ""}
                </option>
              ))}
            </select>
          </div>
          <label style={{ display: "flex", gap: "0.5rem", alignItems: "center", marginBottom: "1rem" }}>
            <input
              type="checkbox"
              checked={includeIg}
              onChange={(e) => setIncludeIg(e.target.checked)}
            />
            Also link Instagram Professional account (if available)
          </label>
          <button className="btn" type="button" onClick={() => void selectAccounts()}>
            Link selected accounts
          </button>
        </div>
      ) : null}

      <div className="panel">
        <h2>Connected accounts</h2>
        {accounts.length === 0 ? (
          <div className="empty">No accounts linked yet.</div>
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th>Platform</th>
                <th>Name</th>
                <th>Status</th>
                <th>Token</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              {accounts.map((a) => (
                <tr key={a.id}>
                  <td>{a.platform}</td>
                  <td>
                    {a.name}
                    {a.username ? ` (@${a.username})` : ""}
                  </td>
                  <td>
                    <span className={`badge ${a.status}`}>{a.status}</span>
                  </td>
                  <td>{a.token_present ? "Encrypted" : "Missing"}</td>
                  <td>
                    <button className="btn danger" type="button" onClick={() => void disconnect(a.id)}>
                      Disconnect
                    </button>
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
