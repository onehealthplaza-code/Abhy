"use client";
import { useCallback, useEffect, useState } from "react";
import { Button, Card, ErrorNote, Field, Input, PageHeader, SampleBadge, Select, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { useSession } from "@/lib/session";
import type { Category } from "@/lib/types";

type Brand = { id: number; name: string; slug: string; logo_url: string | null; colors: string[]; typography: string; guidelines: string; target_audience: string; positioning: string; is_sample: boolean; product_count: number };

export default function Catalog() {
  const { can } = useSession();
  const [brands, setBrands] = useState<Brand[]>([]);
  const [cats, setCats] = useState<Category[]>([]);
  const [edit, setEdit] = useState<Partial<Brand> | null>(null);
  const [cat, setCat] = useState({ name: "", parent_id: "", description: "" });
  const [err, setErr] = useState<unknown>(null);
  const load = useCallback(() => { api<Brand[]>("/api/admin/brands").then(setBrands).catch(setErr); api<Category[]>("/api/admin/categories").then(setCats).catch(setErr); }, []);
  useEffect(() => { load(); }, [load]);
  const saveBrand = async (e: React.FormEvent) => {
    e.preventDefault(); setErr(null);
    const body = { name: edit?.name, logo_url: edit?.logo_url || null, colors: edit?.colors || [], typography: edit?.typography || "", guidelines: edit?.guidelines || "", target_audience: edit?.target_audience || "", positioning: edit?.positioning || "" };
    try { await api(`/api/admin/brands${edit?.id ? `/${edit.id}` : ""}`, { method: edit?.id ? "PUT" : "POST", json: body }); setEdit(null); load(); } catch (x) { setErr(x); }
  };
  return (
    <>
      <PageHeader title="Brands & Catalog" subtitle="Multiple brands and a category tree under one company. Products, bundles, upsells and pricing are managed per product in the Factory."
        actions={can("catalog:write") && <Button onClick={() => setEdit({ colors: [] })}>New brand</Button>} />
      <ErrorNote error={err} />
      {edit && <Card className="mb-6" title={edit.id ? `Edit ${edit.name}` : "New brand"}><form onSubmit={saveBrand} className="grid gap-4 md:grid-cols-2">
        <Field label="Brand name"><Input required value={edit.name || ""} onChange={(e) => setEdit({ ...edit, name: e.target.value })} /></Field>
        <Field label="Logo URL"><Input value={edit.logo_url || ""} onChange={(e) => setEdit({ ...edit, logo_url: e.target.value })} /></Field>
        <Field label="Brand colours (hex, comma-separated)"><Input value={(edit.colors || []).join(", ")} onChange={(e) => setEdit({ ...edit, colors: e.target.value.split(",").map((c) => c.trim()).filter(Boolean) })} /></Field>
        <Field label="Typography"><Input value={edit.typography || ""} onChange={(e) => setEdit({ ...edit, typography: e.target.value })} /></Field>
        <Field label="Target audience"><Textarea value={edit.target_audience || ""} onChange={(e) => setEdit({ ...edit, target_audience: e.target.value })} /></Field>
        <Field label="Positioning"><Textarea value={edit.positioning || ""} onChange={(e) => setEdit({ ...edit, positioning: e.target.value })} /></Field>
        <div className="md:col-span-2"><Field label="Brand guidelines (used by Brand & Design agents)"><Textarea className="min-h-32" value={edit.guidelines || ""} onChange={(e) => setEdit({ ...edit, guidelines: e.target.value })} /></Field></div>
        <div className="flex gap-2"><Button type="submit">Save brand</Button><Button type="button" variant="ghost" onClick={() => setEdit(null)}>Cancel</Button></div>
      </form></Card>}
      <div className="grid gap-6 lg:grid-cols-[2fr_1fr]">
        <div className="grid gap-4 md:grid-cols-2">{brands.map((b) => (
          <Card key={b.id} title={<span className="flex items-center gap-2">{b.name}{b.is_sample && <SampleBadge />}</span>} action={can("catalog:write") && <button className="text-xs text-brand-700" onClick={() => setEdit(b)}>Edit</button>}>
            <div className="mb-3 flex gap-1.5">{b.colors.map((c) => <span key={c} className="h-6 w-6 rounded-md border border-line" style={{ background: c }} title={c} />)}</div>
            <p className="text-sm text-ink-2">{b.positioning}</p><p className="mt-2 text-xs text-ink-3">Audience: {b.target_audience || "—"}</p>
            <p className="text-xs text-ink-3">Type: {b.typography || "—"} · {b.product_count} product(s)</p>
          </Card>))}</div>
        <Card title="Categories">
          <ul className="mb-5 space-y-1 text-sm">{cats.filter((c) => !c.parent_id).map((c) => <li key={c.id}><span className="font-medium">{c.name}</span>
            <ul className="ml-4">{cats.filter((s) => s.parent_id === c.id).map((s) => <li key={s.id} className="text-ink-2">↳ {s.name}</li>)}</ul></li>)}</ul>
          {can("catalog:write") && <form className="space-y-3 border-t border-line pt-4" onSubmit={async (e) => {
            e.preventDefault(); setErr(null);
            try { await api("/api/admin/categories", { method: "POST", json: { ...cat, parent_id: cat.parent_id ? Number(cat.parent_id) : null } }); setCat({ name: "", parent_id: "", description: "" }); load(); } catch (x) { setErr(x); }
          }}>
            <Field label="New category"><Input required value={cat.name} onChange={(e) => setCat({ ...cat, name: e.target.value })} /></Field>
            <Field label="Parent (for a subcategory)"><Select value={cat.parent_id} onChange={(e) => setCat({ ...cat, parent_id: e.target.value })}><option value="">Top level</option>{cats.filter((c) => !c.parent_id).map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</Select></Field>
            <Field label="Description"><Input value={cat.description} onChange={(e) => setCat({ ...cat, description: e.target.value })} /></Field>
            <Button type="submit" size="sm">Add category</Button></form>}
        </Card>
      </div>
    </>
  );
}
