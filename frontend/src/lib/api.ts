export const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_URL?.replace(/\/$/, "") || "http://localhost:8000";

export type WakeState = "ready" | "waking" | "error";

type WakeListener = (state: WakeState, message?: string) => void;
const listeners = new Set<WakeListener>();

export function subscribeWakeState(fn: WakeListener): () => void {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

function emitWakeState(state: WakeState, message?: string) {
  listeners.forEach((fn) => fn(state, message));
}

export function getStoredToken(): string | null {
  if (typeof window === "undefined") return null;
  return localStorage.getItem("learnmate_token");
}

export function setStoredToken(token: string | null) {
  if (typeof window === "undefined") return;
  if (token) localStorage.setItem("learnmate_token", token);
  else localStorage.removeItem("learnmate_token");
}

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function sleep(ms: number) {
  return new Promise((r) => setTimeout(r, ms));
}

/**
 * Fetch wrapper with automatic Render cold-start wake-up retry & clear loading state.
 */
export async function apiFetch<T>(
  path: string,
  options: RequestInit = {},
  maxRetries = 3
): Promise<T> {
  const token = getStoredToken();
  const headers = new Headers(options.headers || {});
  if (token && !headers.has("Authorization")) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  if (!(options.body instanceof FormData) && !headers.has("Content-Type") && options.body) {
    headers.set("Content-Type", "application/json");
  }

  let attempt = 0;
  const method = (options.method || "GET").toUpperCase();
  const effectiveRetries = method === "GET" ? maxRetries : 1;
  while (true) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 120000);
    try {
      const resp = await fetch(`${API_BASE_URL}${path}`, {
        ...options,
        headers,
        credentials: "include",
        signal: controller.signal,
      });
      clearTimeout(timer);

      if ([502, 503, 504].includes(resp.status) && attempt < effectiveRetries) {
        emitWakeState(
          "waking",
          "Waking up the LearnMate AI server—please wait while it starts up..."
        );
        await sleep(2500 * Math.pow(1.6, attempt));
        attempt++;
        continue;
      }

      emitWakeState("ready");

      if (!resp.ok) {
        let msg = `Request failed (${resp.status})`;
        try {
          const errJson = await resp.json();
          msg = errJson.detail || errJson.message || msg;
        } catch {
          // ignore
        }
        throw new ApiError(resp.status, msg);
      }

      if (resp.status === 204) return undefined as T;
      return (await resp.json()) as T;
    } catch (err: unknown) {
      clearTimeout(timer);
      if (err instanceof ApiError) throw err;

      if (attempt < effectiveRetries && err instanceof Error && err.name !== "AbortError") {
        emitWakeState(
          "waking",
          "Connecting to LearnMate AI backend—retrying automatically if server is waking from sleep..."
        );
        await sleep(2500 * Math.pow(1.6, attempt));
        attempt++;
        continue;
      }
      emitWakeState(
        "error",
        "Unable to reach the backend server right now. Click Retry to reconnect."
      );
      throw new ApiError(503, "Backend unreachable after retries. Please retry.");
    }
  }
}

export async function wakeUpBackend(): Promise<boolean> {
  try {
    await apiFetch("/api/health", { method: "GET" }, 2);
    return true;
  } catch {
    return false;
  }
}

/**
 * Decode any HTML entities (e.g. &#x36;0m -> 60m) safely for plain-text display.
 */
export function decodeHtmlEntities(input: unknown): string {
  const str = String(input ?? "");
  if (!str || !str.includes("&")) return str;
  if (typeof document !== "undefined") {
    const txt = document.createElement("textarea");
    txt.innerHTML = str;
    return txt.value;
  }
  return str
    .replace(/&#x([0-9a-fA-F]+);/g, (_, hex) => String.fromCharCode(parseInt(hex, 16)))
    .replace(/&#(\d+);/g, (_, dec) => String.fromCharCode(parseInt(dec, 10)))
    .replace(/&amp;/g, "&")
    .replace(/&lt;/g, "<")
    .replace(/&gt;/g, ">")
    .replace(/&quot;/g, '"')
    .replace(/&#39;/g, "'");
}

export function formatRelativeDate(iso?: string): string {
  if (!iso) return "";
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return "";
  const now = new Date();
  const startOfToday = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  const startOfDate = new Date(dt.getFullYear(), dt.getMonth(), dt.getDate()).getTime();
  const diffDays = Math.round((startOfToday - startOfDate) / 86400000);
  const timeStr = dt.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  if (diffDays === 0) return `Today, ${timeStr}`;
  if (diffDays === 1) return `Yesterday, ${timeStr}`;
  return `${dt.toLocaleDateString([], { month: "short", day: "numeric", year: "numeric" })}, ${timeStr}`;
}

/**
 * Authenticated PDF file download helper.
 */
export async function downloadAuthenticatedPdf(
  path: string,
  fallbackFilename: string,
  options: RequestInit = {}
): Promise<void> {
  const token = getStoredToken();
  const headers = new Headers(options.headers || {});
  if (token && !headers.has("Authorization")) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  if (options.body && !(options.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const resp = await fetch(`${API_BASE_URL}${path}`, {
    ...options,
    headers,
    credentials: "include",
  });

  if (!resp.ok) {
    let msg = `PDF export failed (${resp.status})`;
    try {
      const e = await resp.json();
      msg = e.detail || msg;
    } catch {
      // ignore
    }
    throw new ApiError(resp.status, msg);
  }

  const disp = resp.headers.get("content-disposition") || "";
  const match = disp.match(/filename="?([^"]+)"?/i);
  const filename = match?.[1] || (fallbackFilename.endsWith(".pdf") ? fallbackFilename : `${fallbackFilename}.pdf`);

  const blob = await resp.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/**
 * Authenticated private PDF fetch -> Object URL for secure in-app viewing.
 */
export async function fetchPrivatePdfBlobUrl(documentId: string): Promise<string> {
  const token = getStoredToken();
  const headers: HeadersInit = token ? { Authorization: `Bearer ${token}` } : {};
  const resp = await fetch(`${API_BASE_URL}/api/documents/${documentId}/file`, {
    headers,
    credentials: "include",
  });
  if (!resp.ok) {
    throw new ApiError(resp.status, "Could not load private PDF file.");
  }
  const blob = await resp.blob();
  return URL.createObjectURL(blob);
}

/**
 * SSE Chat stream client.
 */
export async function streamChat(
  payload: {
    session_id?: string | null;
    document_id?: string | null;
    message: string;
    language: string;
  },
  callbacks: {
    onMeta?: (meta: {
      session_id: string;
      detected_language: string;
      intent: string;
      citations: number[];
    }) => void;
    onToken: (text: string) => void;
    onDone?: (done: { session_id: string; citations: number[] }) => void;
    onError: (detail: string) => void;
  }
) {
  const token = getStoredToken();
  const resp = await fetch(`${API_BASE_URL}/api/chat/stream`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    credentials: "include",
    body: JSON.stringify(payload),
  });

  if (!resp.ok || !resp.body) {
    let msg = `Chat stream failed (${resp.status})`;
    try {
      const e = await resp.json();
      msg = e.detail || msg;
    } catch {
      // ignore
    }
    callbacks.onError(msg);
    return;
  }

  const reader = resp.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const lines = buffer.split("\n\n");
    buffer = lines.pop() || "";

    for (const block of lines) {
      const line = block.trim();
      if (!line.startsWith("data:")) continue;
      try {
        const event = JSON.parse(line.slice(5).trim());
        if (event.type === "meta") callbacks.onMeta?.(event);
        else if (event.type === "token") callbacks.onToken(event.text);
        else if (event.type === "done") callbacks.onDone?.(event);
        else if (event.type === "error") callbacks.onError(event.detail);
      } catch {
        // ignore malformed chunk
      }
    }
  }
}
