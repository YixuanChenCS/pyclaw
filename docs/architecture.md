# 架构

Pyclaw 是本地 coding agent。安装、配置与 demo 见 [README](../README.md)。模块是进程内的职责划分，目前不需要将每个模块单独部署。

## 模块与边界

| 模块 | 位置 | 职责 |
| --- | --- | --- |
| 仓库理解 | `services/repo_intelligence/` | 文件扫描、RepoMap、符号搜索、上下文构建、影响分析 |
| Agent 核心 | `services/agent_core/` | session、计划、动作选择、补丁/命令生成、验证策略、失败后的修复 |
| 执行运行时 | `services/execution_runtime/` | 任务领取、命令执行、补丁应用、审批记录、取消、持久化和恢复 |
| API | `apps/api/` | HTTP、鉴权、工作区范围、任务与审批控制、事件流和产物读取 |
| 用户交互 | `apps/cli/`、`apps/dashboard_web/` | CLI 直接执行任务；React 网页提交和查看任务 |
| 可观测性 | `services/ops_observability/` | 审计、trace、指标与失败记录；API 使用 SQLite 实现，CLI 当前使用 Noop 实现 |

`packages/shared_types/` 定义跨模块契约，`packages/provider_adapters/` 适配模型与外部能力。Agent 核心保持 headless：模型调用通过适配层完成，命令执行和工作区修改交给运行时，交互展示交给 CLI/网页。

API 的服务组装工厂只从 `apps/api/platform_api/adapter.py` 导入。`main.py` 直接调用工厂，`app.py` 负责创建 FastAPI 应用、注册路由和中间件。各层 `__init__.py` 不再导出服务工厂。

## 执行流程

```text
CLI → 检查工作区、注册目录 → 创建并领取 run
    → repo_intelligence 构建上下文
    → agent_core 制定计划、选择动作
    → 生成并校验补丁/命令 → execution_runtime 执行
    → 更新上下文、运行验证 → 完成 / 修复重试 / 等待审批
    → SQLite 保存 session、事件和产物 → API/网页读取
```

`agent-plan` 只生成计划；`agent-patch` 从直接补丁计划开始；`agent-run` 先规划再交给 `AgentCoreCoordinator` 执行。CLI 会处理补充上下文请求。

成功应用补丁后，coordinator 尝试刷新索引并构建受影响文件的上下文。索引刷新失败记录警告，不撤销已成功应用的补丁。Python 修改可触发语法检查，找到匹配测试时执行定向 pytest；找不到时可以使用显式配置且通过校验的 fallback pytest 命令。

验证结果区分语法检查、测试通过/失败和缺少功能验证。失败信息（命令、退出码、输出）进入 session，供后续修复与重跑使用；重复相同失败会升级到审批，避免无限循环。没有功能测试通过时，不能仅凭补丁应用成功就认定功能正确。

## 持久化、审批与恢复

默认运行数据库为 `.execution_runtime/runtime.sqlite3`，保存 run 快照、追加事件、幂等记录、产物、审批、Agent session、补丁快照和恢复状态；网页任务还持久化 workspace 目录及任务参数。API 和 worker 的可观测性数据保存在同目录的 `observability.sqlite3`。

主要状态路径：

```text
QUEUED → RUNNING → SUCCEEDED / FAILED
             ├→ WAITING_FOR_APPROVAL → QUEUED → RUNNING → 继续执行 / FAILED
             ├→ NEEDS_RECOVERY
             └→ CANCELLING → CANCELLED
```

完整转换规则由 [state_machine.py](../services/execution_runtime/state_machine.py) 定义。任务领取和租约由 SQLite 管理，并限制同工作区的并发执行。事件流按持久化序号回放，内存队列不是任务状态的依据。

审批请求及其 session 恢复点在同一事务中保存。API 只记录审批决定，独立 worker 将已决定的任务重新入队、领取，再调用 `AgentCoreCoordinator.resume_after_approval()`；API 不执行后续动作。恢复需要有效的 session 和可解析的工作区。CLI 遇到审批或恢复需求时返回相应状态，不包含常驻的后台消费者。

过期任务恢复会检查副作用历史：可安全重试的任务重新排队；可能已经执行命令或修改文件的任务进入显式恢复状态，不能盲目重放。运行时提供补丁快照与任务回滚能力。应用补丁、执行命令、记录审批与最终结束任务是分别执行的操作。

## 执行与访问约束

命令通过 argv 执行，运行时管理工作目录、超时、取消和输出上限。补丁采用严格 diff 匹配，并检查目标路径及符号链接不能逃逸工作区。这里是本机进程执行，不提供远程容器沙箱。

API 按配置限制允许的工作区范围，支持 bearer token；前端用携带认证头的 fetch 读取事件流。各模块的边界由命令、补丁、鉴权、审批与恢复测试共同验证。

## 网页任务执行

`dashboard_web → API → SQLite → 独立 worker → AgentCoreCoordinator → execution_runtime`。

- API 持久化 workspace 的规范目录和任务参数，只入队、记录审批决定及取消请求。
- `python -m apps.worker` 与 API 使用同一数据库和工作区允许范围。每个进程一次执行一个任务，SQLite 原子领取与心跳协调多个 worker；本机文件锁防止旧租约进程和新进程同时修改工作区。
- worker 重建仓库上下文并读取 AgentSession。审批决定持久化后，任务重新排队，由 worker 恢复；API 不执行审批后的动作。
- 取消请求对执行中的任务先标记 `cancelling`，worker 终止命令及其子进程，再确认 `cancelled`。未执行的任务可以直接取消。
- SIGINT/SIGTERM 停止领取新任务并等待当前任务结束。进程意外退出后，未产生副作用的过期任务重新排队；已开始命令或补丁的任务进入 `needs_recovery`，不自动重放，也阻止同工作区后续任务领取。
- `tests/integration/test_worker.py` 通过独立子进程验证网页使用的 HTTP 接口、API 重启、领取竞争、心跳、审批、取消及崩溃恢复；只替换模型响应，不替换执行器。

Repo insights API 尚未提供；部署接口需要配置适配器。远程沙箱和分布式调度不属于当前本地 demo。

## 开发与验证

核心回归覆盖位于 `tests/unit/` 和 `tests/integration/`。`tests/fixtures/languages/`、`sample-code-base/` 和对应 RepoMap 期望结果仍被测试使用。

`uv build` 生成源码包并从源码包构建 wheel。wheel 包含两套 `.scm` 查询资源，React 独立构建。CI 在仓库外的隔离环境运行 `scripts/smoke_installed_package.py`，检查安装后的 CLI、版本、查询资源和 RepoMap，防止只在开发目录中可用。

依赖声明只维护在 `pyproject.toml`，解析后的版本保存在 `uv.lock`。开发工具使用 `dev` 依赖组；运行环境可用 `uv sync --locked --no-dev` 安装。CI 在 Python 3.10、3.11、3.14 上运行测试与安装包检查。
