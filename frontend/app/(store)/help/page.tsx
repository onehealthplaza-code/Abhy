import type { Metadata } from "next";
import Link from "next/link";
import { SupportAssistant } from "@/components/store/SupportAssistant";
import { serverApi } from "@/lib/api";

export const metadata: Metadata = { title: "Help centre", description: "Answers about downloads, licences, subscriptions and refunds." };

export default async function Help() {
  const pages = (await serverApi<{ slug: string; title: string }[]>("/api/store/policies")) || [];
  return (
    <div className="mx-auto max-w-5xl px-4 py-12 sm:px-6">
      <h1 className="font-display text-4xl font-semibold tracking-tight">Help centre</h1>
      <p className="mt-2 text-ink-3">Search our help pages and product information, or contact a person from your account.</p>
      <div className="mt-8 grid gap-8 md:grid-cols-[3fr_2fr]">
        <SupportAssistant />
        <div>
          <h2 className="font-semibold">Help pages</h2>
          {pages.length === 0 ? <p className="mt-2 text-sm text-ink-3">No help pages have been published yet.</p> :
            <ul className="mt-3 space-y-2">{pages.map((p) => <li key={p.slug}><Link href={`/help/${p.slug}`} className="text-brand-700 hover:underline">{p.title}</Link></li>)}</ul>}
          <p className="mt-6 text-sm text-ink-3">Refunds and order questions: <Link href="/account#support" className="text-brand-700">Account → Support</Link></p>
        </div>
      </div>
    </div>
  );
}
