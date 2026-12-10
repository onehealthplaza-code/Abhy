import Link from "next/link";
import { Cover } from "@/components/Cover";
import { ProductCard } from "@/components/ProductCard";
import { Newsletter } from "@/components/store/Newsletter";
import { serverApi } from "@/lib/api";
import type { Category, ProductCard as P } from "@/lib/types";

type Home = { featured: P[]; new_arrivals: P[]; best_sellers: P[]; special_offers: P[]; categories: (Category & { product_count: number })[];
  testimonials: { rating: number; title: string; body: string; product: string; author: string }[] };

function Shelf({ title, items, href }: { title: string; items: P[]; href?: string }) {
  if (!items.length) return null;
  return (
    <section className="mx-auto max-w-7xl px-4 py-12 sm:px-6">
      <div className="mb-6 flex items-end justify-between"><h2 className="font-display text-2xl font-semibold tracking-tight">{title}</h2>
        {href && <Link href={href} className="text-sm font-medium text-brand-700 hover:underline">View all →</Link>}</div>
      <div className="grid grid-cols-2 gap-x-5 gap-y-8 sm:grid-cols-3 lg:grid-cols-4">{items.slice(0, 8).map((p) => <ProductCard key={p.id} p={p} />)}</div>
    </section>
  );
}

export default async function HomePage() {
  const data = await serverApi<Home>("/api/store/home");
  if (!data) return <p className="p-10 text-center text-ink-3">The store is temporarily unavailable. Please try again shortly.</p>;
  const hero = data.featured.slice(0, 3);
  return (
    <>
      <section className="relative overflow-hidden bg-brand-900 text-white">
        <div className="absolute inset-0 opacity-40" style={{ background: "radial-gradient(60% 80% at 80% 20%, #2563eb 0%, transparent 60%)" }} />
        <div className="relative mx-auto grid max-w-7xl items-center gap-12 px-4 py-20 sm:px-6 lg:grid-cols-2 lg:py-28">
          <div>
            <p className="text-sm font-semibold uppercase tracking-[0.18em] text-brand-100">Original digital products</p>
            <h1 className="mt-4 font-display text-4xl font-semibold leading-[1.08] tracking-tight sm:text-5xl">Professional tools and knowledge, ready the moment you need them.</h1>
            <p className="mt-5 max-w-lg text-lg text-white/75">Guides, financial models, toolkits, research and courses — researched, written and quality-checked by our studio, and delivered instantly to your library.</p>
            <div className="mt-8 flex flex-wrap gap-3">
              <Link href="/products" className="inline-flex h-12 items-center rounded-lg bg-white px-6 font-semibold text-brand-900 hover:bg-brand-50">Browse the catalog</Link>
              <Link href="#categories" className="inline-flex h-12 items-center rounded-lg border border-white/25 px-6 font-semibold hover:bg-white/10">Explore categories</Link>
            </div>
            <dl className="mt-10 grid max-w-md grid-cols-3 gap-6 text-sm">
              <div><dt className="text-white/60">Delivery</dt><dd className="mt-1 font-semibold">Instant</dd></div>
              <div><dt className="text-white/60">Checkout</dt><dd className="mt-1 font-semibold">Stripe-secured</dd></div>
              <div><dt className="text-white/60">Licence</dt><dd className="mt-1 font-semibold">Clear terms</dd></div>
            </dl>
          </div>
          {hero.length > 0 && (
            <div className="relative hidden h-[420px] lg:block" aria-hidden>
              {hero.map((p, i) => (
                <div key={p.id} className="absolute w-56 shadow-2xl" style={{ left: `${i * 26}%`, top: `${[40, 0, 60][i]}px`, transform: `rotate(${[-6, 2, 8][i]}deg)` }}>
                  <Cover title={p.title} color={p.cover_color} workspace={p.workspace} coverUrl={p.cover_url} />
                </div>))}
            </div>)}
        </div>
      </section>

      <Shelf title="Featured" items={data.featured} href="/products" />

      <section id="categories" className="bg-paper">
        <div className="mx-auto max-w-7xl px-4 py-14 sm:px-6">
          <h2 className="font-display text-2xl font-semibold tracking-tight">Browse by category</h2>
          <div className="mt-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {data.categories.map((c) => (
              <Link key={c.id} href={`/products?category=${c.slug}`} className="group rounded-xl border border-line bg-white p-5 transition-shadow hover:shadow-md">
                <p className="font-semibold group-hover:text-brand-700">{c.name}</p>
                <p className="mt-1 text-sm text-ink-3">{c.description}</p>
                <p className="mt-3 text-xs font-medium text-ink-3">{c.product_count} product{c.product_count === 1 ? "" : "s"}</p>
              </Link>))}
          </div>
        </div>
      </section>

      <Shelf title="New arrivals" items={data.new_arrivals} href="/products?sort=newest" />
      <Shelf title="Best sellers" items={data.best_sellers} />
      <Shelf title="Special offers" items={data.special_offers} />

      {data.testimonials.length > 0 && (
        <section className="mx-auto max-w-7xl px-4 py-12 sm:px-6">
          <h2 className="font-display text-2xl font-semibold tracking-tight">From verified customers</h2>
          <div className="mt-6 grid gap-5 md:grid-cols-3">{data.testimonials.map((t, i) => (
            <figure key={i} className="rounded-xl border border-line p-6"><p className="text-amber-500">{"★".repeat(t.rating)}</p>
              <blockquote className="mt-3 text-ink-2">“{t.body || t.title}”</blockquote>
              <figcaption className="mt-4 text-sm text-ink-3">{t.author} · {t.product}</figcaption></figure>))}</div>
        </section>)}

      <section className="mx-auto max-w-7xl px-4 py-12 sm:px-6">
        <div className="grid gap-6 md:grid-cols-3">
          {[["Researched before it's written", "Every product starts from validated market research and a documented brief."],
            ["Reviewed before it's published", "Each release passes a quality checklist for accuracy, originality and licensing."],
            ["Yours the moment you pay", "Files appear in your private library as soon as your payment is confirmed."]].map(([t, b]) => (
            <div key={t}><p className="font-semibold">{t}</p><p className="mt-2 text-sm text-ink-3">{b}</p></div>))}
        </div>
      </section>

      <section className="bg-brand-900">
        <div className="mx-auto max-w-7xl px-4 py-14 text-white sm:px-6">
          <h2 className="font-display text-2xl font-semibold">New releases, once a month</h2>
          <p className="mt-2 text-white/70">One email when we publish something new. No spam; unsubscribe anytime.</p>
          <Newsletter />
        </div>
      </section>
    </>
  );
}
