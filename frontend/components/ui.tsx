"use client";
import Link from "next/link";
import type { ButtonHTMLAttributes, InputHTMLAttributes, ReactNode, SelectHTMLAttributes, TextareaHTMLAttributes } from "react";
import { ApiError } from "@/lib/api";

import { cx } from "@/lib/cx";
export { cx };

type BtnProps = ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "primary" | "secondary" | "ghost" | "danger"; size?: "sm" | "md" | "lg"; loading?: boolean };
export function Button({ variant = "primary", size = "md", loading, className, children, disabled, ...rest }: BtnProps) {
  const v = {
    primary: "bg-brand-600 text-white hover:bg-brand-700 shadow-sm",
    secondary: "bg-white text-ink border border-line hover:border-ink-3/40 hover:bg-paper",
    ghost: "text-ink-2 hover:bg-paper",
    danger: "bg-white text-red-700 border border-red-200 hover:bg-red-50",
  }[variant];
  const s = { sm: "h-8 px-3 text-sm", md: "h-10 px-4 text-sm", lg: "h-12 px-6 text-base" }[size];
  return (
    <button {...rest} disabled={disabled || loading}
      className={cx("inline-flex items-center justify-center gap-2 rounded-lg font-medium transition-colors disabled:opacity-50 disabled:cursor-not-allowed", v, s, className)}>
      {loading && <span className="h-3.5 w-3.5 animate-spin rounded-full border-2 border-current border-r-transparent" aria-hidden />}
      {children}
    </button>
  );
}
export function LinkButton({ href, children, variant = "primary", className }: { href: string; children: ReactNode; variant?: "primary" | "secondary"; className?: string }) {
  return <Link href={href} className={cx("inline-flex h-10 items-center justify-center rounded-lg px-4 text-sm font-medium transition-colors",
    variant === "primary" ? "bg-brand-600 text-white hover:bg-brand-700" : "border border-line bg-white hover:bg-paper", className)}>{children}</Link>;
}
export function Card({ children, className, title, action }: { children: ReactNode; className?: string; title?: ReactNode; action?: ReactNode }) {
  return (
    <section className={cx("rounded-xl border border-line bg-white", className)}>
      {(title || action) && <header className="flex items-center justify-between gap-3 border-b border-line px-5 py-3.5">
        <h2 className="text-sm font-semibold text-ink">{title}</h2>{action}</header>}
      <div className="p-5">{children}</div>
    </section>
  );
}
const tones: Record<string, string> = {
  gray: "bg-slate-100 text-slate-700", blue: "bg-brand-50 text-brand-700", green: "bg-emerald-50 text-emerald-700",
  amber: "bg-amber-50 text-amber-800", red: "bg-red-50 text-red-700", violet: "bg-violet-50 text-violet-700",
};
export function Badge({ children, tone = "gray", className }: { children: ReactNode; tone?: keyof typeof tones | string; className?: string }) {
  return <span className={cx("inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-xs font-medium", tones[tone] || tones.gray, className)}>{children}</span>;
}
export function SampleBadge() {
  return <Badge tone="amber" className="uppercase tracking-wide">Sample</Badge>;
}
const statusTone: Record<string, string> = {
  paid: "green", published: "green", approved: "green", resolved: "green", completed: "green", applied: "green", active: "green", accepted: "green",
  pending: "amber", awaiting_approval: "amber", approval: "amber", open: "blue", unreviewed: "amber", draft: "gray",
  sent: "green", trialing: "green", not_configured: "amber", past_due: "amber", running: "blue", unpaid: "red", incomplete_expired: "gray",
  failed: "red", rejected: "red", blocked: "red", refunded: "violet", canceled: "gray", archived: "gray", discarded: "gray", ended: "gray",
};
export function StatusBadge({ status }: { status: string }) {
  return <Badge tone={statusTone[status] || "blue"}>{status.replace(/_/g, " ")}</Badge>;
}
export function Field({ label, hint, children, error }: { label: string; hint?: string; children: ReactNode; error?: string }) {
  return (
    <label className="block">
      <span className="mb-1.5 block text-sm font-medium text-ink-2">{label}</span>
      {children}
      {hint && !error && <span className="mt-1 block text-xs text-ink-3">{hint}</span>}
      {error && <span className="mt-1 block text-xs text-red-700">{error}</span>}
    </label>
  );
}
const inputCls = "w-full rounded-lg border border-line bg-white px-3 py-2 text-sm text-ink placeholder:text-ink-3 focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-100";
export function Input(props: InputHTMLAttributes<HTMLInputElement>) { return <input {...props} className={cx(inputCls, "h-10", props.className)} />; }
export function Textarea(props: TextareaHTMLAttributes<HTMLTextAreaElement>) { return <textarea {...props} className={cx(inputCls, "min-h-24", props.className)} />; }
export function Select(props: SelectHTMLAttributes<HTMLSelectElement>) { return <select {...props} className={cx(inputCls, "h-10", props.className)} />; }

export function ErrorNote({ error }: { error: unknown }) {
  if (!error) return null;
  const e = error instanceof ApiError ? error : null;
  return (
    <div role="alert" className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">
      <p className="font-medium">{e ? e.message : String((error as Error).message || error)}</p>
      {e && e.problems.length > 0 && <ul className="mt-1 list-disc pl-5">{e.problems.map((p) => <li key={p}>{p}</li>)}</ul>}
    </div>
  );
}
export function Notice({ children, tone = "info" }: { children: ReactNode; tone?: "info" | "warning" | "success" }) {
  const t = { info: "border-brand-100 bg-brand-50 text-brand-900", warning: "border-amber-200 bg-amber-50 text-amber-900", success: "border-emerald-200 bg-emerald-50 text-emerald-900" }[tone];
  return <div className={cx("rounded-lg border px-4 py-3 text-sm", t)}>{children}</div>;
}
export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return <div className="rounded-xl border border-dashed border-line px-6 py-10 text-center"><p className="font-medium text-ink">{title}</p>
    {children && <div className="mt-1 text-sm text-ink-3">{children}</div>}</div>;
}
export function PageHeader({ title, subtitle, actions }: { title: string; subtitle?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div><h1 className="font-display text-2xl font-semibold tracking-tight text-ink">{title}</h1>
        {subtitle && <p className="mt-1 text-sm text-ink-3">{subtitle}</p>}</div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}
export function Stat({ label, value, delta, hint }: { label: string; value: ReactNode; delta?: number | null; hint?: string }) {
  return (
    <div className="rounded-xl border border-line bg-white p-4">
      <p className="text-xs font-medium uppercase tracking-wide text-ink-3">{label}</p>
      <p className="num mt-2 font-display text-2xl font-semibold text-ink">{value}</p>
      <div className="mt-1 h-4 text-xs">
        {delta !== undefined && delta !== null && Number.isFinite(delta) && (
          <span className={delta >= 0 ? "text-emerald-700" : "text-red-700"}>{delta >= 0 ? "▲" : "▼"} {Math.abs(delta).toFixed(1)}% vs prior period</span>)}
        {hint && <span className="text-ink-3">{hint}</span>}
      </div>
    </div>
  );
}
export function Table({ head, children, empty }: { head: ReactNode[]; children: ReactNode; empty?: boolean }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-sm">
        <thead><tr className="border-b border-line text-xs uppercase tracking-wide text-ink-3">{head.map((h, i) => <th key={i} className="px-3 py-2 font-medium">{h}</th>)}</tr></thead>
        <tbody className="divide-y divide-line">{children}</tbody>
      </table>
      {empty && <p className="px-3 py-6 text-center text-sm text-ink-3">Nothing here yet.</p>}
    </div>
  );
}
export function Tabs<T extends string>({ tabs, value, onChange }: { tabs: { key: T; label: string }[]; value: T; onChange: (k: T) => void }) {
  return (
    <div role="tablist" className="mb-5 flex gap-1 overflow-x-auto border-b border-line">
      {tabs.map((t) => (
        <button key={t.key} role="tab" aria-selected={value === t.key} onClick={() => onChange(t.key)}
          className={cx("-mb-px whitespace-nowrap border-b-2 px-3 py-2 text-sm font-medium",
            value === t.key ? "border-brand-600 text-brand-700" : "border-transparent text-ink-3 hover:text-ink")}>{t.label}</button>
      ))}
    </div>
  );
}
