import { FormEvent, useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { api } from "../../api/client";
import type { BrandAutomation } from "../../types";

export function BrandAutomationPage() {
  const { brandId } = useParams();
  const [form, setForm] = useState<Partial<BrandAutomation>>({});
  const [keywords, setKeywords] = useState("");
  const [spam, setSpam] = useState("");
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    if (!brandId) return;
    void api<BrandAutomation>(`/api/brands/${brandId}/automation`).then((data) => {
      setForm(data);
      setKeywords((data.comment_keywords || []).join(", "));
      setSpam((data.spam_keywords || []).join(", "));
    });
  }, [brandId]);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    if (!brandId) return;
    const updated = await api<BrandAutomation>(`/api/brands/${brandId}/automation`, {
      method: "PUT",
      body: JSON.stringify({
        automation_enabled: form.automation_enabled,
        reply_to_dms: form.reply_to_dms,
        reply_to_comments: form.reply_to_comments,
        moderate_comments: form.moderate_comments,
        keyword_comment_to_dm: form.keyword_comment_to_dm,
        holding_message: form.holding_message,
        grouping_window_seconds: form.grouping_window_seconds,
        comment_keywords: keywords
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean),
        spam_keywords: spam
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean),
      }),
    });
    setForm(updated);
    setSaved(true);
  }

  return (
    <div className="panel">
      <h2>Automation</h2>
      <p>Per-brand controls. Global emergency shutdown is only in agency Settings.</p>
      {saved ? <p style={{ color: "var(--accent)" }}>Saved</p> : null}
      <form onSubmit={(e) => void onSubmit(e)}>
        {(
          [
            ["automation_enabled", "Automation enabled"],
            ["reply_to_dms", "Reply to DMs"],
            ["reply_to_comments", "Reply to comments"],
            ["moderate_comments", "Moderate comments (hide spam, never delete)"],
            ["keyword_comment_to_dm", "Keyword comment-to-DM"],
          ] as const
        ).map(([key, label]) => (
          <label
            key={key}
            style={{ display: "flex", gap: "0.6rem", alignItems: "center", marginBottom: "0.75rem" }}
          >
            <input
              type="checkbox"
              checked={Boolean(form[key])}
              onChange={(e) => {
                setForm((prev) => ({ ...prev, [key]: e.target.checked }));
                setSaved(false);
              }}
            />
            {label}
          </label>
        ))}
        <div className="field">
          <label htmlFor="holding">Holding message</label>
          <textarea
            id="holding"
            value={form.holding_message || ""}
            onChange={(e) => {
              setForm((prev) => ({ ...prev, holding_message: e.target.value }));
              setSaved(false);
            }}
          />
        </div>
        <div className="field">
          <label htmlFor="window">Grouping window (seconds)</label>
          <input
            id="window"
            type="number"
            min={5}
            max={300}
            value={form.grouping_window_seconds ?? 45}
            onChange={(e) => {
              setForm((prev) => ({
                ...prev,
                grouping_window_seconds: Number(e.target.value),
              }));
              setSaved(false);
            }}
          />
        </div>
        <div className="field">
          <label htmlFor="keywords">Comment-to-DM keywords (comma-separated)</label>
          <input id="keywords" value={keywords} onChange={(e) => setKeywords(e.target.value)} />
        </div>
        <div className="field">
          <label htmlFor="spam">Spam keywords to hide (comma-separated)</label>
          <input id="spam" value={spam} onChange={(e) => setSpam(e.target.value)} />
        </div>
        <button className="btn" type="submit">
          Save automation
        </button>
      </form>
    </div>
  );
}
