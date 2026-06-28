import { useState } from "react";
import type { RunCreateRequest } from "../types";

const workspacePathStorageKey = "pyclaw.dashboard.workspacePath";

interface CreateRunFormProps {
  creating: boolean;
  onCreate: (request: RunCreateRequest) => Promise<void>;
}

export function CreateRunForm({ creating, onCreate }: CreateRunFormProps) {
  const [workspacePath, setWorkspacePath] = useState(() => localStorage.getItem(workspacePathStorageKey) || "");
  const [prompt, setPrompt] = useState("");
  const [targetPaths, setTargetPaths] = useState("");

  async function submit() {
    const normalizedWorkspacePath = workspacePath.trim();
    const normalizedPrompt = prompt.trim();
    if (!normalizedWorkspacePath || !normalizedPrompt) {
      return;
    }
    localStorage.setItem(workspacePathStorageKey, normalizedWorkspacePath);
    await onCreate({
      workspace_path: normalizedWorkspacePath,
      prompt: normalizedPrompt,
      target_paths: parseTargetPaths(targetPaths),
    });
    setPrompt("");
    setTargetPaths("");
  }

  return (
    <form
      className="create-run-form"
      onSubmit={(event) => {
        event.preventDefault();
        void submit();
      }}
    >
      <label>
        Workspace
        <input
          value={workspacePath}
          onChange={(event) => setWorkspacePath(event.target.value)}
          placeholder="/absolute/path/to/repo"
          required
        />
      </label>
      <label>
        Prompt
        <textarea
          value={prompt}
          onChange={(event) => setPrompt(event.target.value)}
          placeholder="Describe the run"
          required
          rows={3}
        />
      </label>
      <label>
        File selections
        <textarea
          value={targetPaths}
          onChange={(event) => setTargetPaths(event.target.value)}
          placeholder="optional, comma or newline separated"
          rows={2}
        />
      </label>
      <button type="submit" disabled={creating || !workspacePath.trim() || !prompt.trim()}>
        {creating ? "Creating..." : "Create Run"}
      </button>
    </form>
  );
}

function parseTargetPaths(value: string): string[] {
  return value
    .split(/[,\n]/)
    .map((item) => item.trim())
    .filter(Boolean);
}
