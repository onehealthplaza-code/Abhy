import Link from "next/link";
import { Logo, StoreHeader } from "@/components/store/Header";
import { serverApi } from "@/lib/api";

export default async function StoreLayout({ children }: { children: React.ReactNode }) {
  // Only published help/legal pages are linked; drafts never appear on the storefront.
  const pages = (await serverApi<{ slug: string; title: string }[]>("/api/store/policies")) || [];
  return (
    <div className="flex min-h-screen flex-col">
      <StoreHeader />
      <main className="flex-1">{children}</main>
      <footer className="border-t border-line bg-paper">
        <div className="mx-auto grid max-w-7xl gap-8 px-4 py-12 text-sm sm:px-6 md:grid-cols-4">
          <div><Logo /><p className="mt-3 text-ink-3">Original digital products, created by our studio and delivered instantly after payment.</p></div>
          <div><p className="font-semibold">Shop</p><ul className="mt-3 space-y-2 text-ink-3">
            <li><Link href="/products">All products</Link></li><li><Link href="/products?sort=newest">New arrivals</Link></li></ul></div>
          <div><p className="font-semibold">Account</p><ul className="mt-3 space-y-2 text-ink-3">
            <li><Link href="/account">Library & downloads</Link></li><li><Link href="/account#support">Support & refunds</Link></li><li><Link href="/help">Help centre</Link></li>
            {pages.map((p) => <li key={p.slug}><Link href={`/help/${p.slug}`}>{p.title}</Link></li>)}</ul></div>
          <div><p className="font-semibold">Trust</p><ul className="mt-3 space-y-2 text-ink-3">
            <li>Secure checkout by Stripe</li><li>Files released only after confirmed payment</li><li>Clear licence on every product</li></ul></div>
        </div>
        <p className="border-t border-line py-5 text-center text-xs text-ink-3">© {new Date().getFullYear()} NEXORA AI. All rights reserved.</p>
      </footer>
    </div>
  );
}
