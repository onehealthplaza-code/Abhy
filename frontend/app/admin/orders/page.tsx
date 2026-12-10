"use client";
import { useCallback, useEffect, useState } from "react";
import { Button, Card, ErrorNote, Input, PageHeader, SampleBadge, Select, StatusBadge, Table, Tabs, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { dateTime, money } from "@/lib/format";
import { useSession } from "@/lib/session";
import type { Order } from "@/lib/types";

type Ticket = { id: number; kind: string; subject: string; body: string; status: string; resolution: string; order_id: number | null; customer_email: string; created_at: string };
type Review = { id: number; product: string; rating: number; title: string; body: string; created_at: string };

export default function Orders() {
  const { can } = useSession();
  const [tab, setTab] = useState<"orders" | "tickets" | "reviews">("orders");
  const [orders, setOrders] = useState<Order[]>([]);
  const [tickets, setTickets] = useState<Ticket[]>([]);
  const [reviews, setReviews] = useState<Review[]>([]);
  const [status, setStatus] = useState("");
  const [q, setQ] = useState("");
  const [err, setErr] = useState<unknown>(null);
  const load = useCallback(() => {
    const p = new URLSearchParams(); if (status) p.set("status", status); if (q) p.set("q", q);
    api<Order[]>(`/api/admin/orders?${p}`).then(setOrders).catch(setErr);
    api<Ticket[]>("/api/admin/tickets").then(setTickets).catch(setErr);
    if (can("support:write")) api<Review[]>("/api/admin/reviews").then(setReviews).catch(() => {});
  }, [status, q, can]);
  useEffect(() => { load(); }, [load]);
  const open = tickets.filter((t) => t.status === "open" || t.status === "pending").length;
  return (
    <>
      <PageHeader title="Orders & Support" subtitle="Orders become paid only on a verified payment-provider confirmation. Refunds are executed through the provider." />
      <Tabs value={tab} onChange={setTab} tabs={[{ key: "orders", label: "Orders" }, { key: "tickets", label: `Support & refunds (${open} open)` }, { key: "reviews", label: `Review moderation (${reviews.length})` }]} />
      <ErrorNote error={err} />
      {tab === "orders" && <>
        <div className="mb-4 flex gap-2"><Select className="!w-40" value={status} onChange={(e) => setStatus(e.target.value)}><option value="">All statuses</option>{["pending", "paid", "failed", "canceled", "refunded"].map((s) => <option key={s}>{s}</option>)}</Select>
          <Input className="!w-64" placeholder="Order number or email" value={q} onChange={(e) => setQ(e.target.value)} /></div>
        <Card><Table head={["Order", "Customer", "Items", "Total", "Country", "Campaign", "Status", "Created"]} empty={!orders.length}>
          {orders.map((o) => <tr key={o.id}><td className="px-3 py-2 font-medium">{o.number} {o.is_sample && <SampleBadge />}</td><td className="px-3 py-2">{o.customer?.email}</td>
            <td className="px-3 py-2 text-ink-2">{o.items.map((i) => i.title).join(", ")}</td><td className="num px-3 py-2">{money(o.total_cents, o.currency)}</td>
            <td className="px-3 py-2">{o.country || "—"}</td><td className="px-3 py-2 text-ink-3">{o.campaign_code || "—"}</td><td className="px-3 py-2"><StatusBadge status={o.status} /></td><td className="px-3 py-2 text-ink-3">{dateTime(o.created_at)}</td></tr>)}
        </Table></Card></>}
      {tab === "tickets" && <div className="space-y-3">{tickets.length === 0 && <p className="text-sm text-ink-3">No tickets.</p>}{tickets.map((t) => <TicketRow key={t.id} t={t} can={can} onDone={load} />)}</div>}
      {tab === "reviews" && <div className="space-y-3">{reviews.length === 0 && <p className="text-sm text-ink-3">No reviews awaiting moderation.</p>}
        {reviews.map((r) => <Card key={r.id}><p className="text-sm"><span className="text-amber-500">{"★".repeat(r.rating)}</span> <strong>{r.product}</strong></p><p className="mt-1 text-sm">{r.title} — {r.body}</p>
          <div className="mt-3 flex gap-2"><Button size="sm" onClick={async () => { await api(`/api/admin/reviews/${r.id}/approve`, { method: "POST" }); load(); }}>Approve</Button>
            <Button size="sm" variant="danger" onClick={async () => { await api(`/api/admin/reviews/${r.id}/reject`, { method: "POST" }); load(); }}>Reject</Button></div></Card>)}</div>}
    </>
  );
}

function TicketRow({ t, can, onDone }: { t: Ticket; can: (p: string) => boolean; onDone: () => void }) {
  const [res, setRes] = useState(t.resolution);
  const [err, setErr] = useState<unknown>(null);
  const update = async (status: string) => { setErr(null); try { await api(`/api/admin/tickets/${t.id}`, { method: "PATCH", json: { status, resolution: res } }); onDone(); } catch (e) { setErr(e); } };
  return (
    <Card title={<span className="flex items-center gap-2">#{t.id} {t.subject} <StatusBadge status={t.status} /></span>} action={<span className="text-xs capitalize text-ink-3">{t.kind} · {t.customer_email} · {dateTime(t.created_at)}</span>}>
      <p className="text-sm text-ink-2">{t.body}</p>
      {can("support:write") && t.status !== "resolved" && <div className="mt-3 space-y-2"><Textarea className="min-h-16" placeholder="Resolution / reply" value={res} onChange={(e) => setRes(e.target.value)} />
        <div className="flex flex-wrap gap-2"><Button size="sm" onClick={() => update("resolved")}>Resolve</Button><Button size="sm" variant="secondary" onClick={() => update("pending")}>Mark pending</Button>
          <Button size="sm" variant="ghost" onClick={() => update("rejected")}>Reject</Button>
          {t.kind === "refund" && can("refunds:approve") && <Button size="sm" variant="danger" onClick={async () => { if (!confirm("Issue a full refund through the payment provider? Access is revoked when the provider confirms.")) return;
            setErr(null); try { await api(`/api/admin/tickets/${t.id}/approve-refund`, { method: "POST" }); onDone(); } catch (e) { setErr(e); } }}>Approve & issue refund</Button>}</div></div>}
      {t.resolution && t.status === "resolved" && <p className="mt-2 text-sm text-emerald-800">{t.resolution}</p>}
      <ErrorNote error={err} />
    </Card>
  );
}
