import { FormEvent, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";

interface AppConfig {
  app_name: string;
  app_env: string;
  meta_configured: boolean;
  meta_redirect_uri: string;
  ai_provider: string;
  ai_model: string;
  ai_key_configured: boolean;
  ai_using_demo_adapter: boolean;
  ai_fallback_provider?: string;
  ai_fallback_configured?: boolean;
  gemini_model?: string;
  gemini_key_configured?: boolean;
  ai_requests_last_minute?: number;
  ai_requests_today?: number;
  ai_rate_limited?: boolean;
  ai_max_requests_per_minute?: number;
  smtp_configured: boolean;
  escalation_notify_email: string;
  seed_demo_data: boolean;
  demo_brand_count: number;
}

interface GlobalSettings {
  global_automation_enabled: boolean;
  emergency_shutdown: boolean;
  emergency_shutdown_reason: string | null;
}

interface MetaSetup {
  configured: boolean;
  app_id_set: boolean;
  app_secret_set: boolean;
  redirect_uri: string;
  webhook_url: string;
  webhook_verify_token_set: boolean;
  api_version: string;
  scopes: string[];
  steps: string[];
}

interface DemoStatus {
  demo_brand_count: number;
  brands: { id: string; name: string; slug: string }[];
  seed_enabled: boolean;
  note: string;
}

interface DerienStatus {
  present: boolean;
  brand_id: string | null;
  name: string | null;
  slug: string;
  website: string;
  instagram: string;
  knowledge_count: number;
  approved_knowledge_count: number;
  pending_knowledge_count: number;
  knowledge_sources: {
    id: string;
    kind: string;
    status: string;
    url: string;
    label: string;
    last_refreshed_at: string | null;
  }[];
  personality_name: string | null;
  confirmation_needed: string[];
  poc_simulated: boolean;
  note: string;
}

export function SettingsPage() {
  const [config, setConfig] = useState<AppConfig | null>(null);
  const [global, setGlobal] = useState<GlobalSettings | null>(null);
  const [meta, setMeta] = useState<MetaSetup | null>(null);
  const [demo, setDemo] = useState<DemoStatus | null>(null);
  const [derien, setDerien] = useState<DerienStatus | null>(null);
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [message, setMessage] = useState("");
  const [reason, setReason] = useState("Manual emergency stop");
  const [busy, setBusy] = useState(false);
  const [mfaEnabled, setMfaEnabled] = useState(false);
  const [mfaRequired, setMfaRequired] = useState(false);
  const [mfaSecret, setMfaSecret] = useState("");
  const [mfaUri, setMfaUri] = useState("");
  const [mfaCode, setMfaCode] = useState("");

  async function load() {
    setConfig(await api<AppConfig>("/api/settings/app-config"));
    setGlobal(await api<GlobalSettings>("/api/settings/global"));
    setMeta(await api<MetaSetup>("/api/settings/meta-setup"));
    setDemo(await api<DemoStatus>("/api/settings/demo"));
    setDerien(await api<DerienStatus>("/api/settings/derien-poc"));
    const mfa = await api<{ mfa_enabled: boolean; mfa_required: boolean }>("/api/auth/mfa/status");
    setMfaEnabled(mfa.mfa_enabled);
    setMfaRequired(mfa.mfa_required);
  }

  useEffect(() => {
    void load();
  }, []);

  async function changePassword(e: FormEvent) {
    e.preventDefault();
    await api("/api/settings/change-password", {
      method: "POST",
      body: JSON.stringify({
        current_password: currentPassword,
        new_password: newPassword,
      }),
    });
    setMessage("Password updated");
    setCurrentPassword("");
    setNewPassword("");
  }

  async function toggleEmergency(enabled: boolean) {
    const data = await api<GlobalSettings>("/api/settings/emergency-shutdown", {
      method: "POST",
      body: JSON.stringify({ enabled, reason }),
    });
    setGlobal(data);
  }

  async function removeDemo() {
    if (
      !window.confirm(
        "Remove ALL fictional demo brands and their conversations? Real client brands will not be touched."
      )
    ) {
      return;
    }
    setBusy(true);
    try {
      await api("/api/settings/demo", { method: "DELETE" });
      await load();
      setMessage("Demo brands removed");
    } finally {
      setBusy(false);
    }
  }

  async function reseedDemo() {
    if (
      !window.confirm(
        "Delete existing demo brands and recreate the 3 fictional demo brands? Real brands stay."
      )
    ) {
      return;
    }
    setBusy(true);
    try {
      await api("/api/settings/demo/reseed", { method: "POST" });
      await load();
      setMessage("Demo brands reseeded");
    } finally {
      setBusy(false);
    }
  }

  async function seedDemo() {
    setBusy(true);
    try {
      await api("/api/settings/demo/seed", { method: "POST" });
      await load();
      setMessage("Demo seed checked");
    } finally {
      setBusy(false);
    }
  }

  async function seedDerien() {
    setBusy(true);
    try {
      await api("/api/settings/derien-poc/seed", { method: "POST" });
      await load();
      setMessage("De Rien POC seed checked");
    } finally {
      setBusy(false);
    }
  }

  async function reseedDerien() {
    if (
      !window.confirm(
        "Delete and recreate the De Rien POC brand (knowledge, personality, simulated inbox)? Other brands stay."
      )
    ) {
      return;
    }
    setBusy(true);
    try {
      await api("/api/settings/derien-poc/reseed", { method: "POST" });
      await load();
      setMessage("De Rien POC reseeded");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div>
      <div className="page-header">
        <div>
          <h1>Settings</h1>
          <p>
            Agency admin settings. Demo data and Meta setup live here. Emergency shutdown is global only.
          </p>
        </div>
      </div>

      {message ? <p style={{ color: "var(--accent)" }}>{message}</p> : null}

      <div className="panel">
        <h2>Connection status</h2>
        {config ? (
          <table className="table">
            <tbody>
              <tr>
                <td>Environment</td>
                <td>{config.app_env}</td>
              </tr>
              <tr>
                <td>Meta app</td>
                <td>
                  {config.meta_configured
                    ? "Configured"
                    : "Not configured yet — see Meta setup below"}
                </td>
              </tr>
              <tr>
                <td>AI</td>
                <td>
                  {config.ai_provider} / {config.ai_model} —{" "}
                  {config.ai_using_demo_adapter
                    ? "demo adapter (set AI_PROVIDER=groq + AI_API_KEY in .env for live Groq)"
                    : config.ai_key_configured
                      ? "live provider (key configured)"
                      : "provider selected but API key missing — replies will escalate"}
                  <div className="meta" style={{ marginTop: "0.35rem" }}>
                    Fallback: {config.ai_fallback_provider || "none"}
                    {config.ai_fallback_provider === "gemini"
                      ? config.gemini_key_configured
                        ? ` (${config.gemini_model || "gemini"} key configured)`
                        : " (add GEMINI_API_KEY in .env for free-tier backup)"
                      : ""}
                  </div>
                  <div className="meta" style={{ marginTop: "0.35rem" }}>
                    Free-tier usage: {config.ai_requests_last_minute ?? 0}/
                    {config.ai_max_requests_per_minute ?? "—"} req/min ·{" "}
                    {config.ai_requests_today ?? 0} today
                    {config.ai_rate_limited ? " · primary rate limited" : ""}
                  </div>
                </td>
              </tr>
              <tr>
                <td>SMTP</td>
                <td>
                  {config.smtp_configured ? "Configured" : "Console fallback"} →{" "}
                  {config.escalation_notify_email}
                </td>
              </tr>
              <tr>
                <td>Demo brands</td>
                <td>{config.demo_brand_count} fictional brand(s) loaded</td>
              </tr>
            </tbody>
          </table>
        ) : null}
      </div>

      <div className="panel">
        <h2>Meta setup (when you are ready)</h2>
        <p>
          Real Meta OAuth is built into the app. Leave it unconfigured until you finish Meta Developer
          setup. The demo brands work without Meta credentials.
        </p>
        {meta ? (
          <>
            <table className="table">
              <tbody>
                <tr>
                  <td>Status</td>
                  <td>
                    <span className={`badge ${meta.configured ? "active" : "draft"}`}>
                      {meta.configured ? "Ready to connect" : "Waiting for credentials"}
                    </span>
                  </td>
                </tr>
                <tr>
                  <td>App ID</td>
                  <td>{meta.app_id_set ? "Set in .env" : "Missing META_APP_ID"}</td>
                </tr>
                <tr>
                  <td>App Secret</td>
                  <td>{meta.app_secret_set ? "Set in .env" : "Missing META_APP_SECRET"}</td>
                </tr>
                <tr>
                  <td>OAuth redirect URI</td>
                  <td>
                    <code>{meta.redirect_uri}</code>
                  </td>
                </tr>
                <tr>
                  <td>Webhook URL</td>
                  <td>
                    <code>{meta.webhook_url}</code>
                  </td>
                </tr>
                <tr>
                  <td>Verify token</td>
                  <td>
                    {meta.webhook_verify_token_set
                      ? "Set in server .env (value never shown)"
                      : "Not set — add META_WEBHOOK_VERIFY_TOKEN to .env"}
                  </td>
                </tr>
                <tr>
                  <td>API version</td>
                  <td>{meta.api_version}</td>
                </tr>
              </tbody>
            </table>
            <h3 style={{ fontFamily: "var(--font-display)", marginTop: "1.25rem" }}>
              Click-by-click checklist
            </h3>
            <ol style={{ color: "var(--text-muted)", paddingLeft: "1.25rem", lineHeight: 1.7 }}>
              {meta.steps.map((step, i) => (
                <li key={i}>{step}</li>
              ))}
            </ol>
            <p style={{ fontSize: "0.9rem" }}>
              Scopes requested: <code>{meta.scopes.join(", ")}</code>
            </p>
          </>
        ) : null}
      </div>

      <div className="panel">
        <h2>De Rien Skincare POC</h2>
        <p>
          {derien?.note ||
            "Primary real-brand proof of concept. Meta stays simulated until credentials are connected."}
        </p>
        {derien?.present ? (
          <>
            <table className="table">
              <tbody>
                <tr>
                  <td>Brand</td>
                  <td>
                    {derien.name} <code>({derien.slug})</code>
                  </td>
                </tr>
                <tr>
                  <td>Website</td>
                  <td>
                    <a href={derien.website} target="_blank" rel="noreferrer">
                      {derien.website}
                    </a>
                  </td>
                </tr>
                <tr>
                  <td>Instagram</td>
                  <td>
                    <a href={derien.instagram} target="_blank" rel="noreferrer">
                      {derien.instagram}
                    </a>
                  </td>
                </tr>
                <tr>
                  <td>Personality</td>
                  <td>{derien.personality_name || "—"} (editable on brand page)</td>
                </tr>
                <tr>
                  <td>Knowledge items</td>
                  <td>
                    {derien.knowledge_count} total — {derien.approved_knowledge_count} approved,{" "}
                    {derien.pending_knowledge_count} pending approval (dynamic website extract)
                  </td>
                </tr>
                <tr>
                  <td>Knowledge sources</td>
                  <td>
                    {(derien.knowledge_sources || []).length === 0
                      ? "None registered"
                      : derien.knowledge_sources.map((s) => (
                          <div key={s.id}>
                            {s.kind}: {s.label || s.url}{" "}
                            <code>({s.status})</code>
                          </div>
                        ))}
                  </td>
                </tr>
                <tr>
                  <td>Social delivery</td>
                  <td>
                    {derien.poc_simulated
                      ? "Simulated locally — Meta not connected"
                      : "Live Meta path"}
                  </td>
                </tr>
              </tbody>
            </table>
            {derien.confirmation_needed.length > 0 ? (
              <>
                <h3 style={{ fontFamily: "var(--font-display)", marginTop: "1rem" }}>
                  Needs brand confirmation
                </h3>
                <ul style={{ color: "var(--text-muted)", lineHeight: 1.6 }}>
                  {derien.confirmation_needed.map((item, i) => (
                    <li key={i}>{item}</li>
                  ))}
                </ul>
              </>
            ) : null}
          </>
        ) : (
          <p>De Rien POC is not loaded yet.</p>
        )}
        <div className="row-actions">
          <button className="btn secondary" type="button" disabled={busy} onClick={() => void seedDerien()}>
            Seed De Rien POC
          </button>
          <button className="btn secondary" type="button" disabled={busy} onClick={() => void reseedDerien()}>
            Reseed De Rien POC
          </button>
          <Link className="btn" to="/simulation-lab">
            Open Simulation Lab
          </Link>
        </div>
      </div>

      <div className="panel">
        <h2>Demo data</h2>
        <p>
          {demo?.note ||
            "Fictional brands labelled [DEMO]. Completely separate from real client brands (is_demo flag)."}
        </p>
        {demo && demo.brands.length > 0 ? (
          <ul style={{ color: "var(--text-muted)" }}>
            {demo.brands.map((b) => (
              <li key={b.id}>
                {b.name} <code>({b.slug})</code>
              </li>
            ))}
          </ul>
        ) : (
          <p>No demo brands currently loaded.</p>
        )}
        <div className="row-actions">
          <button className="btn secondary" type="button" disabled={busy} onClick={() => void seedDemo()}>
            Seed demo (if missing)
          </button>
          <button className="btn secondary" type="button" disabled={busy} onClick={() => void reseedDemo()}>
            Reseed demo brands
          </button>
          <button className="btn danger" type="button" disabled={busy} onClick={() => void removeDemo()}>
            Remove all demo brands
          </button>
        </div>
      </div>

      <div className="panel">
        <h2>Emergency global shutdown</h2>
        <p>
          Stops AI replies for every brand immediately. Use only for incidents. Per-brand pause remains on
          each brand page.
        </p>
        {global?.emergency_shutdown ? (
          <div className="error" style={{ marginBottom: "1rem" }}>
            ACTIVE: {global.emergency_shutdown_reason || "Emergency shutdown enabled"}
          </div>
        ) : null}
        <div className="field">
          <label htmlFor="reason">Reason</label>
          <input id="reason" value={reason} onChange={(e) => setReason(e.target.value)} />
        </div>
        <div className="row-actions">
          <button className="btn danger" type="button" onClick={() => void toggleEmergency(true)}>
            Enable emergency shutdown
          </button>
          <button className="btn secondary" type="button" onClick={() => void toggleEmergency(false)}>
            Clear shutdown
          </button>
        </div>
      </div>

      <div className="panel">
        <h2>Multi-factor authentication (TOTP)</h2>
        <p style={{ color: "var(--text-muted)" }}>
          {mfaEnabled
            ? "MFA is enabled for this admin account."
            : "Add an authenticator app for stronger admin login security."}
          {mfaRequired ? " MFA is required by server policy." : ""}
        </p>
        {!mfaEnabled ? (
          <div className="row-actions">
            <button
              className="btn"
              type="button"
              onClick={() =>
                void (async () => {
                  const setup = await api<{ otpauth_uri: string; secret: string }>(
                    "/api/auth/mfa/setup",
                    { method: "POST" },
                  );
                  setMfaUri(setup.otpauth_uri);
                  setMfaSecret(setup.secret);
                  setMessage("Scan the otpauth URI / enter the secret in your authenticator, then confirm.");
                })()
              }
            >
              Start MFA setup
            </button>
          </div>
        ) : null}
        {mfaSecret ? (
          <div style={{ marginTop: "1rem" }}>
            <p>
              Secret (once): <code>{mfaSecret}</code>
            </p>
            <p style={{ wordBreak: "break-all", fontSize: "0.85rem" }}>
              <code>{mfaUri}</code>
            </p>
            <div className="field">
              <label htmlFor="mfa-confirm">Confirm code</label>
              <input
                id="mfa-confirm"
                value={mfaCode}
                onChange={(e) => setMfaCode(e.target.value)}
                minLength={6}
                maxLength={8}
              />
            </div>
            <button
              className="btn"
              type="button"
              onClick={() =>
                void (async () => {
                  await api("/api/auth/mfa/enable", {
                    method: "POST",
                    body: JSON.stringify({ code: mfaCode }),
                  });
                  setMfaEnabled(true);
                  setMfaSecret("");
                  setMfaUri("");
                  setMfaCode("");
                  setMessage("MFA enabled");
                })()
              }
            >
              Enable MFA
            </button>
          </div>
        ) : null}
      </div>

      <div className="panel">
        <h2>Change password</h2>
        <form onSubmit={(e) => void changePassword(e)}>
          <div className="field">
            <label htmlFor="current">Current password</label>
            <input
              id="current"
              type="password"
              value={currentPassword}
              onChange={(e) => setCurrentPassword(e.target.value)}
              required
            />
          </div>
          <div className="field">
            <label htmlFor="new">New password</label>
            <input
              id="new"
              type="password"
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              required
              minLength={12}
            />
          </div>
          <button className="btn" type="submit">
            Update password
          </button>
        </form>
      </div>
    </div>
  );
}
