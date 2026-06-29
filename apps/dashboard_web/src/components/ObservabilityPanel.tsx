import type { AlertRecord, AuditLogRecord, UsageReport } from "../types";
import { formatDateTime, statusClass } from "../format";

interface ObservabilityPanelProps {
  auditLogs: AuditLogRecord[];
  usage: UsageReport | null;
  alerts: AlertRecord[];
  loading: boolean;
  selectedRunId: string | null;
  onRefresh: () => Promise<void>;
}

export function ObservabilityPanel({ auditLogs, usage, alerts, loading, selectedRunId, onRefresh }: ObservabilityPanelProps) {
  return (
    <section className="pane observability-pane" aria-label="Observability">
      <div className="pane-header">
        <div>
          <h2>Observability</h2>
          <span>{selectedRunId || "all runs"}</span>
        </div>
        <button type="button" onClick={() => void onRefresh()} disabled={loading}>
          {loading ? "Loading..." : "Refresh"}
        </button>
      </div>
      <div className="operations-content observability-content">
        <div className="observability-block">
          <h3>Alerts</h3>
          {alerts.length ? (
            <div className="alert-list">
              {alerts.map((alert) => (
                <div className="health-row" key={alert.alert_id}>
                  <span className={`status-badge ${statusClass(alert.severity)}`}>{alert.severity}</span>
                  <span>{alert.message || alert.alert_id}</span>
                  {typeof alert.count === "number" && <span>{alert.count}</span>}
                </div>
              ))}
            </div>
          ) : (
            <div className="empty-state">No active alerts.</div>
          )}
        </div>

        <div className="observability-block">
          <h3>Usage</h3>
          {usage?.items.length ? (
            <div className="usage-grid">
              {usage.items.map((item) => (
                <div className="usage-row" key={item.key}>
                  <span>{item.key}</span>
                  <span>{item.runs_total} runs</span>
                  <span>{item.command_count} commands</span>
                  <span>{item.approval_count} approvals</span>
                </div>
              ))}
            </div>
          ) : (
            <div className="empty-state">No usage data.</div>
          )}
        </div>

        <div className="observability-block">
          <h3>Audit</h3>
          {auditLogs.length ? (
            <div className="audit-list">
              {auditLogs.map((record) => (
                <article className="audit-row" key={record.audit_id}>
                  <div>
                    <span className={`status-badge ${statusClass(record.result)}`}>{record.result}</span>
                    <strong>{record.action}</strong>
                  </div>
                  <span>{formatDateTime(record.created_at || null)}</span>
                  <span>{record.actor || record.request_id || record.resource_id || "system"}</span>
                </article>
              ))}
            </div>
          ) : (
            <div className="empty-state">No audit logs.</div>
          )}
        </div>
      </div>
    </section>
  );
}
