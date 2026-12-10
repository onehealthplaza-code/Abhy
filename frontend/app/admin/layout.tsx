"use client";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Logo } from "@/components/store/Header";
import { cx } from "@/components/ui";
import { api } from "@/lib/api";
import { useSession } from "@/lib/session";

const NAV: { group: string; items: { href: string; label: string; perm: string }[] }[] = [
  { group: "Executive", items: [{ href: "/admin", label: "Command Center", perm: "dashboard:read" }] },
  { group: "Create", items: [
    { href: "/admin/intelligence", label: "Market Intelligence", perm: "products:read" },
    { href: "/admin/factory", label: "Product Factory", perm: "products:read" },
    { href: "/admin/studio", label: "Content Studio", perm: "products:read" },
    { href: "/admin/catalog", label: "Brands & Catalog", perm: "products:read" },
    { href: "/admin/calendar", label: "Calendar", perm: "products:read" },
  ] },
  { group: "Sell", items: [
    { href: "/admin/orders", label: "Orders & Support", perm: "orders:read" },
    { href: "/admin/customers", label: "Customers", perm: "customers:read" },
    { href: "/admin/marketing", label: "Marketing", perm: "customers:read" },
  ] },
  { group: "Run", items: [
    { href: "/admin/finance", label: "Finance", perm: "finance:read" },
    { href: "/admin/agents", label: "AI Agents", perm: "products:read" },
    { href: "/admin/governance", label: "Governance", perm: "users:manage" },
  ] },
];

type Status = { payments: { configured: boolean }; ai: { configured: boolean; model: string | null }; environment: string };

export default function AdminLayout({ children }: { children: React.ReactNode }) {
  const { session, loading, can, logout } = useSession();
  const router = useRouter();
  const path = usePathname();
  const [status, setStatus] = useState<Status | null>(null);
  const [open, setOpen] = useState(false);
  useEffect(() => {
    if (loading) return;
    if (!session) router.replace(`/account/login?next=${encodeURIComponent(path)}`);
    else if (!session.is_staff) router.replace("/account");
    else if (session.mfa_setup_required) { if (path !== "/admin/security") router.replace("/admin/security"); }
    else api<Status>("/api/admin/system/status").then(setStatus).catch(() => {});
  }, [loading, session, router, path]);
  if (!session?.is_staff) return <div className="grid min-h-screen place-items-center text-ink-3">Checking access…</div>;
  return (
    <div className="min-h-screen bg-paper">
      <aside className={cx("fixed inset-y-0 left-0 z-40 w-64 border-r border-line bg-white transition-transform lg:translate-x-0", open ? "translate-x-0" : "-translate-x-full")}>
        <div className="flex h-16 items-center border-b border-line px-5"><Link href="/admin"><Logo /></Link></div>
        <nav className="h-[calc(100vh-8rem)] overflow-y-auto px-3 py-4">
          {NAV.map((g) => {
            const items = session.mfa_setup_required ? [] : g.items.filter((i) => can(i.perm));
            if (!items.length) return null;
            return (<div key={g.group} className="mb-5"><p className="px-3 pb-1.5 text-[11px] font-semibold uppercase tracking-wider text-ink-3">{g.group}</p>
              {items.map((i) => {
                const active = i.href === "/admin" ? path === "/admin" : path.startsWith(i.href);
                return <Link key={i.href} href={i.href} onClick={() => setOpen(false)} className={cx("block rounded-lg px-3 py-2 text-sm",
                  active ? "bg-brand-50 font-medium text-brand-700" : "text-ink-2 hover:bg-paper")}>{i.label}</Link>;
              })}</div>);
          })}
          <div className="mb-5"><p className="px-3 pb-1.5 text-[11px] font-semibold uppercase tracking-wider text-ink-3">Account</p>
            <Link href="/admin/security" onClick={() => setOpen(false)} className={cx("block rounded-lg px-3 py-2 text-sm",
              path === "/admin/security" ? "bg-brand-50 font-medium text-brand-700" : "text-ink-2 hover:bg-paper")}>My security</Link></div>
          <div className="mb-5"><p className="px-3 pb-1.5 text-[11px] font-semibold uppercase tracking-wider text-ink-3">Storefront</p>
            <Link href="/" className="block rounded-lg px-3 py-2 text-sm text-ink-2 hover:bg-paper">View marketplace ↗</Link></div>
        </nav>
        <div className="absolute bottom-0 w-full border-t border-line px-5 py-3 text-xs">
          <p className="truncate font-medium text-ink">{session.user.full_name || session.user.email}</p>
          <div className="flex justify-between text-ink-3"><span className="uppercase">{session.user.role}</span>
            <button onClick={async () => { await logout(); router.push("/"); }} className="hover:text-ink">Sign out</button></div>
        </div>
      </aside>
      <div className="lg:pl-64">
        <header className="sticky top-0 z-30 flex h-16 items-center gap-3 border-b border-line bg-white/90 px-4 backdrop-blur sm:px-8">
          <button className="rounded-lg border border-line px-2.5 py-1 text-sm lg:hidden" onClick={() => setOpen(!open)} aria-label="Toggle navigation">Menu</button>
          <div className="ml-auto flex items-center gap-2 text-xs">
            {status && <>
              <span className={cx("rounded-full px-2.5 py-1 font-medium", status.payments.configured ? "bg-emerald-50 text-emerald-700" : "bg-red-50 text-red-700")}>
                {status.payments.configured ? "● Payments live" : "● Payments not configured"}</span>
              <span className={cx("rounded-full px-2.5 py-1 font-medium", status.ai.configured ? "bg-emerald-50 text-emerald-700" : "bg-amber-50 text-amber-800")}>
                {status.ai.configured ? `● AI: ${status.ai.model}` : "● AI provider not configured"}</span>
              <span className="rounded-full bg-slate-100 px-2.5 py-1 font-medium uppercase text-slate-600">{status.environment}</span>
            </>}
          </div>
        </header>
        <main className="mx-auto max-w-7xl px-4 py-8 sm:px-8">
          {session.mfa_setup_required && <div className="mb-6 rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900">
            Set up two-factor authentication to unlock the Command Center. This is required for all staff accounts.</div>}
          {session.mfa_setup_required && path !== "/admin/security" ? null : children}</main>
      </div>
    </div>
  );
}
