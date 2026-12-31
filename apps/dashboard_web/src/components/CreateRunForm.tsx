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
      <div className="composer-heading"><span>NEW TASK <span className="composer-divider">/</span> 新建任务</span><span className="composer-tag">本地执行</span></div>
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
          rows={3}
        />
      </label>
      <div className="prompt-presets" aria-label="任务描述模板">
        {[
          ["⌁", "修复问题", "请分析当前代码中的问题，做最小必要修改，保留已有功能，并运行相关测试验证。"],
          ["＋", "实现功能", "请先分析代码结构，根据我的需求实现功能，并补充或运行相关测试。需求："],
          ["✓", "补充测试", "请为指定模块补充正常输入与边界情况的测试，不修改业务逻辑，并运行测试验证。"],
        ].map(([icon, label, text]) => <button key={label} type="button" disabled={creating} onClick={() => setPrompt(text)}><span aria-hidden="true">{icon}</span>{label}</button>)}
      </div>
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
