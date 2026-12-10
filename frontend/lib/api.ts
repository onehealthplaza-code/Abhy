export class ApiError extends Error {
  status: number;
  problems: string[];
  constructor(status: number, message: string, problems: string[] = []) {
    super(message);
    this.status = status;
    this.problems = problems;
  }
}

function messageFrom(detail: unknown): { message: string; problems: string[] } {
  if (typeof detail === "string") return { message: detail, problems: [] };
  if (Array.isArray(detail)) {
    const msgs = detail.map((d: { loc?: string[]; msg?: string }) =>
      `${(d.loc || []).filter((x) => x !== "body").join(".")}: ${d.msg}`);
    return { message: "Please check the highlighted fields", problems: msgs };
  }
  if (detail && typeof detail === "object") {
    const d = detail as { message?: string; problems?: string[] };
    return { message: d.message || "Request failed", problems: d.problems || [] };
  }
  return { message: "Request failed", problems: [] };
}

/** Browser-side API call. Requests go to /api/* which Next.js proxies to FastAPI (same-origin cookie). */
export async function api<T = unknown>(path: string, init: RequestInit & { json?: unknown } = {}): Promise<T> {
  const { json, headers, ...rest } = init;
  const res = await fetch(path, {
    credentials: "same-origin",
    ...rest,
    headers: { ...(json !== undefined ? { "content-type": "application/json" } : {}), ...headers },
    body: json !== undefined ? JSON.stringify(json) : rest.body,
  });
  if (res.status === 204) return undefined as T;
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const { message, problems } = messageFrom((data as { detail?: unknown }).detail);
    throw new ApiError(res.status, message, problems);
  }
  return data as T;
}

/** Server-side fetch for public storefront pages (SEO-rendered). */
export async function serverApi<T>(path: string): Promise<T | null> {
  const base = process.env.API_INTERNAL_URL || "http://localhost:8000";
  try {
    const res = await fetch(`${base}${path}`, { cache: "no-store" });
    if (!res.ok) return null;
    return (await res.json()) as T;
  } catch {
    return null;
  }
}
