# Pyclaw

本地 coding agent：读取仓库、规划任务、生成修改、运行验证，并保存执行记录。CLI 和 React 网页均可提交并执行任务；网页任务由独立 worker 自动领取。

## 实现状态

| 能力 | 当前状态 |
| --- | --- |
| 仓库理解 | 已实现文件扫描、RepoMap、符号搜索、上下文构建和影响分析 |
| CLI coding agent | 已实现计划、补丁与命令生成、执行、验证和失败修复 |
| 网页自动执行 | 已实现 React → API 入队 → 独立 worker 执行；已实操验证网页提交后自动完成并展示 diff |
| 持久化与调度 | 已实现网页任务的 workspace、任务参数和 session 持久化，原子领取、租约心跳及同工作区互斥 |
| 审批与取消 | 已实现 API 保存审批决定、worker 重新领取执行，以及运行中取消；已验证网页审批继续和命令取消 |
| 重启恢复 | 已实现无副作用任务自动重试；已执行命令或补丁的任务进入 `needs_recovery`，不自动重放；已有跨进程回归 |
| 事件与产物 | 已实现持久化事件回放、实时事件流、diff、命令输出、任务状态及审计查询 |
| 真实模型验证 | 已验证 CLI 修改、worker 新增功能、测试失败后修复重测、审批后修改；已保留显式启用的验收测试 |

截至 2026-12-31，本地默认回归为 **467 通过、4 跳过**，另有 15 项参数化子测试通过；前端构建通过。4 项真实模型用例此前已另行启用验证，本轮提交前未重复调用真实模型。上述验收使用独立测试项目，不代表所有仓库或模型都已验证。

## 尚未完成与当前边界

- **Repo Insights 网页数据接口**：仓库理解服务已实现，但网页调用的 `GET /runs/{run_id}/repo-insights` 尚未提供，目前显示占位提示。
- **网页恢复操作面板**：能显示 `needs_recovery` 状态和事件；恢复详情及补丁回滚已有 API，尚未接入网页操作面板。回滚后仍需人工检查，不会自动继续任务。
- **实际部署能力**：已有部署路由和适配器契约，默认启动没有接入具体部署平台，返回 `deployment_unavailable`。
- **执行环境**：当前是本机 macOS/Linux worker，不提供远程容器沙箱、跨机器分布式调度或 Windows worker 支持。
- **持续真实模型回归**：测试入口已实现，但默认 CI 不启用付费模型调用；修改核心流程后仍需手动运行。功能验证目前以 Python 语法检查和 pytest 为主，其他项目需提供合适的验证命令。

## 结构

```text
apps/       cli/、api/、worker/、dashboard_web/
services/   repo_intelligence/、agent_core/、execution_runtime/、ops_observability/
packages/   shared_types/、provider_adapters/
tests/      unit/、integration/、fixtures/
scripts/    离线 demo、安装包检查、查询资源维护
```

六模块职责、执行流程、审批与恢复见 [架构文档](docs/architecture.md)。

## 安装

需要 Python `>=3.10,<3.15`、uv 和 Git；启动网页还需要 Node.js/npm。以下命令均从仓库根目录开始。

```bash
uv sync --locked --group dev
source .venv/bin/activate
pyclaw --help
```

已有环境只刷新项目入口时可用 `uv pip install --python .venv/bin/python --no-deps -e .`。`pyclaw` 与 `python -m apps.cli` 启动同一新版 CLI。

## 离线 demo

```bash
python -m scripts.demo_execution_runtime
```

在临时目录中创建错误代码、应用预设补丁、运行 unittest 并回放事件；成功输出包含 `patch.applied`、`command.completed`、`run.completed`。不调用模型，退出后临时目录和数据库会被清除。

## Coding agent demo

配置自己可用的模型与凭据。下面沿用项目默认模型名，在独立临时目录里修复一个加法函数。

```bash
export OPENAI_API_KEY="你的 API key"
DEMO_DIR="$(mktemp -d)"
cat > "$DEMO_DIR/calculator.py" <<'PY'
def add(a, b):
    return a - b
PY
cat > "$DEMO_DIR/test_calculator.py" <<'PY'
from calculator import add

def test_add():
    assert add(2, 3) == 5
PY

pyclaw --provider litellm --model openai/gpt-4o-mini \
  --runtime-db-path "$PWD/.execution_runtime/runtime.sqlite3" \
  --fallback-test-command "python -m pytest test_calculator.py" \
  agent-patch --workspace "$DEMO_DIR" \
  --target-path calculator.py --read-only test_calculator.py \
  --prompt "Fix add so it returns a + b. Modify only calculator.py."

cat "$DEMO_DIR/calculator.py"
python -m pytest "$DEMO_DIR/test_calculator.py" -q
```

| 子命令 | 用途 |
| --- | --- |
| `agent-plan` | 只生成计划 |
| `agent-patch` | 直接执行指定文件的修改任务 |
| `agent-run` | 先规划，再执行完整流程 |

全局参数放在子命令之前。执行命令返回码：0 完成、1 未成功完成、2 等待审批、3 需要恢复。完成后仍需查看功能验证结果；语法检查通过不等于测试通过。

## 配置

CLI 配置优先级：命令行 > 项目配置文件 > 环境变量 > 默认值。项目文件按 `.agent_core.yml`、`.pyclaw.conf.yml` 的顺序查找，也可用 `--config` 显式指定。

| 配置 | 用途 |
| --- | --- |
| `AGENT_CORE_MODEL` / `--model` | 模型名；当前 provider 适配为 LiteLLM |
| `OPENAI_API_KEY`、`ANTHROPIC_API_KEY`、`OPENROUTER_API_KEY` 等 | 对应模型凭据 |
| `EXECUTION_RUNTIME_DB_PATH` / `--runtime-db-path` | CLI 运行数据库，默认 `.execution_runtime/runtime.sqlite3` |
| `AGENT_CORE_FALLBACK_TEST_COMMAND` / `--fallback-test-command` | 找不到定向测试时使用的受限 pytest 命令 |
| `PYCLAW_API_DB_PATH` | API 与 worker 共用的运行数据库 |
| `PYCLAW_API_WORKSPACE_ROOTS` | API 与 worker 允许的工作目录，多个根目录以逗号分隔 |
| `PYCLAW_API_BEARER_TOKEN` | API bearer token；未设置时不启用此认证 |
| `PYCLAW_API_ALLOWED_ORIGINS` | 允许的网页来源，以逗号分隔 |

凭据通过环境变量或本地配置提供，不提交到仓库。

API 和 worker 从启动目录读取项目配置，优先级为项目配置文件 > 环境变量 > 默认值；不会自动加载网页提交目录里的模型配置。两进程应从同一目录启动，并保持数据库及工作区配置一致。

## 执行超时与恢复

CLI 和 worker 默认启用三层时限；数值单位为秒，必须是正的有限数字。

| 时限 | 默认 | 环境变量 | CLI 全局参数 |
| --- | --- | --- | --- |
| 单条命令（含自动测试及输出收集） | 300 秒 | `EXECUTION_RUNTIME_COMMAND_TIMEOUT_SECONDS` | `--command-timeout-seconds` |
| 单次模型请求（含供应商内部重试等待） | 120 秒 | `AGENT_CORE_MODEL_TIMEOUT_SECONDS` | `--model-timeout-seconds` |
| 整个任务 | 1800 秒 | `AGENT_CORE_TASK_TIMEOUT_SECONDS` | `--task-timeout-seconds` |

也可写入项目配置，仍遵循 CLI > 项目配置 > 环境变量 > 默认值：

```yaml
agent_core:
  model:
    request_timeout_seconds: 120
  task_timeout_seconds: 1800
execution_runtime:
  command_timeout_seconds: 300
```

任务首次开始执行时把截止时间保存到 SQLite；首次排队时间不计入，后续审批等待、重启间隔计入。审批等待期间不会强制关闭审批单，但再次领取时若已过期，会在执行模型或命令前停止，不会获得新的完整时长。`agent-plan` 是无执行记录的规划预览，单次调用也受任务时限约束。

- **命令超时**：POSIX 下先向进程组发送 SIGTERM，0.25 秒后发送 SIGKILL；保留已收集的输出及 `command.timeout` 事件。总时限到期中止命令时会记录 `command.cancelled`，任务恢复原因标明总时限已到。
- **模型超时**：取消本地请求等待，停止本次任务，不自动重试该请求。远端供应商是否已生成内容或计费由供应商决定。
- **超时后的状态**：没有执行命令或应用补丁时为 `failed`；存在这些副作用时为 `needs_recovery`，保留现场、阻止同 workspace 后续任务，不自动回滚或重放。检查 diff/日志，必要时调用已有补丁回滚接口，再取消旧任务、重新提交。任意命令的外部副作用无法自动撤销。
- **CLI 退出码**：无副作用的超时返回 1；需要人工恢复返回 3。worker 保持运行，继续处理其他可执行任务。

时限通过异步取消实施，进程清理及状态落盘可能略晚于截止时间；同步代码执行期间不能即时抢占。强杀 worker 时仍走已有租约过期恢复逻辑。

## 启动网页

终端 A，从仓库根目录启动 API：

```bash
export PYCLAW_API_WORKSPACE_ROOTS="$PWD"
export PYCLAW_API_DB_PATH="$PWD/.execution_runtime/runtime.sqlite3"
export PYCLAW_API_BEARER_TOKEN="local-dev-token"
export PYCLAW_API_ALLOWED_ORIGINS="http://127.0.0.1:5173,http://localhost:5173"
uv run --locked uvicorn apps.api.main:app --host 127.0.0.1 --port 8000
```

终端 B，从仓库根目录启动 worker（数据库路径和工作区范围须与 API 一致）：

```bash
export PYCLAW_API_WORKSPACE_ROOTS="$PWD"
export PYCLAW_API_DB_PATH="$PWD/.execution_runtime/runtime.sqlite3"
# 按前面的模型配置设置 OPENAI_API_KEY 等凭据
uv run --locked python -m apps.worker
```

worker 使用项目的模型配置和环境变量。`--once` 只处理一个可领取任务；默认持续消费队列。Ctrl+C / SIGTERM 停止领取新任务，等待当前任务结束；要中止当前任务，请在网页点取消。

网页的 Workspace 必须位于允许范围内。若要修改其他项目，把终端 A、B 的 `PYCLAW_API_WORKSPACE_ROOTS` 都改成该项目目录或其父目录。模型凭据需要在 worker 所在终端可用。

终端 C，从仓库根目录启动 React：

```bash
cd apps/dashboard_web
npm ci
npm run dev -- --port 5173 --strictPort
```

打开 `http://127.0.0.1:5173`，填写 API 地址 `http://127.0.0.1:8000` 和 token `local-dev-token`。交互式接口文档在 `http://127.0.0.1:8000/docs`；`GET /health` 无需认证。

```bash
curl http://127.0.0.1:8000/health
curl http://127.0.0.1:8000/runs -H "Authorization: Bearer local-dev-token"
```

API 和 worker 必须同时运行。网页提交任务后会从 `queued` 进入 `running`，worker 自动读取仓库、规划、执行并保存结果。审批决定由 API 保存，再由 worker 领取继续执行；取消执行中的任务会先进入 `cancelling`，停止命令后变为 `cancelled`。

网页提交的 workspace 和任务参数保存在 SQLite，API 重启不影响排队任务。worker 异常退出后，租约过期（默认 30 秒）会触发恢复：没有执行副作用的任务自动重试；已经开始命令或修改文件的任务进入 `needs_recovery`，需检查工作区后回滚或取消，避免重复执行。同一工作区的后续任务在恢复问题处理前不会被领取。

## 开发与验证

```bash
python -m pytest -q
npm --prefix apps/dashboard_web run build
uv build
```

默认测试无需模型凭据。真实模型验收使用环境变量中的 `OPENAI_API_KEY`，显式启用后会产生调用费用：

```bash
AGENT_CORE_RUN_LIVE_TESTS=1 uv run --locked pytest tests/integration/test_agent_core_live_cli_patch.py tests/integration/test_agent_core_live_worker.py -q
```

可用 `AGENT_CORE_LIVE_MODEL` 指定模型，默认 `openai/gpt-4o-mini`。验收覆盖 CLI 修改、API 入队后独立 worker 新增功能，先观察测试失败再修复重测，以及审批前不修改文件、审批后由新 worker 继续执行。测试使用临时工作区，检查原始测试文件未被修改，并独立重跑功能测试；worker 日志、数据库和结果 JSON 保存在 pytest 的临时测试目录中。

每次修改规划、补丁、验证或 worker 执行流程后，先运行默认回归，再显式运行上述真实模型测试。`tests/integration/test_worker.py` 还覆盖连续功能测试失败后停止并请求人工检查，防止无限重试或误报成功。

Python 发布包与 React 分别构建。CI 从源码包构建 wheel，在隔离环境安装后，于仓库外运行 `scripts/smoke_installed_package.py`，检查 CLI、版本和 RepoMap 查询资源。

依赖统一维护在 `pyproject.toml`，运行依赖位于 `project.dependencies`，开发工具位于 `dependency-groups.dev`。修改后运行 `uv lock` 更新锁文件，再执行 `uv sync --locked --group dev`。只安装运行环境可用 `uv sync --locked --no-dev`。`scripts/tsl_pack_langs.py` 用于手动更新查询规则，需要准备它指定的语言定义文件。运行数据保存在 `.execution_runtime/`，不要当缓存清除。
