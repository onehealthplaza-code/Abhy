"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { cart } from "@/lib/cart";
import { money } from "@/lib/format";
import type { Order } from "@/lib/types";

/** Stripe redirects here, but the order only becomes paid when the signed webhook confirms it. */
export default function CheckoutSuccess() {
  const [order, setOrder] = useState<Order | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    const number = new URLSearchParams(location.search).get("order");
    if (!number) { setError("Missing order reference."); return; }
    let tries = 0;
    let timer: ReturnType<typeof setTimeout>;
    const poll = async () => {
      try {
        const o = await api<Order>(`/api/account/orders/${number}`);
        setOrder(o);
        if (o.status === "paid") { cart.clear(); return; }
      } catch (e) { setError((e as Error).message); return; }
      if (++tries < 30) timer = setTimeout(poll, 2000);
    };
    poll();
    return () => clearTimeout(timer);
  }, []);
  return (
    <div className="mx-auto max-w-xl px-4 py-20 text-center">
      {error ? <p className="text-red-700">{error}</p> : !order ? <p className="text-ink-3">Loading your order…</p> : order.status === "paid" ? (
        <>
          <div className="mx-auto grid h-14 w-14 place-items-center rounded-full bg-emerald-50 text-2xl text-emerald-700">✓</div>
          <h1 className="mt-5 font-display text-3xl font-semibold">Payment confirmed</h1>
          <p className="mt-2 text-ink-2">Order {order.number} · {money(order.total_cents, order.currency)}</p>
          <Link href="/account" className="mt-8 inline-flex h-12 items-center rounded-lg bg-brand-600 px-6 font-semibold text-white hover:bg-brand-700">Go to my library</Link>
        </>
      ) : order.status === "pending" ? (
        <>
          <div className="mx-auto h-10 w-10 animate-spin rounded-full border-4 border-brand-100 border-t-brand-600" />
          <h1 className="mt-5 font-display text-2xl font-semibold">Confirming your payment…</h1>
          <p className="mt-2 text-ink-3">We release your files as soon as the payment provider confirms the payment. This usually takes a few seconds.</p>
        </>
      ) : <><h1 className="font-display text-2xl font-semibold">Payment {order.status}</h1><p className="mt-2 text-ink-3">No charge was completed. You can try again from your cart.</p></>}
    </div>
  );
}
