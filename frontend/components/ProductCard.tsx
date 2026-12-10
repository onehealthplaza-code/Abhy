import Link from "next/link";
import { money } from "@/lib/format";
import type { ProductCard as P } from "@/lib/types";
import { Cover } from "./Cover";

export function ProductCard({ p }: { p: P }) {
  const price = p.from_price;
  return (
    <Link href={`/products/${p.slug}`} className="group block">
      <div className="relative transition-transform duration-200 group-hover:-translate-y-0.5">
        <Cover title={p.title} color={p.cover_color} workspace={p.workspace} coverUrl={p.cover_url} className="shadow-sm group-hover:shadow-md" />
        {p.is_sample && <span className="absolute bottom-2 right-2 rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-bold uppercase tracking-wide text-amber-900">Sample</span>}
      </div>
      <div className="mt-3">
        <p className="text-xs text-ink-3">{p.category?.name}</p>
        <h3 className="mt-0.5 font-medium leading-snug text-ink group-hover:text-brand-700">{p.title}</h3>
        <div className="mt-1 flex items-center gap-2 text-sm">
          {price && <span className="num font-semibold">{price.effective_price_cents < price.price_cents && "from "}{money(price.effective_price_cents, price.currency)}</span>}
          {price && price.effective_price_cents < price.price_cents && <span className="num text-ink-3 line-through">{money(price.price_cents, price.currency)}</span>}
          {p.rating && <span className="text-xs text-ink-3">★ {p.rating.average} ({p.rating.count})</span>}
        </div>
        <p className="mt-1 text-xs text-ink-3">{p.formats.join(" · ")}</p>
      </div>
    </Link>
  );
}
