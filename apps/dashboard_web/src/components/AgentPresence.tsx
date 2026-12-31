interface AgentPresenceProps {
  status?: string;
}

const labels: Record<string, string> = {
  queued: "任务排队中",
  running: "Agent 正在执行",
  waiting_for_approval: "等待你的审批",
  needs_recovery: "需要人工恢复",
  succeeded: "任务已完成",
  failed: "任务执行失败",
  cancelling: "正在停止任务",
  cancelled: "任务已取消",
};

/** Decorative motion; the label always reflects the selected run, not worker health. */
export function AgentPresence({ status }: AgentPresenceProps) {
  return (
    <div className={`agent-presence presence-${status || "idle"}`}>
      <div className="agent-orbit" aria-hidden="true">
        <div className="orbit-halo" />
        <div className="orbit-ring ring-one" />
        <div className="orbit-ring ring-two" />
        <div className="orbit-core">
          <svg viewBox="0 0 40 40" fill="none">
            <path d="m15 12-8 8 8 8M25 12l8 8-8 8M23 8l-6 24" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        </div>
      </div>
      <span className="presence-label" role="status"><i />{status ? labels[status] || status : "从一个任务开始"}</span>
    </div>
  );
}
