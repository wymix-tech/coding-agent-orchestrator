# M1 实施与验证记录

范围：[实施计划 T1–T4](superpowers/plans/2026-11-10-cao-continuity-and-final-validation.md)。M2、M3 尚未实施；本轮没有同步或迁移正式 demo，也没有提交 Git。

## 实施结果

- **T1 策略与迁移**：新增 `orchestration_policy.py`。新 Work 默认 `provider-owned-v1`；缺省字段的历史 Work 保持 legacy。显式 `orchestration preflight/migrate/rollback` 使用备份日志与状态 guard，预检只读，迁移/回滚中断可恢复，后续进度冲突时拒绝覆盖。保留历史 SDD 数据、失败与 unverified 原文，不更改证据 lifecycle_contract。
- **T2 运行冲突**：新增 `runtime_conflicts.py`。同步返回不因缺少 child ID 留锁；异步、真实未完成写入与未知结果保留。按路径重叠判断冲突，只读检查始终可用。跨 Host 的 session/call 身份不混用，子会话只能排除 Host 明确关联的自身同步调用。
- **T3 执行边界**：新策略移除实施提示词、模型、子代理、step 读取、原生阶段和准备期验证基线的写入许可条件。产品、原生文档与委派统一保留 Work 暂停、需求范围变更和真实运行冲突检查。review 的代理与执行形式仍由 Host/SDD 管理。
- **T4 最终验收**：聚合必要来源、原生完成、稳定输入与项目验收缺项，不再要求实施交接证明或原生执行的伪 shell 记录。主会话可以直接记录 workflow complete。最终技术结果仍需真实执行回执；引用真实当前回执的派生报告可通过，只有文字成功声明不能通过。

## 运行事实与恢复细节

`runtime.host_observation=off` 关闭可选诊断，不能关闭新策略的最小写入事实。最小事实保存在编排日志，调用归属保存在独立 bindings；诊断配额耗尽不会把已允许的操作改成拒绝，也不会生成未执行写入的永久锁。必需的编排记录失败时拒绝启动该写入，原生执行捕获在此决定之后运行。

缺少 Host tool-call ID 时保留实际 observation event ID，`tool_call_id` 仍为空。检查真实文件与进程后可使用：

```bash
cao runtime settle-effect --work WORK --host pi --session SESSION \
  --observation-event OBSERVATION_EVENT_ID \
  --resolution observed-stopped --evidence inspection.json --reason "实际检查依据"
```

inspection JSON 包含匹配的 host、session_id、observation_event_id、resolution，以及非空 observations 字符串。它是检查声明，不是执行成功或进程终止回执。原有 `--call` 和 settle-launch 入口保持兼容。

## 验证证据

日志位于 `/private/tmp/cao-continuity-final-validation/`。以下按测试批次列出，不相加当作不重复测试总数。

| 验证批次 | 结果 | 日志 |
| --- | --- | --- |
| 新策略与运行冲突，包含迁移恢复、缺 ID、异步状态、配额与跨 Host 身份 | 23 项通过 | `m1-policy-runtime-verified.log` |
| 运行冲突、执行边界与最终验收 | 32 项通过 | `m1-admission-final.log` |
| 策略、执行、运行恢复及历史原生验收 | 53 项通过 | `m1-final-regression.log` |
| 早期实施交接、Host、子会话、本地安装与评审记录兼容回归 | 81 项通过 | `t1-t3-regression.log` |
| 任务连续性与完成矩阵最终回归 | 47 项通过 | `m1-continuity-verified.log` |
| Pi 适配器最终回归 | 46 项通过 | `m1-pi-verified.log` |
| Python 编译、TypeScript 检查 | 通过 | `m1-compile-verified.log`、`m1-ts-verified.log` |
| 发行清单 | 234 个文件有效 | `m1-release-verified.log` |
| 更广完整性回归 | 71 项中 68 通过、3 个既有失败 | `m1-integrity-regression.log` |

`git diff --check` 通过；未运行本轮全仓 `make test`，不将定向回归结果视为全仓结果。

三 provider 的 standard CLI 测试分别执行：新策略 Work → 原生完成声明/产物 → 真实配置测试执行 → 回执引用草稿 → 绑定 → conformance → verify → done。测试不使用 native_implementation 或 unverified 绕过。OpenSpec/light 另有成功链路和失败/过期/篡改负例。

这些测试使用本地构造的 provider 原生产物及真正执行的 unittest，不代表运行了上游 SDD 的完整模型工作流。Pi 验证是扩展与 Host 协议测试，未对真实 pi-subagents 插件进程做模型端到端测试。

## 已有失败的核对

以下 3 项在实施前代码副本也同样失败：

1. `test_lifecycle_integrity.Integrity.test_native_review_dependencies_are_distinct_from_baseline_transport`。
2. `test_lifecycle_repair_boundaries.EvidenceRelocation.test_legacy_template_route_migrates_only_complete_identical_contracts`。
3. `test_lifecycle_repair_boundaries.EvidenceRelocation.test_same_rule_with_changed_downstream_review_is_not_equivalent`。

基线副本通过本轮开始前保存的 `before.patch`、未跟踪文件清单和原有实现重建，放在 `/private/tmp/cao-continuity-final-validation/baseline/`；复现日志为 `pre-m1-existing-failures.log`。这些测试仍然保留，未通过删测或跳过处理。本轮不声称全仓测试全绿。

共享历史协议夹具在配置中显式使用 legacy；新策略测试通过真实新建或受控迁移启用新政策，避免同一 fixture 混合两种协议。

## 复核与后续边界

只读代码复核提出的异步兄弟任务遗漏、原生写入/委派绕过、Host 命名空间、缺调用 ID、诊断关闭、配额、部分观测身份重复等问题，均补充了失败回归并修复。

后续仍按计划推进 M2 的检查点/恢复体验及原生证据映射、报告输出分域，以及 M3 的整体迁移说明、隔离 demo 和正式项目技能同步。M1 没有通过手工修改 code_snapshot 或重写历史证据处理问题。
