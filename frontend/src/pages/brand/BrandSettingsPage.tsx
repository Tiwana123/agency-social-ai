import { FormEvent, useEffect, useState } from "react";
import { useNavigate, useOutletContext, useParams } from "react-router-dom";
import { api } from "../../api/client";
import type { Brand } from "../../types";

export function BrandSettingsPage() {
  const { brandId } = useParams();
  const navigate = useNavigate();
  const ctx = useOutletContext<{ brand: Brand | null; setBrand: (b: Brand) => void }>();
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [website, setWebsite] = useState("");
  const [timezone, setTimezone] = useState("UTC");

  useEffect(() => {
    if (!ctx.brand) return;
    setName(ctx.brand.name);
    setDescription(ctx.brand.description || "");
    setWebsite(ctx.brand.website_url || "");
    setTimezone(ctx.brand.timezone || "UTC");
  }, [ctx.brand]);

  async function save(e: FormEvent) {
    e.preventDefault();
    if (!brandId) return;
    const updated = await api<Brand>(`/api/brands/${brandId}`, {
      method: "PATCH",
      body: JSON.stringify({
        name,
        description,
        website_url: website || null,
        timezone,
      }),
    });
    ctx.setBrand(updated);
  }

  async function remove() {
    if (!brandId) return;
    if (!window.confirm("Delete this brand and all its isolated data?")) return;
    await api(`/api/brands/${brandId}`, { method: "DELETE" });
    navigate("/brands");
  }

  return (
    <div>
      <div className="panel">
        <h2>Brand settings</h2>
        <form onSubmit={(e) => void save(e)}>
          <div className="field">
            <label htmlFor="name">Name</label>
            <input id="name" value={name} onChange={(e) => setName(e.target.value)} required />
          </div>
          <div className="field">
            <label htmlFor="description">Description</label>
            <textarea
              id="description"
              value={description}
              onChange={(e) => setDescription(e.target.value)}
            />
          </div>
          <div className="field">
            <label htmlFor="website">Website</label>
            <input id="website" value={website} onChange={(e) => setWebsite(e.target.value)} />
          </div>
          <div className="field">
            <label htmlFor="timezone">Timezone</label>
            <input id="timezone" value={timezone} onChange={(e) => setTimezone(e.target.value)} />
          </div>
          <button className="btn" type="submit">
            Save
          </button>
        </form>
      </div>
      <div className="panel">
        <h2>Danger zone</h2>
        <button className="btn danger" type="button" onClick={() => void remove()}>
          Delete brand
        </button>
      </div>
    </div>
  );
}
