"use client";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { cart } from "@/lib/cart";
import { money } from "@/lib/format";
import type { ProductPublic } from "@/lib/types";

export function BuyBox({ p }: { p: ProductPublic }) {
  const router = useRouter();
  const [selected, setSelected] = useState(p.price_options[0]?.id);
  const po = p.price_options.find((o) => o.id === selected);
  if (!p.price_options.length) return <p className="text-sm text-ink-3">Not currently available for purchase.</p>;
  const add = (go: boolean) => {
    if (!po) return;
    cart.add({ priceOptionId: po.id, productId: p.id, slug: p.slug, title: p.title, option: po.name, priceCents: po.effective_price_cents, currency: po.currency, color: p.cover_color });
    if (go) router.push("/cart");
  };
  return (
    <div>
      <fieldset className="space-y-2.5">
        <legend className="mb-2 text-sm font-semibold">Choose a licence</legend>
        {p.price_options.map((o) => (
          <label key={o.id} className={`flex cursor-pointer items-start gap-3 rounded-xl border p-4 transition-colors ${selected === o.id ? "border-brand-500 bg-brand-50/60 ring-1 ring-brand-500" : "border-line hover:border-ink-3/40"}`}>
            <input type="radio" name="license" className="mt-1 accent-brand-600" checked={selected === o.id} onChange={() => setSelected(o.id)} />
            <span className="flex-1"><span className="flex justify-between gap-3"><span className="font-medium">{o.name}</span>
              <span className="num font-semibold">{money(o.effective_price_cents, o.currency)}{o.billing_interval && <span className="text-sm font-normal text-ink-3"> / {o.billing_interval}</span>}
                {o.effective_price_cents < o.price_cents && <span className="ml-2 text-sm font-normal text-ink-3 line-through">{money(o.price_cents, o.currency)}</span>}</span></span>
              <span className="mt-0.5 block text-xs capitalize text-ink-3">{o.billing_interval ? `Subscription · renews every ${o.billing_interval} · cancel any time` : `${o.license_type} licence`}{o.description && ` · ${o.description}`}</span></span>
          </label>))}
      </fieldset>
      {p.is_sample ? (
        <p className="mt-5 rounded-lg bg-amber-50 p-3 text-sm text-amber-900">This is a sample listing used for demonstration and cannot be purchased.</p>
      ) : (
        <div className="mt-5 grid gap-2.5 sm:grid-cols-2">
          <button onClick={() => add(true)} className="h-12 rounded-lg bg-brand-600 font-semibold text-white hover:bg-brand-700">Buy now</button>
          <button onClick={() => add(false)} className="h-12 rounded-lg border border-line font-semibold hover:bg-paper">Add to cart</button>
        </div>)}
      <ul className="mt-5 space-y-1.5 text-xs text-ink-3">
        <li>✓ Secure checkout processed by Stripe</li><li>✓ Instant access in your library after payment is confirmed</li><li>✓ Refund requests reviewed by our team (see <a href="/help" className="underline">Help</a>)</li><li>Taxes, where applicable, are shown at checkout</li>
      </ul>
    </div>
  );
}
