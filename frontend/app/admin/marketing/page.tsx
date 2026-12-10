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
    </>
  );
}
