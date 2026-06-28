import { useState } from "react";
import type { ApprovalRecord } from "../types";
import { formatDateTime, statusClass } from "../format";

interface ApprovalPanelProps {
  approvals: ApprovalRecord[];
  decidingId: string | null;
  onDecision: (approvalId: string, decision: "approved" | "rejected", comment?: string) => Promise<void>;
}

export function ApprovalPanel({ approvals, decidingId, onDecision }: ApprovalPanelProps) {
  const [comments, setComments] = useState<Record<string, string>>({});
  const pending = approvals.filter((approval) => approval.status === "pending");
  const visible = pending.length ? pending : approvals;

  return (
    <section className="pane approval-pane" aria-label="Approvals">
      <div className="pane-header">
        <div>
          <h2>Approvals</h2>
          <span>{pending.length} pending</span>
        </div>
      </div>
      <div className="approval-list">
        {visible.map((approval) => (
          <article className="approval-item" key={approval.approval_id}>
            <div className="approval-topline">
              <span className={`status-badge ${statusClass(approval.status)}`}>{approval.status}</span>
              <span>{approval.kind}</span>
              <span>{formatDateTime(approval.created_at)}</span>
            </div>
            <div className="approval-reason">{approval.reason}</div>
            {approval.command_argv.length > 0 && <pre className="command-line">{approval.command_argv.join(" ")}</pre>}
            {approval.patch_id && <div className="muted-line">Patch: {approval.patch_id}</div>}
            {approval.status === "pending" ? (
              <div className="approval-actions">
                <input
                  value={comments[approval.approval_id] ?? ""}
                  onChange={(event) =>
                    setComments((current) => ({ ...current, [approval.approval_id]: event.target.value }))
                  }
                  placeholder="Decision comment"
                />
                <button
                  type="button"
                  disabled={decidingId === approval.approval_id}
                  onClick={() => onDecision(approval.approval_id, "approved", comments[approval.approval_id])}
                >
                  Approve
                </button>
                <button
                  className="danger-button"
                  type="button"
                  disabled={decidingId === approval.approval_id}
                  onClick={() => onDecision(approval.approval_id, "rejected", comments[approval.approval_id])}
                >
                  Reject
                </button>
              </div>
            ) : (
              <div className="muted-line">{approval.comment || "No decision comment."}</div>
            )}
          </article>
        ))}
        {!visible.length && <div className="empty-state">No approvals for this run.</div>}
      </div>
    </section>
  );
}
