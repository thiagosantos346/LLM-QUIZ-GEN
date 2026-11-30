// SPDX-License-Identifier: AGPL-3.0-only

export class ApiHttpError extends Error {
  readonly status: number;
  readonly path: string;

  constructor(path: string, status: number, detail?: string) {
    super(`Erro na rota ${path} (HTTP ${status})${detail ? `: ${detail}` : ""}`);
    this.name = "ApiHttpError";
    this.status = status;
    this.path = path;
  }
}

export function resolveDefaultBaseUrl(explicit?: string): string {
  if (explicit !== undefined) {
    return explicit.replace(/\/+$/, "");
  }
  const isVitest = typeof process !== "undefined" && Boolean(process.env?.VITEST);
  if (typeof window !== "undefined" && !isVitest) {
    return "";
  }
  return "http://127.0.0.1:8000";
}

export async function readApiErrorDetail(resp: Response): Promise<string> {
  try {
    const data = (await resp.json()) as { detail?: unknown };
    if (typeof data?.detail === "string") return data.detail;
  } catch {
    // ignore non-JSON body
  }
  return resp.statusText || "";
}

export async function checkBackendHealth(
  baseUrl = resolveDefaultBaseUrl(),
  fetchImpl: typeof fetch = globalThis.fetch,
  options: { timeoutMs?: number; retries?: number } = {}
): Promise<boolean> {
  const timeoutMs = options.timeoutMs ?? 3000;
  const retries = options.retries ?? 2;
  const url = `${baseUrl}/health`;

  for (let attempt = 0; attempt <= retries; attempt += 1) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), timeoutMs);
    try {
      const resp = await fetchImpl(url, { signal: controller.signal });
      if (resp.ok) return true;
    } catch {
      // network error or timeout -> retry
    } finally {
      clearTimeout(timer);
    }
  }
  return false;
}
