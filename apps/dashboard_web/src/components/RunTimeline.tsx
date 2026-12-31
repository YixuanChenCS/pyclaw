import type { RunEvent, RunResult } from "../types";
import { eventDetail, eventTitle, formatDateTime, statusClass } from "../format";

interface RunTimelineProps {
  run: RunResult | null;
  events: RunEvent[];
  streamState: string;
  cancelling: boolean;
  filter: string;
  onFilterChange: (filter: string) => void;
  onCancel: (run: RunResult) => Promise<void>;
}

const terminalStatuses = new Set(["cancelled", "failed", "succeeded"]);

export function RunTimeline({ run, events, streamState, cancelling, filter, onFilterChange, onCancel }: RunTimelineProps) {
  const canCancel = Boolean(run && !terminalStatuses.has(run.status));
  const normalizedFilter = filter.trim().toLowerCase();
  const visibleEvents = normalizedFilter
    ? events.filter((event) => eventSearchText(event).includes(normalizedFilter))
    : events;

  return (
    <section className={`pane timeline-pane ${run?.status === "running" ? "is-running" : ""}`} aria-label="Timeline">
      <div className="pane-header">
        <div>
          <h2>Execution timeline</h2>
          <span>{run ? run.run_id : "No run selected"}</span>
        </div>
        <div className="timeline-actions">
          <span className={`status-badge ${statusClass(run?.status)}`}>{run?.status || streamState}</span>
          <button
            className="danger-button"
            type="button"
            disabled={!run || !canCancel || cancelling}
            onClick={() => {
              if (run) {
                void onCancel(run);
              }
            }}
          >
            {cancelling ? "Cancelling..." : "Cancel"}
          </button>
        </div>
      </div>
      <div className="filter-bar compact-filter">
        <label>
          Filter events
          <input
            value={filter}
            onChange={(event) => onFilterChange(event.target.value)}
            placeholder="event type, message, payload"
          />
        </label>
      </div>
      <div className="timeline-list">
        {visibleEvents.map((event) => {
          const detail = eventDetail(event);
          return (
            <article className="timeline-event" key={event.event_id}>
              <div className="event-rail">
                <span className={`event-marker ${statusClass(event.run_status)}`} />
              </div>
              <div className="event-body">
                <div className="event-topline">
                  <span className="event-type">{event.event_type}</span>
                  <span className="event-time">{formatDateTime(event.created_at)}</span>
                </div>
                <div className="event-title">{eventTitle(event)}</div>
                {detail && <pre className="event-detail">{detail}</pre>}
              </div>
            </article>
          );
        })}
        {!visibleEvents.length && (
          <div className="empty-state">
            {run ? (events.length ? "No events match this filter." : "No events for this run yet.") : "执行过程将在这里展开：计划、修改、验证，每一步都有迹可循。"}
          </div>
        )}
      </div>
    </section>
  );
}

function eventSearchText(event: RunEvent): string {
  return [
    event.event_type,
    event.message,
    event.run_status,
    event.task_id,
    event.task_status,
    event.artifact_id,
    event.approval_id,
    JSON.stringify(event.payload),
  ]
    .filter(Boolean)
    .join(" ")
    .toLowerCase();
}
