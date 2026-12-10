"use client";
import { useState } from "react";
import { api } from "@/lib/api";

export function Newsletter() {
  const [email, setEmail] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  return (
    <form className="mt-5 flex max-w-md gap-2" onSubmit={async (e) => {
      e.preventDefault(); setErr(null);
      try { const r = await api<{ message: string }>("/api/store/newsletter", { method: "POST", json: { email } }); setMsg(r.message); setEmail(""); }
      catch (x) { setErr((x as Error).message); }
    }}>
      {msg ? <p className="text-sm text-brand-100">{msg}</p> : <>
        <input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@company.com" aria-label="Email address"
          className="h-11 flex-1 rounded-lg border border-white/20 bg-white/10 px-3 text-sm text-white placeholder:text-white/50 focus:outline-none focus:ring-2 focus:ring-white/40" />
        <button className="h-11 rounded-lg bg-white px-5 text-sm font-semibold text-brand-900 hover:bg-brand-50">Subscribe</button>
      </>}
      {err && <p className="text-sm text-red-200">{err}</p>}
    </form>
  );
}
