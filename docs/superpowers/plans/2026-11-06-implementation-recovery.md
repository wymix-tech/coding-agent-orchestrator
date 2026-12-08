# CAO Implementation Recovery Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 修复已批准 BMAD 实现派发的父子绑定，并可靠展示中止前的部分修改。

**Architecture:** 保留现有门禁和 Session/Work 存储。新增小型领域模块处理实现派发绑定及只读恢复投影，宿主仅提供真实事件。复用 runtime 观察和 Work-start 快照，不增加执行器。

**Tech Stack:** Python unittest、现有 Python 领域模块、Pi TypeScript 扩展与 Node test runner。

## Global Constraints

- Python 3.10+；Pi 开发 Node.js 22.18+；不增加依赖。
- 核心政策保持宿主中立，Pi 只转换可观察的宿主事件。
- 保留现有未提交修改；不更新 demo 安装副本，不编辑其运行状态。
- 不放宽原生批准、评审、测试、验证或 done 门禁。
- 不自动重试、回滚、关闭运行或制造历史执行证据。
- 新增模块和测试单文件不超过 500 行；既有大文件仅作必要的接线修改。
- 用户选择当前目录实施；直接顺序执行，不派发子代理，不自动 git commit。

---

## Task 1：实际派发与实现者绑定

**Files:**
- Create: `scripts/implementation_handoff.py`
- Create: `tests/test_implementation_handoff.py`
- Modify: `scripts/cao_native_sync.py`（observe_implementation_read / implementation_write_guard）
- Modify: `scripts/cao_host_events.py`（派发、子会话启动/任务、结果接线）
- Modify: `scripts/native_obligations.py`（准备缺失的诊断）
- Modify: `tests/test_local_experiment_repairs.py`（不再使用未派发的任意 child 作合法夹具）
- Modify: `protocol/session.schema.json`

**Interfaces:**
- `launch_request(repo, work, raw) -> bool`：识别当前原生实现任务的同步单任务派发。
- `reserve_launch(repo, work, session, raw) -> dict`：返回 ready/reason/next，成功时仅保存准备/派发观察。
- `observe(repo, work, session, raw, event) -> None`：将真实子任务与父派发关联，观察派发终止。
- `child_write_state(repo, work, session_id) -> dict`：验证当前绑定，不能用 child 身份单独授权。

- [x] 添加 CLI/host 回归：route 前读取后派发被拒；重新完整读取后允许派发；无派发 child 被拒。
- [x] 添加错误任务、父会话、重复 child、旧 route/意图与重复事件测试。
- [x] 运行 RED：

```bash
TMPDIR=/private/tmp PYTHONPATH="$PWD/tests:$PWD" .venv/bin/python -m unittest tests.test_implementation_handoff -v
```

预期：现有实现允许无派发 child 或不能识别合法派发，断言失败；不以导入错误充当 RED。

- [x] 实现原生引用块的任务模板读取、当前准备校验、派发身份保存、实际子任务绑定及写入验证。模板示例：

```text
> Read {spec_file} fully and implement it — the spec is the sole source of truth.
>
> When done, report what you changed and how you verified it.
```

替换路径后只匹配原始任务正文；父 `pre_tool` 保存 pending 派发，实际子 prompt 观察后才写入 native_implementation。

- [x] 更新旧夹具，使合法 child 必须先经过实际派发观察；保持原生批准与 fallback 回归。
- [x] 运行 GREEN：

```bash
TMPDIR=/private/tmp PYTHONPATH="$PWD/tests:$PWD" .venv/bin/python -m unittest tests.test_implementation_handoff tests.test_local_experiment_repairs tests.test_native_route_sync tests.test_native_implementation_navigation tests.test_host_lifecycle_contract -q
```

预期全部通过。保留工作区改动，不提交。

## Task 2：部分变更观察与中止恢复投影

**Files:**
- Create: `scripts/implementation_recovery.py`
- Create: `tests/test_implementation_recovery.py`
- Modify: `scripts/runtime_host.py`
- Modify: `scripts/cao_host_events.py`
- Modify: `scripts/cao_guidance.py`
- Modify: `tests/test_runtime_host.py`

**Interfaces:**
- 消费 `runtime_queries.events(repo, work_id)` 的 tool.started/finished/gate.denied，现有 `review_changes.freeze`、Session 派发关联及 Work verification。
- `summary(repo, work, session) -> dict | None`：返回有界事实、明确覆盖限制、最后验证状态与安全下一步。
- `render(summary) -> str`：只读渲染，不能改变 Work 权限或完成状态；`observe_outcome(repo, session, raw)` 保留真实中止事实及未执行调用元数据。

- [x] 用临时 NO_VCS 仓库写失败测试：先成功修改 pom.xml，再开始无结果的 User.java 调用，中止时必须报告两者的不同证据级别。
- [x] 添加失败调用产生副作用、无基线、观察关闭、重复结果、跨 Work/host、外部路径及大量目标截断的测试。
- [x] 运行 RED：

```bash
TMPDIR=/private/tmp PYTHONPATH="$PWD/tests:$PWD" .venv/bin/python -m unittest tests.test_implementation_recovery tests.test_runtime_host -v
```

- [x] 在 runtime 观察中只记录 effect、经过边界校验的有界目标和截断数量。摘要用当前基线差异确认当前文件变化，不宣称它们必然由该 child 造成。
- [x] 在失败/中止/恢复事件添加有界摘要；缺少观察或基线时输出限制，不伪造空变更结论；保留验证新鲜度与单写入者限制。
- [x] 运行 GREEN：上述测试，加 `tests.test_runtime_recovery`、`tests.test_host_lifecycle_contract`、`tests.test_session_continuation`。

## Task 3：Pi 真实中止事件、文档与最终验证

**Files:**
- Modify: `hosts/pi/coding-orchestrator.ts`
- Modify: `tests/test_pi_adapter.mjs`
- Modify: `protocol/host-event.schema.json`、`protocol/session.schema.json`（只更新新增字段的合同）
- Modify: `references/provider-bmad.md`、`references/task-continuity.md`、`docs/cao-module-structure.md`
- Create: `docs/2026-11-06-implementation-recovery-validation.md`

自审后的最小调整：`scripts/effect_resolution.py` 提取既有检查文件校验，`scripts/runtime_commands.py` 增加 `settle-launch` 受控恢复入口，避免“无子会话的未知派发”没有恢复出口。保留 settle-effect 原有 already_resolved 契约；该入口只记录检查声明，不自动重试或证明终止。更新两份启动模板，明确仅 host-generated 绑定可豁免协调器 bootstrap。未修改 cao_guidance/native_obligations 的既有导航算法，接线集中在 host response 与原契约消费者。

**Interfaces:**
- Pi `AgentEndEvent.messages` 中实际 stopReason 转换为现有 outcome；`agent_settled.aborted` 补充最终中止观察。
- 保留 tool_result 原始内容/结构；不新增自动续跑。

- [x] 为 agent_end 的 aborted/error/completed、最终 settled 中止和子 prompt 的真实派发匹配添加 RED 测试。
- [x] 用最小 TypeScript 修改传递 outcome；缺少宿主能力时不推断完成或取消来源。
- [x] 运行 Pi 类型检查、adapter 测试与完整相关 Python 回归。

```bash
TMPDIR=/private/tmp CAO_TEST_PYTHON="$PWD/.venv/bin/python" npm run test:pi
npm run check:pi
PATH="$PWD/.venv/bin:$PATH" make check
.venv/bin/python tools/release/build_release.py --check
git diff --check
```

- [x] 对照设计逐项自审：错误 child 不得写入、失效合同不能复用、中止不重试、观察不是验收、故障摘要不跨 Work 泄漏。
- [x] 记录实际测试数量、失败与环境限制；不宣称未执行的真实模型回放通过。保留未提交工作区，报告 C/D 尚未实施。
