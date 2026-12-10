import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Cover } from "@/components/Cover";
import { ProductCard } from "@/components/ProductCard";
import { BuyBox } from "@/components/store/BuyBox";
import { serverApi } from "@/lib/api";
import { bytes, date } from "@/lib/format";
import type { ProductPublic } from "@/lib/types";

type Params = Promise<{ slug: string }>;

export async function generateMetadata({ params }: { params: Params }): Promise<Metadata> {
  const { slug } = await params;
  const p = await serverApi<ProductPublic>(`/api/store/products/${slug}`);
  return p ? { title: p.title, description: p.subtitle || p.description.slice(0, 160) } : { title: "Product not found" };
}

export default async function ProductPage({ params }: { params: Params }) {
  const { slug } = await params;
  const p = await serverApi<ProductPublic>(`/api/store/products/${slug}`);
  if (!p) notFound();
  const jsonLd = {
    "@context": "https://schema.org", "@type": "Product", name: p.title, description: p.subtitle,
    offers: p.price_options.map((o) => ({ "@type": "Offer", price: (o.effective_price_cents / 100).toFixed(2), priceCurrency: o.currency })),
    ...(p.rating ? { aggregateRating: { "@type": "AggregateRating", ratingValue: p.rating.average, reviewCount: p.rating.count } } : {}),
  };
  return (
    <div className="mx-auto max-w-7xl px-4 py-10 sm:px-6">
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(jsonLd) }} />
      <nav className="mb-6 text-sm text-ink-3"><Link href="/products" className="hover:underline">Products</Link>
        {p.category && <> / <Link href={`/products?category=${p.category.slug}`} className="hover:underline">{p.category.name}</Link></>}</nav>
      <div className="grid gap-12 lg:grid-cols-[1fr_420px]">
        <div>
          <div className="grid gap-8 md:grid-cols-[260px_1fr]">
            <Cover title={p.title} color={p.cover_color} workspace={p.workspace} coverUrl={p.cover_url} size="lg" className="shadow-xl" />
            <div>
              {p.is_sample && <span className="mb-3 inline-block rounded bg-amber-100 px-2 py-0.5 text-xs font-bold uppercase tracking-wide text-amber-900">Sample listing</span>}
              <p className="text-sm font-medium text-brand-700">{p.brand?.name}</p>
              <h1 className="mt-1 font-display text-3xl font-semibold leading-tight tracking-tight">{p.title}</h1>
              <p className="mt-2 text-lg text-ink-2">{p.subtitle}</p>
              {p.rating && <p className="mt-3 text-sm"><span className="text-amber-500">★</span> {p.rating.average} · {p.rating.count} review{p.rating.count === 1 ? "" : "s"}</p>}
              <dl className="mt-6 grid grid-cols-2 gap-4 text-sm">
                <div><dt className="text-ink-3">Formats</dt><dd className="font-medium">{(p.deliverable_formats.length ? p.deliverable_formats : p.formats).join(", ")}</dd></div>
                <div><dt className="text-ink-3">Language</dt><dd className="font-medium uppercase">{p.language}</dd></div>
                <div><dt className="text-ink-3">Version</dt><dd className="font-medium">v{p.version}</dd></div>
                <div><dt className="text-ink-3">Released</dt><dd className="font-medium">{date(p.published_at)}</dd></div>
              </dl>
            </div>
          </div>

          <section className="mt-12"><h2 className="font-display text-xl font-semibold">About this product</h2>
            <p className="mt-3 whitespace-pre-line leading-relaxed text-ink-2">{p.description}</p></section>

          {p.benefits.length > 0 && <section className="mt-10"><h2 className="font-display text-xl font-semibold">What you get</h2>
            <ul className="mt-4 grid gap-3 sm:grid-cols-2">{p.benefits.map((b) => <li key={b} className="flex gap-2.5 rounded-lg bg-paper p-3 text-sm"><span className="text-brand-600">✓</span>{b}</li>)}</ul></section>}

          {p.contents_list.length > 0 && <section className="mt-10"><h2 className="font-display text-xl font-semibold">Contents</h2>
            <ol className="mt-4 divide-y divide-line rounded-xl border border-line">{p.contents_list.map((c, i) => <li key={i} className="flex gap-4 px-4 py-3 text-sm"><span className="num text-ink-3">{String(i + 1).padStart(2, "0")}</span>{c}</li>)}</ol></section>}

          {p.previews.length > 0 && <section className="mt-10"><h2 className="font-display text-xl font-semibold">Free preview</h2>
            <ul className="mt-4 space-y-2">{p.previews.map((f) => <li key={f.id}><a href={`/api/store/previews/${f.id}`} className="flex items-center justify-between rounded-lg border border-line px-4 py-3 text-sm hover:bg-paper" target="_blank" rel="noreferrer">
              <span className="font-medium">{f.filename}</span><span className="text-ink-3">{bytes(f.size_bytes)} · Open preview →</span></a></li>)}</ul></section>}

          <section className="mt-10"><h2 className="font-display text-xl font-semibold">Licence</h2><p className="mt-3 text-sm leading-relaxed text-ink-2">{p.license_summary || "Personal use licence."}</p></section>

          {p.faq.length > 0 && <section className="mt-10"><h2 className="font-display text-xl font-semibold">Frequently asked questions</h2>
            <div className="mt-4 divide-y divide-line rounded-xl border border-line">{p.faq.map((f) => (
              <details key={f.q} className="group px-4 py-3"><summary className="cursor-pointer list-none font-medium">{f.q}<span className="float-right text-ink-3 group-open:rotate-45">+</span></summary>
                <p className="mt-2 text-sm text-ink-2">{f.a}</p></details>))}</div></section>}

          <section className="mt-10"><h2 className="font-display text-xl font-semibold">Customer reviews</h2>
            {p.reviews.length === 0 ? <p className="mt-3 text-sm text-ink-3">No reviews yet. Reviews can only be left by verified buyers.</p> :
              <ul className="mt-4 space-y-4">{p.reviews.map((r) => <li key={r.id} className="rounded-xl border border-line p-4">
                <p className="text-amber-500">{"★".repeat(r.rating)}<span className="text-line">{"★".repeat(5 - r.rating)}</span></p>
                {r.title && <p className="mt-1 font-medium">{r.title}</p>}<p className="mt-1 text-sm text-ink-2">{r.body}</p>
                <p className="mt-2 text-xs text-ink-3">{r.author}{r.verified_purchase && " · Verified purchase"} · {date(r.created_at)}</p></li>)}</ul>}
          </section>
        </div>
        <aside className="lg:sticky lg:top-24 lg:self-start"><div className="rounded-2xl border border-line p-6 shadow-sm"><BuyBox p={p} /></div></aside>
      </div>
      {(p.bundle_items?.length ?? 0) > 0 && <section className="mt-16"><h2 className="font-display text-2xl font-semibold">Included in this bundle</h2>
        <p className="mb-6 mt-1 text-sm text-ink-2">Buying this bundle adds all {p.bundle_items!.length} products below to your library once payment is confirmed.</p>
        <div className="grid grid-cols-2 gap-5 sm:grid-cols-4">{p.bundle_items!.map((r) => <ProductCard key={r.id} p={r} />)}</div></section>}
      {p.related.length > 0 && <section className="mt-16"><h2 className="mb-6 font-display text-2xl font-semibold">You may also like</h2>
        <div className="grid grid-cols-2 gap-5 sm:grid-cols-4">{p.related.map((r) => <ProductCard key={r.id} p={r} />)}</div></section>}
    </div>
  );
}
