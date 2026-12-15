import { FormEvent, useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { api } from "../../api/client";
import type { Personality } from "../../types";

export function PersonalityPage() {
  const { brandId } = useParams();
  const [form, setForm] = useState<Partial<Personality>>({});
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    if (!brandId) return;
    void api<Personality>(`/api/brands/${brandId}/personality`).then(setForm);
  }, [brandId]);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    if (!brandId) return;
    const updated = await api<Personality>(`/api/brands/${brandId}/personality`, {
      method: "PUT",
      body: JSON.stringify({
        display_name: form.display_name,
        tone: form.tone,
        voice_guidelines: form.voice_guidelines,
        do_list: form.do_list,
        dont_list: form.dont_list,
        language: form.language,
        system_prompt_extra: form.system_prompt_extra,
        emoji_policy: form.emoji_policy,
      }),
    });
    setForm(updated);
    setSaved(true);
  }

  function set<K extends keyof Personality>(key: K, value: Personality[K]) {
    setForm((prev) => ({ ...prev, [key]: value }));
    setSaved(false);
  }

  return (
    <div className="panel">
      <h2>AI Personality</h2>
      <p>Per-brand voice only. Never shared across brands.</p>
      {saved ? <p style={{ color: "var(--accent)" }}>Saved</p> : null}
      <form onSubmit={(e) => void onSubmit(e)}>
        {(
          [
            ["display_name", "Display name"],
            ["tone", "Tone"],
            ["language", "Language"],
            ["emoji_policy", "Emoji policy"],
          ] as const
        ).map(([key, label]) => (
          <div className="field" key={key}>
            <label htmlFor={key}>{label}</label>
            <input
              id={key}
              value={(form[key] as string) || ""}
              onChange={(e) => set(key, e.target.value)}
            />
          </div>
        ))}
        {(
          [
            ["voice_guidelines", "Voice guidelines"],
            ["do_list", "Do"],
            ["dont_list", "Don't"],
            ["system_prompt_extra", "Extra system instructions"],
          ] as const
        ).map(([key, label]) => (
          <div className="field" key={key}>
            <label htmlFor={key}>{label}</label>
            <textarea
              id={key}
              value={(form[key] as string) || ""}
              onChange={(e) => set(key, e.target.value)}
            />
          </div>
        ))}
        <button className="btn" type="submit">
          Save personality
        </button>
      </form>
    </div>
  );
}
