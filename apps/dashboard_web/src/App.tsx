import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { PyclawApi } from "./api";
import type {
  ApprovalRecord,
  AlertRecord,
  ArtifactDetail,
  AuditLogRecord,
  HealthResult,
  RepoInsightsResult,
  RunCreateRequest,
  RunEvent,
  RunListFilters,
  RunResult,
  UsageReport,
} from "./types";
import { ApprovalPanel } from "./components/ApprovalPanel";
import { ArtifactViewer } from "./components/ArtifactViewer";
import { ObservabilityPanel } from "./components/ObservabilityPanel";
import { RepoInsights } from "./components/RepoInsights";
import { RunsList } from "./components/RunsList";
import { RunTimeline } from "./components/RunTimeline";
import { SystemHealthPanel } from "./components/SystemHealthPanel";
import { ApiError } from "./api";

const defaultBaseUrl = import.meta.env.VITE_PYCLAW_API_BASE_URL || "http://127.0.0.1:8000";
const tokenStorageKey = "pyclaw.dashboard.token";
const baseUrlStorageKey = "pyclaw.dashboard.baseUrl";

export function App() {
  const [baseUrl, setBaseUrl] = useState(() => localStorage.getItem(baseUrlStorageKey) || defaultBaseUrl);
  const [token, setToken] = useState(() => localStorage.getItem(tokenStorageKey) || "");
  const [runs, setRuns] = useState<RunResult[]>([]);
  const [selectedRun, setSelectedRun] = useState<RunResult | null>(null);
  const [events, setEvents] = useState<RunEvent[]>([]);
  const [artifacts, setArtifacts] = useState<ArtifactDetail[]>([]);
  const [approvals, setApprovals] = useState<ApprovalRecord[]>([]);
  const [auditLogs, setAuditLogs] = useState<AuditLogRecord[]>([]);
  const [usage, setUsage] = useState<UsageReport | null>(null);
  const [alerts, setAlerts] = useState<AlertRecord[]>([]);
  const [selectedDiffId, setSelectedDiffId] = useState<string | null>(null);
  const [selectedLogId, setSelectedLogId] = useState<string | null>(null);
  const [runFilters, setRunFilters] = useState<RunListFilters>({ search: "", status: "all" });
  const [eventFilter, setEventFilter] = useState("");
  const [health, setHealth] = useState<HealthResult | null>(null);
  const [repoInsights, setRepoInsights] = useState<RepoInsightsResult | null>(null);
  const [repoInsightsMessage, setRepoInsightsMessage] = useState<string | null>(null);
  const [detailLoadedRunId, setDetailLoadedRunId] = useState<string | null>(null);
  const [loadingRuns, setLoadingRuns] = useState(false);
  const [creatingRun, setCreatingRun] = useState(false);
  const [cancellingRunId, setCancellingRunId] = useState<string | null>(null);
  const [decidingId, setDecidingId] = useState<string | null>(null);
  const [checkingHealth, setCheckingHealth] = useState(false);
  const [loadingObservability, setLoadingObservability] = useState(false);
  const [loadingRepoInsights, setLoadingRepoInsights] = useState(false);
  const [streamState, setStreamState] = useState("idle");
  const [error, setError] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  const api = useMemo(() => new PyclawApi({ baseUrl, token }), [baseUrl, token]);
  const filteredRuns = useMemo(() => {
    const search = runFilters.search.trim().toLowerCase();
    if (!search) {
      return runs;
    }
    return runs.filter((run) =>
      [run.run_id, run.status, run.summary, run.error_message]
        .filter(Boolean)
        .join(" ")
        .toLowerCase()
        .includes(search),
    );
  }, [runFilters.search, runs]);
  const eventLogText = useMemo(() => {
    const commandEvents = events.filter((event) => event.event_type.startsWith("command."));
    if (!commandEvents.length) {
      return "";
    }
    return commandEvents
      .map((event) => {
        const parts = [`#${event.sequence}`, event.event_type];
        if (event.task_id) {
          parts.push(`task=${event.task_id}`);
        }
        const payload = Object.keys(event.payload).length ? `\n${JSON.stringify(event.payload, null, 2)}` : "";
        return `${parts.join(" ")}${payload}`;
      })
      .join("\n\n");
  }, [events]);

  const saveConnection = useCallback(() => {
    localStorage.setItem(baseUrlStorageKey, baseUrl);
    if (token.trim()) {
      localStorage.setItem(tokenStorageKey, token.trim());
    } else {
      localStorage.removeItem(tokenStorageKey);
    }
  }, [baseUrl, token]);

  const refreshRuns = useCallback(async () => {
    setLoadingRuns(true);
    setError(null);
    try {
      const nextRuns = await api.listRuns({ status: runFilters.status });
      setRuns(nextRuns);
      setSelectedRun((current) => {
        if (!current) {
          return nextRuns[0] ?? null;
        }
        return nextRuns.find((run) => run.run_id === current.run_id) ?? nextRuns[0] ?? null;
      });
    } catch (error_) {
      setError(error_ instanceof Error ? error_.message : String(error_));
    } finally {
      setLoadingRuns(false);
    }
  }, [api, runFilters.status]);

  const refreshRepoInsights = useCallback(
    async (runId: string) => {
      setLoadingRepoInsights(true);
      setRepoInsightsMessage(null);
      try {
        setRepoInsights(await api.getRunRepoInsights(runId));
      } catch (error_) {
        setRepoInsights(null);
        if (error_ instanceof ApiError && error_.status === 404) {
          setRepoInsightsMessage("Repo insights API is not available yet. Expected GET /runs/{run_id}/repo-insights.");
        } else {
          setRepoInsightsMessage(error_ instanceof Error ? error_.message : String(error_));
        }
      } finally {
        setLoadingRepoInsights(false);
      }
    },
    [api],
  );

  const loadRunDetail = useCallback(
    async (run: RunResult) => {
      setError(null);
      setSelectedRun(run);
      setEvents([]);
      setArtifacts([]);
      setApprovals([]);
      setRepoInsights(null);
      setRepoInsightsMessage(null);
      setSelectedDiffId(null);
      setSelectedLogId(null);
      setDetailLoadedRunId(null);
      abortRef.current?.abort();
      try {
        const [freshRun, runEvents, runArtifacts, runApprovals] = await Promise.all([
          api.getRun(run.run_id),
          api.listRunEvents(run.run_id),
          api.listArtifacts(run.run_id),
          api.listApprovals(run.run_id),
        ]);
        setSelectedRun(freshRun);
        setEvents(runEvents);
        setArtifacts(runArtifacts);
        setApprovals(runApprovals);
        void refreshRepoInsights(run.run_id);
        setDetailLoadedRunId(run.run_id);
        setSelectedDiffId(runArtifacts.find((artifact) => artifact.artifact_type === "patch" || artifact.artifact_type === "diff")?.artifact_id ?? null);
        setSelectedLogId(
          runArtifacts.find((artifact) =>
            ["log", "command_output", "test_result"].includes(artifact.artifact_type),
          )?.artifact_id ?? null,
        );
      } catch (error_) {
        setError(error_ instanceof Error ? error_.message : String(error_));
      }
    },
    [api, refreshRepoInsights],
  );

  const createRun = useCallback(
    async (request: RunCreateRequest) => {
      setCreatingRun(true);
      setError(null);
      try {
        const accepted = await api.createRun(request);
        const createdRun = await api.getRun(accepted.run_id);
        setSelectedRun(createdRun);
        await refreshRuns();
      } catch (error_) {
        setError(error_ instanceof Error ? error_.message : String(error_));
      } finally {
        setCreatingRun(false);
      }
    },
    [api, refreshRuns],
  );

  const refreshRunSideData = useCallback(async (runId: string) => {
    try {
      const [freshRun, runArtifacts, runApprovals] = await Promise.all([
        api.getRun(runId),
        api.listArtifacts(runId),
        api.listApprovals(runId),
      ]);
      setSelectedRun(freshRun);
      setArtifacts(runArtifacts);
      setApprovals(runApprovals);
    } catch (error_) {
      setError(error_ instanceof Error ? error_.message : String(error_));
    }
  }, [api]);

  const decideApproval = useCallback(
    async (approvalId: string, decision: "approved" | "rejected", comment?: string) => {
      setDecidingId(approvalId);
      setError(null);
      try {
        await api.decideApproval(approvalId, decision, comment);
        if (selectedRun) {
          await refreshRunSideData(selectedRun.run_id);
        }
      } catch (error_) {
        setError(error_ instanceof Error ? error_.message : String(error_));
      } finally {
        setDecidingId(null);
      }
    },
    [api, refreshRunSideData, selectedRun],
  );

  const refreshHealth = useCallback(async () => {
    setCheckingHealth(true);
    setError(null);
    try {
      setHealth(await api.getHealth());
    } catch (error_) {
      setError(error_ instanceof Error ? error_.message : String(error_));
    } finally {
      setCheckingHealth(false);
    }
  }, [api]);

  const refreshObservability = useCallback(async () => {
    setLoadingObservability(true);
    setError(null);
    try {
      const [nextAuditLogs, nextUsage, nextAlerts] = await Promise.all([
        api.listAuditLogs(selectedRun?.run_id ?? null),
        api.getUsageReport("workspace_id"),
        api.listAlerts(),
      ]);
      setAuditLogs(nextAuditLogs);
      setUsage(nextUsage);
      setAlerts(nextAlerts);
    } catch (error_) {
      setError(error_ instanceof Error ? error_.message : String(error_));
    } finally {
      setLoadingObservability(false);
    }
  }, [api, selectedRun?.run_id]);

  const cancelRun = useCallback(
    async (run: RunResult) => {
      setCancellingRunId(run.run_id);
      setError(null);
      try {
        await api.cancelRun(run.run_id);
        const updatedRun = await api.getRun(run.run_id);
        setSelectedRun(updatedRun);
        await refreshRuns();
        await refreshRunSideData(run.run_id);
      } catch (error_) {
        setError(error_ instanceof Error ? error_.message : String(error_));
      } finally {
        setCancellingRunId(null);
      }
    },
    [api, refreshRuns, refreshRunSideData],
  );

  useEffect(() => {
    saveConnection();
  }, [saveConnection]);

  useEffect(() => {
    void refreshRuns();
  }, [refreshRuns]);

  useEffect(() => {
    void refreshHealth();
  }, [refreshHealth]);

  useEffect(() => {
    void refreshObservability();
  }, [refreshObservability]);

  useEffect(() => {
    if (selectedRun) {
      void loadRunDetail(selectedRun);
    }
  }, [selectedRun?.run_id, loadRunDetail]);

  useEffect(() => {
    if (!selectedRun || detailLoadedRunId !== selectedRun.run_id) {
      return;
    }
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    setStreamState("streaming");
    const lastEventId = events.at(-1)?.event_id;
    api
      .streamRunEvents(
        selectedRun.run_id,
        (event) => {
          setEvents((current) => {
            if (current.some((existing) => existing.event_id === event.event_id)) {
              return current;
            }
            return [...current, event].sort((left, right) => left.sequence - right.sequence);
          });
          if (
            event.event_type === "artifact.created" ||
            event.event_type === "approval.requested" ||
            event.event_type === "approval.resolved" ||
            event.event_type.startsWith("run.")
          ) {
            void refreshRunSideData(selectedRun.run_id);
          }
        },
        controller.signal,
        lastEventId,
      )
      .catch((error_) => {
        if (!controller.signal.aborted) {
          setStreamState("stream error");
          setError(error_ instanceof Error ? error_.message : String(error_));
        }
      });
    return () => {
      controller.abort();
      setStreamState("idle");
    };
  }, [api, selectedRun?.run_id, detailLoadedRunId, refreshRunSideData]);

  return (
    <main className="dashboard-shell">
      <header className="topbar">
        <div>
          <h1>Pyclaw Dashboard</h1>
          <span>prompt, approvals, files, search, timeline, diffs, logs, repo insights, health</span>
        </div>
        <form className="connection-form" onSubmit={(event) => event.preventDefault()}>
          <label>
            API
            <input value={baseUrl} onChange={(event) => setBaseUrl(event.target.value)} />
          </label>
          <label>
            Token
            <input
              value={token}
              onChange={(event) => setToken(event.target.value)}
              placeholder="optional bearer token"
              type="password"
            />
          </label>
          <button type="button" onClick={refreshRuns}>
            Refresh
          </button>
        </form>
      </header>

      {error && (
        <div className="error-banner" role="alert">
          {error}
        </div>
      )}

      <div className="dashboard-grid">
        <RunsList
          runs={filteredRuns}
          selectedRunId={selectedRun?.run_id ?? null}
          loading={loadingRuns}
          creating={creatingRun}
          filters={runFilters}
          onSelect={setSelectedRun}
          onRefresh={refreshRuns}
          onFiltersChange={setRunFilters}
          onCreate={createRun}
        />
        <RunTimeline
          run={selectedRun}
          events={events}
          streamState={streamState}
          cancelling={selectedRun ? cancellingRunId === selectedRun.run_id : false}
          filter={eventFilter}
          onFilterChange={setEventFilter}
          onCancel={cancelRun}
        />
        <div className="detail-stack">
          <RepoInsights
            runId={selectedRun?.run_id ?? null}
            insights={repoInsights}
            loading={loadingRepoInsights}
            message={repoInsightsMessage}
            onRefresh={() => (selectedRun ? refreshRepoInsights(selectedRun.run_id) : Promise.resolve())}
          />
          <ArtifactViewer
            title="Diff"
            artifacts={artifacts}
            selectedId={selectedDiffId}
            preferredTypes={["patch", "diff"]}
            emptyText="No diff or patch artifacts for this run."
            apiBaseUrl={baseUrl}
            onSelect={setSelectedDiffId}
          />
          <ArtifactViewer
            title="Logs"
            artifacts={artifacts}
            selectedId={selectedLogId}
            preferredTypes={["log", "command_output", "test_result"]}
            emptyText="No log artifacts for this run."
            apiBaseUrl={baseUrl}
            fallbackText={eventLogText}
            onSelect={setSelectedLogId}
          />
          <ApprovalPanel approvals={approvals} decidingId={decidingId} onDecision={decideApproval} />
          <SystemHealthPanel health={health} checkingHealth={checkingHealth} onRefreshHealth={refreshHealth} />
          <ObservabilityPanel
            auditLogs={auditLogs}
            usage={usage}
            alerts={alerts}
            loading={loadingObservability}
            selectedRunId={selectedRun?.run_id ?? null}
            onRefresh={refreshObservability}
          />
        </div>
      </div>
    </main>
  );
}
