import type { RunResult } from "../types";
import type { RunListFilters } from "../types";
import { formatDateTime, statusClass } from "../format";

interface RunsListProps {
  runs: RunResult[];
  selectedRunId: string | null;
  loading: boolean;
  filters: RunListFilters;
  onSelect: (run: RunResult) => void;
  onRefresh: () => void;
  onFiltersChange: (filters: RunListFilters) => void;
}

const statusOptions = ["all", "queued", "running", "waiting_for_approval", "needs_recovery", "succeeded", "failed", "cancelled"];

export function RunsList({
  runs,
  selectedRunId,
  loading,
  filters,
  onSelect,
  onRefresh,
  onFiltersChange,
}: RunsListProps) {
  return (
    <section className="pane runs-pane" aria-label="Runs">
      <div className="pane-header">
        <div>
          <h2>Tasks</h2>
          <span>{runs.length} loaded</span>
        </div>
        <button className="icon-button" type="button" onClick={onRefresh} title="Refresh runs" aria-label="Refresh runs">
          ↻
        </button>
      </div>
      <div className="filter-bar">
        <label>
          Search
          <input
            value={filters.search}
            onChange={(event) => onFiltersChange({ ...filters, search: event.target.value })}
            placeholder="run id, status, summary"
          />
        </label>
        <label>
          Status
          <select
            value={filters.status}
            onChange={(event) => onFiltersChange({ ...filters, status: event.target.value })}
          >
            {statusOptions.map((status) => (
              <option key={status} value={status}>
                {status}
              </option>
            ))}
          </select>
        </label>
      </div>
      <div className="run-list" aria-busy={loading}>
        {runs.map((run) => (
          <button
            key={run.run_id}
            className={`run-row ${run.run_id === selectedRunId ? "selected" : ""}`}
            type="button"
            onClick={() => onSelect(run)}
          >
            <span className={`status-dot ${statusClass(run.status)}`} />
            <span className="run-main">
              <span className="run-id">{run.run_id}</span>
              <span className="run-summary">{run.summary || run.error_message || "No summary yet"}</span>
            </span>
            <span className={`status-badge ${statusClass(run.status)}`}>{run.status}</span>
            <span className="run-time">{formatDateTime(run.started_at || run.finished_at)}</span>
          </button>
        ))}
        {!runs.length && <div className="empty-state">{loading ? "Loading runs..." : "还没有任务。提交你的第一个想法，执行记录会出现在这里。"}</div>}
      </div>
    </section>
  );
}
