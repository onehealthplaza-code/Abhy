"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { Cover } from "@/components/Cover";
import { Button, ErrorNote, Input, Notice } from "@/components/ui";
import { api } from "@/lib/api";
import { cart, useCart } from "@/lib/cart";
import { money } from "@/lib/format";
import { useSession } from "@/lib/session";

export default function CartPage() {
  const lines = useCart();
  const { session } = useSession();
  const [status, setStatus] = useState<{ payments_enabled: boolean } | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [canceled, setCanceled] = useState(false);
  const [code, setCode] = useState("");
  const [coupon, setCoupon] = useState<{ code: string; discount_cents: number } | null>(null);
  const [couponErr, setCouponErr] = useState<string | null>(null);
  useEffect(() => { api<{ payments_enabled: boolean }>("/api/store/status").then(setStatus).catch(() => {}); setCanceled(new URLSearchParams(location.search).has("canceled")); }, []);
  const currency = lines[0]?.currency || "USD";
  const subtotal = lines.reduce((s, l) => s + l.priceCents, 0);
  const discount = coupon?.discount_cents ?? 0;
  const total = subtotal - discount;
  useEffect(() => { setCoupon(null); }, [subtotal]); // re-check the code if the cart changes
  const applyCode = async (e: React.FormEvent) => {
    e.preventDefault(); setCouponErr(null);
    try { setCoupon(await api("/api/store/coupons/check", { method: "POST", json: { code, subtotal_cents: subtotal, currency } })); }
    catch (x) { setCoupon(null); setCouponErr((x as Error).message); }
  };
  const checkout = async () => {
    setErr(null); setBusy(true);
    try {
      const r = await api<{ checkout_url: string }>("/api/checkout", { method: "POST", json: { items: lines.map((l) => ({ price_option_id: l.priceOptionId })), coupon_code: coupon?.code ?? null } });
      window.location.href = r.checkout_url; // Stripe-hosted payment page
    } catch (e) { setErr(e); setBusy(false); }
  };
  return (
    <div className="mx-auto max-w-5xl px-4 py-10 sm:px-6">
      <h1 className="font-display text-3xl font-semibold tracking-tight">Your cart</h1>
      {canceled && <div className="mt-4"><Notice tone="warning">Checkout was canceled. Nothing was charged.</Notice></div>}
      {lines.length === 0 ? (
        <div className="mt-8 rounded-xl border border-dashed border-line p-12 text-center"><p className="font-medium">Your cart is empty.</p>
          <Link href="/products" className="mt-2 inline-block text-sm text-brand-700 hover:underline">Browse products</Link></div>
      ) : (
        <div className="mt-8 grid gap-10 lg:grid-cols-[1fr_340px]">
          <ul className="divide-y divide-line rounded-xl border border-line">{lines.map((l) => (
            <li key={l.productId} className="flex items-center gap-4 p-4">
              <div className="w-16 shrink-0"><Cover title={l.title} color={l.color} size="sm" className="!p-2 [&_p]:text-[7px]" /></div>
              <div className="flex-1"><Link href={`/products/${l.slug}`} className="font-medium hover:text-brand-700">{l.title}</Link><p className="text-sm text-ink-3">{l.option}</p></div>
              <p className="num font-semibold">{money(l.priceCents, l.currency)}</p>
              <button onClick={() => cart.remove(l.productId)} className="text-sm text-ink-3 hover:text-red-700" aria-label={`Remove ${l.title}`}>Remove</button>
            </li>))}</ul>
          <div className="h-fit rounded-xl border border-line p-6">
            <div className="flex justify-between text-sm"><span className="text-ink-3">Subtotal</span><span className="num">{money(subtotal, currency)}</span></div>
            {coupon && <div className="mt-2 flex justify-between text-sm text-emerald-700"><span>Code {coupon.code} <button className="ml-1 text-xs text-ink-3 underline" onClick={() => setCoupon(null)}>remove</button></span><span className="num">−{money(discount, currency)}</span></div>}
            {!coupon && <form onSubmit={applyCode} className="mt-3 flex gap-2">
              <Input aria-label="Discount code" placeholder="Discount code" value={code} onChange={(e) => setCode(e.target.value)} className="!h-9" />
              <Button type="submit" size="sm" variant="secondary" disabled={!code.trim()}>Apply</Button></form>}
            {couponErr && <p className="mt-1 text-xs text-red-700">{couponErr}</p>}
            <div className="mt-3 flex justify-between border-t border-line pt-3 font-semibold"><span>Total</span><span className="num">{money(total, currency)}</span></div>
            <p className="mt-1 text-xs text-ink-3">Taxes, if applicable, are calculated at payment.</p>
            <div className="mt-5 space-y-3">
              <ErrorNote error={err} />
              {status && !status.payments_enabled && <Notice tone="warning">Online payments are not enabled yet, so orders cannot be placed. Please check back soon.</Notice>}
              {!session ? (
                <Link href="/account/login?next=/cart" className="flex h-12 items-center justify-center rounded-lg bg-brand-600 font-semibold text-white hover:bg-brand-700">Sign in to check out</Link>
              ) : (
                <Button size="lg" className="w-full" loading={busy} disabled={!status?.payments_enabled} onClick={checkout}>Proceed to secure payment</Button>
              )}
              <p className="text-center text-xs text-ink-3">You will be redirected to Stripe to pay. Files unlock after payment is confirmed.</p>
            </div>
          </div>
        </div>)}
    </div>
  );
}
