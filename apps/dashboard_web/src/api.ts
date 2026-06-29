import type {
  ApprovalRecord,
  AlertRecord,
  ArtifactDetail,
  AuditLogRecord,
  HealthResult,
  RepoInsightsResult,
  RunAccepted,
  RunCreateRequest,
  RunEvent,
  RunResult,
  TraceResult,
  UsageReport,
} from "./types";

export interface ApiConfig {
  baseUrl: string;
  token?: string;
}

export class ApiError extends Error {
  status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

const jsonHeaders = {
  Accept: "application/json",
  "Content-Type": "application/json",
};

function authHeaders(token?: string): HeadersInit {
  return token ? { Authorization: `Bearer ${token}` } : {};
}

async function readError(response: Response): Promise<string> {
  try {
    const body = await response.json();
    const error = body?.error;
    if (error?.message) {
      return String(error.message);
    }
    return JSON.stringify(body);
  } catch {
    return `${response.status} ${response.statusText}`;
  }
}

export class PyclawApi {
  private readonly baseUrl: string;
  private readonly token?: string;

  constructor(config: ApiConfig) {
    this.baseUrl = config.baseUrl.replace(/\/+$/, "");
    this.token = config.token?.trim() || undefined;
  }

  async listRuns(options: { limit?: number; status?: string } = {}): Promise<RunResult[]> {
    const params = new URLSearchParams({ limit: String(options.limit ?? 50) });
    if (options.status && options.status !== "all") {
      params.set("status", options.status);
    }
    return this.request<RunResult[]>(`/runs?${params.toString()}`);
  }

  async createRun(request: RunCreateRequest): Promise<RunAccepted> {
    return this.request<RunAccepted>("/runs", {
      method: "POST",
      body: JSON.stringify(request),
    });
  }

  async cancelRun(runId: string): Promise<RunAccepted> {
    return this.request<RunAccepted>(`/runs/${encodeURIComponent(runId)}/cancel`, {
      method: "POST",
    });
  }

  async getRun(runId: string): Promise<RunResult> {
    return this.request<RunResult>(`/runs/${encodeURIComponent(runId)}`);
  }

  async listRunEvents(runId: string): Promise<RunEvent[]> {
    return this.request<RunEvent[]>(`/runs/${encodeURIComponent(runId)}/events`);
  }

  async listArtifacts(runId: string): Promise<ArtifactDetail[]> {
    return this.request<ArtifactDetail[]>(`/runs/${encodeURIComponent(runId)}/artifacts`);
  }

  async getArtifact(artifactId: string): Promise<ArtifactDetail> {
    return this.request<ArtifactDetail>(`/artifacts/${encodeURIComponent(artifactId)}`);
  }

  async listApprovals(runId: string, status?: string): Promise<ApprovalRecord[]> {
    const params = new URLSearchParams({ run_id: runId });
    if (status) {
      params.set("status", status);
    }
    return this.request<ApprovalRecord[]>(`/approvals?${params.toString()}`);
  }

  async decideApproval(approvalId: string, decision: "approved" | "rejected", comment?: string): Promise<ApprovalRecord> {
    return this.request<ApprovalRecord>(`/approvals/${encodeURIComponent(approvalId)}/decision`, {
      method: "POST",
      body: JSON.stringify({ decision, comment: comment?.trim() || null }),
    });
  }

  async getHealth(): Promise<HealthResult> {
    return this.request<HealthResult>("/health");
  }

  async listAuditLogs(runId?: string | null): Promise<AuditLogRecord[]> {
    const params = new URLSearchParams({ limit: "25" });
    if (runId) {
      params.set("run_id", runId);
    }
    return this.request<AuditLogRecord[]>(`/audit-logs?${params.toString()}`);
  }

  async getUsageReport(groupBy = "workspace_id"): Promise<UsageReport> {
    const params = new URLSearchParams({ group_by: groupBy, limit: "10" });
    return this.request<UsageReport>(`/usage?${params.toString()}`);
  }

  async listAlerts(): Promise<AlertRecord[]> {
    return this.request<AlertRecord[]>("/alerts");
  }

  async getTrace(traceId: string): Promise<TraceResult> {
    return this.request<TraceResult>(`/traces/${encodeURIComponent(traceId)}`);
  }

  async getRunRepoInsights(runId: string): Promise<RepoInsightsResult> {
    return this.request<RepoInsightsResult>(`/runs/${encodeURIComponent(runId)}/repo-insights`);
  }

  async streamRunEvents(
    runId: string,
    onEvent: (event: RunEvent) => void,
    signal: AbortSignal,
    lastEventId?: string,
  ): Promise<void> {
    const params = new URLSearchParams();
    if (lastEventId) {
      params.set("last_event_id", lastEventId);
    }
    const suffix = params.size ? `?${params.toString()}` : "";
    const response = await fetch(`${this.baseUrl}/runs/${encodeURIComponent(runId)}/events/stream${suffix}`, {
      headers: {
        Accept: "text/event-stream",
        ...authHeaders(this.token),
      },
      signal,
    });
    if (!response.ok) {
      throw new ApiError(response.status, await readError(response));
    }
    if (!response.body) {
      return;
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    while (!signal.aborted) {
      const { value, done } = await reader.read();
      if (done) {
        break;
      }
      buffer += decoder.decode(value, { stream: true });
      const chunks = buffer.split(/\r?\n\r?\n/);
      buffer = chunks.pop() ?? "";
      for (const chunk of chunks) {
        const event = parseSseChunk(chunk);
        if (event) {
          onEvent(event);
        }
      }
    }
  }

  private async request<T>(path: string, init: RequestInit = {}): Promise<T> {
    const response = await fetch(`${this.baseUrl}${path}`, {
      ...init,
      headers: {
        ...jsonHeaders,
        ...authHeaders(this.token),
        ...init.headers,
      },
    });
    if (!response.ok) {
      throw new ApiError(response.status, await readError(response));
    }
    return response.json() as Promise<T>;
  }
}

function parseSseChunk(chunk: string): RunEvent | null {
  const dataLines = chunk
    .split(/\r?\n/)
    .filter((line) => line.startsWith("data:"))
    .map((line) => line.slice(5).trimStart());
  if (!dataLines.length) {
    return null;
  }
  try {
    return JSON.parse(dataLines.join("\n")) as RunEvent;
  } catch {
    return null;
  }
}
