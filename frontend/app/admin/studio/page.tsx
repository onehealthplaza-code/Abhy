"use client";
import { useCallback, useEffect, useState } from "react";
import { Badge, Button, Card, ErrorNote, Field, Input, PageHeader, Select, StatusBadge, Table, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { dateTime, label } from "@/lib/format";
import { useSession } from "@/lib/session";

type Asset = { id: number; title: string; kind: string; body: string; has_file: boolean; owner: string; license: string; source: string; source_reference: string;
  product_id: number | null; version: number; review_status: string; review_notes: string; updated_at: string };
const KINDS = ["text", "image", "infographic", "slide", "video_script", "ad_copy", "email", "social", "seo", "translation", "other"];

export default function Studio() {
  const { can } = useSession();
  const [assets, setAssets] = useState<Asset[]>([]);
  const [products, setProducts] = useState<{ id: number; title: string }[]>([]);
  const [filter, setFilter] = useState({ review_status: "", kind: "" });
  const [sel, setSel] = useState<Asset | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const load = useCallback(() => {
    const q = new URLSearchParams(Object.entries(filter).filter(([, v]) => v));
    api<Asset[]>(`/api/admin/assets?${q}`).then(setAssets).catch(setErr);
  }, [filter]);
  useEffect(() => { load(); api<{ items: { id: number; title: string }[] }>("/api/admin/products").then((r) => setProducts(r.items)).catch(() => {}); }, [load]);
  const pname = (id: number | null) => products.find((p) => p.id === id)?.title || "—";
  return (
    <>
      <PageHeader title="AI Content & Creative Studio" subtitle="Reusable asset library with ownership, licensing, versions and a mandatory accuracy/originality/licence review." />
      <div className="grid gap-6 lg:grid-cols-[1fr_380px]">
        <div>
          <div className="mb-4 flex gap-2">
            <Select className="!w-44" value={filter.review_status} onChange={(e) => setFilter({ ...filter, review_status: e.target.value })}><option value="">All reviews</option><option value="unreviewed">Unreviewed</option><option value="approved">Approved</option><option value="rejected">Rejected</option></Select>
            <Select className="!w-44" value={filter.kind} onChange={(e) => setFilter({ ...filter, kind: e.target.value })}><option value="">All kinds</option>{KINDS.map((k) => <option key={k} value={k}>{label(k)}</option>)}</Select>
          </div>
          <ErrorNote error={err} />
          <Card><Table head={["Asset", "Kind", "Source", "Product", "Version", "Review", "Updated"]} empty={!assets.length}>
            {assets.map((a) => <tr key={a.id} onClick={() => setSel(a)} className={`cursor-pointer hover:bg-paper ${sel?.id === a.id ? "bg-brand-50/50" : ""}`}>
              <td className="px-3 py-2 font-medium">{a.title}</td><td className="px-3 py-2">{label(a.kind)}</td><td className="px-3 py-2"><Badge tone={a.source === "ai" ? "violet" : "gray"}>{label(a.source)}</Badge></td>
              <td className="px-3 py-2 text-ink-3">{pname(a.product_id)}</td><td className="px-3 py-2">v{a.version}</td><td className="px-3 py-2"><StatusBadge status={a.review_status} /></td><td className="px-3 py-2 text-ink-3">{dateTime(a.updated_at)}</td></tr>)}
          </Table></Card>
        </div>
        <div className="space-y-6">
          {sel ? <Review a={sel} canReview={can("assets:review")} onDone={() => { setSel(null); load(); }} productName={pname(sel.product_id)} /> :
            can("assets:write") && <NewAsset products={products} onDone={load} />}
        </div>
      </div>
    </>
  );
}

function NewAsset({ products, onDone }: { products: { id: number; title: string }[]; onDone: () => void }) {
  const blank = { title: "", kind: "text", body: "", owner: "NEXORA AI", license: "Proprietary - all rights reserved", source: "human", source_reference: "", product_id: "" };
  const [f, setF] = useState(blank);
  const [file, setFile] = useState<File | null>(null);
  const [err, setErr] = useState<unknown>(null);
  return (
    <Card title="Add asset"><form className="space-y-3" onSubmit={async (e) => {
      e.preventDefault(); setErr(null);
      const fd = new FormData(); Object.entries(f).forEach(([k, v]) => v !== "" && fd.set(k, v)); if (file) fd.set("file", file);
      try { await api("/api/admin/assets", { method: "POST", body: fd }); setF(blank); setFile(null); onDone(); } catch (x) { setErr(x); }
    }}>
      <Field label="Title"><Input required value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} /></Field>
      <div className="grid grid-cols-2 gap-3"><Field label="Kind"><Select value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })}>{KINDS.map((k) => <option key={k} value={k}>{label(k)}</option>)}</Select></Field>
        <Field label="Source"><Select value={f.source} onChange={(e) => setF({ ...f, source: e.target.value })}><option value="human">Human-made</option><option value="ai">AI-generated</option><option value="licensed_stock">Licensed stock</option></Select></Field></div>
      <Field label="Linked product"><Select value={f.product_id} onChange={(e) => setF({ ...f, product_id: e.target.value })}><option value="">None</option>{products.map((p) => <option key={p.id} value={p.id}>{p.title}</option>)}</Select></Field>
      <Field label="Text content"><Textarea value={f.body} onChange={(e) => setF({ ...f, body: e.target.value })} /></Field>
      <Field label="File (optional)"><input type="file" onChange={(e) => setFile(e.target.files?.[0] || null)} className="text-sm" /></Field>
      <Field label="Owner"><Input value={f.owner} onChange={(e) => setF({ ...f, owner: e.target.value })} /></Field>
      <Field label="Licence"><Input value={f.license} onChange={(e) => setF({ ...f, license: e.target.value })} /></Field>
      <Field label="Source reference / licence ID" hint="Required for licensed stock. For AI assets, record model and prompt reference."><Input value={f.source_reference} onChange={(e) => setF({ ...f, source_reference: e.target.value })} /></Field>
      <ErrorNote error={err} /><Button type="submit">Add to library</Button>
    </form></Card>
  );
}

function Review({ a, canReview, onDone, productName }: { a: Asset; canReview: boolean; onDone: () => void; productName: string }) {
  const [c, setC] = useState({ factual_accuracy_checked: false, originality_checked: false, license_verified: false, notes: "" });
  const [err, setErr] = useState<unknown>(null);
  const decide = async (decision: string) => {
    setErr(null);
    try { await api(`/api/admin/assets/${a.id}/review`, { method: "POST", json: { decision, ...c } }); onDone(); } catch (x) { setErr(x); }
  };
  return (
    <Card title={a.title} action={<button onClick={onDone} className="text-xs text-ink-3">Close</button>}>
      <dl className="space-y-1 text-sm"><div><dt className="inline text-ink-3">Owner: </dt><dd className="inline">{a.owner}</dd></div><div><dt className="inline text-ink-3">Licence: </dt><dd className="inline">{a.license}</dd></div>
        <div><dt className="inline text-ink-3">Source: </dt><dd className="inline">{label(a.source)} {a.source_reference && `(${a.source_reference})`}</dd></div><div><dt className="inline text-ink-3">Product: </dt><dd className="inline">{productName}</dd></div></dl>
      {a.body && <pre className="mt-3 max-h-56 overflow-auto whitespace-pre-wrap rounded-md bg-paper p-3 text-xs">{a.body}</pre>}
      {a.has_file && <a href={`/api/admin/assets/${a.id}/file`} target="_blank" rel="noreferrer" className="mt-2 inline-block text-sm text-brand-700">Open file ↗</a>}
      {a.review_notes && <p className="mt-2 text-sm text-ink-2">Review notes: {a.review_notes}</p>}
      {canReview && <div className="mt-4 space-y-2 border-t border-line pt-4"><p className="text-sm font-semibold">Review</p>
        {([["factual_accuracy_checked", "Facts checked against sources"], ["originality_checked", "Original — not copied from others' work"], ["license_verified", "Licence & ownership verified"]] as const).map(([k, l]) =>
          <label key={k} className="flex items-center gap-2 text-sm"><input type="checkbox" checked={c[k]} onChange={(e) => setC({ ...c, [k]: e.target.checked })} className="accent-brand-600" />{l}</label>)}
        <Textarea placeholder="Notes" value={c.notes} onChange={(e) => setC({ ...c, notes: e.target.value })} className="min-h-16" />
        <ErrorNote error={err} />
        <div className="flex gap-2"><Button size="sm" onClick={() => decide("approved")}>Approve</Button><Button size="sm" variant="danger" onClick={() => decide("rejected")}>Reject</Button></div></div>}
    </Card>
  );
}
