export type RunStatus =
  | "queued"
  | "running"
  | "waiting_for_approval"
  | "needs_recovery"
  | "cancelling"
  | "cancelled"
  | "succeeded"
  | "failed";

export type ArtifactType = "summary" | "patch" | "diff" | "log" | "command_output" | "test_result";

export type ContentKind = "text" | "json" | "binary";

export interface ArtifactSummary {
  artifact_id: string;
  run_id: string;
  artifact_type: ArtifactType;
  label: string | null;
  uri: string | null;
  size_bytes?: number | null;
  created_at?: string | null;
}

export interface ArtifactDetail extends ArtifactSummary {
  content: unknown | null;
  content_inline: boolean;
  content_kind: ContentKind | null;
  content_note: string | null;
  download_uri: string | null;
}

export interface RunResult {
  run_id: string;
  status: RunStatus;
  summary: string | null;
  artifacts: ArtifactSummary[];
  started_at: string | null;
  finished_at: string | null;
  error_message: string | null;
}

export interface RunCreateRequest {
  workspace_path: string;
  prompt: string;
  target_paths: string[];
  run_id?: string | null;
  session_id?: string | null;
}

export interface RunAccepted {
  run_id: string;
  status: RunStatus;
}

export interface RunEvent {
  run_id: string;
  event_type: string;
  event_id: string;
  sequence: number;
  message: string | null;
  run_status: RunStatus | null;
  task_id: string | null;
  task_status: string | null;
  artifact_id: string | null;
  approval_id: string | null;
  payload: Record<string, unknown>;
  created_at: string | null;
}

export type ApprovalStatus = "pending" | "approved" | "rejected" | "expired" | string;

export interface ApprovalRecord {
  approval_id: string;
  run_id: string;
  status: ApprovalStatus;
  kind: string;
  reason: string;
  task_id: string | null;
  patch_id: string | null;
  command_argv: string[];
  approved: boolean | null;
  created_at: string | null;
  updated_at: string | null;
  decided_at: string | null;
  expires_at: string | null;
  reviewer: string | null;
  comment: string | null;
}

export interface DashboardState {
  runs: RunResult[];
  selectedRun: RunResult | null;
  events: RunEvent[];
  artifacts: ArtifactDetail[];
  approvals: ApprovalRecord[];
}

export interface RunListFilters {
  search: string;
  status: string;
}

export interface RepoFileSummary {
  path: string;
  summary: string | null;
  language: string | null;
  content?: string | null;
}

export interface RepoSymbolMatch {
  name: string;
  kind: string;
  path: string;
  line: number | null;
}

export interface RepoImpactAnalysis {
  changed_paths: string[];
  impacted_paths: string[];
  warnings: string[];
}

export interface RepoInsightsResult {
  workspace_id: string | null;
  run_id: string;
  file_summaries: RepoFileSummary[];
  reference_file_summaries: RepoFileSummary[];
  symbols: RepoSymbolMatch[];
  mentioned_paths: string[];
  dependency_hints: string[];
  warnings: string[];
  impact: RepoImpactAnalysis | null;
  created_at: string | null;
}

export interface HealthResult {
  service: string;
  status: string;
  checked_at: string;
  details: Record<string, unknown>;
}

export interface AuditLogRecord {
  audit_id: string;
  created_at?: string | null;
  request_id?: string | null;
  actor?: string | null;
  action: string;
  resource_type?: string | null;
  resource_id?: string | null;
  run_id?: string | null;
  workspace_id?: string | null;
  result: string;
  ip?: string | null;
  user_agent?: string | null;
  payload?: Record<string, unknown>;
}

export interface UsageReportItem {
  key: string;
  runs_total: number;
  runs_failed: number;
  input_tokens: number;
  output_tokens: number;
  command_count: number;
  approval_count: number;
}

export interface UsageReport {
  group_by: string;
  items: UsageReportItem[];
}

export interface AlertRecord {
  alert_id: string;
  severity: string;
  message?: string;
  count?: number;
}

export interface TraceSpan {
  span_id: string;
  trace_id: string;
  parent_span_id: string | null;
  name: string;
  status: string;
  started_at?: string | null;
  finished_at?: string | null;
  duration_ms?: number | null;
  attributes?: Record<string, unknown>;
}

export interface TraceResult {
  trace_id: string;
  spans: TraceSpan[];
}
