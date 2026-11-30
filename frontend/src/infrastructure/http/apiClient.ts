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

export interface HealthProbeResult {
  readonly ok: boolean;
  readonly latencyMs: number;
  readonly url: string;
  readonly status?: number;
  readonly error?: string;
}

export function resolveFetch(fetchImpl?: typeof fetch): typeof fetch {
  if (fetchImpl && fetchImpl !== globalThis.fetch) {
    return fetchImpl;
  }
  return (...args: Parameters<typeof fetch>) => globalThis.fetch(...args);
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

export async function checkBackendHealthDetailed(
  baseUrl = resolveDefaultBaseUrl(),
  fetchImpl?: typeof fetch,
  options: { timeoutMs?: number; retries?: number } = {}
): Promise<HealthProbeResult> {
  const safeFetch = resolveFetch(fetchImpl);
  const timeoutMs = options.timeoutMs ?? 3000;
  const retries = options.retries ?? 2;
  const url = `${baseUrl}/health`;
  const started = Date.now();
  let lastError = "Sem resposta";
  let lastStatus: number | undefined;

  for (let attempt = 0; attempt <= retries; attempt += 1) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), timeoutMs);
    try {
      const resp = await safeFetch(url, { signal: controller.signal });
      lastStatus = resp.status;
      if (resp.ok) {
        return {
          ok: true,
          latencyMs: Date.now() - started,
          url,
          status: resp.status,
        };
      }
      lastError = `HTTP ${resp.status}`;
    } catch (err) {
      lastError = err instanceof Error ? err.message : String(err);
    } finally {
      clearTimeout(timer);
    }
  }
  return {
    ok: false,
    latencyMs: Date.now() - started,
    url,
    status: lastStatus,
    error: lastError,
  };
}

export async function checkBackendHealth(
  baseUrl = resolveDefaultBaseUrl(),
  fetchImpl?: typeof fetch,
  options: { timeoutMs?: number; retries?: number } = {}
): Promise<boolean> {
  const res = await checkBackendHealthDetailed(baseUrl, fetchImpl, options);
  return res.ok;
}
