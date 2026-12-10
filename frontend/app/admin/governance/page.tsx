"use client";
import { useCallback, useEffect, useState } from "react";
import { Badge, Button, Card, ErrorNote, Field, Input, Notice, PageHeader, Select, StatusBadge, Table, Tabs, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { dateTime, label } from "@/lib/format";
import { useSession } from "@/lib/session";
import type { User } from "@/lib/types";

type Log = { id: number; actor: string | null; action: string; entity_type: string; entity_id: string | null; data: Record<string, unknown>; ip: string | null; created_at: string };
type Status = { environment: string; payments: { configured: boolean }; ai: { configured: boolean; provider: string | null; model: string | null }; production_readiness_problems: string[] };

export default function Governance() {
  const { session, can } = useSession();
  const [tab, setTab] = useState<"users" | "audit" | "permissions" | "settings" | "integrations">("users");
  const [users, setUsers] = useState<User[]>([]);
  const [logs, setLogs] = useState<Log[]>([]);
  const [perm, setPerm] = useState<Record<string, string[]>>({});
  const [settings, setSettings] = useState<Record<string, unknown>>({});
  const [status, setStatus] = useState<Status | null>(null);
  const [action, setAction] = useState("");
  const [err, setErr] = useState<unknown>(null);
  const [nu, setNu] = useState({ email: "", full_name: "", role: "editor", password: "" });
  const load = useCallback(() => {
    api<User[]>("/api/admin/users").then(setUsers).catch(setErr);
    if (can("audit:read")) api<Log[]>(`/api/admin/audit-logs?${action ? `action=${encodeURIComponent(action)}` : ""}`).then(setLogs).catch(setErr);
    api<Record<string, string[]>>("/api/admin/permissions").then(setPerm).catch(() => {});
    api<Record<string, unknown>>("/api/admin/settings").then(setSettings).catch(() => {});
    api<Status>("/api/admin/system/status").then(setStatus).catch(() => {});
  }, [action, can]);
  useEffect(() => { load(); }, [load]);
  const roles = ["ceo", "admin", "editor", "marketing", "finance", "support"];
  return (
    <>
      <PageHeader title="Administration & Governance" subtitle="Accounts, role-based permissions, approval policies, integrations and the complete audit trail." />
      <Tabs value={tab} onChange={setTab} tabs={[{ key: "users", label: "Staff accounts" }, { key: "audit", label: "Audit log" }, { key: "permissions", label: "Permissions" }, { key: "settings", label: "Policies" }, { key: "integrations", label: "Integrations & security" }]} />
      <ErrorNote error={err} />
      {tab === "users" && <div className="grid gap-6 lg:grid-cols-[2fr_1fr]">
        <Card><Table head={["Name", "Role", "Status", "Last login", ""]} empty={!users.length}>
          {users.map((u) => <tr key={u.id}><td className="px-3 py-2"><p className="font-medium">{u.full_name}</p><p className="text-xs text-ink-3">{u.email}</p></td>
            <td className="px-3 py-2">{u.id === session?.user.id ? <Badge tone="blue">{u.role}</Badge> :
              <Select className="!h-8 !w-32" value={u.role} onChange={async (e) => { setErr(null); try { await api(`/api/admin/users/${u.id}`, { method: "PATCH", json: { role: e.target.value } }); load(); } catch (x) { setErr(x); } }}>
                {roles.map((r) => <option key={r} value={r}>{label(r)}</option>)}</Select>}</td>
            <td className="px-3 py-2"><StatusBadge status={u.is_active ? "active" : "ended"} /></td><td className="px-3 py-2 text-ink-3">{dateTime(u.last_login_at)}</td>
            <td className="px-3 py-2 text-right">{u.id !== session?.user.id && <button className="text-xs text-brand-700" onClick={async () => { setErr(null); try { await api(`/api/admin/users/${u.id}`, { method: "PATCH", json: { is_active: !u.is_active } }); load(); } catch (x) { setErr(x); } }}>{u.is_active ? "Deactivate" : "Reactivate"}</button>}</td></tr>)}
        </Table></Card>
        <Card title="Add staff member"><form className="space-y-3" onSubmit={async (e) => {
          e.preventDefault(); setErr(null);
          try { await api("/api/admin/users", { method: "POST", json: nu }); setNu({ email: "", full_name: "", role: "editor", password: "" }); load(); } catch (x) { setErr(x); }
        }}>
          <Field label="Full name"><Input required value={nu.full_name} onChange={(e) => setNu({ ...nu, full_name: e.target.value })} /></Field>
          <Field label="Email"><Input required type="email" value={nu.email} onChange={(e) => setNu({ ...nu, email: e.target.value })} /></Field>
          <Field label="Role"><Select value={nu.role} onChange={(e) => setNu({ ...nu, role: e.target.value })}>{roles.map((r) => <option key={r} value={r}>{label(r)}</option>)}</Select></Field>
          <Field label="Temporary password" hint="At least 12 characters. Share it securely."><Input required type="password" minLength={12} value={nu.password} onChange={(e) => setNu({ ...nu, password: e.target.value })} autoComplete="new-password" /></Field>
          <Button type="submit">Create account</Button></form></Card>
      </div>}
      {tab === "audit" && <Card action={<Input className="!h-8 !w-56" placeholder="Filter by action" value={action} onChange={(e) => setAction(e.target.value)} />} title="Audit trail">
        <Table head={["When", "Actor", "Action", "Entity", "Details", "IP"]} empty={!logs.length}>
          {logs.map((l) => <tr key={l.id}><td className="whitespace-nowrap px-3 py-2 text-ink-3">{dateTime(l.created_at)}</td><td className="px-3 py-2">{l.actor || "system"}</td>
            <td className="px-3 py-2 font-mono text-xs">{l.action}</td><td className="px-3 py-2">{l.entity_type} {l.entity_id && `#${l.entity_id}`}</td>
            <td className="max-w-xs truncate px-3 py-2 font-mono text-xs text-ink-3" title={JSON.stringify(l.data)}>{JSON.stringify(l.data)}</td><td className="px-3 py-2 text-ink-3">{l.ip}</td></tr>)}
        </Table></Card>}
      {tab === "permissions" && <Card title="Role-based permission matrix"><div className="overflow-x-auto"><table className="w-full text-sm">
        <thead><tr className="border-b border-line text-xs text-ink-3"><th className="px-3 py-2 text-left">Permission</th>{roles.map((r) => <th key={r} className="px-3 py-2">{label(r)}</th>)}</tr></thead>
        <tbody>{Object.entries(perm).map(([p, rs]) => <tr key={p} className="border-b border-line"><td className="px-3 py-1.5 font-mono text-xs">{p}</td>{roles.map((r) => <td key={r} className="text-center">{rs.includes(r) ? <span className="text-emerald-700">✓</span> : <span className="text-line">·</span>}</td>)}</tr>)}</tbody></table></div></Card>}
      {tab === "settings" && <div className="grid gap-6 md:grid-cols-3">{Object.entries(settings).map(([k, v]) => <SettingCard key={k} k={k} v={v} onDone={load} />)}</div>}
      {tab === "integrations" && status && <div className="grid gap-6 md:grid-cols-2">
        <Card title="Integrations"><ul className="space-y-3 text-sm">
          <li className="flex justify-between"><span>Payments (Stripe)</span><StatusBadge status={status.payments.configured ? "active" : "blocked"} /></li>
          <li className="flex justify-between"><span>AI provider {status.ai.model && `(${status.ai.provider} · ${status.ai.model})`}</span><StatusBadge status={status.ai.configured ? "active" : "blocked"} /></li>
          <li className="flex justify-between"><span>Email delivery</span><Badge>not yet integrated</Badge></li>
          <li className="flex justify-between"><span>Object storage</span><Badge>local private disk</Badge></li></ul>
          <p className="mt-4 text-xs text-ink-3">API keys are read only from server environment variables or a secret manager and are never stored in the database or shown in this interface.</p></Card>
        <Card title="Production readiness">{status.production_readiness_problems.length === 0 ? <Notice tone="success">No blocking configuration problems.</Notice> :
          <ul className="list-disc space-y-1 pl-5 text-sm text-amber-900">{status.production_readiness_problems.map((p) => <li key={p}>{p}</li>)}</ul>}
          <p className="mt-4 text-xs text-ink-3">Environment: {status.environment}. The API refuses to start in production while any problem remains. Backups: see docs/OPERATIONS.md.</p></Card>
      </div>}
    </>
  );
}

function SettingCard({ k, v, onDone }: { k: string; v: unknown; onDone: () => void }) {
  const [text, setText] = useState(JSON.stringify(v, null, 2));
  const [err, setErr] = useState<unknown>(null);
  const [ok, setOk] = useState(false);
  return <Card title={label(k)}><Textarea className="min-h-48 font-mono text-xs" value={text} onChange={(e) => setText(e.target.value)} />
    <ErrorNote error={err} />{ok && <p className="text-xs text-emerald-700">Saved</p>}
    <Button size="sm" className="mt-2" onClick={async () => { setErr(null); setOk(false); try { await api(`/api/admin/settings/${k}`, { method: "PUT", json: JSON.parse(text) }); setOk(true); onDone(); } catch (x) { setErr(x); } }}>Save</Button></Card>;
}
