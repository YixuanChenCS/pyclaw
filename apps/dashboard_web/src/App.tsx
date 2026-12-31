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
import { AgentPresence } from "./components/AgentPresence";
import { CreateRunForm } from "./components/CreateRunForm";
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
  const [inspectorTab, setInspectorTab] = useState("changes");
  const [motionEnabled, setMotionEnabled] = useState(() => localStorage.getItem("pyclaw.dashboard.motion") !== "off");
  const [showConnection, setShowConnection] = useState(false);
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
          setRepoInsightsMessage("仓库分析视图尚未接入，当前可查看修改与执行日志。");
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
      setRuns((current) => current.map((run) => run.run_id === runId ? freshRun : run));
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
    <main className={`dashboard-shell ${motionEnabled ? "" : "motion-paused"}`}>
      <div className="ambient-field" aria-hidden="true"><span /><span /></div>
      <header className="topbar">
        <a className="brand" href="#"><span className="brand-mark">⌘</span><strong>pyclaw<span className="brand-label"> / agent workspace</span></strong></a>
        <div className="topbar-actions">
          <button className="motion-toggle" type="button" aria-pressed={motionEnabled} title="切换界面装饰动效" onClick={() => {
            setMotionEnabled(!motionEnabled);
            localStorage.setItem("pyclaw.dashboard.motion", motionEnabled ? "off" : "on");
          }}>{motionEnabled ? "◉" : "○"}<span>动效{motionEnabled ? "开启" : "关闭"}</span></button>
          <span className={`connection-status ${health?.status === "ready" ? "online" : ""}`}><i />{health?.status === "ready" ? "API connected" : "API not ready"}</span>
          <button type="button" className="settings-button" aria-expanded={showConnection} onClick={() => setShowConnection(!showConnection)}>⚙ Connection</button>
        </div>
      </header>
      {showConnection && <form className="connection-form" onSubmit={(event) => { event.preventDefault(); void refreshRuns(); void refreshHealth(); }}>
        <label>API endpoint<input value={baseUrl} onChange={(event) => setBaseUrl(event.target.value)} /></label>
        <label>Access token<input value={token} onChange={(event) => setToken(event.target.value)} placeholder="Optional bearer token" type="password" /></label>
        <button type="submit">Reconnect ↗</button>
      </form>}

      {error && (
        <div className="error-banner" role="alert">
          {error === "Failed to fetch" ? "暂时无法连接 API。请确认 API 服务已启动，或在 Connection 中检查连接地址。" : error}
        </div>
      )}

      <div className="dashboard-grid">
        <RunsList
          runs={filteredRuns}
          selectedRunId={selectedRun?.run_id ?? null}
          loading={loadingRuns}
          filters={runFilters}
          onSelect={setSelectedRun}
          onRefresh={refreshRuns}
          onFiltersChange={setRunFilters}
        />
        <div className="agent-column">
          <section className="welcome-panel">
            <div className="welcome-heading">
              <div className="welcome-copy">
                <div className="eyebrow"><span className="spark">✳</span> LOCAL FIRST. BUILT TO SHIP.</div>
                <h1>Less friction.<br /><span>More creation.</span></h1>
                <p>把想法变成代码，让每一步都有迹可循。</p>
              </div>
              <AgentPresence status={selectedRun?.status} />
            </div>
            <CreateRunForm creating={creatingRun} onCreate={createRun} />
            <div className="workflow-caption"><span><b>01</b> 理解仓库</span><i>→</i><span><b>02</b> 修改代码</span><i>→</i><span><b>03</b> 运行验证</span></div>
          </section>
        <RunTimeline
          run={selectedRun}
          events={events}
          streamState={streamState}
          cancelling={selectedRun ? cancellingRunId === selectedRun.run_id : false}
          filter={eventFilter}
          onFilterChange={setEventFilter}
          onCancel={cancelRun}
        />
        </div>
        <aside className="inspector">
          <div className="inspector-heading"><span>WORKSPACE INSPECTOR</span><span className="inspector-count">{artifacts.length} artifacts</span></div>
          <div className="inspector-tabs" aria-label="Inspector views">
            {[["changes", "Changes"], ["logs", "Terminal"], ["system", "Overview"]].map(([value, label]) => <button key={value} type="button" aria-pressed={inspectorTab === value} className={inspectorTab === value ? "selected" : ""} onClick={() => setInspectorTab(value)}>{label}</button>)}
          </div>
          <div className="detail-stack">
          {inspectorTab === "system" && <>

          <RepoInsights
            runId={selectedRun?.run_id ?? null}
            insights={repoInsights}
            loading={loadingRepoInsights}
            message={repoInsightsMessage}
            onRefresh={() => (selectedRun ? refreshRepoInsights(selectedRun.run_id) : Promise.resolve())}
          />
          </>}
          {inspectorTab === "changes" && <ArtifactViewer
            title="Diff"
            artifacts={artifacts}
            selectedId={selectedDiffId}
            preferredTypes={["patch", "diff"]}
            emptyText="No diff or patch artifacts for this run."
            apiBaseUrl={baseUrl}
            onSelect={setSelectedDiffId}
          />}
          {inspectorTab === "logs" && <ArtifactViewer
            title="Logs"
            artifacts={artifacts}
            selectedId={selectedLogId}
            preferredTypes={["log", "command_output", "test_result"]}
            emptyText="No log artifacts for this run."
            apiBaseUrl={baseUrl}
            fallbackText={eventLogText}
            onSelect={setSelectedLogId}
          />}
          <ApprovalPanel approvals={approvals} decidingId={decidingId} onDecision={decideApproval} />
          {inspectorTab === "system" && <>
          <SystemHealthPanel health={health} checkingHealth={checkingHealth} onRefreshHealth={refreshHealth} />
          <ObservabilityPanel
            auditLogs={auditLogs}
            usage={usage}
            alerts={alerts}
            loading={loadingObservability}
            selectedRunId={selectedRun?.run_id ?? null}
            onRefresh={refreshObservability}
          />
          </>}
        </div>
        <div className="inspector-footer"><span>⌘</span> Built to work alongside you.</div>
        </aside>
      </div>
    </main>
  );
}
