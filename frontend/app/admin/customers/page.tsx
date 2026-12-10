"use client";
import { useCallback, useEffect, useState } from "react";
import { Badge, Card, ErrorNote, Input, PageHeader, SampleBadge, Select, StatusBadge, Table } from "@/components/ui";
import { api } from "@/lib/api";
import { date, label, money } from "@/lib/format";
import type { Order, User } from "@/lib/types";

type Row = User & { orders: number; lifetime_value_cents: number; segment: string; marketing_opt_in: boolean };
type Detail = { customer: User; lifetime_value_cents: number; marketing_opt_in: boolean; orders: Order[]; library: string[]; tickets: { id: number; subject: string; status: string; kind: string }[] };

export default function Customers() {
  const [rows, setRows] = useState<Row[]>([]);
  const [q, setQ] = useState("");
  const [segment, setSegment] = useState("");
  const [sample, setSample] = useState(true);
  const [sel, setSel] = useState<Detail | null>(null);
  const [subs, setSubs] = useState(0);
  const [err, setErr] = useState<unknown>(null);
  const load = useCallback(() => {
    const p = new URLSearchParams({ include_sample: String(sample) }); if (q) p.set("q", q); if (segment) p.set("segment", segment);
    api<Row[]>(`/api/admin/customers?${p}`).then(setRows).catch(setErr);
  }, [q, segment, sample]);
  useEffect(() => { load(); api<{ count: number }>("/api/admin/subscribers").then((r) => setSubs(r.count)).catch(() => {}); }, [load]);
  return (
    <>
      <PageHeader title="Customers" subtitle={`CRM: profiles, purchase history, segments and lifetime value. ${subs} newsletter subscriber(s).`} />
      <div className="mb-4 flex flex-wrap items-center gap-2"><Input className="!w-64" placeholder="Search name or email" value={q} onChange={(e) => setQ(e.target.value)} />
        <Select className="!w-48" value={segment} onChange={(e) => setSegment(e.target.value)}><option value="">All segments</option>{["prospect", "first_purchase", "repeat", "high_value"].map((s) => <option key={s} value={s}>{label(s)}</option>)}</Select>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={sample} onChange={(e) => setSample(e.target.checked)} className="accent-brand-600" />Include sample data</label></div>
      <ErrorNote error={err} />
      <div className="grid gap-6 lg:grid-cols-[2fr_1fr]">
        <Card><Table head={["Customer", "Country", "Segment", "Orders", "Lifetime value", "Joined"]} empty={!rows.length}>
          {rows.map((r) => <tr key={r.id} className="cursor-pointer hover:bg-paper" onClick={() => api<Detail>(`/api/admin/customers/${r.id}`).then(setSel).catch(setErr)}>
            <td className="px-3 py-2"><p className="font-medium">{r.full_name || "—"} {r.is_sample && <SampleBadge />}</p><p className="text-xs text-ink-3">{r.email}</p></td><td className="px-3 py-2">{r.country || "—"}</td>
            <td className="px-3 py-2"><Badge tone={r.segment === "high_value" ? "green" : r.segment === "prospect" ? "gray" : "blue"}>{label(r.segment)}</Badge></td>
            <td className="num px-3 py-2">{r.orders}</td><td className="num px-3 py-2">{money(r.lifetime_value_cents)}</td><td className="px-3 py-2 text-ink-3">{date(r.created_at)}</td></tr>)}
        </Table></Card>
        {sel ? <Card title={sel.customer.full_name || sel.customer.email} action={<button className="text-xs text-ink-3" onClick={() => setSel(null)}>Close</button>}>
          <p className="text-sm text-ink-3">{sel.customer.email} · {sel.customer.country || "—"} · marketing {sel.marketing_opt_in ? "opted in" : "not opted in"}</p>
          <p className="mt-3 text-sm">Lifetime value: <strong className="num">{money(sel.lifetime_value_cents)}</strong></p>
          <p className="mt-4 text-sm font-semibold">Library ({sel.library.length})</p><ul className="text-sm text-ink-2">{sel.library.map((t) => <li key={t}>• {t}</li>)}</ul>
          <p className="mt-4 text-sm font-semibold">Orders</p><ul className="space-y-1 text-sm">{sel.orders.map((o) => <li key={o.id} className="flex justify-between"><span>{o.number}</span><span className="flex gap-2"><span className="num">{money(o.total_cents, o.currency)}</span><StatusBadge status={o.status} /></span></li>)}</ul>
          <p className="mt-4 text-sm font-semibold">Support</p>{sel.tickets.length === 0 ? <p className="text-sm text-ink-3">None</p> : <ul className="text-sm">{sel.tickets.map((t) => <li key={t.id} className="flex justify-between"><span>{t.subject}</span><StatusBadge status={t.status} /></li>)}</ul>}
        </Card> : <Card><p className="text-sm text-ink-3">Select a customer to see their profile, library, orders and support history.</p></Card>}
      </div>
    </>
  );
}
