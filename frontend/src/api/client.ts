export class ApiError extends Error {
  constructor(public status: number, message: string, public detail?: unknown) {
    super(message);
  }
}

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`/api${path}`, {
    ...init,
    headers: { ...(init?.body instanceof FormData ? {} : { "Content-Type": "application/json" }), ...init?.headers },
  });
  if (!res.ok) {
    let msg = res.statusText || `Request failed (${res.status})`;
    let detail: unknown;
    try {
      const body = await res.json();
      detail = body.detail;
      if (typeof detail === "string") msg = detail;
      else if (detail && typeof detail === "object" && "message" in detail) msg = String((detail as { message: unknown }).message);
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(res.status, msg, detail);
  }
  return res.json() as Promise<T>;
}

export interface Health { status: string; app: string; version: string; database: string }
export interface LLMSettings {
  provider: "mock" | "openai_compat" | "anthropic";
  model: string;
  base_url: string | null;
  is_mock: boolean;
  configured: boolean;
  api_key_set: boolean;
}
