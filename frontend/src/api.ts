// Thin fetch wrapper around the gateway: bearer token, JSON, readable errors, automatic sign-out on 401.
const TOKEN_KEY = "tt_token";
export const getToken = () => localStorage.getItem(TOKEN_KEY);
export const setToken = (t: string | null) => (t ? localStorage.setItem(TOKEN_KEY, t) : localStorage.removeItem(TOKEN_KEY));
let onUnauthorized: () => void = () => {};
export const setUnauthorizedHandler = (f: () => void) => (onUnauthorized = f);

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

function errText(body: any, status: number): string {
  const d = body?.detail;
  if (typeof d === "string") return d;
  if (Array.isArray(d)) return d.map((x: any) => `${(x.loc || []).slice(1).join(".")}: ${x.msg}`.replace(/^: /, "")).join("; ");
  return `Request failed (${status})`;
}

async function request(method: string, path: string, body?: unknown, params?: Record<string, any>): Promise<Response> {
  const qs = params ? "?" + new URLSearchParams(Object.entries(params).filter(([, v]) => v !== "" && v != null).map(([k, v]) => [k, String(v)])).toString() : "";
  const res = await fetch(`/api${path}${qs}`, {
    method,
    headers: { ...(body !== undefined ? { "Content-Type": "application/json" } : {}), ...(getToken() ? { Authorization: `Bearer ${getToken()}` } : {}) },
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  if (res.status === 401 && !path.startsWith("/auth/login")) onUnauthorized();
  if (!res.ok) {
    let j: any = null;
    try { j = await res.json(); } catch { /* not json */ }
    throw new ApiError(res.status, errText(j, res.status));
  }
  return res;
}

const json = async (r: Response) => (r.status === 204 ? null : r.json());
export const api = {
  get: (p: string, params?: Record<string, any>) => request("GET", p, undefined, params).then(json),
  post: (p: string, b?: unknown, params?: Record<string, any>) => request("POST", p, b ?? {}, params).then(json),
  put: (p: string, b: unknown) => request("PUT", p, b).then(json),
  patch: (p: string, b: unknown) => request("PATCH", p, b).then(json),
  del: (p: string) => request("DELETE", p).then(json),
  async download(p: string, params: Record<string, any>, filename: string) {
    const r = await request("GET", p, undefined, params);
    const a = document.createElement("a");
    a.href = URL.createObjectURL(await r.blob());
    a.download = filename;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  },
};
