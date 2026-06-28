import type { RepoInsightsResult } from "../types";
import { formatDateTime } from "../format";

interface RepoInsightsProps {
  runId: string | null;
  insights: RepoInsightsResult | null;
  loading: boolean;
  message: string | null;
  onRefresh: () => Promise<void>;
}

export function RepoInsights({ runId, insights, loading, message, onRefresh }: RepoInsightsProps) {
  return (
    <section className="pane repo-insights-pane" aria-label="Repo insights">
      <div className="pane-header">
        <div>
          <h2>Repo Insights</h2>
          <span>{insights ? formatDateTime(insights.created_at) : "API-backed"}</span>
        </div>
        <button type="button" disabled={!runId || loading} onClick={() => void onRefresh()}>
          {loading ? "Loading..." : "Refresh"}
        </button>
      </div>
      <div className="insights-content">
        {!runId ? (
          <div className="empty-state">Select a run to load repo insights.</div>
        ) : message ? (
          <div className="empty-state">{message}</div>
        ) : insights ? (
          <>
            <InsightGroup
              title="Files"
              items={[...insights.mentioned_paths, ...insights.file_summaries.map((item) => item.path)]}
              emptyText="No files returned by repo insights."
            />
            <InsightGroup
              title="Reference Files"
              items={insights.reference_file_summaries.map((item) => item.path)}
              emptyText="No reference files returned."
            />
            <InsightGroup
              title="Symbols"
              items={insights.symbols.map(formatSymbol)}
              emptyText="No symbols returned."
            />
            <InsightGroup
              title="Impact"
              items={insights.impact ? [...insights.impact.changed_paths, ...insights.impact.impacted_paths] : []}
              emptyText="No impact analysis returned."
            />
            <InsightGroup
              title="Dependencies"
              items={insights.dependency_hints}
              emptyText="No dependency hints returned."
            />
            <InsightGroup title="Warnings" items={[...insights.warnings, ...(insights.impact?.warnings ?? [])]} emptyText="No repo warnings." tone="warning" />
          </>
        ) : (
          <div className="empty-state">Repo insights have not been loaded.</div>
        )}
      </div>
    </section>
  );
}

function InsightGroup({
  title,
  items,
  emptyText,
  tone,
}: {
  title: string;
  items: string[];
  emptyText: string;
  tone?: "warning";
}) {
  const uniqueItems = [...new Set(items.filter(Boolean))];
  return (
    <div className="insight-group">
      <h3>{title}</h3>
      {uniqueItems.length ? (
        <div className="chip-list">
          {uniqueItems.slice(0, 18).map((item) => (
            <span className={`chip ${tone ?? ""}`} key={item}>
              {item}
            </span>
          ))}
          {uniqueItems.length > 18 && <span className="chip muted-chip">+{uniqueItems.length - 18}</span>}
        </div>
      ) : (
        <div className="muted-line">{emptyText}</div>
      )}
    </div>
  );
}

function formatSymbol(symbol: RepoInsightsResult["symbols"][number]): string {
  const location = `${symbol.path}${symbol.line == null ? "" : `:${symbol.line}`}`;
  return `${symbol.name} (${symbol.kind}) ${location}`;
}
