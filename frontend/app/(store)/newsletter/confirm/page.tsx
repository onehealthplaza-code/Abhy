"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { ErrorNote, Notice } from "@/components/ui";
import { api } from "@/lib/api";

export default function ConfirmNewsletter() {
  const [state, setState] = useState<"working" | "done" | "error">("working");
  const [err, setErr] = useState<unknown>(null);
  useEffect(() => {
    const token = new URLSearchParams(location.search).get("token") || "";
    api("/api/store/newsletter/confirm", { method: "POST", json: { token } }).then(() => setState("done")).catch((x) => { setErr(x); setState("error"); });
  }, []);
  return (
    <div className="mx-auto max-w-md px-4 py-16">
      <h1 className="font-display text-3xl font-semibold tracking-tight">Newsletter</h1>
      <div className="mt-6">{state === "working" ? <p className="text-ink-3">Confirming…</p> : state === "done" ?
        <Notice tone="success">You&apos;re subscribed. Every email includes an unsubscribe link.</Notice> : <ErrorNote error={err} />}</div>
      <p className="mt-6 text-sm"><Link href="/" className="text-brand-700">Back to the marketplace</Link></p>
    </div>
  );
}
