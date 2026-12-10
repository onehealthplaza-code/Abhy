"use client";
import { useCallback, useEffect, useState } from "react";
import { Button, Card, ErrorNote, Field, Input, Notice, PageHeader, SampleBadge, Select, StatusBadge, Table } from "@/components/ui";
import { api } from "@/lib/api";
import { label, money, pct } from "@/lib/format";
import { useSession } from "@/lib/session";

type C = { id: number; code: string; name: string; channel: string; status: string; budget_cents: number; spend_cents: number; attributed_revenue_cents: number; orders: number; roi_pct: number | null; is_sample: boolean };

export default function Marketing() {
  const { can } = useSession();
  const [rows, setRows] = useState<C[]>([]);
  const [days, setDays] = useState(90);
  const [f, setF] = useState({ code: "", name: "", channel: "email", budget: "" });
  const [err, setErr] = useState<unknown>(null);
  const load = useCallback(() => { api<C[]>(`/api/admin/campaigns?days=${days}`).then(setRows).catch(setErr); }, [days]);
  useEffect(() => { load(); }, [load]);
  const status = async (id: number, s: string) => { setErr(null); try { await api(`/api/admin/campaigns/${id}/status?status=${s}`, { method: "POST" }); load(); } catch (e) { setErr(e); } };
  return (
    <>
      <PageHeader title="Marketing & Distribution" subtitle="Campaigns are tracked by code: orders carrying the code count as attributed revenue; expenses with the code count as spend." />
      <Notice>Draft launch copy with the Marketing Agent from a product's “AI production” tab. External publishing integrations (email platform, social, ads) are not yet connected; campaigns require CEO/admin activation.</Notice>
      <div className="mt-6 grid gap-6 lg:grid-cols-[2fr_1fr]">
        <Card title="Campaign performance" action={<Select className="!h-8 !w-32" value={days} onChange={(e) => setDays(Number(e.target.value))}>{[30, 90, 365].map((d) => <option key={d} value={d}>Last {d} days</option>)}</Select>}>
          <ErrorNote error={err} />
          <Table head={["Campaign", "Channel", "Budget", "Spend", "Orders", "Revenue", "ROI", "Status", ""]} empty={!rows.length}>
            {rows.map((c) => <tr key={c.id}><td className="px-3 py-2"><p className="font-medium">{c.name} {c.is_sample && <SampleBadge />}</p><p className="font-mono text-xs text-ink-3">{c.code}</p></td>
              <td className="px-3 py-2">{label(c.channel)}</td><td className="num px-3 py-2">{money(c.budget_cents)}</td><td className="num px-3 py-2">{money(c.spend_cents)}</td><td className="num px-3 py-2">{c.orders}</td>
              <td className="num px-3 py-2">{money(c.attributed_revenue_cents)}</td><td className="num px-3 py-2">{pct(c.roi_pct)}</td><td className="px-3 py-2"><StatusBadge status={c.status} /></td>
              <td className="px-3 py-2 text-right text-xs">{can("marketing:write") && c.status === "draft" && <button className="text-brand-700" onClick={() => status(c.id, "awaiting_approval")}>Submit</button>}
                {can("marketing:approve") && c.status === "awaiting_approval" && <button className="text-brand-700" onClick={() => status(c.id, "active")}>Approve</button>}
                {can("marketing:write") && c.status === "active" && <button className="text-ink-3" onClick={() => status(c.id, "ended")}>End</button>}</td></tr>)}
          </Table>
        </Card>
        {can("marketing:write") && <Card title="New campaign"><form className="space-y-3" onSubmit={async (e) => {
          e.preventDefault(); setErr(null);
          try { await api("/api/admin/campaigns", { method: "POST", json: { code: f.code, name: f.name, channel: f.channel, budget_cents: Math.round(Number(f.budget || 0) * 100) } }); setF({ code: "", name: "", channel: "email", budget: "" }); load(); } catch (x) { setErr(x); }
        }}>
          <Field label="Name"><Input required value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
          <Field label="Tracking code" hint="Letters, numbers, - and _. Add ?campaign=CODE to links."><Input required value={f.code} onChange={(e) => setF({ ...f, code: e.target.value.toUpperCase() })} /></Field>
          <Field label="Channel"><Select value={f.channel} onChange={(e) => setF({ ...f, channel: e.target.value })}>{["email", "seo", "social", "ads", "affiliate", "referral", "content"].map((c) => <option key={c} value={c}>{label(c)}</option>)}</Select></Field>
          <Field label="Budget (USD)"><Input type="number" min={0} value={f.budget} onChange={(e) => setF({ ...f, budget: e.target.value })} /></Field>
          <Button type="submit">Create draft</Button></form></Card>}
      </div>
      {can("marketing:write") && <Coupons canEdit={can("marketing:approve")} />}
    </>
  );
}

type Cp = { id: number; code: string; description: string; percent_off: number | null; amount_off_cents: number | null; currency: string | null;
  min_subtotal_cents: number; max_redemptions: number | null; redeemed_count: number; starts_at: string | null; expires_at: string | null; is_active: boolean };

function Coupons({ canEdit }: { canEdit: boolean }) {
  const blank = { code: "", description: "", kind: "percent", value: "", currency: "USD", min: "", max: "", expires: "" };
  const [rows, setRows] = useState<Cp[]>([]);
  const [f, setF] = useState(blank);
  const [err, setErr] = useState<unknown>(null);
  const load = useCallback(() => { api<Cp[]>("/api/admin/coupons").then(setRows).catch(setErr); }, []);
  useEffect(() => { load(); }, [load]);
  const toggle = async (c: Cp) => {
    setErr(null);
    try {
      await api(`/api/admin/coupons/${c.id}`, { method: "PUT", json: { code: c.code, description: c.description, percent_off: c.percent_off, amount_off_cents: c.amount_off_cents,
        currency: c.currency, min_subtotal_cents: c.min_subtotal_cents, max_redemptions: c.max_redemptions, starts_at: c.starts_at, expires_at: c.expires_at, is_active: !c.is_active } });
      load();
    } catch (x) { setErr(x); }
  };
  return (
    <div className="mt-6 grid gap-6 lg:grid-cols-[2fr_1fr]">
      <Card title="Discount codes">
        <ErrorNote error={err} />
        <Table head={["Code", "Discount", "Minimum", "Used", "Expires", "Status", ""]} empty={!rows.length}>
          {rows.map((c) => <tr key={c.id}><td className="px-3 py-2"><p className="font-mono font-medium">{c.code}</p><p className="text-xs text-ink-3">{c.description}</p></td>
            <td className="px-3 py-2">{c.percent_off ? `${c.percent_off}%` : money(c.amount_off_cents, c.currency || "USD")}</td>
            <td className="num px-3 py-2">{c.min_subtotal_cents ? money(c.min_subtotal_cents, c.currency || "USD") : "—"}</td>
            <td className="num px-3 py-2">{c.redeemed_count}{c.max_redemptions ? ` / ${c.max_redemptions}` : ""}</td>
            <td className="px-3 py-2 text-ink-3">{c.expires_at ? new Date(c.expires_at).toLocaleDateString("en-GB") : "—"}</td>
            <td className="px-3 py-2"><StatusBadge status={c.is_active ? "active" : "ended"} /></td>
            <td className="px-3 py-2 text-right text-xs">{canEdit && <button className="text-brand-700" onClick={() => toggle(c)}>{c.is_active ? "Deactivate" : "Activate"}</button>}</td></tr>)}
        </Table>
        <p className="mt-3 text-xs text-ink-3">Codes apply to one-time purchases. A use is counted only when the payment is confirmed.</p>
      </Card>
      {canEdit ? <Card title="New discount code"><form className="space-y-3" onSubmit={async (e) => {
        e.preventDefault(); setErr(null);
        const cents = (v: string) => (v ? Math.round(Number(v) * 100) : null);
        try {
          await api("/api/admin/coupons", { method: "POST", json: {
            code: f.code, description: f.description,
            percent_off: f.kind === "percent" ? Number(f.value) : null,
            amount_off_cents: f.kind === "amount" ? cents(f.value) : null, currency: f.kind === "amount" ? f.currency : null,
            min_subtotal_cents: cents(f.min) ?? 0, max_redemptions: f.max ? Number(f.max) : null,
            expires_at: f.expires ? new Date(`${f.expires}T23:59:59`).toISOString() : null } });
          setF(blank); load();
        } catch (x) { setErr(x); }
      }}>
        <Field label="Code" hint="Letters, numbers, - and _"><Input required pattern="[A-Za-z0-9_\-]{3,40}" value={f.code} onChange={(e) => setF({ ...f, code: e.target.value.toUpperCase() })} /></Field>
        <Field label="Description"><Input value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} /></Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Type"><Select value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })}><option value="percent">Percent off</option><option value="amount">Amount off</option></Select></Field>
          <Field label={f.kind === "percent" ? "Percent" : "Amount"}><Input required type="number" min={f.kind === "percent" ? 1 : 0.01} max={f.kind === "percent" ? 100 : undefined} step={f.kind === "percent" ? 1 : 0.01} value={f.value} onChange={(e) => setF({ ...f, value: e.target.value })} /></Field>
        </div>
        {f.kind === "amount" && <Field label="Currency"><Input required maxLength={3} value={f.currency} onChange={(e) => setF({ ...f, currency: e.target.value.toUpperCase() })} /></Field>}
        <div className="grid grid-cols-2 gap-3">
          <Field label="Minimum order (optional)"><Input type="number" min={0} step="0.01" value={f.min} onChange={(e) => setF({ ...f, min: e.target.value })} /></Field>
          <Field label="Max uses (optional)"><Input type="number" min={1} value={f.max} onChange={(e) => setF({ ...f, max: e.target.value })} /></Field>
        </div>
        <Field label="Expires (optional)"><Input type="date" value={f.expires} onChange={(e) => setF({ ...f, expires: e.target.value })} /></Field>
        <Button type="submit">Create code</Button>
      </form></Card> : <Card title="Discount codes"><p className="text-sm text-ink-3">Creating or changing a code needs CEO/admin approval rights.</p></Card>}
    </div>
  );
}
