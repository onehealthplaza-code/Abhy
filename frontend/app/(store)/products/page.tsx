import Link from "next/link";
import { ProductCard } from "@/components/ProductCard";
import { serverApi } from "@/lib/api";
import type { Category, ProductCard as P } from "@/lib/types";

export const metadata = { title: "All products" };
type SP = Promise<Record<string, string | undefined>>;

const WORKSPACES = ["books", "business_toolkits", "financial_templates", "research_reports", "courses", "presentations", "creative_assets", "software"];
const FORMATS = ["PDF", "EPUB", "DOCX", "XLSX", "PPTX", "CSV", "PNG", "ZIP"];

export default async function Catalog({ searchParams }: { searchParams: SP }) {
  const sp = await searchParams;
  const params = new URLSearchParams(Object.entries(sp).filter(([, v]) => v) as [string, string][]);
  const [list, cats] = await Promise.all([
    serverApi<{ items: P[]; total: number; page: number; page_size: number }>(`/api/store/products?${params}`),
    serverApi<Category[]>("/api/store/categories"),
  ]);
  const href = (patch: Record<string, string | undefined>) => {
    const next = new URLSearchParams(params);
    Object.entries(patch).forEach(([k, v]) => (v ? next.set(k, v) : next.delete(k)));
    next.delete("page");
    return `/products?${next}`;
  };
  const chip = (active: boolean) => `block rounded-md px-2 py-1 ${active ? "bg-brand-50 font-medium text-brand-700" : "text-ink-2 hover:bg-paper"}`;
  return (
    <div className="mx-auto max-w-7xl px-4 py-10 sm:px-6">
      <div className="mb-8 flex flex-wrap items-end justify-between gap-4">
        <div><h1 className="font-display text-3xl font-semibold tracking-tight">{sp.q ? `Results for “${sp.q}”` : "All products"}</h1>
          <p className="mt-1 text-sm text-ink-3">{list?.total ?? 0} product{list?.total === 1 ? "" : "s"}</p></div>
        <form className="flex gap-2" action="/products">
          {Object.entries(sp).filter(([k, v]) => v && k !== "sort" && k !== "page").map(([k, v]) => <input key={k} type="hidden" name={k} value={v} />)}
          <label className="sr-only" htmlFor="sort">Sort</label>
          <select id="sort" name="sort" defaultValue={sp.sort || "newest"} className="h-10 rounded-lg border border-line px-3 text-sm">
            <option value="newest">Newest</option><option value="price_asc">Price: low to high</option><option value="price_desc">Price: high to low</option><option value="title">Title A–Z</option>
          </select>
          <button className="h-10 rounded-lg border border-line px-4 text-sm font-medium hover:bg-paper">Apply</button>
        </form>
      </div>
      <div className="grid gap-10 lg:grid-cols-[220px_1fr]">
        <aside className="space-y-7 text-sm">
          <div><p className="mb-2 font-semibold">Category</p>
            <Link href={href({ category: undefined })} className={chip(!sp.category)}>All</Link>
            {cats?.map((c) => <Link key={c.id} href={href({ category: c.slug })} className={chip(sp.category === c.slug)}>{c.name} <span className="text-ink-3">({c.product_count})</span></Link>)}</div>
          <div><p className="mb-2 font-semibold">Type</p>
            <Link href={href({ workspace: undefined })} className={chip(!sp.workspace)}>All types</Link>
            {WORKSPACES.map((w) => <Link key={w} href={href({ workspace: w })} className={chip(sp.workspace === w)}>{w.replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase())}</Link>)}</div>
          <div><p className="mb-2 font-semibold">Format</p><div className="flex flex-wrap gap-1.5">
            {FORMATS.map((f) => <Link key={f} href={href({ format: sp.format === f ? undefined : f })}
              className={`rounded-md border px-2 py-0.5 text-xs ${sp.format === f ? "border-brand-500 bg-brand-50 text-brand-700" : "border-line text-ink-2"}`}>{f}</Link>)}</div></div>
          <div><p className="mb-2 font-semibold">Price</p>
            {[["Under $25", "2500"], ["Under $50", "5000"], ["Any price", undefined]].map(([l, v]) =>
              <Link key={l} href={href({ max_price_cents: v })} className={chip(sp.max_price_cents === v)}>{l}</Link>)}</div>
        </aside>
        <div>
          {!list ? <p className="text-ink-3">Catalog unavailable.</p> : list.items.length === 0 ? (
            <div className="rounded-xl border border-dashed border-line p-12 text-center"><p className="font-medium">No products match these filters.</p>
              <Link href="/products" className="mt-2 inline-block text-sm text-brand-700 hover:underline">Clear filters</Link></div>
          ) : (
            <div className="grid grid-cols-2 gap-x-5 gap-y-9 sm:grid-cols-3">{list.items.map((p) => <ProductCard key={p.id} p={p} />)}</div>
          )}
          {list && list.total > list.page_size && (
            <div className="mt-10 flex justify-center gap-2">
              {Array.from({ length: Math.ceil(list.total / list.page_size) }, (_, i) => i + 1).map((n) => {
                const q = new URLSearchParams(params); q.set("page", String(n));
                return <Link key={n} href={`/products?${q}`} className={`rounded-md border px-3 py-1 text-sm ${n === list.page ? "border-brand-500 bg-brand-50" : "border-line"}`}>{n}</Link>;
              })}
            </div>)}
        </div>
      </div>
    </div>
  );
}
