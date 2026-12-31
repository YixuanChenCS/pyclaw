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
        工作目录
        <input
          value={workspacePath}
          onChange={(event) => setWorkspacePath(event.target.value)}
          placeholder="/absolute/path/to/repo"
          required
        />
      </label>
      <label>
        你想完成什么？
        <textarea
          value={prompt}
          onChange={(event) => setPrompt(event.target.value)}
          placeholder="修复一个 bug、实现新功能，或者为这段代码补上测试…"
          required
          rows={4}
        />
      </label>
      <details className="target-options"><summary>限定修改文件 <span>可选</span></summary><label>
        文件路径
        <textarea
          value={targetPaths}
          onChange={(event) => setTargetPaths(event.target.value)}
          placeholder="optional, comma or newline separated"
          rows={2}
        />
      </label>
      </details>
      <button className="primary-button" type="submit" disabled={creating || !workspacePath.trim() || !prompt.trim()}>
        {creating ? "正在提交…" : "启动任务  ↗"}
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
