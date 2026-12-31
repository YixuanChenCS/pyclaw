import type { ArtifactDetail, ArtifactType } from "../types";
import { artifactText, formatDateTime } from "../format";

interface ArtifactViewerProps {
  title: string;
  artifacts: ArtifactDetail[];
  selectedId: string | null;
  preferredTypes: ArtifactType[];
  emptyText: string;
  apiBaseUrl: string;
  fallbackText?: string;
  onSelect: (artifactId: string) => void;
}

export function ArtifactViewer({
  title,
  artifacts,
  selectedId,
  preferredTypes,
  emptyText,
  apiBaseUrl,
  fallbackText,
  onSelect,
}: ArtifactViewerProps) {
  const visible = artifacts.filter((artifact) => preferredTypes.includes(artifact.artifact_type));
  const selected = visible.find((artifact) => artifact.artifact_id === selectedId) ?? visible[0] ?? null;

  return (
    <section className="pane artifact-pane" aria-label={title}>
      <div className="pane-header">
        <div>
          <h2>{title}</h2>
          <span>{visible.length} artifacts</span>
        </div>
      </div>
      {visible.length > 0 && (
        <div className="artifact-tabs" role="tablist" aria-label={`${title} artifacts`}>
          {visible.map((artifact) => (
            <button
              key={artifact.artifact_id}
              className={`artifact-tab ${artifact.artifact_id === selected?.artifact_id ? "selected" : ""}`}
              type="button"
              onClick={() => onSelect(artifact.artifact_id)}
            >
              {artifact.label || artifact.artifact_type}
            </button>
          ))}
        </div>
      )}
      {selected ? (
        <>
          <div className="artifact-meta">
            <span>{selected.artifact_type}</span>
            <span>{formatDateTime(selected.created_at)}</span>
            {selected.size_bytes != null && <span>{selected.size_bytes} bytes</span>}
            {selected.download_uri && <a href={downloadHref(apiBaseUrl, selected.download_uri)}>Download</a>}
          </div>
          <pre className={`artifact-content ${title.toLowerCase() === "diff" ? "diff-content" : ""}`}>
            {title.toLowerCase() === "diff" ? artifactText(selected).split("\n").map((line, index) => <span key={index} className={`diff-line ${line.startsWith("+") ? "addition" : line.startsWith("-") ? "deletion" : line.startsWith("@@") ? "hunk" : ""}`}>{line}{"\n"}</span>) : artifactText(selected)}
          </pre>
        </>
      ) : fallbackText ? (
        <pre className="artifact-content">{fallbackText}</pre>
      ) : (
        <div className="empty-state">{emptyText}</div>
      )}
    </section>
  );
}

function downloadHref(apiBaseUrl: string, downloadUri: string): string {
  if (/^https?:\/\//i.test(downloadUri)) {
    return downloadUri;
  }
  return `${apiBaseUrl.replace(/\/+$/, "")}/${downloadUri.replace(/^\/+/, "")}`;
}
