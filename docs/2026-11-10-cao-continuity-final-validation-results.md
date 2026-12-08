# M3 升级、隔离验收与 demo 交付记录

依据：[T9–T10 实施计划](superpowers/plans/2026-11-10-cao-continuity-and-final-validation.md)。前置结果见 [M1](2026-11-10-cao-m1-validation.md)、[M2](2026-11-10-cao-m2-validation.md) 和 [评审修复](2026-11-10-cao-m1-m2-review-fixes.md)。

本轮已实施文档升级、入口恢复、策略迁移验证、发行包安装验证和正式 demo 同步。全仓验证发现未清理的既有失败；以下分别记录通过项与未通过项，不将安装成功视为全仓测试通过。未提交 Git、未发布版本。

## 文档与入口

- 新增运行时指南 `references/orchestration-policy.md`，说明新 Work、历史 active/suspended 的显式预检、迁移、失败恢复和受保护回滚；completed 保留原策略和异常记录。策略迁移与 lifecycle contract 迁移分开。
- README、主技能、Host 模板、执行/恢复/连续性/原生生命周期及三个 provider 指南统一说明：SDD/Host 自主执行，CAO 记录关键节点，原生完成后校验证据、执行项目验证。删除活跃指南中的旧评审票据入口和 unverified 解锁建议；历史协议说明保留。
- 新增空项目 bootstrap 和嵌套调用的失败回归，修复 bootstrap 未安装本地运行时以及继承 `CAO_FORWARDED_ROOT` 时误拒绝新调用的问题。路由仍以实际项目本地副本为终点；不回退使用开发仓库执行项目逻辑。另恢复 checkpoint 的历史 `payload` 读取合同，同时保留新增事件身份与重试语义。
- 策略回归补充 suspended Work 的失败验证、历史 unverified 与未决运行保留，迁移不将它们标记通过。

主技能小于 10,000 字节；受管理模板各 37 行。发行包包含新模块、schema 和升级指南，当前受管集合为 239 个文件。

## 已通过的验证

日志统一保存在 `/private/tmp/cao-m3/`，Pi 检查日志为 `/private/tmp/cao-m3-ts.log` 和 `/private/tmp/cao-m3-pi.log`。不同测试批次存在交集，不能相加作为不重复测试总数。

| 验证 | 实际结果 | 证据 |
| --- | --- | --- |
| 入口、文档、模板、安装、发行内容和迁移定向回归 | 73 项执行，72 通过、1 跳过 | `m3-final-focused.log` |
| checkpoint 历史字段兼容、幂等与切换 | 20 项通过 | `checkpoint-history-fix.log` |
| 迁移、指导文档与验证期间嵌套 CAO 调用 | 41 项通过 | `migration-guidance.log` |
| Pi TypeScript / 适配器 | 类型检查通过；46 项通过、0 跳过 | `cao-m3-ts.log`、`cao-m3-pi.log` |
| 独立 Python 环境安装发行包，开发仓库之外运行 | 三个 Host 的 OpenSpec 本地夹具均完成 bind/conformance/verify/done | `package-install-final.log`、`installed-smoke-final.log` |
| 隔离 demo Java 业务测试 | JDK 17，10 项通过，0 失败/错误/跳过 | `demo-business-jdk17.log` |
| 隔离 demo 新 Work 主链路 | 27 次 CLI 调用；含一次首次缓存权限失败，恢复后完成，旧证据失效按预期返回 2 | `demo-replay.json`、`demo-replay-resume.log` |
| 异步冲突、迟到结果及恢复 | 7 次 CLI 调用，预期冲突拒绝，检查登记后恢复 | `continuity-replay.json` |
| 发行归档与正式安装一致性 | 239 个文件逐字节 SHA 匹配 | `archive-parity.json` |
| Python 编译、发行清单、差异空白检查 | 通过 | 收尾检查命令与下述结果 |

安装冒烟测试改用已配置的真实测试命令，通过 `lifecycle execute` 记录回执；不再把独立 subprocess 的输出文字当成已观测执行证明。临时独立环境安装了实际发行 wheel，依赖使用本机已有 PyYAML；未下载新的依赖。

## 隔离场景范围

隔离副本为 `/private/tmp/cao-m3/demo/`，保留非 Git 项目布局及原生 BMAD 安装；排除构建输出、备份和嵌套 worktrees。重放使用专用 `m3-*` 测试会话与新 Work，不修改正式业务数据。

主链路执行：新 Work → light 原生 SPEC → checkpoint → 两次压缩事件 → 暂停 → A→B→A → 新执行意图恢复 → 同步工具返回且无 child → 实际 Java 测试 → 主会话 announce/record changes_requested → 隔离源码注释修补 → 旧回执绑定被拒绝 → 重新真实执行 → 托管草稿/不可变判断修订 → bind → conformance → verify → done。负面评审结果没有新增执行或完成门禁；新 Work 未使用 unverified。

另一链路通过已安装本地模块记录异步运行事实，检查未结束时禁止切换、结束后可切换、迟到未知结果保留原 Work 归属并阻止另一 Work 写入；检查说明明确记录“仅模拟事件，未启动外部进程”，登记停止后才恢复。

上述 Host/评审/异步事件为测试构造；真实执行的是现有 Java 业务测试与 CAO CLI，不代表真实 Pi 子代理或上游 BMAD 模型工作流端到端运行。Pi 必须在更新后重载，当前会话不宣称已经加载新扩展。

## 正式 demo 同步

- 项目：`/Users/wymix/Projects/demo`。
- 使用 `project-install --repo ... --apply --host pi` 安装器，在工具获准越过可写根后执行；预览 0 冲突，保留 501 个已有非受管文件。
- 受管运行时：239 个文件，清单摘要 `78200e549a55f31206992da5003c2fbec5fecd81fad0fb06445b55c917e6ad78`。
- 旧技能备份：`/Users/wymix/Projects/demo/.orchestrator/backups/project-installation/30e7f00375604282a755404a4b1345a3`。最后一处 checkpoint 兼容修复的更新前副本另存 `/Users/wymix/Projects/demo/.orchestrator/backups/project-installation/3f12708197eb4e39b9cdfe1030ace245`。原安装清单、Pi 配置、受管理说明与保护哈希另存 `/private/tmp/cao-m3/formal-before/`。
- Pi package 保持 `../.agents/skills/coding-agent-orchestrator`；受管理说明调用 `sh .agents/skills/coding-agent-orchestrator/cao`，未引用开发仓库。Host 安装和说明更新均退出 0，项目本地 launcher 的实际 help 调用成功。
- 逐文件确认业务源码 31 个文件、原生产物 55 个文件、两条 Work、3 个 lifecycle 文件及 `pom.xml` 的原字节哈希均未改变。正式项目没有 active Work，因此没有执行任何策略迁移。
- 原两条 completed legacy Work 保留原完成结论；注册 Work 的历史 unverified 原文保留。未知非受管文件按安装器合同保留，未删除旧项目自有内容。

## 全仓验证与遗留项

首次执行 `PATH="$PWD/.venv/bin:$PATH" TMPDIR=/private/tmp make test`：1538 项，109 个失败、25 个错误、4 个跳过，日志 `full-test.log`。该次运行受本地端口权限与默认 JDK 27 影响；部分失败来自仍断言已退役评审控制器或开发仓库入口的旧测试，不能以定向通过覆盖这些结果。

已用 JDK 17 和所需本地权限复跑首次失败的 107 个不同测试 ID，并在 M3 前代码副本上运行同一批次。基线由 HEAD、`before.patch` 和实施前未跟踪文件集合重建；本轮未跟踪入口文件的改动单独逆向还原。基线记录为 `baseline-failures.log`、`baseline-result.json`，当前失败复跑为 `retest-failures.log`。中间文档修改引入的模板/指南断言失败已修复，最终 73 项定向回归覆盖这些检查。

最终全仓复跑按原 discovery 测试 ID 分成四组独立进程，保留全部发现的测试与重复导入实例；原始输出在 `full-final-0.log` 至 `full-final-3.log`，总表为 `full-final-result.json`。实际复跑 1541 项：89 个失败、17 个错误、4 个跳过。涉及 86 个不同失败测试 ID，均在 M3 前基线中复现，没有新增失败测试 ID。汇总见 `final-summary.json`；失败/错误数包含重复导入和 subtest，不等于不同失败测试数量。

该轮捕获的 checkpoint 历史 `payload` 兼容问题已随后修复，20 项针对历史读取、幂等、暂停与切换的回归通过，并同步到正式 demo。未为这一兼容字段补充再次启动全仓复跑，因此上述 1541 项结果仍包含这个已修复失败，不把它改写成新一轮全仓通过结论。

剩余问题需继续逐项核对，包括退役 review begin/attach/classify 控制器断言、开发仓库入口/Host 安装假设、旧 scope_review 门禁、历史 lifecycle 依赖比较及运行恢复夹具。不是所有失败都已证明仅为测试过时；它们保持未解决状态，未删测、跳过或放宽技术验证来制造通过。全仓绿色验收与正式版本发布条件仍未满足。

运行日志包含本地完整诊断，保留在临时目录，不复制到发行内容。初次隔离 Maven 因错误工作目录、缓存权限和 JDK 版本失败的记录均已保留；使用项目要求的 JDK 17 后重跑通过，没有修改业务测试来规避检查。
