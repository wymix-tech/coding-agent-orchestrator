# Native Contract C/D Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 补齐原生 context/选型/初始化/来源契约，减少 Spec 歧义及子查询上下文污染。

**Architecture:** 在原有领域模块增量修复。新的只读小模块负责 Spec warning 和 child 查询投影；所有原审批、写入及证据门禁保留。

**Tech Stack:** Python 3.10+、unittest、现有 Pi/Node 测试（Node.js 22.18+），无新依赖。

## Global Constraints

- 在当前工作区直接执行，不启动子代理，不自动提交、重置或部署。
- 保留 A/B 及前序未提交修改；C/D 基线为 `/tmp/cao-pre-contract-repair-20261106.patch` 和 50 个文件哈希清单。
- 新增单文件不超过 500 行；既有大文件仅作必要接线。
- 来源/接收/诊断/视图不是批准、完成或自动续跑授权。
- 先 RED，再最小实现与 GREEN；已有 60 项 C/D 相关基线测试通过。

---

## Task 1：context、实际选项与初始化导航

**Files:** `scripts/native_route.py`、`scripts/project_sources.py`、`scripts/project_architecture.py`、`scripts/project_setup.py`、`scripts/setup_rules.py`、相关 project references。
**Tests:** `tests/test_native_artifact_context.py`、新增 `tests/test_project_choice_contract.py`，已有 architecture/setup lifecycle suites。
**Interfaces:** 原有 `validate_artifact_context(repo, path)`、`observe_question(repo, raw, event, host, session_id)`、`state(repo, scopes)` 返回形状保持兼容，只补充诊断或导航字段。

- [x] 写失败测试并运行：

```python
spec.write_text("---\ncontext: ['{project-root}/docs/design.md']\n---\n")
self.assertEqual([], native_route.validate_artifact_context(repo, spec))
```

另测未知占位符、前缀逃逸、外部 symlink、Spec 相对正文链接；多问题相同 label 按 question 匹配，未知 question 不附加候选描述；架构列表提供精确 rule_id，Java/Maven 导航不使用 DDD rule。

```bash
TMPDIR=/private/tmp PYTHONPATH="$PWD/tests:$PWD" .venv/bin/python -m unittest tests.test_native_artifact_context tests.test_project_choice_contract -v
```

- [x] 最小实现：前缀解析后使用 repo_file；正文引用以 Spec 目录解析。观察选项时绑定具体问题，不把全部 options 平铺。初始化建议复用已接受 technology 的 setup_rules，不选择产品技术。
- [x] GREEN 并回归 architecture、identity/setup、context suites；保留原始 Spec 和字段证据。

## Task 2：真实安装恢复和 handoff 来源

**Files:** `scripts/startup_request.py`、`scripts/provider_restart.py`、`scripts/request_binding.py`、`scripts/recovery_plan.py`、`scripts/cao_work_commands.py`、`protocol/work-item.schema.json`。
**Tests:** `tests/test_request_binding.py`、`tests/test_provider_restart.py`、`tests/test_continuity_operations.py`。
**Interfaces:** `select_source(repo, requirement, source_id, identity, *, work=None)`；安装恢复上下文只由实际 pending restart 的主 SessionStart 写入。handoff acceptance 记录原绑定快照，仅用于同一 Work 的接收关系。

- [x] RED：显式旧 source 在已观察新资源重载会话应成功；未观察重载、foreign host、已消费 pending 应拒绝；缺少身份保留文件来源。
- [x] 复用 pending 原来源和 provider_restart 事实，写入有界接收上下文；在 select_source 对显式与默认分支统一判断，保留关联历史。
- [x] 绑定原 Work 来源跨会话时验证 handoff reception 的 Work、requirement、generation、session 和 source；不会将它升级为续跑授权。
- [x] GREEN 并运行 restart、request_binding、handoff/continuity 回归。

## Task 3：未决业务细节 warning

**Files:** 新增 `scripts/spec_diagnostics.py`、修改 `scripts/native_route.py`、`scripts/cao_native_sync.py`、`references/provider-bmad.md`。
**Tests:** 新增 `tests/test_spec_readiness_diagnostics.py`，复用 RouteSync fixture。
**Interfaces:** `readiness_diagnostics(path) -> list[dict]`，输出 code/field/path/line/severity/expected。只读 warning，绝不授予或取消审批。

- [x] RED：已无 Open Questions 但 frozen matrix 有“具体标识待确认”应暴露 warning；代码围栏及注释中的示例不产生相同告警。
- [x] 最小实现限于实际 native Spec 业务正文；route check/propose/state 和 approval show/request 透出诊断。
- [x] GREEN：原有 Open Questions 仍阻塞，普通 warning 不变成硬门禁，Spec 字节和任务勾选保持不变。

## Task 4：有界默认输出和 child 查询

**Files:** `scripts/cli_output.py`、新增 `scripts/child_context.py`、修改 `scripts/cao_bootstrap.py`、`scripts/cao_work_commands.py`。
**Tests:** `tests/test_agent_output_budget.py`、`tests/test_continuity_output_projection.py`、新增 `tests/test_child_query_context.py`。
**Interfaces:** `child_context.projection(repo, identity, *, requested_work=None) -> dict | None`；无可靠 child 观察返回 None，交给原正常查询；已观察 child 返回其分配任务的精简视图。

- [x] RED：超大控制字段应返回完整 next --work argv，不包含默认 --full-json；原 full-json 模式保留未投影数据。
- [x] RED：真实 child 的 bootstrap/status/next 不含协调器需求、所有 Work 或历史评审；不重新附着当前 active Work；错误绑定只诊断。
- [x] 实现最小投影并在查询入口先使用；只报告分配，不宣称写权限、完成或验证新鲜。
- [x] GREEN 并回归既有 Pi reviewer 会话、A/B handoff、输出预算和 CLI 协议。

## Task 5：最终验证与文档

- [x] 更新模块文档、相关运行指南和 C/D 验证记录；保留 A/B 历史验证记录。
- [x] 自审跨 Work/host 隔离、占位符路径边界、选项歧义、已消费请求、默认输出预算与审批门禁。
- [x] 运行最终定向 Python 集成、完整 Pi adapter 测试、Python 编译、TypeScript 检查、release --check 和 git diff --check。
- [x] 记录实际数量和限制；不声称未执行的全量 Python、真实模型业务回放或 demo 部署通过。保留未提交当前分支。

验证结果见 `docs/2026-11-06-native-contract-validation.md`：联合 Python 526 项（525 通过、1 跳过），Pi 46 项通过。测试 PATH 统一使用项目 `.venv/bin`；Java 工具链使用 Java 17。
