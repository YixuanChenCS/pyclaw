import type { HealthResult } from "../types";
import { formatDateTime, statusClass } from "../format";

interface SystemHealthPanelProps {
  health: HealthResult | null;
  checkingHealth: boolean;
  onRefreshHealth: () => Promise<void>;
}

export function SystemHealthPanel({ health, checkingHealth, onRefreshHealth }: SystemHealthPanelProps) {
  return (
    <section className="pane system-health-pane" aria-label="System health">
      <div className="pane-header">
        <div>
          <h2>System Health</h2>
          <span>{health ? formatDateTime(health.checked_at) : "not checked"}</span>
        </div>
        <button type="button" onClick={() => void onRefreshHealth()} disabled={checkingHealth}>
          {checkingHealth ? "Checking..." : "Check"}
        </button>
      </div>
      <div className="operations-content">
        <div className="health-row">
          <span className={`status-badge ${statusClass(health?.status)}`}>{health?.status || "unknown"}</span>
          <span>{health?.service || "platform-api"}</span>
        </div>
        {health?.details && Object.keys(health.details).length > 0 ? (
          <pre className="compact-json">{JSON.stringify(health.details, null, 2)}</pre>
        ) : (
          <div className="empty-state">No health details loaded.</div>
        )}
      </div>
    </section>
  );
}
