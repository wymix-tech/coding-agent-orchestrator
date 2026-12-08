# CAO 长任务连续性与最终验收 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. 默认在当前会话顺序执行；本计划不要求启动子代理。

**Goal:** CAO 支持长任务、切换、中断与恢复，记录关键节点，在 SDD 原生流程完成后校验证据并执行项目整体验证。

**Architecture:** 保留 Work、checkpoint、handoff、runtime、conformance、verify、done；将 provider 过程判断从执行许可中移出。用独立编排策略版本控制新行为，通用运行冲突判定与最终验收共用事实来源，provider adapter 只读映射原生产物。

**Tech Stack:** Python 3.10+、unittest、Pi TypeScript、Node.js 22.18+、Node test runner；不新增运行时第三方依赖。

## Global Constraints

- 依据：[修复方案](../specs/2026-11-10-cao-continuity-and-final-validation-design.md)。用户已要求按该方案拆分计划；M1 实施记录见 [M1 验证报告](../../2026-11-10-cao-m1-validation.md)，M2（T5–T8）已完成，见 [M2 验证报告](../../2026-11-10-cao-m2-validation.md)；M3 已实施文档、迁移验证、隔离验收与正式 demo 同步；全仓测试仍有既有失败，见 [M3 交付记录](../../2026-11-10-cao-continuity-final-validation-results.md)。
- 使用当前项目 `.agents/skills/coding-agent-orchestrator`。
- 不新增全体子代理注册要求，不恢复 reviewer CAO 扩展注入。
- 评审记录缺失、负面结论、reviewer 身份缺失仍是信息性事项，不成为最终门禁。
- 声明可以用于恢复与解释，不能自动升级为测试通过证明。
- 保留真实运行冲突、CAO 状态完整性、用户暂停与授权范围约束。
- 原生报告保留原位，只保存引用和摘要；不重写 provider 流程，不自动初始化 Git。
- 实现放入拥有该职责的 domain module，CLI 仅解析与分发，不向 `scripts/cao.py` 添加业务逻辑。
- 当前工作区包含大量已有修改。实施前保存差异清单；不 reset/stash、不整体覆盖、不提交无关修改。任务可作为独立提交单元，但只有核对过本任务差异后才提交。
- 本文的“新增接口”均为拟实施合同；不得当作当前已有能力使用。现有接口保留调用兼容，内部归一化另行扩展。

## 依赖与交付

| 里程碑 | 任务 | 可交付结果 | 发布条件 |
| --- | --- | --- | --- |
| M1 核心边界修复 | T1→T2→T3→T4 | 不干涉 provider 实施，真实完成证据可收尾 | T1–T4 一起通过；不能只发布 T3 |
| M2 连续性与证据体验 | T5→T6；T7→T8 | 中断切换可恢复，原生报告无需改写，快照稳定 | 所有任务基于 M1；最终一起做场景回归 |
| M3 升级与 demo 交付 | T9→T10 | 升级文档、迁移验证、项目本地同步 | M1/M2 全部完成，隔离副本通过后同步 |

执行时按 T1–T10 顺序推进，避免多个任务同时修改 host、lifecycle 等共享模块。每步保持失败回归→最小实现→通过回归的顺序；每任务完成后记录变更文件、实际命令、结果与剩余风险。

## T1：编排策略版本与可恢复迁移

**Files:** 新增 `scripts/orchestration_policy.py`、`tests/test_orchestration_policy.py`；修改 `scripts/cao_work_commands.py`、`scripts/cao_cli.py`、`scripts/lifecycle_migration.py`、`protocol/work-item.schema.json`、`docs/cao-module-structure.md`。

**Interfaces:**

- 新增 `version(work: dict) -> str`、`enabled(work: dict) -> bool`。
- Work 字段 `orchestration_policy`：`provider-owned-v1` 为新策略，缺省视为 `legacy`；未知值报错，不自动升级。
- 新增 `preflight(repo: Path, work: dict) -> dict`、`migrate(repo: Path, work: dict) -> dict`、`rollback(repo: Path, work: dict) -> dict`，实现放在 `orchestration_policy.py`；借用已有事务、状态 guard、迁移日志工具，不改变 `lifecycle_contract`。
- 拟新增 CLI `cao orchestration preflight|migrate|rollback --work ID`；migrate/rollback 支持 `--check`，返回源/目标策略、输入摘要、冲突与保留字段清单。

- [x] 1. 保存 `git status --short`、`git diff --binary` 与未跟踪文件列表到 `/private/tmp/cao-continuity-final-validation/`；记录 Python/Node 版本。仅记录，不删除现有文件。
- [x] 2. 添加纯策略测试及迁移集成测试：缺省 legacy、未知版本报错、预检不改任何字节、失败中途可恢复、回滚拒绝覆盖后来进度、completed Work 不改写。

```python
def test_absent_policy_does_not_upgrade_history(self):
    from scripts.orchestration_policy import version, enabled
    work = {'id': 'historical', 'lifecycle_contract': 2}
    self.assertEqual('legacy', version(work))
    self.assertFalse(enabled(work))
    self.assertNotIn('orchestration_policy', work)
```

- [x] 3. 运行 `PYTHONPATH=tests:. .venv/bin/python -m unittest tests.test_orchestration_policy -v`，确认失败来自缺失策略行为。
- [x] 4. 实现策略解析和事务迁移。核心解析合同如下；迁移写入必须经 `save_work` 与现有 guard，不能直接写 Work JSON。

```python
POLICY = 'provider-owned-v1'

def version(work):
    value = work.get('orchestration_policy', 'legacy')
    if value not in {'legacy', POLICY}:
        raise ValueError('ORCHESTRATION_POLICY_UNSUPPORTED')
    return value

def enabled(work):
    return version(work) == POLICY
```

- [x] 5. 为新 Work 写入新策略；历史 active/suspended 仅显式迁移。日志保存迁移前完整 Work、来源指纹、预期新状态与进度冲突令牌；迁移不清除未决运行、验证失败、旧 unverified 或历史事件。
- [x] 6. 运行策略及现有完整性回归：`PYTHONPATH=tests:. .venv/bin/python -m unittest tests.test_orchestration_policy tests.test_lifecycle_integrity tests.test_continuity_operations -v`。

**完成标准：** 可以在不重解释历史证据的情况下启用/回滚新策略；迁移失败后继续同一日志，不创建第二次迁移。

## T2：通用运行冲突判定，解除“缺 child 就活跃”的假设

**Files:** 新增 `scripts/runtime_conflicts.py`、`tests/test_runtime_conflicts.py`；修改 `scripts/runtime_host.py`、`scripts/runtime_queries.py`、`scripts/host_effects.py`、`scripts/implementation_handoff.py`、`scripts/effect_resolution.py`、`hosts/pi/coding-orchestrator.ts`、`protocol/host-event.schema.json`。

**Interfaces:**

- 新增 `observations(repo: Path, work: dict) -> list[dict]`：只读收集原始运行事实，保持 Work、代次、call/run 身份。
- 新增 `evaluate(rows: list[dict], *, operation: str, targets: list[str]) -> dict`，operation 为 `read|checkpoint|pause|write|activate|seal`；输出 `{ready, conflicts, diagnostics}`。
- 归一化行固定包含 `id, work_id, generation, state, may_write, targets, source`；state 为 `finished|running|outcome_unknown`；`targets=None` 表示未知，`[]` 表示已知不涉及文件。不得把缺少目标写成空列表。
- 会话 active 仅是会话事实，不是进程 running 的充分条件。事实互相矛盾时保留诊断，以实际存活/未结束副作用事实保护冲突操作。

- [x] 1. 添加参数化场景：同步调用已返回且无 child、同步失败但无独立存活证据、异步运行、父调用返回但后台进程仍活跃、取消后结果未知、只读 reviewer、未知写入范围。

```python
def test_read_and_pause_remain_available_during_unknown_write(self):
    from scripts.runtime_conflicts import evaluate
    rows = [{'id': 'call-1', 'work_id': 'A', 'generation': 1,
             'state': 'outcome_unknown', 'may_write': True,
             'targets': None, 'source': 'host'}]
    for operation in ('read', 'checkpoint', 'pause'):
        self.assertTrue(evaluate(rows, operation=operation, targets=[])['ready'])
    self.assertFalse(evaluate(rows, operation='write', targets=['src/auth.py'])['ready'])
```

- [x] 2. 运行 `PYTHONPATH=tests:. .venv/bin/python -m unittest tests.test_runtime_conflicts -v`，确认冲突政策回归失败。
- [x] 3. 将 Host 原始事件转为上述行，分别记录调用结束、派生进程状态和未知副作用；不要求子代理加载 CAO。实现目标路径规范化、祖先/子目录重叠、未知范围保守处理；只读与记录操作恒可用。
- [x] 4. 旧 launch/settle 继续可查询，新策略不因缺 child 自动创建未决写入；真实异步/未完成 effect 仍需检查。settle 声明保留原有来源等级，不能升级为执行回执。
- [x] 5. 运行 `PYTHONPATH=tests:. .venv/bin/python -m unittest tests.test_runtime_conflicts tests.test_runtime_host tests.test_runtime_recovery -v` 和 `npm run check:pi`、`npm run test:pi`。

**完成标准：** 不依赖 provider 指令判断运行冲突；同步返回不遗留虚构锁，真实后台风险也不会随父调用返回被抹除。

## T3：撤掉 Host 与导航中的 provider 过程门禁

**Files:** 修改 `scripts/cao_host_events.py`、`scripts/cao_native_sync.py`、`scripts/implementation_handoff.py`、`scripts/native_obligations.py`、`scripts/native_route.py`、`scripts/native_contracts.py`、`scripts/child_context.py`、`scripts/cao_guidance.py`、`tests/test_implementation_handoff.py`、`tests/test_host_lifecycle_contract.py`、`tests/test_child_query_context.py`。

**Interfaces:** 消费 T1 `enabled` 与 T2 冲突结果；保留 `implementation_preflight`、`implementation_write_guard` 等现有函数的兼容调用。新策略下原生阶段判断只进入导航诊断，不进入 deny 条件。

- [x] 1. 建立门禁清单，逐项登记调用方、旧理由、新处理方式：pre_tool、launch、resume、next、verify、done、stop/before_settle。区分 CAO 状态保护、Work 绑定、用户暂停、运行冲突与 provider 过程控制。
- [x] 2. 在现有 `ImplementationHandoffTests` 添加以下回归；该类 setup 中使用 T1 受控迁移启用新策略，旧策略断言另保留兼容类。

```python
def test_finished_launch_without_child_allows_native_repair(self):
    self.prepare()
    self.assertEqual('allow', self.launch()['decision'])
    self.case.hook('post_tool', toolName='subagent', toolCallId='launch-1',
                   input={'task': self.prompt}, isError=False)
    result = self.case.hook('pre_tool', toolName='write',
        toolCallId='repair', input={'path': 'src/auth.py', 'content': 'fixed'})
    self.assertEqual('allow', result['decision'], result)
    self.assertFalse(self.case.work()['sdd'].get('workflow', {}).get(
        'unverified', {}).get('allowed', False))
```

- [x] 3. 增加主会话直接实施、不同提示词/模型、未读取 step、不同 native status、缺少验证基线时允许普通产品修改和测试的回归；保留越权写 CAO 状态、旧 Work 会话写新任务、明确暂停及活跃冲突拒绝回归。
- [x] 4. 运行 `PYTHONPATH=tests:. .venv/bin/python -m unittest tests.test_implementation_handoff tests.test_host_lifecycle_contract -v`，确认新行为失败，再实施分支调整。
- [x] 5. 新策略 Host 许可只检查编排约束。不要简单 `return allow` 绕过保护；route、SPEC、契约 hash、实施提示词和子代理模型变为只读信息。删除推荐 `--allow-unverified` 才能继续的导航。
- [x] 6. 运行上述回归及 `tests.test_child_query_context`、`tests.test_project_local_review_records`，核对评审完全由 Host/SDD 自主管理。

**完成标准：** demo 的完成实施→测试→评审准备→普通修补链路不再触发 CHILD_REQUIRED/HANDOFF_REQUIRED；本任务暂不独立发布。

## T4：统一最终验收条件与失败导航

**Files:** 修改 `scripts/lifecycle_contract.py`、`scripts/native_completion.py`、`scripts/cao_completion.py`、`scripts/cao_verification.py`、`scripts/conformance.py`、`scripts/completion_policy.py`、`scripts/native_execution.py`、`scripts/cao_workflow_commands.py`；新增 `tests/test_provider_owned_completion.py`，扩展 `tests/test_lifecycle_completion_matrix.py`、`tests/test_lifecycle_repair_boundaries.py`。

**Interfaces:** 扩展现有 `lifecycle_contract.prerequisites(repo, work)` 为最终验收的必要项集合；返回保留 `ready/reason/next`，增加 `obligations/blockers/warnings`。`completion`、`next_action`、verify 前置和 done 共用该结果，不各写一套政策。

- [x] 1. 使用现有真实 CLI fixture 建立三 provider 终态矩阵：原生完成+真实证据可验收；原生未完成、缺必要产物、错误 Work/需求、运行冲突不可验收。不得把 T3 的实施例外作为 fixture 前置。
- [x] 2. 加入“缺 native_implementation/评审身份仍成功”“缺两项必要证据一次返回两项”“旧通过不能隐藏新失败”“报告错误不自动重跑 SDD”场景。测试函数分别命名 `test_missing_child_binding_is_not_completion_obligation`、`test_all_required_missing_evidence_is_reported`、`test_latest_failure_cannot_reuse_old_pass`、`test_report_repair_keeps_native_progress`。
- [x] 3. 运行 `PYTHONPATH=tests:. .venv/bin/python -m unittest tests.test_provider_owned_completion -v`，核对失败原因后修改最终政策。
- [x] 4. 保留原生范围完成、必要产物、真实技术回执、新鲜度与最终输入稳定性；删除实施 prompt、child、review 过程条件。新策略的原生入口记录不要求可执行 shell 回执；它是流程声明，实际测试必须有独立真实执行证据。
- [x] 5. 普通测试不经正式验收前置；正式 `cao verify` 在原生完成与必要证据齐备后运行。`done` 仅重查有效结果，不重复执行命令；发生输入变化或失败则拒绝完成。
- [x] 6. `lifecycle repair` 保留 failed baseline 诊断语义；普通评审修补导航直接指向原生修补，不能建议伪造失败。报告、产品、环境、stale 分别给出具体动作。
- [x] 7. 运行 `PYTHONPATH=tests:. .venv/bin/python -m unittest tests.test_provider_owned_completion tests.test_lifecycle_completion_matrix tests.test_lifecycle_repair_boundaries tests.test_native_lifecycle_contract -v`，执行 M1 场景：同步实施无 child→测试通过→评审发现缺陷→修补→原生完成→verify→done。

**完成标准：** M1 可交付；既能完成正常任务，也能拒绝伪造/缺失/失败/过期证据，不要求 unverified 绕过。

## T5：关键节点记录、来源分级与精简恢复包

**Files:** 新增 `scripts/checkpoint_records.py`、`scripts/json_inputs.py`、`tests/test_continuity_milestones.py`；修改 `scripts/cao_work_commands.py`、`scripts/cao_work_store.py`、`scripts/cao_sessions.py`、`scripts/sdd_review_records.py`、`scripts/continuity_view.py`、`scripts/cao_guidance.py`、`scripts/runtime_commands.py`、`scripts/effect_resolution.py` 及 `protocol/work-item.schema.json`、`protocol/session.schema.json`；扩展 `tests/test_handoffs.py`、`tests/test_continuity_output_projection.py`、`tests/test_project_local_review_records.py`。

**Interfaces:** 继续使用 `queue_event`、checkpoint、handoff 和 review announce/record；事件共同信封为 `{event_id, work_id, generation, occurred_at, source, references}`，source 为 `coordinator-declaration|host-observation|controlled-execution`。Host 未提供的 call/session/run 不补造。恢复包增加 `summary/current_unit/next_native_action/uncertain_calls/read_before_resume`，不增加新的执行权。

- [x] 1. 添加重复事件幂等、同 ID 不同内容冲突、缺 session ID 仍可记录、声明不满足技术验证、记录失败可补录的回归；必须区分业务记录失败与受保护状态损坏。
- [x] 2. 运行 `PYTHONPATH=tests:. .venv/bin/python -m unittest tests.test_handoffs tests.test_project_local_review_records -v` 作为调整前基线，再加入新回归确认失败。
- [x] 3. 扩展现有事件和恢复投影，不新建逐步 SDD 状态机。记录失败明确返回待补录信息；下一 checkpoint 使用相同 event_id 重试，不记录虚假成功、不阻断 provider 工作。
- [x] 4. 主会话评审前后分别 announce/record；结果和缺失情况只进入恢复上下文与摘要。保留 schema、来源和主会话写入约束，不增加 reviewer 校验。
- [x] 5. 对已有 JSON `--input`/`--evidence` 文件参数统一支持 `-` 从 stdin 读取 JSON；只在参数解析层转换传输形式，引用仍按仓库路径和身份验证。增加真实 CLI stdin 测试，覆盖非法 JSON、空输入与仓库外引用。
- [x] 6. 恢复包先回答“做什么、做到哪里、不确定什么、下一步是什么”；长日志分页，保留文件引用，状态输出长度沿用现有预算。
- [x] 7. 运行 `PYTHONPATH=tests:. .venv/bin/python -m unittest tests.test_handoffs tests.test_project_local_review_records tests.test_continuity_output_projection tests.test_agent_output_budget -v`。

**完成标准：** 关键记录可重试、可追溯、来源明确，恢复提示不重新发明审批或子代理要求。

## T6：暂停、切换、恢复及压缩后的任务一致性

**Files:** 新增 `tests/test_provider_owned_switch.py`；修改 `scripts/work_operations.py`、`scripts/recovery_plan.py`、`scripts/session_continuation.py`、`scripts/continuity_view.py`、`scripts/cao_work_commands.py`、`scripts/cao_host_events.py`、`hosts/pi/coding-orchestrator.ts`；扩展 `tests/test_continuity_operations.py`、`tests/test_switch_host_chain.py`、`tests/test_session_continuation.py`、`tests/test_pi_adapter.mjs`。

**Interfaces:** 切换激活、恢复诊断和自动继续可用性消费 T2 冲突事实；暂停意图沿用 T5 事件，独立于进程状态。`resume --check` 与 `handoff --check` 保持严格只读。

- [x] 1. 添加完整序列回归：A 实施→压缩→暂停→登记 B→发现活跃冲突不激活→真实停止→切换 B→A 迟到结果→返回 A。断言原生任务、需求批准、Work 代次及结果归属。
- [x] 2. 增加提问不继续、暂停不继续、缺真实 turn ID 只提醒、一次用户 turn 不无限续跑、active 只读 reviewer 不冒充活跃写进程的回归。
- [x] 3. 运行 `PYTHONPATH=tests:. .venv/bin/python -m unittest tests.test_continuity_operations tests.test_switch_host_chain tests.test_session_continuation -v`，确认新增场景失败。
- [x] 4. 暂停先持久化意图和检查点，不宣称进程结束；激活前统一检查写入冲突。迟到结果按原 Work/代次记录，旧会话不能提交新任务结果。
- [x] 5. 移除自动继续对 `NATIVE_IMPLEMENTATION_CONTINUE` 单一 provider 阶段的依赖；仍要求真实执行意图、当前 Work/turn、无待答问题、无暂停与真实冲突。无法安全推断时只提供恢复提示。
- [x] 6. 保留切换日志的 prepared/applying 恢复与乐观冲突保护；对每个 journal/Work/index 写入点注入失败，复用现有测试的故障注入方式。
- [x] 7. 运行上述 Python 回归和 `npm run check:pi`、`npm run test:pi`。

**完成标准：** 暂停可立即记录、切换不混任务、恢复不重复未知副作用，压缩不会自动重派已完成实施或重新询问有效批准。

## T7：原生证据只读映射与完整缺项诊断

**Files:** 新增 `scripts/native_evidence_mapping.py`、`tests/test_native_evidence_mapping.py`；修改 `scripts/native_reports.py`、`scripts/native_completion.py`、`scripts/lifecycle_contract.py`、`scripts/cao_cli.py`、`docs/cao-module-structure.md`；扩展 `tests/test_provider_owned_completion.py`。

**Interfaces:**

- 新增 `map_source(repo: Path, work: dict, relative: str, *, declaration: dict | None = None) -> dict`，只读返回 `{provider, work_id, requirement_sha256, source, declared_outcome, identity, coverage, diagnostics}`；source 为 `{path, sha256}`。
- `declared_outcome` 允许 `passed|failed|unknown`；identity 为已识别身份或明确缺项。返回值不包含伪造执行回执。
- 扩展现有 `lifecycle bind --report PATH`，新增可选 `--mapping FILE`，读取显式产物映射；映射只解释原生字段，不能覆盖来源字节、运行结果或身份矛盾。

- [x] 1. 三 provider 各建立原格式样例；记录文件字节后映射，断言字节不变。未知格式返回 unknown，身份冲突、仓库外路径、symlink 逃逸、损坏引用不能通过。
- [x] 2. 加入负例：写着“全部通过”的说明文档只有声明等级，不能作为真实测试回执。存在真实回执时仍核对 Work、需求、输入和最新运行结果。

```python
def test_unknown_prose_stays_unknown_and_unchanged(self):
    from scripts.native_evidence_mapping import map_source
    before = (self.repo / self.source).read_bytes()
    mapped = map_source(self.repo, self.work, self.source)
    self.assertEqual('unknown', mapped['declared_outcome'])
    self.assertEqual(before, (self.repo / self.source).read_bytes())
```

本测试在新测试类 setup 中创建临时仓库、`self.work`、provider 所属 `self.source`，内容固定为“Work continues; no terminal result declared.”，不能含可解析的成功终态。

- [x] 3. 运行 `PYTHONPATH=tests:. .venv/bin/python -m unittest tests.test_native_evidence_mapping -v`，确认缺少映射行为后实现 adapter 归一化；复用现有 native_reports 的解析与路径校验。
- [x] 4. 更新 bind 和最终缺项聚合：必要项与 informational 分开；统一列出缺来源、身份冲突、未完成、unknown 和 stale。不要求用户重写原生报告为 CAO checks/gates JSON。
- [x] 5. 运行映射、T4 completion 与 `tests.test_native_lifecycle_contract` 回归。

**完成标准：** 原生报告不改写，provider 完成事实可校验；声明不升级为执行证明，未知格式有明确补充映射入口。

## T8：固定派生报告输出与证据域，消除快照循环

**Files:** 新增 `scripts/derived_evidence.py`；修改 `scripts/native_report_draft.py`、`scripts/native_execution.py`、`scripts/acceptance_inputs.py`、`scripts/evidence_domains.py`、`scripts/lifecycle_contract.py`、`scripts/cao_guidance.py`；新增 `tests/test_native_report_outputs.py`，扩展 `tests/test_snapshot_integrity.py`、`tests/test_snapshot_scope.py`。

**Interfaces:** 新策略的 CAO 派生清单固定写入 `.orchestrator/evidence/WORK_ID/GENERATION/EVENT_ID.json`，由受控命令生成不可变版本；不接受用户选择任意现有文件后将其排除出技术快照。原生报告保留引用。旧 prepare/draft/bind CLI 保持兼容，导航一次给完整操作及必要项。

- [x] 1. 添加真实执行后生成/补充 CAO 报告不改变 code_snapshot、技术结果仍 fresh 的回归；编辑源码、测试、配置、验证脚本时必须 stale。
- [x] 2. 加入 provider 输出目录内业务代码和 YAML 运行配置修改的负例，禁止整目录排除；现有文件不能通过注册 report 路径被隐藏。
- [x] 3. 运行 `PYTHONPATH=tests:. .venv/bin/python -m unittest tests.test_native_report_outputs tests.test_snapshot_integrity tests.test_snapshot_scope -v`，核对新增失败。
- [x] 4. 统一报告身份和写入范围；保留来源 hash、执行 ID、输入指纹。报告修订创建新事件版本，不能覆盖历史判断；旧草稿只能显式编辑后重新绑定，不静默追加/覆盖。
- [x] 5. 对兼容输出预先注册准确文件；封装现有 prepare→execute→draft→fill→bind 导航，使生成报告不改变产品快照。禁止改 code_snapshot 字符串来适配结果。
- [x] 6. 运行上述回归、`tests.test_native_lifecycle_contract`、`tests.test_acceptance_integrity` 与 `tests.test_provider_owned_completion`，重放“多项证据缺失→补齐报告→bind→done”，断言无 WRONG_SNAPSHOT 循环。

**完成标准：** 代码与报告变更正确分域；真实代码修改仍使结果过期，生成报告无需重复执行已有效的测试。

## T9：迁移、文档、打包与全项目验证

执行记录：以下勾选表示已实施/已执行，不代表所有检查通过；全仓失败、基线对照及最终结果单独记录在 M3 交付文档。

**Files:** 修改 `SKILL.md`、`README.md`、`templates/AGENTS.md`、`templates/CLAUDE.md`、`references/task-continuity.md`、`references/native-lifecycle.md`、`references/execution.md`、`references/native-route-contract.md`、`references/sdd-review-records.md`、`references/provider-bmad.md`、`references/provider-openspec.md`、`references/provider-speckit.md`、`docs/cao-module-structure.md`；按实际新文件核对 `release-manifest.txt`、`pyproject.toml`、`package.json`。

**Interfaces:** 文档统一为 Work 开始→原生自主执行与关键留证→原生完成→conformance→verify→done；迁移使用 T1 CLI。保持短主技能入口与项目相对调用，不将实现细节注入业务用户流程。

- [x] 1. 搜索所有活跃导航和说明中的 CHILD_REQUIRED/HANDOFF_REQUIRED、literal prompt、强制 child、allow-unverified 解锁、评审票据与失败基线解锁文字；逐项归类历史说明或当前规则，不能全局替换破坏历史记录。
- [x] 2. 更新新 Work 教程、历史 active/suspended 升级和回滚流程；completed 保留原策略及历史异常。加入只读预检、真实冲突解除与迁移失败恢复示例。
- [x] 3. T1 迁移完整场景验证：旧 active、新 active、suspended、completed、未决运行、已有验证失败、历史 unverified。断言不抹除错误、例外和来源；升级不自动标记 passed。
- [x] 4. 执行下列命令，保存退出码及完整日志到 `/private/tmp/cao-continuity-final-validation/`。全量测试失败时区分已有失败和新增失败；修复本次相关失败，不删测、跳过或降低真实技术门槛。

```bash
PATH="$PWD/.venv/bin:$PATH" make check
PATH="$PWD/.venv/bin:$PATH" TMPDIR=/private/tmp make test
npm run check:pi
PATH="$PWD/.venv/bin:$PATH" TMPDIR=/private/tmp CAO_TEST_PYTHON="$PWD/.venv/bin/python" npm run test:pi
.venv/bin/python tools/release/build_release.py --check
git diff --check
```

- [x] 5. 验证发行包安装后可从开发仓库外启动，新模块/schema 均包含；复用 `tests/installed_package_smoke.py` 与现有发行构建工具，不仅检查源码 checkout。

**完成标准：** 代码、教程、schema、发行内容表达同一行为；有明确实际验证记录，未通过的检查不能写成通过。

## T10：隔离 demo 验收、项目本地同步与交付记录

**Files:** 按需修改 `scripts/project_installation.py`、`tests/test_project_local_review_records.py`；新增 `docs/2026-11-10-cao-continuity-final-validation-results.md`。实际 demo 的修改仅限项目内 CAO 技能副本、受管理说明及必要 Host 安装配置。

**Interfaces:** 使用已存在的 `project-install --repo PATH --apply --host pi`，不直接复制整个开发目录。实际调用前从 `--help` 核对参数；新策略迁移使用 T1 的显式预检与事务入口。

- [x] 1. 创建 `/private/tmp/cao-continuity-final-validation/demo/` 隔离副本；保留非 Git 条件、原生项目布局，使用脱敏运行数据。正式 demo 的会话和 completed Work 仅作只读参照。
- [x] 2. 使用全新测试 Work，按真实工具事件重放：同步实施无 child→主会话测试→评审 announce→Host 自主评审→record→测试全绿后修补→原生收尾→证据校验→项目验证→done。断言没有新增 unverified，不要求 reviewer CAO 扩展。
- [x] 3. 再重放暂停/恢复、异步仍写时切换、确认结束后 A→B→A、多次压缩、迟到结果、报告补录、代码修改后验证失效场景。不可把模拟事件重放声称为真实模型子代理端到端测试；Pi 无法实测的能力明确列为限制。
- [x] 4. 核对隔离副本内 `cao` 入口、Pi package、受管理说明全部引用该副本 `.agents/skills/coding-agent-orchestrator`，不引用开发仓库。运行真实业务验证，报告实际测试数量和退出码。
- [x] 5. 预览正式 demo 安装差异、备份更新前技能清单和受管理配置；隔离验证成功后按项目安装器同步。demo 在可写根以外，写入命令使用工具要求的权限申请；不通过其他工具绕过该限制。
- [x] 6. 核对正式 demo 安装清单、项目相对入口、Pi 配置与两条 completed Work 历史。旧注册 Work 的 unverified 原文和完成结论不改写。若存在 active Work，先预检再显式迁移，不能借同步技能静默改业务状态。
- [x] 7. 在结果文档记录实现任务状态、真实测试结果、版本/清单指纹、迁移/同步范围、备份位置及需要重载 Pi 的情况；最终答复区分已实现、已测试与受环境限制未验证。

**完成标准：** 正式 demo 使用其本地技能副本；历史事实保留；新任务真实链路可完成，任务连续性与最终技术验收同时有效。

## 方案覆盖自检与任务收尾

| 方案要求 | 覆盖任务 |
| --- | --- |
| 策略版本、历史保留、事务迁移/回滚 | T1、T9、T10 |
| 解除子代理/提示词/原生阶段门禁 | T2、T3、T4 |
| 保留真实运行冲突与 CAO 状态保护 | T2、T3、T6 |
| 主会话评审前后记录且无评审门禁 | T4、T5 |
| 长任务、暂停、恢复、压缩与切换 | T5、T6 |
| SDD 完成后证据校验、项目整体验证 | T4、T7、T8 |
| 原生报告不改写、unknown 不伪装通过 | T7 |
| 报告与代码快照分域 | T8 |
| 项目本地技能、非 Git、demo 历史保护 | T9、T10 |

每项交付记录都应列出真实工具结果与未解决问题；计划勾选完成不能代替执行证据。实施默认使用 executing-plans 顺序推进，不额外要求用户选择代理执行方式。
