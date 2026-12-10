"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useCart } from "@/lib/cart";
import { useSession } from "@/lib/session";

export function Logo({ dark }: { dark?: boolean }) {
  return (
    <span className="flex items-center gap-2">
      <span className="grid h-8 w-8 place-items-center rounded-lg bg-brand-600 font-display text-sm font-bold text-white">N</span>
      <span className={`font-display text-lg font-semibold tracking-tight ${dark ? "text-white" : "text-ink"}`}>NEXORA<span className="text-brand-600"> AI</span></span>
    </span>
  );
}

export function StoreHeader() {
  const lines = useCart();
  const { session } = useSession();
  const router = useRouter();
  const [q, setQ] = useState("");
  return (
    <header className="sticky top-0 z-30 border-b border-line bg-white/90 backdrop-blur">
      <div className="mx-auto flex h-16 max-w-7xl items-center gap-6 px-4 sm:px-6">
        <Link href="/" aria-label="NEXORA AI home"><Logo /></Link>
        <nav className="hidden items-center gap-5 text-sm text-ink-2 md:flex">
          <Link href="/products" className="hover:text-ink">All products</Link>
          <Link href="/products?workspace=financial_templates" className="hover:text-ink">Templates</Link>
          <Link href="/products?workspace=books" className="hover:text-ink">Guides</Link>
          <Link href="/products?workspace=courses" className="hover:text-ink">Courses</Link>
          <Link href="/help" className="hover:text-ink">Help</Link>
        </nav>
        <form className="ml-auto hidden max-w-xs flex-1 sm:block" onSubmit={(e) => { e.preventDefault(); router.push(`/products?q=${encodeURIComponent(q)}`); }}>
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search products…" aria-label="Search products"
            className="h-9 w-full rounded-lg border border-line bg-paper px-3 text-sm focus:border-brand-500 focus:bg-white focus:outline-none" />
        </form>
        <div className="ml-auto flex items-center gap-4 text-sm sm:ml-0">
          {session?.is_staff && <Link href="/admin" className="hidden font-medium text-brand-700 hover:underline sm:inline">Command Center</Link>}
          <Link href={session ? "/account" : "/account/login"} className="text-ink-2 hover:text-ink">{session ? "My library" : "Sign in"}</Link>
          <Link href="/cart" className="relative rounded-lg border border-line px-3 py-1.5 font-medium hover:bg-paper">
            Cart{lines.length > 0 && <span className="ml-1.5 rounded-full bg-brand-600 px-1.5 text-xs text-white">{lines.length}</span>}
          </Link>
        </div>
      </div>
    </header>
  );
}
