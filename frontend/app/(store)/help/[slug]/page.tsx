import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { serverApi } from "@/lib/api";
import { date } from "@/lib/format";

type Doc = { slug: string; title: string; body: string; updated_at: string };
type Params = Promise<{ slug: string }>;

export async function generateMetadata({ params }: { params: Params }): Promise<Metadata> {
  const d = await serverApi<Doc>(`/api/store/policies/${(await params).slug}`);
  return { title: d ? d.title : "Page not found" };
}

export default async function HelpPage({ params }: { params: Params }) {
  const d = await serverApi<Doc>(`/api/store/policies/${(await params).slug}`);
  if (!d) notFound();
  return (
    <article className="mx-auto max-w-3xl px-4 py-12 sm:px-6">
      <Link href="/help" className="text-sm text-brand-700">← Help centre</Link>
      <h1 className="mt-3 font-display text-4xl font-semibold tracking-tight">{d.title}</h1>
      <p className="mt-1 text-sm text-ink-3">Last updated {date(d.updated_at)}</p>
      <div className="mt-8 space-y-4 leading-relaxed text-ink-2">{d.body.split(/\n{2,}/).map((para, i) => <p key={i} className="whitespace-pre-line">{para}</p>)}</div>
    </article>
  );
}
