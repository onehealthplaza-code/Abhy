"use client";
import { useCallback, useEffect, useMemo, useState } from "react";
import { Badge, Button, Card, ErrorNote, Field, Input, PageHeader, Select, Tabs, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { label } from "@/lib/format";
import { useSession } from "@/lib/session";

type Ev = { id: number; title: string; kind: string; date: string; recurrence: string; product_id: number | null; notes: string };
const KINDS = ["research", "production", "review", "launch", "campaign", "promotion", "content", "update"];
const tone: Record<string, string> = { launch: "green", campaign: "violet", promotion: "amber", review: "blue", research: "gray", production: "blue", content: "gray", update: "gray" };
const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;

export default function CalendarPage() {
  const { can } = useSession();
  const [view, setView] = useState<"month" | "week" | "day">("month");
  const [anchor, setAnchor] = useState(new Date());
  const [events, setEvents] = useState<Ev[]>([]);
  const [err, setErr] = useState<unknown>(null);
  const [f, setF] = useState({ title: "", kind: "production", starts_on: iso(new Date()), recurrence: "none", notes: "" });

  const { start, end, days } = useMemo(() => {
    const a = new Date(anchor.getFullYear(), anchor.getMonth(), anchor.getDate());
    let s: Date, e: Date;
    if (view === "day") { s = a; e = a; }
    else if (view === "week") { s = new Date(a); s.setDate(a.getDate() - ((a.getDay() + 6) % 7)); e = new Date(s); e.setDate(s.getDate() + 6); }
    else { const first = new Date(a.getFullYear(), a.getMonth(), 1); s = new Date(first); s.setDate(1 - ((first.getDay() + 6) % 7)); e = new Date(s); e.setDate(s.getDate() + 41); }
    const ds: Date[] = []; for (const d = new Date(s); d <= e; d.setDate(d.getDate() + 1)) ds.push(new Date(d));
    return { start: iso(s), end: iso(e), days: ds };
  }, [anchor, view]);
  const load = useCallback(() => { api<Ev[]>(`/api/admin/calendar?start=${start}&end=${end}`).then(setEvents).catch(setErr); }, [start, end]);
  useEffect(() => { load(); }, [load]);
  const shift = (n: number) => { const d = new Date(anchor); if (view === "month") d.setMonth(d.getMonth() + n); else d.setDate(d.getDate() + n * (view === "week" ? 7 : 1)); setAnchor(d); };
  const today = iso(new Date());
  return (
    <>
      <PageHeader title="Product & Content Calendar" subtitle="Schedule research, production, reviews, launches, campaigns and promotions — with recurring workflows."
        actions={<><Button variant="secondary" size="sm" onClick={() => shift(-1)}>←</Button><Button variant="secondary" size="sm" onClick={() => setAnchor(new Date())}>Today</Button><Button variant="secondary" size="sm" onClick={() => shift(1)}>→</Button></>} />
      <Tabs value={view} onChange={setView} tabs={[{ key: "month", label: "Month" }, { key: "week", label: "Week" }, { key: "day", label: "Day" }]} />
      <ErrorNote error={err} />
      <div className="grid gap-6 lg:grid-cols-[1fr_300px]">
        <div>
          <p className="mb-3 font-display text-lg font-semibold">{anchor.toLocaleDateString("en-GB", view === "day" ? { weekday: "long", day: "numeric", month: "long", year: "numeric" } : { month: "long", year: "numeric" })}</p>
          <div className={`grid gap-px overflow-hidden rounded-xl border border-line bg-line ${view === "day" ? "grid-cols-1" : "grid-cols-7"}`}>
            {view !== "day" && ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map((d) => <div key={d} className="bg-paper px-2 py-1.5 text-xs font-semibold text-ink-3">{d}</div>)}
            {days.map((d) => {
              const k = iso(d); const evs = events.filter((e) => e.date === k);
              const dim = view === "month" && d.getMonth() !== anchor.getMonth();
              return <div key={k} className={`bg-white p-1.5 ${view === "month" ? "min-h-24" : "min-h-48"} ${dim ? "opacity-50" : ""}`}>
                <p className={`mb-1 text-xs ${k === today ? "inline-block rounded-full bg-brand-600 px-1.5 font-semibold text-white" : "text-ink-3"}`}>{d.getDate()}</p>
                <ul className="space-y-1">{evs.map((e, i) => <li key={`${e.id}-${i}`} className="group flex items-start justify-between gap-1">
                  <Badge tone={tone[e.kind]} className="!block w-full truncate text-left" >{e.recurrence !== "none" && "↻ "}{e.title}</Badge>
                  {can("calendar:write") && <button className="hidden text-[10px] text-red-700 group-hover:block" aria-label={`Delete ${e.title}`} onClick={async () => { if (confirm(`Delete "${e.title}"${e.recurrence !== "none" ? " and all its repeats" : ""}?`)) { await api(`/api/admin/calendar/${e.id}`, { method: "DELETE" }); load(); } }}>✕</button>}
                </li>)}</ul></div>;
            })}
          </div>
        </div>
        {can("calendar:write") && <Card title="Schedule"><form className="space-y-3" onSubmit={async (e) => {
          e.preventDefault(); setErr(null);
          try { await api("/api/admin/calendar", { method: "POST", json: f }); setF({ ...f, title: "", notes: "" }); load(); } catch (x) { setErr(x); }
        }}>
          <Field label="Title"><Input required value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} /></Field>
          <Field label="Type"><Select value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })}>{KINDS.map((k) => <option key={k} value={k}>{label(k)}</option>)}</Select></Field>
          <Field label="Date"><Input type="date" value={f.starts_on} onChange={(e) => setF({ ...f, starts_on: e.target.value })} /></Field>
          <Field label="Repeat"><Select value={f.recurrence} onChange={(e) => setF({ ...f, recurrence: e.target.value })}><option value="none">Does not repeat</option><option value="weekly">Weekly</option><option value="monthly">Monthly</option></Select></Field>
          <Field label="Notes"><Textarea className="min-h-16" value={f.notes} onChange={(e) => setF({ ...f, notes: e.target.value })} /></Field>
          <Button type="submit">Add to calendar</Button></form></Card>}
      </div>
    </>
  );
}
