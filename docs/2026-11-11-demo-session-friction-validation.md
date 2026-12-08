# 2026-11-11 demo 会话摩擦修复与验证

依据 `docs/2026-11-11-demo-login-session-analysis.md` 和用户批准的 A–D 方案实施。保留当前工作区已有 M1–M3 改动，没有提交或重置。运行日志位于 `/private/tmp/cao-nov11/`。

## 实现

1. `cao_tool_policy.py` 不再把未知可执行程序的参数当作写入目标；引用的 `--command` 和验证 wrapper 路径保持参数身份。重定向、已知写入命令及后续 shell 段继续独立检查。未知执行仍按潜在 writer 处理。
2. `runtime_host.py`、`host_effects.py`、`runtime_conflicts.py` 增加兼容旧记录的 `write_scope`：项目内路径、项目外路径的匿名组件身份、未知范围。不同临时文件可并发，相同目标、父子路径和符号链接别名仍冲突；无法确定的调用仍保守阻止冲突操作。跨 Work 与晚到结果绑定沿用原合同。
3. `native_progress.py` 对 active/suspended 的 provider-owned Work 保留任务初始文字、当前文字、前后文件摘要及增删观察。同步允许修订；文件改名仍保留原范围。旧策略和 completed 历史不迁移。当前解析器没有可用的结构化 provider ID，继续沿用已有 source ID，通过明确映射登记对应关系，不推断语义等价。
4. `acceptance_trace.py` 保留观察过的范围；`native_reports.py` 在最终 sdd_acceptance 校验检查已移除 source ID 是否映射到实际原生 criterion，再沿用该 criterion 的真实通过证据要求。未同步修订也重新观察。`criteria[].covers` 可把早期条目身份对应到修正后的验收项，无须恢复错误文字。这不是实质缩减范围的用户授权。
5. `cao_work_commands.py` 对明确指定的 completed Work 返回 `already_completed`、原时间和原结果，不再次评估、执行原生转换或写入关闭事件。关闭竞争发生后重新读取终态。`continuity_view.py` 优先显示历史终态，覆盖陈旧的 done 导航；不把后续文件变化视为重新认证。
6. `native_execution.py` 对未认可命令返回 `next_commands`，每条使用已认可命令、原 Work 与输出请求。指引优先复用当前回执或既有 wrapper。真实技术报告留在构建目录；本轮没有新增 XML 解析器或放宽来源/新鲜度检查。
7. 更新最终证据、评审和恢复指引：主会话评审前预告、之后记录，推荐 stdin；Host 参数按 Host 协议使用；原生流程保留前像，无前像明确做现状审查；复用已确认决策。这些均未增加执行或评审门禁。

## 验证

新增四个回归文件：`test_shell_scope_regressions.py`、`test_native_task_revisions.py`、`test_done_idempotency.py`、`test_evidence_entry_navigation.py`。覆盖会话原始 JDK/PATH 命令、持久化临时写入范围、真实冲突、修订和文件改名、未同步删除、最终映射与证据、重复关闭及状态字节不变。先观察缺失行为失败，再实施通过。

各批次包含重叠测试，不相加作为唯一测试数量：

| 批次 | 结果 | 日志 |
| --- | --- | --- |
| shell、原生修订、done、runtime 冲突 | 38 通过 | regressions-final.log |
| 证据导航、托管报告、映射、执行/切换/最终完成、会话继续 | 49 通过 | integration.log |
| 原生证据、旧行为兼容、项目安装与评审记录 | 75 通过 | compatibility-final.log |
| 原生修订、路由、原生遗漏与本地 HTTP smoke | 51 通过 | native-scope.log |
| Pi adapter | 46 通过、0 跳过 | pi-test-corrected.log |
| TypeScript、Python 编译、239 文件发布清单 | 通过 | pi-check.log、compile.log、release.log |

只读交叉评审检查本轮实现和 39 项针对性回归，未发现具体新增缺陷。

验证过程中保留的失败与边界：

- Pi 首次运行命中系统 Python 3.9，与项目要求不符；设置项目环境 PATH 后 46 项通过。
- 原生 HTTP 测试首次因沙箱禁止 socket.bind 失败；批准在沙箱外重跑后整批 51 项通过。
- compatibility 首次与修订开发并行执行，捕获新增文件改名回归失败；修复后整批 75 项通过。
- 额外 runtime/Host/恢复测试批次 60 项中，一条 `VerifyIntegrity.test_r7_crash_can_be_superseded_without_faking_success` 在杀死父进程后等待管道退出超时，测试和清理各产生一个 error。单独重跑仍失败；在 M3 保存的旧基线 `/private/tmp/cao-m3/baseline` 也复现同一超时，见 crash-retest.log、crash-baseline.log。这条遗留失败未在本轮修复，不能宣称全部相关测试或仓库全量通过。
- 没有重跑约 1500 项完整仓库测试，也没有执行真实模型端到端会话或重新认证 demo 的业务功能。

## demo 同步

通过 `project-install --repo /Users/wymix/Projects/demo --apply` 更新项目内 `.agents/skills/coding-agent-orchestrator`，239 个托管文件与开发源码及安装清单逐项 SHA-256 一致；无冲突、无移除项。旧非托管文件沿用安装器保留行为。

备份：`/Users/wymix/Projects/demo/.orchestrator/backups/project-installation/d6c3e70ef403418c8419346c7e24e6da`。

源代码、原生产物、Work、生命周期、需求和 pom 共 107 个受保护文件同步前后字节一致，包含今天已完成的登录 Work。没有重新打开历史任务或修改验收结果。本地 launcher `--help` 成功。清单和校验分别位于 install-applied.json、install-verified.json、protected-before.json。

Pi 需重新加载一次以使用新副本；本轮未声称已经观察到用户实际 reload。
