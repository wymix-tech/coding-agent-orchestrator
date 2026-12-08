# Pi 会话连续性修复实施与验证记录

对应方案：`docs/superpowers/specs/2026-11-05-pi-session-continuity-design.md`。
基准版本：`ff05f42`。改动保留在当前工作区，未提交、推送或更新 demo 的安装副本。

## 已实施

| 批次 | 结果 |
| --- | --- |
| A | route propose 成功和 unchanged 返回当前 next_action/guidance；导航含来源、Work 和 route 身份以及阶段有效条件 |
| B | Pi 在 session_compact 后恢复当前 Work；保留原始输入来源，隔离子评审上下文；expanded/context-only 提示不参与来源记录或批准 |
| C | start --request-source 与 request bind 记录来源和关联历史；安装恢复候选与普通 Work 来源分开；Work 附着保留真实用户回合 |
| D | 原生 SPEC 自足指引；必读 context 校验路径和可读性，正文引用仅告警；支持带注释及带引号的 YAML 路径；JSON 错误带行列 |
| E | 默认 list 为轻量投影，保留总数、截断数、active Work 和检查命令；--full-json 保留完整数据；agent 模式收敛 start/bootstrap |
| F | request intent 显式声明本轮范围；仅初始实施阶段可申请一次纠偏；新输入、问题回答使旧意图失效，自动重试/压缩不重置额度 |

原生评审、批准、测试、验证与 done 的权限仍由现有领域规则控制。
续跑声明是代理对真实观察输入的解释，不能充当任何批准证据。
当前实现只对 Pi 的真实 input 回合启用有界纠偏；无可靠回合身份时只提醒。
跨会话恢复保留 Work 中已绑定的原始请求；新回合必须依据当前会话实际输入声明意图，不继承上一会话的续跑授权。

## 审查修复

审查发现并修复了：

- before_agent_start 的展开内容、extension 输入被误记为用户原话。
- existing Work 重新绑定请求时没有保留历史、可能使用旧需求哈希。
- YAML 路径注释被误识别成路径；带引号的 `#` 和逗号必须保留。
- context-only 提示仍可进入批准观察分支。
- Work 附着丢失用户回合；问答完成后未清除等待状态。
- 新增 request bind/intent 未被识别为可信 CAO 控制命令；补齐入口识别及回归，仍要求真实 CAO 启动入口。

相关回归先观察失败再修复；复核未留下高、中优先级问题。

## 验证环境

使用仓库 `.venv` 的 Python 3.11。系统 `python3` 为 3.9，不满足项目要求。
macOS 使用 `TMPDIR=/private/tmp`，避免默认临时路径的符号链接影响既有路径边界夹具。
真实 Maven 测试使用已安装的 JDK 17；机器默认 Maven 使用 JDK 27，与夹具指定版本不一致。

最终定向回归、Pi 测试、编译与发布检查的结果见本记录末尾。

完整 Python 首轮执行 1569 项，4 项跳过，出现 4 个 failure 和 8 个 error：

- 8 个 error 均为沙箱禁止本地端口；Dashboard 与 smoke 相关测试已在沙箱外重跑通过。
- schema 清单与技能文档预算检查在后续改动及定向测试中修复；补充了长文档目录。
- Maven 缓存权限在沙箱外重跑解决；显式使用 JDK 17 后 Maven/JUnit 实测通过。
- 剩余进程取消回归 `test_project_owned_provider_command_can_be_cancelled` 报
  `VERIFICATION_PROCESS_CLEANUP_FAILED: [Errno 1] Operation not permitted`，返回 125 而非 130。
  在独立临时目录导出的原始 HEAD（含原始 tests）上、沙箱外运行同一测试，复现相同失败。
  本次未修改 verification_runner/provider_execution，也未将此项标记为通过。

这次完整运行期间仍在修复审查项，因此不将该首轮结果表述为最终代码的全量通过；
后续对所有受影响模块及宿主进行定向复验。未声称完成真实模型的端到端业务开发回放。

## 可复现命令

```bash
TMPDIR=/private/tmp PYTHONPATH="$PWD/tests:$PWD" .venv/bin/python -m unittest \
  tests.test_native_route_sync tests.test_native_artifact_context \
  tests.test_native_implementation_navigation tests.test_pi_route_guidance \
  tests.test_request_binding tests.test_session_continuation \
  tests.test_host_lifecycle_contract tests.test_demo2_usage_flow \
  tests.test_provider_restart tests.test_continuity_output_projection \
  tests.test_agent_output_budget tests.test_review_upgrade_output \
  tests.test_host_output tests.test_skill_guidance tests.test_route_inputs \
  tests.test_intake_route_recovery -v
TMPDIR=/private/tmp CAO_TEST_PYTHON="$PWD/.venv/bin/python" npm run test:pi
TMPDIR=/private/tmp PYTHONPATH="$PWD/tests:$PWD" .venv/bin/python -m unittest \
  tests.test_cao_module_boundaries tests.test_lifecycle_repair_boundaries \
  tests.test_pi_bootstrap_repairs tests.test_pi_session_repairs \
  tests.test_pi_log_contract tests.test_review_convergence tests.test_verification_setup -v
PATH="$PWD/.venv/bin:$PATH" make check
npm run check:pi
.venv/bin/python tools/release/build_release.py --check
git diff --check
```

原有进程取消失败的重现命令（需允许本地进程管理）：

```bash
TMPDIR=/private/tmp .venv/bin/python -m unittest \
  tests.test_orchestration_recovery_closure.RecoveryClosure.test_project_owned_provider_command_can_be_cancelled -v
```

## 最终验证结果

- 会话连续性、来源、导航、输出与宿主生命周期定向回归：154 项通过。
- 控制命令、模块边界与相关策略回归：80 项通过。
- Pi 适配器：42 项通过，无失败或跳过。
- Python 编译、TypeScript 类型检查通过。
- 发布清单检查通过（221 个文件）；`git diff --check` 通过。
- 全量测试限制：上述进程取消用例在当前环境和原始 HEAD 均失败；不声明全量通过。

代码保留在当前分支工作区；未提交、推送或更新 demo 安装副本。
