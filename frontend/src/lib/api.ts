import type {
  AsyncCrawlerRunResponse,
  ConnectorsHealthResponse,
  CrawlerRunListResponse,
  CrawlerRunRead,
  CrawlerSettingsUpdatePayload,
  CrawlerSettingsWithKeywordsRead,
  CrawlerStatusResponse,
  CrawlerStreamEvent,
  FetchMode,
  KeywordCreatePayload,
  KeywordRead,
  KeywordUpdatePayload,
  LeadFilters,
  LeadImportJsonPayload,
  LeadListResponse,
  LeadRead,
  LeadUpdatePayload,
  PipelineImportResult,
  Platform,
  StatsSummary,
  TokenResponse,
  UserRead,
} from "./types";

const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000";
const TOKEN_STORAGE_KEY = "cloudcredit_access_token";

export class ApiError extends Error {
  status: number;
  code: string;

  constructor(message: string, status: number, code = "api_error") {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
  }
}

let unauthorizedHandler: (() => void) | null = null;

export function registerUnauthorizedHandler(handler: () => void) {
  unauthorizedHandler = handler;
}

export function getStoredToken(): string | null {
  if (typeof window === "undefined") return null;
  try {
    return window.localStorage.getItem(TOKEN_STORAGE_KEY);
  } catch {
    return null;
  }
}

export function setStoredToken(token: string) {
  if (typeof window === "undefined") return;
  window.localStorage.setItem(TOKEN_STORAGE_KEY, token);
}

export function clearStoredToken() {
  if (typeof window === "undefined") return;
  window.localStorage.removeItem(TOKEN_STORAGE_KEY);
}

function buildQueryString(params: Record<string, string | number | undefined | null>): string {
  const sp = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && value !== "") {
      sp.set(key, String(value));
    }
  }
  const qs = sp.toString();
  return qs ? `?${qs}` : "";
}

async function parseErrorResponse(response: Response): Promise<ApiError> {
  let message = `Request failed (${response.status})`;
  let code = "api_error";
  try {
    const data = await response.json();
    if (data?.error?.message) {
      message = String(data.error.message);
      code = String(data.error.code ?? code);
    } else if (data?.detail) {
      message = typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail);
    }
  } catch {
    // fallback to HTTP status message
  }
  return new ApiError(message, response.status, code);
}

async function apiFetch<T>(
  path: string,
  options: RequestInit = {},
  { skipAuthRedirect = false }: { skipAuthRedirect?: boolean } = {}
): Promise<T> {
  const token = getStoredToken();
  const headers = new Headers(options.headers);
  if (token && !headers.has("Authorization")) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  if (options.body && !(options.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...options,
    headers,
  });

  if (response.status === 401) {
    if (!skipAuthRedirect) {
      clearStoredToken();
      unauthorizedHandler?.();
    }
    throw await parseErrorResponse(response);
  }

  if (!response.ok) {
    throw await parseErrorResponse(response);
  }

  if (response.status === 204) {
    return undefined as T;
  }

  return (await response.json()) as T;
}

export const api = {
  async login(email: string, password: string): Promise<TokenResponse> {
    return apiFetch<TokenResponse>(
      "/auth/login",
      {
        method: "POST",
        body: JSON.stringify({ email, password }),
      },
      { skipAuthRedirect: true }
    );
  },

  async me(): Promise<UserRead> {
    return apiFetch<UserRead>("/auth/me");
  },

  async getStats(filters: Pick<LeadFilters, "date_from" | "date_to" | "platform" | "cloud_provider" | "score" | "status" | "keyword" | "q" | "posted_within_hours"> = {}): Promise<StatsSummary> {
    const qs = buildQueryString({
      q: filters.q,
      platform: filters.platform,
      keyword: filters.keyword,
      date_from: filters.date_from,
      date_to: filters.date_to,
      cloud_provider: filters.cloud_provider,
      score: filters.score,
      status: filters.status,
      posted_within_hours: filters.posted_within_hours,
    });
    return apiFetch<StatsSummary>(`/stats${qs}`);
  },

  async getLeads(filters: LeadFilters = {}): Promise<LeadListResponse> {
    const qs = buildQueryString({
      q: filters.q,
      platform: filters.platform,
      keyword: filters.keyword,
      date_from: filters.date_from,
      date_to: filters.date_to,
      cloud_provider: filters.cloud_provider,
      score: filters.score,
      status: filters.status,
      posted_within_hours: filters.posted_within_hours,
      sort_by: filters.sort_by,
      sort_order: filters.sort_order,
      page: filters.page,
      limit: filters.limit,
    });
    return apiFetch<LeadListResponse>(`/leads${qs}`);
  },

  async getLead(id: number): Promise<LeadRead> {
    return apiFetch<LeadRead>(`/leads/${id}`);
  },

  async updateLead(id: number, payload: LeadUpdatePayload): Promise<LeadRead> {
    return apiFetch<LeadRead>(`/leads/${id}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    });
  },

  async deleteLead(id: number): Promise<void> {
    return apiFetch<void>(`/leads/${id}`, { method: "DELETE" });
  },

  async getKeywords(): Promise<KeywordRead[]> {
    return apiFetch<KeywordRead[]>("/keywords");
  },

  async createKeyword(payload: KeywordCreatePayload): Promise<KeywordRead> {
    return apiFetch<KeywordRead>("/keywords", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  async updateKeyword(id: number, payload: KeywordUpdatePayload): Promise<KeywordRead> {
    return apiFetch<KeywordRead>(`/keywords/${id}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    });
  },

  async deleteKeyword(id: number): Promise<void> {
    return apiFetch<void>(`/keywords/${id}`, { method: "DELETE" });
  },

  async getCrawlerStatus(): Promise<CrawlerStatusResponse> {
    return apiFetch<CrawlerStatusResponse>("/crawler/status");
  },

  async getCrawlerRuns(limit = 6, offset = 0): Promise<CrawlerRunListResponse> {
    return apiFetch<CrawlerRunListResponse>(`/crawler/runs?limit=${limit}&offset=${offset}`);
  },

  async triggerCrawlerRun(platforms?: Platform[], mode?: FetchMode): Promise<CrawlerRunRead[]> {
    const body: Record<string, unknown> = {};
    if (platforms?.length) body.platforms = platforms;
    if (mode) body.mode = mode;
    return apiFetch<CrawlerRunRead[]>("/crawler/run", {
      method: "POST",
      body: JSON.stringify(body),
    });
  },

  async triggerAsyncCrawlerRun(
    platforms?: Platform[],
    mode?: FetchMode
  ): Promise<AsyncCrawlerRunResponse> {
    const body: Record<string, unknown> = {};
    if (platforms?.length) body.platforms = platforms;
    if (mode) body.mode = mode;
    return apiFetch<AsyncCrawlerRunResponse>("/crawler/run-async", {
      method: "POST",
      body: JSON.stringify(body),
    });
  },

  async subscribeCrawlerStream({
    onEvent,
    onError,
    signal,
  }: {
    onEvent: (event: CrawlerStreamEvent) => void;
    onError?: (err: unknown) => void;
    signal?: AbortSignal;
  }): Promise<void> {
    const token = getStoredToken();
    const response = await fetch(`${API_BASE_URL}/crawler/stream`, {
      method: "GET",
      headers: {
        Accept: "text/event-stream",
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
      signal,
    });

    if (response.status === 401) {
      clearStoredToken();
      unauthorizedHandler?.();
      throw await parseErrorResponse(response);
    }

    if (!response.ok || !response.body) {
      throw await parseErrorResponse(response);
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";

    try {
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const blocks = buffer.split("\n\n");
        buffer = blocks.pop() ?? "";
        for (const block of blocks) {
          if (!block.trim() || block.startsWith(":")) continue;
          const lines = block.split("\n");
          let eventType = "message";
          const dataLines: string[] = [];
          for (const rawLine of lines) {
            const line = rawLine.replace(/\r$/, "");
            if (line.startsWith("event:")) {
              eventType = line.slice(6).trim();
            } else if (line.startsWith("data:")) {
              dataLines.push(line.slice(5).trim());
            }
          }
          if (dataLines.length === 0) continue;
          try {
            const parsed = JSON.parse(dataLines.join("\n")) as CrawlerStreamEvent;
            onEvent({ ...parsed, event: parsed.event || eventType });
          } catch {
            // ignore partial/non-JSON frame
          }
        }
      }
    } catch (err) {
      if (!signal?.aborted) {
        onError?.(err);
      }
    } finally {
      reader.releaseLock();
    }
  },

  async importLeadsCsv(file: File, platform: Platform = "LINKEDIN"): Promise<PipelineImportResult> {
    const token = getStoredToken();
    const form = new FormData();
    form.append("platform", platform);
    form.append("file", file);

    const response = await fetch(`${API_BASE_URL}/leads/import`, {
      method: "POST",
      headers: token ? { Authorization: `Bearer ${token}` } : {},
      body: form,
    });

    if (response.status === 401) {
      clearStoredToken();
      unauthorizedHandler?.();
      throw await parseErrorResponse(response);
    }

    if (!response.ok) {
      throw await parseErrorResponse(response);
    }

    return (await response.json()) as PipelineImportResult;
  },

  async importLeadsJson(payload: LeadImportJsonPayload): Promise<PipelineImportResult> {
    return apiFetch<PipelineImportResult>("/leads/import", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  async getCrawlerSettings(): Promise<CrawlerSettingsWithKeywordsRead> {
    return apiFetch<CrawlerSettingsWithKeywordsRead>("/settings/crawler");
  },

  async getConnectorsHealth(probe = false): Promise<ConnectorsHealthResponse> {
    return apiFetch<ConnectorsHealthResponse>(
      `/settings/connectors-health${probe ? "?probe=true" : ""}`
    );
  },

  async updateCrawlerSettings(
    payload: CrawlerSettingsUpdatePayload
  ): Promise<CrawlerSettingsWithKeywordsRead> {
    return apiFetch<CrawlerSettingsWithKeywordsRead>("/settings/crawler", {
      method: "PUT",
      body: JSON.stringify(payload),
    });
  },

  async exportLeads(format: "csv" | "xlsx", filters: LeadFilters = {}): Promise<void> {
    const token = getStoredToken();
    const qs = buildQueryString({
      format,
      q: filters.q,
      platform: filters.platform,
      keyword: filters.keyword,
      date_from: filters.date_from,
      date_to: filters.date_to,
      cloud_provider: filters.cloud_provider,
      score: filters.score,
      status: filters.status,
      posted_within_hours: filters.posted_within_hours,
      sort_by: filters.sort_by,
      sort_order: filters.sort_order,
    });

    const response = await fetch(`${API_BASE_URL}/export${qs}`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    });

    if (response.status === 401) {
      clearStoredToken();
      unauthorizedHandler?.();
      throw await parseErrorResponse(response);
    }

    if (!response.ok) {
      throw await parseErrorResponse(response);
    }

    const rawBlob = await response.blob();
    const fallbackMime =
      format === "csv"
        ? "text/csv;charset=utf-8"
        : "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
    const blob = rawBlob.type ? rawBlob : new Blob([rawBlob], { type: fallbackMime });
    const disposition = response.headers.get("Content-Disposition") ?? "";
    const match = /filename="?([^";]+)"?/i.exec(disposition);
    const filename = match?.[1] ?? `cloudcredit_leads.${format}`;

    const url = window.URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    if (typeof anchor.download === "undefined") {
      window.open(url, "_blank", "noopener,noreferrer");
    } else {
      anchor.href = url;
      anchor.download = filename;
      anchor.rel = "noopener noreferrer";
      anchor.style.display = "none";
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
    }
    // Delay revocation so iOS Safari and mobile WebKit finish streaming the blob.
    window.setTimeout(() => window.URL.revokeObjectURL(url), 60_000);
  },
};
