import { FormEvent, useState } from "react";
import { Navigate } from "react-router-dom";
import { ApiError } from "../api/client";
import { useAuth } from "../hooks/useAuth";

export function LoginPage() {
  const { admin, loading, login, verifyMfa } = useAuth();
  const [email, setEmail] = useState("admin@example.com");
  const [password, setPassword] = useState("");
  const [mfaToken, setMfaToken] = useState<string | null>(null);
  const [mfaCode, setMfaCode] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  if (!loading && admin) return <Navigate to="/" replace />;

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      if (mfaToken) {
        await verifyMfa(mfaToken, mfaCode);
        return;
      }
      const result = await login(email, password);
      if (result.mfaRequired && result.mfaToken) {
        setMfaToken(result.mfaToken);
        setMfaCode("");
      }
    } catch (err) {
      setError(err instanceof ApiError ? String(err.detail) : "Login failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="login-page">
      <form className="login-card" onSubmit={(e) => void onSubmit(e)}>
        <div className="logo">A-clan Social AI</div>
        <p>Sign in to the agency workspace. Client logins are not available.</p>
        {error ? <div className="error">{error}</div> : null}
        {!mfaToken ? (
          <>
            <div className="field">
              <label htmlFor="email">Email</label>
              <input
                id="email"
                type="email"
                autoComplete="username"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                required
              />
            </div>
            <div className="field">
              <label htmlFor="password">Password</label>
              <input
                id="password"
                type="password"
                autoComplete="current-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
                minLength={8}
              />
            </div>
          </>
        ) : (
          <div className="field">
            <label htmlFor="mfa">Authenticator code</label>
            <input
              id="mfa"
              type="text"
              inputMode="numeric"
              autoComplete="one-time-code"
              value={mfaCode}
              onChange={(e) => setMfaCode(e.target.value)}
              required
              minLength={6}
              maxLength={8}
              pattern="[0-9]{6,8}"
            />
          </div>
        )}
        <button className="btn" type="submit" disabled={busy}>
          {busy ? "Please wait…" : mfaToken ? "Verify MFA" : "Sign in"}
        </button>
        {mfaToken ? (
          <button
            className="btn"
            type="button"
            style={{ marginTop: "0.5rem", background: "transparent", color: "inherit" }}
            onClick={() => {
              setMfaToken(null);
              setMfaCode("");
            }}
          >
            Back
          </button>
        ) : null}
      </form>
    </div>
  );
}
