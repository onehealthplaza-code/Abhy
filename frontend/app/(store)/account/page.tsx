"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { Cover } from "@/components/Cover";
import { Button, Empty, ErrorNote, Field, Input, Notice, Select, StatusBadge, Tabs, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { bytes, date, money } from "@/lib/format";
import { useSession } from "@/lib/session";
import type { FileInfo, Order, ProductCard } from "@/lib/types";

type LibItem = { product: ProductCard; license_type: string; granted_at: string; files: FileInfo[] };
type Ticket = { id: number; kind: string; subject: string; status: string; resolution: string; created_at: string };

export default function AccountPage() {
  const { session, loading, logout } = useSession();
  const router = useRouter();
  const [tab, setTab] = useState<"library" | "orders" | "support">("library");
  const [lib, setLib] = useState<LibItem[] | null>(null);
  const [orders, setOrders] = useState<Order[]>([]);
  const [tickets, setTickets] = useState<Ticket[]>([]);
  const [err, setErr] = useState<unknown>(null);

  const load = useCallback(async () => {
    try {
      const [l, o, t] = await Promise.all([api<LibItem[]>("/api/account/library"), api<Order[]>("/api/account/orders"), api<Ticket[]>("/api/account/tickets")]);
      setLib(l); setOrders(o); setTickets(t);
    } catch (e) { setErr(e); }
  }, []);
  useEffect(() => {
    if (!loading && !session) router.replace("/account/login?next=/account");
    if (session) load();
    if (location.hash === "#support") setTab("support");
  }, [loading, session, router, load]);

  const download = async (fileId: number) => {
    setErr(null);
    try { const r = await api<{ url: string }>(`/api/account/files/${fileId}/download-link`, { method: "POST" }); window.location.href = r.url; }
    catch (e) { setErr(e); }
  };

  if (!session) return <p className="p-10 text-center text-ink-3">Loading…</p>;
  return (
    <div className="mx-auto max-w-5xl px-4 py-10 sm:px-6">
      <div className="mb-6 flex flex-wrap items-end justify-between gap-3">
        <div><h1 className="font-display text-3xl font-semibold tracking-tight">My account</h1><p className="mt-1 text-sm text-ink-3">{session.user.email}</p></div>
        <Button variant="secondary" onClick={async () => { await logout(); router.push("/"); }}>Sign out</Button>
      </div>
      <Tabs value={tab} onChange={setTab} tabs={[{ key: "library", label: "Library" }, { key: "orders", label: "Orders" }, { key: "support", label: "Support & refunds" }]} />
      <ErrorNote error={err} />

      {tab === "library" && (lib === null ? <p className="text-ink-3">Loading…</p> : lib.length === 0 ?
        <Empty title="Your library is empty">Purchased products appear here once payment is confirmed. <Link href="/products" className="text-brand-700">Browse products</Link></Empty> :
        <ul className="space-y-4">{lib.map((it) => (
          <li key={it.product.id} className="flex gap-5 rounded-xl border border-line p-4">
            <div className="w-20 shrink-0"><Cover title={it.product.title} color={it.product.cover_color} size="sm" className="!p-2 [&_p]:text-[8px]" /></div>
            <div className="flex-1">
              <Link href={`/products/${it.product.slug}`} className="font-semibold hover:text-brand-700">{it.product.title}</Link>
              <p className="text-xs capitalize text-ink-3">{it.license_type} licence · purchased {date(it.granted_at)}</p>
              <ul className="mt-3 space-y-1.5">{it.files.map((f) => (
                <li key={f.id} className="flex items-center justify-between gap-3 text-sm"><span>{f.filename} <span className="text-ink-3">· {bytes(f.size_bytes)} · v{f.product_version}</span></span>
                  <Button size="sm" variant="secondary" onClick={() => download(f.id)}>Download</Button></li>))}</ul>
            </div>
          </li>))}</ul>)}

      {tab === "orders" && (orders.length === 0 ? <Empty title="No orders yet" /> :
        <ul className="divide-y divide-line rounded-xl border border-line">{orders.map((o) => (
          <li key={o.id} className="flex flex-wrap items-center justify-between gap-3 p-4 text-sm">
            <div><p className="font-medium">{o.number}</p><p className="text-ink-3">{o.items.map((i) => i.title).join(", ")}</p><p className="text-xs text-ink-3">{date(o.created_at)}</p></div>
            <div className="flex items-center gap-3"><span className="num font-semibold">{money(o.total_cents, o.currency)}</span><StatusBadge status={o.status} /></div>
          </li>))}</ul>)}

      {tab === "support" && <Support orders={orders} tickets={tickets} onCreated={load} />}
    </div>
  );
}

function Support({ orders, tickets, onCreated }: { orders: Order[]; tickets: Ticket[]; onCreated: () => void }) {
  const [f, setF] = useState({ kind: "support", subject: "", body: "", order_number: "" });
  const [err, setErr] = useState<unknown>(null);
  const [ok, setOk] = useState(false);
  const paid = orders.filter((o) => o.status === "paid");
  return (
    <div className="grid gap-8 md:grid-cols-2">
      <form className="space-y-4" onSubmit={async (e) => {
        e.preventDefault(); setErr(null); setOk(false);
        try { await api("/api/account/tickets", { method: "POST", json: { ...f, order_number: f.order_number || null } }); setOk(true); setF({ kind: "support", subject: "", body: "", order_number: "" }); onCreated(); }
        catch (x) { setErr(x); }
      }}>
        <h2 className="font-semibold">Contact us</h2>
        <Field label="Request type"><Select value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })}>
          <option value="support">Question / help</option><option value="refund">Refund request</option><option value="complaint">Complaint</option><option value="feedback">Feedback</option></Select></Field>
        {(f.kind === "refund" || f.kind === "complaint") && <Field label="Order"><Select required={f.kind === "refund"} value={f.order_number} onChange={(e) => setF({ ...f, order_number: e.target.value })}>
          <option value="">Select an order</option>{(f.kind === "refund" ? paid : orders).map((o) => <option key={o.id} value={o.number}>{o.number} · {money(o.total_cents, o.currency)}</option>)}</Select></Field>}
        <Field label="Subject"><Input required minLength={3} value={f.subject} onChange={(e) => setF({ ...f, subject: e.target.value })} /></Field>
        <Field label="Message"><Textarea required minLength={5} value={f.body} onChange={(e) => setF({ ...f, body: e.target.value })} /></Field>
        <ErrorNote error={err} />{ok && <Notice tone="success">Thanks — we have received your request.</Notice>}
        <Button type="submit">Send</Button>
      </form>
      <div><h2 className="mb-3 font-semibold">Your requests</h2>
        {tickets.length === 0 ? <p className="text-sm text-ink-3">No requests yet.</p> :
          <ul className="space-y-3">{tickets.map((t) => <li key={t.id} className="rounded-lg border border-line p-3 text-sm">
            <div className="flex justify-between gap-2"><span className="font-medium">{t.subject}</span><StatusBadge status={t.status} /></div>
            <p className="text-xs capitalize text-ink-3">{t.kind} · {date(t.created_at)}</p>{t.resolution && <p className="mt-2 text-ink-2">{t.resolution}</p>}</li>)}</ul>}
      </div>
    </div>
  );
}
