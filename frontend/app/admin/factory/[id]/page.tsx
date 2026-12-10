"use client";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { Cover } from "@/components/Cover";
import { Badge, Button, Card, ErrorNote, Field, Input, Notice, SampleBadge, Select, StatusBadge, Table, Tabs, Textarea, cx } from "@/components/ui";
import { api } from "@/lib/api";
import { bytes, dateTime, label, money } from "@/lib/format";
import { useSession } from "@/lib/session";
import type { Category, FileInfo, Price } from "@/lib/types";

type Product = {
  id: number; slug: string; title: string; subtitle: string; description: string; workspace: string; stage: string; version: number; lock_version: number;
  brand_id: number | null; category_id: number | null; tags: string[]; target_market: string; customer_persona: string; market_research: string;
  production_brief: string; outline: string; content: string; benefits: string[]; contents_list: string[]; faq: { q: string; a: string }[];
  cover_url: string | null; cover_color: string; language: string; formats: string[]; license_summary: string; is_featured: boolean;
  production_cost_cents: number; price_options: Price[]; files: FileInfo[]; is_sample: boolean;
  allowed_transitions: string[]; next_stage_check: { stage: string; ok: boolean; problems: string[] } | null; qc_checklist_items: string[];
};
type Run = { id: number; agent_key: string; task: string; status: string; output: Record<string, unknown>; error: string; model: string | null; tokens_in: number; tokens_out: number; cost_microusd: number; created_at: string };
const PIPE = ["idea", "research", "validation", "outline", "production", "design", "quality_control", "approval", "published"];
type TabKey = "overview" | "brief" | "content" | "listing" | "files" | "pricing" | "ai" | "history";

export default function ProductWorkspace() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const { can } = useSession();
  const [p, setP] = useState<Product | null>(null);
  const [draft, setDraft] = useState<Partial<Product>>({});
  const [tab, setTab] = useState<TabKey>("overview");
  const [err, setErr] = useState<unknown>(null);
  const [saved, setSaved] = useState<string | null>(null);
  const [brands, setBrands] = useState<{ id: number; name: string }[]>([]);
  const [cats, setCats] = useState<Category[]>([]);

  const load = useCallback(async () => {
    try { const x = await api<Product>(`/api/admin/products/${id}`); setP(x); setDraft({}); } catch (e) { setErr(e); }
  }, [id]);
  useEffect(() => { load(); api<{ id: number; name: string }[]>("/api/admin/brands").then(setBrands).catch(() => {}); api<Category[]>("/api/admin/categories").then(setCats).catch(() => {}); }, [load]);

  if (!p) return err ? <ErrorNote error={err} /> : <p className="text-ink-3">Loading…</p>;
  const editable = can("products:write") && p.stage !== "published";
  const v = <K extends keyof Product>(k: K): Product[K] => (k in draft ? (draft[k] as Product[K]) : p[k]);
  const set = <K extends keyof Product>(k: K, val: Product[K]) => setDraft((d) => ({ ...d, [k]: val }));
  const dirty = Object.keys(draft).length > 0;
  const save = async () => {
    setErr(null);
    try { const x = await api<Product>(`/api/admin/products/${p.id}`, { method: "PATCH", json: { lock_version: p.lock_version, ...draft } }); setSaved("Saved"); setTimeout(() => setSaved(null), 2000); await load(); void x; }
    catch (e) { setErr(e); }
  };

  return (
    <>
      <div className="mb-6 flex flex-wrap items-start justify-between gap-4">
        <div className="flex items-start gap-4">
          <div className="w-16"><Cover title={p.title} color={v("cover_color")} size="sm" className="!p-2 [&_p]:text-[7px] [&_span]:hidden" /></div>
          <div>
            <Link href="/admin/factory" className="text-xs text-ink-3 hover:underline">← Product Factory</Link>
            <h1 className="font-display text-2xl font-semibold tracking-tight">{p.title}</h1>
            <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-ink-3"><StatusBadge status={p.stage} /><span>{label(p.workspace)}</span><span>v{p.version}</span>
              {p.is_sample && <SampleBadge />}{p.stage === "published" && <Link href={`/products/${p.slug}`} className="text-brand-700 hover:underline">View in store ↗</Link>}</div>
          </div>
        </div>
        {editable && <div className="flex items-center gap-2">{saved && <span className="text-sm text-emerald-700">{saved}</span>}
          {dirty && <Button variant="ghost" onClick={() => setDraft({})}>Discard</Button>}<Button onClick={save} disabled={!dirty}>Save changes</Button></div>}
      </div>
      {p.stage === "published" && <div className="mb-4"><Notice>Published products are read-only so customers always receive what was approved. Archive and reopen to produce a new version.</Notice></div>}
      <ErrorNote error={err} />

      <ol className="mb-6 flex overflow-x-auto rounded-xl border border-line bg-white">
        {PIPE.map((s, i) => {
          const cur = PIPE.indexOf(p.stage);
          return <li key={s} className={cx("flex-1 whitespace-nowrap border-r border-line px-3 py-2.5 text-center text-xs last:border-r-0",
            i < cur ? "text-emerald-700" : i === cur ? "bg-brand-50 font-semibold text-brand-700" : "text-ink-3")}>{i < cur ? "✓ " : ""}{label(s)}</li>;
        })}
      </ol>

      <Tabs value={tab} onChange={setTab} tabs={[{ key: "overview", label: "Workflow" }, { key: "brief", label: "Research & brief" }, { key: "content", label: "Content" },
        { key: "listing", label: "Store listing" }, { key: "files", label: `Files (${p.files.length})` }, { key: "pricing", label: `Pricing (${p.price_options.length})` },
        { key: "ai", label: "AI production" }, { key: "history", label: "Versions & history" }]} />

      {tab === "overview" && <WorkflowPanel p={p} onDone={load} canApprove={can("products:approve")} canWrite={can("products:write")} onDeleted={() => router.push("/admin/factory")} />}

      {tab === "brief" && <Card><div className="grid gap-5 md:grid-cols-2">
        <Field label="Title"><Input disabled={!editable} value={v("title")} onChange={(e) => set("title", e.target.value)} /></Field>
        <Field label="Subtitle"><Input disabled={!editable} value={v("subtitle")} onChange={(e) => set("subtitle", e.target.value)} /></Field>
        <Field label="Brand"><Select disabled={!editable} value={v("brand_id") ?? ""} onChange={(e) => set("brand_id", e.target.value ? Number(e.target.value) : null)}>
          <option value="">No brand</option>{brands.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}</Select></Field>
        <Field label="Category"><Select disabled={!editable} value={v("category_id") ?? ""} onChange={(e) => set("category_id", e.target.value ? Number(e.target.value) : null)}>
          <option value="">Uncategorised</option>{cats.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</Select></Field>
        <Field label="Target market"><Textarea disabled={!editable} value={v("target_market")} onChange={(e) => set("target_market", e.target.value)} /></Field>
        <Field label="Customer persona"><Textarea disabled={!editable} value={v("customer_persona")} onChange={(e) => set("customer_persona", e.target.value)} /></Field>
        <Field label="Market research (cite sources and dates)"><Textarea disabled={!editable} className="min-h-48" value={v("market_research")} onChange={(e) => set("market_research", e.target.value)} /></Field>
        <Field label="Production brief"><Textarea disabled={!editable} className="min-h-48" value={v("production_brief")} onChange={(e) => set("production_brief", e.target.value)} /></Field>
        <Field label="Planned production budget (USD)"><Input disabled={!editable} type="number" min={0} value={v("production_cost_cents") / 100} onChange={(e) => set("production_cost_cents", Math.round(Number(e.target.value) * 100))} /></Field>
        <Field label="Tags (comma-separated)"><Input disabled={!editable} value={v("tags").join(", ")} onChange={(e) => set("tags", e.target.value.split(",").map((t) => t.trim()).filter(Boolean))} /></Field>
      </div></Card>}

      {tab === "content" && <div className="grid gap-6 lg:grid-cols-[1fr_2fr]">
        <Card title="Outline"><Textarea disabled={!editable} className="min-h-[480px] font-mono text-xs" value={v("outline")} onChange={(e) => set("outline", e.target.value)} placeholder="1. Introduction&#10;2. …" /></Card>
        <Card title="Manuscript / content (Markdown)" action={<span className="text-xs text-ink-3">{v("content").split(/\s+/).filter(Boolean).length.toLocaleString()} words · save any time and resume later</span>}>
          <Textarea disabled={!editable} className="min-h-[480px] font-mono text-xs" value={v("content")} onChange={(e) => set("content", e.target.value)} /></Card>
      </div>}

      {tab === "listing" && <Card><div className="grid gap-5 md:grid-cols-2">
        <Field label="Store description"><Textarea disabled={!editable} className="min-h-40" value={v("description")} onChange={(e) => set("description", e.target.value)} /></Field>
        <Field label="Customer benefits (one per line)"><Textarea disabled={!editable} className="min-h-40" value={v("benefits").join("\n")} onChange={(e) => set("benefits", e.target.value.split("\n").filter((x) => x.trim()))} /></Field>
        <Field label="Contents list (one per line)"><Textarea disabled={!editable} className="min-h-40" value={v("contents_list").join("\n")} onChange={(e) => set("contents_list", e.target.value.split("\n").filter((x) => x.trim()))} /></Field>
        <Field label="FAQ (Q: … / A: … pairs)" hint="Write 'Q: question' and 'A: answer' on alternating lines.">
          <Textarea disabled={!editable} className="min-h-40" value={v("faq").map((f) => `Q: ${f.q}\nA: ${f.a}`).join("\n")}
            onChange={(e) => { const lines = e.target.value.split("\n"); const out: { q: string; a: string }[] = [];
              for (let i = 0; i < lines.length; i++) if (lines[i].startsWith("Q:")) out.push({ q: lines[i].slice(2).trim(), a: (lines[i + 1] || "").replace(/^A:/, "").trim() });
              set("faq", out); }} /></Field>
        <Field label="Licence summary"><Textarea disabled={!editable} value={v("license_summary")} onChange={(e) => set("license_summary", e.target.value)} /></Field>
        <div className="space-y-4">
          <Field label="Cover colour"><Input disabled={!editable} type="color" value={v("cover_color")} onChange={(e) => set("cover_color", e.target.value)} className="!w-24 !p-1" /></Field>
          <Field label="Cover image URL (optional, from approved assets)"><Input disabled={!editable} value={v("cover_url") || ""} onChange={(e) => set("cover_url", e.target.value || null)} /></Field>
          <Field label="Formats (comma-separated)"><Input disabled={!editable} value={v("formats").join(", ")} onChange={(e) => set("formats", e.target.value.split(",").map((t) => t.trim().toUpperCase()).filter(Boolean))} /></Field>
          <Field label="Language"><Input disabled={!editable} value={v("language")} onChange={(e) => set("language", e.target.value)} /></Field>
          <label className="flex items-center gap-2 text-sm"><input disabled={!editable} type="checkbox" checked={v("is_featured")} onChange={(e) => set("is_featured", e.target.checked)} className="accent-brand-600" />Feature on homepage</label>
        </div>
      </div></Card>}

      {tab === "files" && <FilesPanel p={p} onDone={load} canWrite={can("products:write")} />}
      {tab === "pricing" && <PricingPanel p={p} onDone={load} canWrite={can("products:write")} />}
      {tab === "ai" && <AiPanel p={p} onDone={load} canRun={can("agents:run")} canApply={can("products:write")} />}
      {tab === "history" && <HistoryPanel p={p} onDone={load} canWrite={editable} />}
    </>
  );
}

function WorkflowPanel({ p, onDone, canApprove, canWrite, onDeleted }: { p: Product; onDone: () => void; canApprove: boolean; canWrite: boolean; onDeleted: () => void }) {
  const [note, setNote] = useState("");
  const [checklist, setChecklist] = useState<Record<string, boolean>>({});
  const [err, setErr] = useState<unknown>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const cur = PIPE.indexOf(p.stage);
  const forward = p.allowed_transitions.filter((t) => t === "archived" || PIPE.indexOf(t) > cur || (p.stage === "archived" && t === "production"));
  const back = p.allowed_transitions.filter((t) => !forward.includes(t));
  const go = async (to: string) => {
    setErr(null); setBusy(to);
    try { await api(`/api/admin/products/${p.id}/transition`, { method: "POST", json: { to_stage: to, note, checklist } }); setNote(""); onDone(); }
    catch (e) { setErr(e); } finally { setBusy(null); }
  };
  return (
    <div className="grid gap-6 lg:grid-cols-[2fr_1fr]">
      <Card title="Move this product forward">
        {p.next_stage_check && <div className="mb-4">
          {p.next_stage_check.ok ? <Notice tone="success">Requirements for <strong>{label(p.next_stage_check.stage)}</strong> are met.</Notice> :
            <Notice tone="warning"><p className="font-medium">Before moving to {label(p.next_stage_check.stage)}:</p><ul className="mt-1 list-disc pl-5">{p.next_stage_check.problems.map((x) => <li key={x}>{x}</li>)}</ul></Notice>}
        </div>}
        {p.stage === "quality_control" && <div className="mb-4 rounded-lg border border-line p-4"><p className="mb-2 text-sm font-semibold">Quality-control checklist</p>
          <div className="grid gap-2 sm:grid-cols-2">{p.qc_checklist_items.map((k) => <label key={k} className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={!!checklist[k]} onChange={(e) => setChecklist({ ...checklist, [k]: e.target.checked })} className="accent-brand-600" />{label(k)}</label>)}</div></div>}
        <Field label="Note for the record (optional)"><Textarea value={note} onChange={(e) => setNote(e.target.value)} className="min-h-16" /></Field>
        <ErrorNote error={err} />
        <div className="mt-4 flex flex-wrap gap-2">
          {forward.map((t) => {
            const needsApprover = t === "published" && !canApprove;
            return <Button key={t} disabled={!canWrite || needsApprover} loading={busy === t} variant={t === "archived" ? "danger" : "primary"} onClick={() => go(t)}
              title={needsApprover ? "Only the CEO or an administrator can publish" : undefined}>{t === "published" ? "Approve & publish" : t === "archived" ? "Archive" : t === "production" && p.stage === "archived" ? "Reopen for new version" : `Move to ${label(t)}`}</Button>;
          })}
          {back.length > 0 && <Select className="!w-56" value="" disabled={!canWrite} onChange={(e) => e.target.value && go(e.target.value)} aria-label="Send back for rework">
            <option value="">Send back for rework…</option>{back.map((t) => <option key={t} value={t}>{label(t)}</option>)}</Select>}
        </div>
        {p.stage === "approval" && !canApprove && <p className="mt-3 text-xs text-ink-3">Waiting for CEO or administrator approval.</p>}
      </Card>
      <Card title="Readiness">
        <ul className="space-y-2 text-sm">
          {[["Market research", !!p.market_research.trim()], ["Target market & persona", !!(p.target_market.trim() && p.customer_persona.trim())], ["Outline", !!p.outline.trim()],
            ["Content", !!p.content.trim()], ["Store description", !!p.description.trim()], ["Deliverable file", p.files.some((f) => f.kind === "deliverable")],
            ["Preview file", p.files.some((f) => f.kind === "preview")], ["Active price", p.price_options.some((o) => o.is_active)]].map(([l, ok]) =>
            <li key={l as string} className="flex justify-between"><span className="text-ink-2">{l}</span><span className={ok ? "text-emerald-700" : "text-ink-3"}>{ok ? "✓ Done" : "Missing"}</span></li>)}
        </ul>
        {canApprove && p.stage !== "published" && p.stage !== "archived" && <Button variant="danger" size="sm" className="mt-5" onClick={async () => {
          if (!confirm("Delete this unpublished product and its files? This cannot be undone.")) return;
          try { await api(`/api/admin/products/${p.id}`, { method: "DELETE" }); onDeleted(); } catch (e) { setErr(e); }
        }}>Delete draft product</Button>}
      </Card>
    </div>
  );
}

function FilesPanel({ p, onDone, canWrite }: { p: Product; onDone: () => void; canWrite: boolean }) {
  const [kind, setKind] = useState("deliverable");
  const [err, setErr] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const upload = async (file: File) => {
    setErr(null); setBusy(true);
    const fd = new FormData(); fd.set("kind", kind); fd.set("file", file);
    try { await api(`/api/admin/products/${p.id}/files`, { method: "POST", body: fd }); onDone(); } catch (e) { setErr(e); } finally { setBusy(false); }
  };
  return (
    <Card title="Preview & downloadable files" action={<span className="text-xs text-ink-3">PDF, EPUB, DOCX, XLSX, PPTX, CSV, PNG, JPG, ZIP, MD · stored privately</span>}>
      {canWrite && <div className="mb-5 flex flex-wrap items-end gap-3 rounded-lg bg-paper p-4">
        <Field label="File type"><Select value={kind} onChange={(e) => setKind(e.target.value)} className="!w-52"><option value="deliverable">Deliverable (buyers only)</option><option value="preview">Public preview</option></Select></Field>
        <label className="inline-flex h-10 cursor-pointer items-center rounded-lg bg-brand-600 px-4 text-sm font-medium text-white hover:bg-brand-700">
          {busy ? "Uploading…" : "Choose file to upload"}<input type="file" className="sr-only" disabled={busy} onChange={(e) => e.target.files?.[0] && upload(e.target.files[0])} /></label>
      </div>}
      <ErrorNote error={err} />
      <Table head={["File", "Type", "Size", "Version", "SHA-256", "Uploaded", ""]} empty={!p.files.length}>
        {p.files.map((f) => <tr key={f.id}><td className="px-3 py-2 font-medium">{f.filename}</td><td className="px-3 py-2"><Badge tone={f.kind === "deliverable" ? "blue" : "gray"}>{f.kind}</Badge></td>
          <td className="num px-3 py-2">{bytes(f.size_bytes)}</td><td className="px-3 py-2">v{f.product_version}</td><td className="px-3 py-2 font-mono text-xs text-ink-3">{f.sha256.slice(0, 12)}…</td>
          <td className="px-3 py-2 text-ink-3">{dateTime(f.created_at)}</td>
          <td className="px-3 py-2 text-right">{canWrite && <button className="text-xs text-red-700 hover:underline" onClick={async () => {
            if (!confirm(`Remove ${f.filename}?`)) return; try { await api(`/api/admin/products/${p.id}/files/${f.id}`, { method: "DELETE" }); onDone(); } catch (e) { setErr(e); } }}>Remove</button>}</td></tr>)}
      </Table>
    </Card>
  );
}

function PricingPanel({ p, onDone, canWrite }: { p: Product; onDone: () => void; canWrite: boolean }) {
  const blank = { name: "", description: "", license_type: "personal", price: "", promo: "", currency: "USD", is_active: true, interval: "" };
  const [f, setF] = useState(blank);
  const [editing, setEditing] = useState<number | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault(); setErr(null);
    const body = { name: f.name, description: f.description, license_type: f.license_type, price_cents: Math.round(Number(f.price) * 100),
      promo_price_cents: f.promo ? Math.round(Number(f.promo) * 100) : null, currency: f.currency, is_active: f.is_active,
      billing_interval: f.interval || null };
    try {
      await api(`/api/admin/products/${p.id}/prices${editing ? `/${editing}` : ""}`, { method: editing ? "PUT" : "POST", json: body });
      setF(blank); setEditing(null); onDone();
    } catch (x) { setErr(x); }
  };
  return (
    <div className="grid gap-6 lg:grid-cols-[2fr_1fr]">
      <Card title="Packages & licences">
        <Table head={["Package", "Licence", "Billing", "Price", "Promo", "Status", ""]} empty={!p.price_options.length}>
          {p.price_options.map((o) => <tr key={o.id}><td className="px-3 py-2 font-medium">{o.name}</td><td className="px-3 py-2 capitalize">{o.license_type}</td>
            <td className="px-3 py-2">{o.billing_interval ? `Every ${o.billing_interval}` : "One-time"}</td>
            <td className="num px-3 py-2">{money(o.price_cents, o.currency)}</td><td className="num px-3 py-2">{o.promo_price_cents ? money(o.promo_price_cents, o.currency) : "—"}</td>
            <td className="px-3 py-2"><StatusBadge status={o.is_active ? "active" : "ended"} /></td>
            <td className="px-3 py-2 text-right">{canWrite && <button className="text-xs text-brand-700 hover:underline" onClick={() => { setEditing(o.id);
              setF({ name: o.name, description: o.description, license_type: o.license_type, price: String(o.price_cents / 100), promo: o.promo_price_cents ? String(o.promo_price_cents / 100) : "", currency: o.currency, is_active: o.is_active, interval: o.billing_interval || "" }); }}>Edit</button>}</td></tr>)}
        </Table>
      </Card>
      {canWrite && <Card title={editing ? "Edit package" : "Add package"}><form onSubmit={submit} className="space-y-3">
        <Field label="Name"><Input required value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} placeholder="Personal" /></Field>
        <Field label="Licence type"><Select value={f.license_type} onChange={(e) => setF({ ...f, license_type: e.target.value })}>
          {["personal", "commercial", "team", "enterprise", "extended"].map((l) => <option key={l} value={l}>{label(l)}</option>)}</Select></Field>
        <div className="grid grid-cols-2 gap-3"><Field label="Price"><Input required type="number" min={0} step="0.01" value={f.price} onChange={(e) => setF({ ...f, price: e.target.value })} /></Field>
          <Field label="Currency"><Input required maxLength={3} value={f.currency} onChange={(e) => setF({ ...f, currency: e.target.value.toUpperCase() })} /></Field></div>
        <Field label="Billing" hint="Subscriptions renew automatically through Stripe Billing until the customer cancels."><Select value={f.interval} onChange={(e) => setF({ ...f, interval: e.target.value })}>
          <option value="">One-time purchase</option><option value="month">Subscription — monthly</option><option value="year">Subscription — yearly</option></Select></Field>
        <Field label="Promotional price (optional)"><Input type="number" min={0} step="0.01" value={f.promo} onChange={(e) => setF({ ...f, promo: e.target.value })} /></Field>
        <Field label="Description"><Input value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} /></Field>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={f.is_active} onChange={(e) => setF({ ...f, is_active: e.target.checked })} className="accent-brand-600" />Available for sale</label>
        <ErrorNote error={err} />
        <div className="flex gap-2"><Button type="submit">{editing ? "Save" : "Add package"}</Button>{editing && <Button variant="ghost" type="button" onClick={() => { setEditing(null); setF(blank); }}>Cancel</Button>}</div>
      </form></Card>}
    </div>
  );
}

function AiPanel({ p, onDone, canRun, canApply }: { p: Product; onDone: () => void; canRun: boolean; canApply: boolean }) {
  const [data, setData] = useState<{ tasks: { key: string; label: string; agent: string; applies_changes: boolean }[]; runs: Run[] } | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const load = useCallback(() => api<typeof data>(`/api/admin/products/${p.id}/ai`).then(setData).catch(setErr), [p.id]);
  useEffect(() => { load(); }, [load]);
  const run = async (task: string) => {
    setErr(null); setBusy(task);
    try { await api(`/api/admin/products/${p.id}/ai/run`, { method: "POST", json: { task } }); } catch (e) { setErr(e); } finally { setBusy(null); load(); }
  };
  const act = async (r: Run, action: "apply" | "discard") => {
    setErr(null);
    try { await api(`/api/admin/products/${p.id}/ai/runs/${r.id}/${action}`, { method: "POST" }); load(); onDone(); } catch (e) { setErr(e); }
  };
  return (
    <div className="space-y-6">
      <Card title="Run a production agent" action={<span className="text-xs text-ink-3">Agents draft; a person reviews and applies. Every run is logged with tokens and cost.</span>}>
        <div className="flex flex-wrap gap-2">{data?.tasks.map((t) => <Button key={t.key} variant="secondary" disabled={!canRun || p.stage === "published"} loading={busy === t.key} onClick={() => run(t.key)}>{t.label}</Button>)}</div>
        <div className="mt-3"><ErrorNote error={err} /></div>
      </Card>
      <Card title="Agent runs for this product">
        {!data?.runs.length ? <p className="text-sm text-ink-3">No runs yet.</p> : <ul className="space-y-3">{data.runs.map((r) => (
          <li key={r.id} className="rounded-lg border border-line p-4 text-sm">
            <div className="flex flex-wrap items-center justify-between gap-2"><span className="font-medium">#{r.id} · {label(r.task)} <span className="font-normal text-ink-3">by {label(r.agent_key)} agent</span></span>
              <span className="flex items-center gap-2 text-xs text-ink-3">{r.model && `${r.model} · `}{r.tokens_in + r.tokens_out} tokens · ${(r.cost_microusd / 1e6).toFixed(4)} · {dateTime(r.created_at)}<StatusBadge status={r.status} /></span></div>
            {r.error && <p className="mt-2 text-red-700">{r.error}</p>}
            {Object.keys(r.output || {}).length > 0 && <pre className="mt-3 max-h-72 overflow-auto whitespace-pre-wrap rounded-md bg-paper p-3 text-xs">{JSON.stringify(r.output, null, 2)}</pre>}
            {r.status === "awaiting_approval" && canApply && <div className="mt-3 flex gap-2"><Button size="sm" onClick={() => act(r, "apply")}>Review done — apply to product</Button><Button size="sm" variant="ghost" onClick={() => act(r, "discard")}>Discard</Button></div>}
          </li>))}</ul>}
      </Card>
    </div>
  );
}

function HistoryPanel({ p, onDone, canWrite }: { p: Product; onDone: () => void; canWrite: boolean }) {
  const [h, setH] = useState<{ events: { id: number; from: string | null; to: string; note: string; actor: string | null; created_at: string }[]; versions: { id: number; version: number; note: string; actor: string | null; created_at: string }[] } | null>(null);
  const [err, setErr] = useState<unknown>(null);
  useEffect(() => { api<typeof h>(`/api/admin/products/${p.id}/history`).then(setH).catch(setErr); }, [p.id, p.lock_version]);
  return (
    <div className="grid gap-6 lg:grid-cols-2">
      <Card title="Workflow history"><ErrorNote error={err} /><ol className="space-y-3 text-sm">{h?.events.map((e) => (
        <li key={e.id} className="border-l-2 border-brand-100 pl-3"><p><span className="text-ink-3">{e.from ? label(e.from) : "—"} →</span> <strong>{label(e.to)}</strong></p>
          <p className="text-xs text-ink-3">{e.actor || "System"} · {dateTime(e.created_at)}</p>{e.note && <p className="mt-1 text-ink-2">{e.note}</p>}</li>))}</ol></Card>
      <Card title="Saved versions"><ul className="space-y-3 text-sm">{h?.versions.length === 0 && <li className="text-ink-3">Versions are saved at publication and before AI drafts are applied.</li>}
        {h?.versions.map((v) => <li key={v.id} className="flex items-start justify-between gap-3"><div><p className="font-medium">v{v.version} · {v.note}</p><p className="text-xs text-ink-3">{v.actor || "System"} · {dateTime(v.created_at)}</p></div>
          {canWrite && <Button size="sm" variant="secondary" onClick={async () => { if (!confirm("Restore this version's content into the working draft?")) return;
            try { await api(`/api/admin/products/${p.id}/versions/${v.id}/restore`, { method: "POST" }); onDone(); } catch (e) { setErr(e); } }}>Restore</Button>}</li>)}</ul></Card>
    </div>
  );
}
