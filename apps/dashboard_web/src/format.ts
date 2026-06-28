import type { ArtifactDetail, RunEvent, RunStatus } from "./types";

export function formatDateTime(value: string | null | undefined): string {
  if (!value) {
    return "-";
  }
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return value;
  }
  return new Intl.DateTimeFormat(undefined, {
    month: "short",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  }).format(date);
}

export function statusClass(status: RunStatus | string | null | undefined): string {
  if (!status) {
    return "neutral";
  }
  if (status === "succeeded" || status === "approved") {
    return "success";
  }
  if (status === "failed" || status === "cancelled" || status === "rejected" || status === "expired") {
    return "danger";
  }
  if (status === "waiting_for_approval" || status === "needs_recovery" || status === "pending") {
    return "warning";
  }
  if (status === "running" || status === "queued" || status === "cancelling") {
    return "active";
  }
  return "neutral";
}

export function artifactText(artifact: ArtifactDetail | null): string {
  if (!artifact) {
    return "";
  }
  if (typeof artifact.content === "string") {
    return artifact.content;
  }
  if (artifact.content !== null && artifact.content !== undefined) {
    return JSON.stringify(artifact.content, null, 2);
  }
  if (artifact.content_note) {
    return artifact.content_note;
  }
  if (artifact.download_uri) {
    return `Download available: ${artifact.download_uri}`;
  }
  return "No inline content is available for this artifact.";
}

export function eventTitle(event: RunEvent): string {
  if (event.message) {
    return event.message;
  }
  return event.event_type.replaceAll(".", " ");
}

export function eventDetail(event: RunEvent): string {
  const pieces: string[] = [];
  if (event.task_id) {
    pieces.push(`task ${event.task_id}`);
  }
  if (event.artifact_id) {
    pieces.push(`artifact ${event.artifact_id}`);
  }
  if (event.approval_id) {
    pieces.push(`approval ${event.approval_id}`);
  }
  if (Object.keys(event.payload).length) {
    pieces.push(JSON.stringify(event.payload));
  }
  return pieces.join(" | ");
}
