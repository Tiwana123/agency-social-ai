import { FormEvent, useEffect, useState } from "react";
import { api } from "../api/client";

interface AppConfig {
  app_name: string;
  app_env: string;
  meta_configured: boolean;
  ai_provider: string;
  ai_model: string;
  ai_key_configured: boolean;
  smtp_configured: boolean;
  escalation_notify_email: string;
}

interface GlobalSettings {
  global_automation_enabled: boolean;
  emergency_shutdown: boolean;
  emergency_shutdown_reason: string | null;
}

export function SettingsPage() {
  const [config, setConfig] = useState<AppConfig | null>(null);
  const [global, setGlobal] = useState<GlobalSettings | null>(null);
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [message, setMessage] = useState("");
  const [reason, setReason] = useState("Manual emergency stop");

  async function load() {
    setConfig(await api<AppConfig>("/api/settings/app-config"));
    setGlobal(await api<GlobalSettings>("/api/settings/global"));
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

  return (
    <div>
      <div className="page-header">
        <div>
          <h1>Settings</h1>
          <p>
            Agency admin settings. Emergency global shutdown lives here only — not on brand pages.
          </p>
        </div>
      </div>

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
                <td>{config.meta_configured ? "Configured" : "Missing META_APP_ID / SECRET"}</td>
              </tr>
              <tr>
                <td>AI</td>
                <td>
                  {config.ai_provider} / {config.ai_model} —{" "}
                  {config.ai_key_configured ? "key set" : "AI_API_KEY missing"}
                </td>
              </tr>
              <tr>
                <td>SMTP</td>
                <td>
                  {config.smtp_configured ? "Configured" : "Console fallback"} →{" "}
                  {config.escalation_notify_email}
                </td>
              </tr>
            </tbody>
          </table>
        ) : null}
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
        <h2>Change password</h2>
        {message ? <p style={{ color: "var(--accent)" }}>{message}</p> : null}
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
              minLength={10}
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
