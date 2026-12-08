# C/D 原生契约与有界上下文：实施及验证记录

日期：2026-11-06。

- 设计：`docs/superpowers/specs/2026-11-06-native-contract-design.md`
- 计划：`docs/superpowers/plans/2026-11-06-native-contract.md`
- 前批 A/B：`docs/2026-11-06-implementation-recovery-validation.md`（保留历史记录）。
- 当前分支：`chore/uv-script-execution`；按用户选择在已有未提交工作区增量实施，无子代理。

## 已交付

### C：原生契约

1. required context 接受精确 `{project-root}/` 前缀、scalar/inline list/indented list；未知占位符、前缀逃逸和外部 symlink 仍拒绝。保留原声明并增加解析路径诊断，不改写 Spec。
2. 正文文档引用从 Spec 目录解析，兼容既有仓库相对声明；显式 `../` 不回退到仓库根下另一个同名文件。普通正文引用仍是 warning，不升级为强制 context。
3. 问卷输入按 host/session/tool-call 隔离；选项描述仅关联确切问题和真实选中项。相同 label、冲突的问题选择器保留真实回答但不附加歧义描述；失败回答不成为授权。证据保留 question index/tool-call 等选择元数据。
4. 架构列表提供含精确 rule ID 的 question option。`setup_navigation.py` 从已接受技术栈推导兼容初始化便利规则，区分 `java-maven` 与 `spring-boot-modular-ddd`，复用已存身份答案；Java/Bazel 等不匹配组合引导 explicit plan，不暗换工具链。
5. 安装恢复的默认/显式 request source 分支统一检查：必须有实际 pending provider restart 被主会话 startup/reload 确认的接收事实。同宿主、resume/new 或“继续”本身不足以转移来源；已消费 pending 不可借用。
6. handoff 来源关联要求同 Work、requirement、source、当前 execution generation 和活跃 primary 接收会话；保留原所有者，另记 received_by/reception_id，更新对应 schema。关联不是审批、需求修改或继续执行意图。

### D：诊断与查询输出

1. `spec_diagnostics.py` 在原生 Intent/验收正文中定位“待确认”、TBD、循环定义的“按确认后的业务规则”等高信号未决细节；排除围栏、注释和行内示例，限制告警数量及摘录长度。
2. route check/propose/state、approval request/show 透出 code/path/line/severity 等诊断。空 Open Questions 不再是唯一可见信号，但原有澄清、审批和写入门禁不变；普通 warning 不新增硬门禁，也不认证语义完备。
3. 默认超预算 fallback 使用完整、有界 `next --work <id>` argv，而非自动返回全量 status；列表指向具体 Work。自审另补非活跃 status 的嵌套 Work identity 回归，避免退回当前 active Work。主会话显式 `--full-json` 仍保留原有完整数据。
4. `child_context.py` 在 bootstrap/status/next 初始化、协调器附着及加载完整上下文之前返回只读分配视图。实现者只见自己的 Spec；评审者只见自己的 ticket/frozen package。切换 active slot 不重绑 child；foreign Work、未绑定或过期任务只返回对应诊断。
5. child 即使传 `--full-json` 也保持任务投影，不暴露协调器需求、全部 Work 或其他评审历史。视图仅导航，不授予写权限、完成或证据新鲜性；不声称构成操作系统文件读取沙箱。
6. 更新模块边界和运行指南。三个新增生产模块分别为 42/47/67 行；新增文件均少于 500 行，无新增依赖。

## TDD 与自审

- 分别观察 context、问题选项关联/初始化导航、显式安装恢复及 handoff 边界、Spec warning、预算 fallback 和 child 查询的预期失败，再作最小修复。
- C context/native route 35 项通过；C 项目选型/初始化相关回归共 99 项，无失败（2 项环境跳过）；来源连续性相关 43 项通过。
- D 初轮 Spec/原生路径/route 39 项通过；实现者/评审者、原生 handoff、预算和会话集成 70 项通过。
- 内联自审覆盖跨 host 同名 call、歧义 label、未选项、失败回答、路径逃逸、外部 symlink、已消费来源、stale generation、active slot 切换和旧 review ticket。
- 按约束直接执行及自审，未派发独立审查子代理；不把自审描述为独立评审。

## 最终验证

环境：仓库 `.venv` Python 3.11.15、Node.js 26.13.0、Java 17；`TMPDIR=/private/tmp`；PATH 前置仓库 `.venv/bin`。

- A/B+C/D Python 定向/集成回归：**526 项，525 通过，1 项跳过，无失败**。
- 跳过项：`test_without_a_console_script_the_skill_launcher_is_used`；当前 PATH 有已安装 `cao` console script，不适用“无 console script”分支。
- 完整 Pi adapter：**46 项通过**，无失败/跳过。
- Python compileall、TypeScript 类型检查、发布清单（226 文件）、`git diff --check` 通过。
- 首轮联合回归有 1 项本地 `__pycache__` 断言失败：夹具调用的 Apple 系统 Python 自动将 pycache 写至 `~/Library/Caches/com.apple.python`。确认实际解释器和 `sys.pycache_prefix` 后，统一 PATH 使用项目 Python，该单测及全部联合回归通过。未修改生产逻辑或断言掩盖环境问题。

联合回归命令：

```bash
PATH="$PWD/.venv/bin:$PATH" TMPDIR=/private/tmp \
JAVA_HOME=$(/usr/libexec/java_home -v 17) PYTHONPATH="$PWD/tests:$PWD" \
.venv/bin/python -m unittest \
  tests.test_implementation_handoff tests.test_implementation_recovery \
  tests.test_runtime_host tests.test_runtime_recovery tests.test_runtime_store \
  tests.test_runtime_logs tests.test_native_route_sync \
  tests.test_native_implementation_navigation tests.test_host_lifecycle_contract \
  tests.test_session_continuation tests.test_local_experiment_repairs \
  tests.test_skill_guidance tests.test_project_instructions \
  tests.test_protocol_consistency tests.test_host_event_gate \
  tests.test_review_launch_host_policy tests.test_native_host_execution \
  tests.test_sessions tests.test_session_integration_repairs \
  tests.test_cao_module_boundaries tests.test_switch_host_chain \
  tests.test_host_adapters tests.test_pi_bootstrap_repairs \
  tests.test_pi_session_repairs tests.test_pi_log_contract \
  tests.test_native_execution_order tests.test_lifecycle_repair_boundaries \
  tests.test_continuity_operations tests.test_native_artifact_context \
  tests.test_project_choice_contract tests.test_project_architecture \
  tests.test_project_context_acceptance tests.test_project_setup_lifecycle \
  tests.test_project_verification_bootstrap tests.test_provider_restart \
  tests.test_request_binding tests.test_spec_readiness_diagnostics \
  tests.test_child_query_context tests.test_agent_output_budget \
  tests.test_continuity_output_projection tests.test_review_convergence \
  tests.test_review_context_packages tests.test_review_task_provenance \
  tests.test_review_resume -q

TMPDIR=/private/tmp CAO_TEST_PYTHON="$PWD/.venv/bin/python" npm run test:pi
PATH="$PWD/.venv/bin:$PATH" make check
npm run check:pi
.venv/bin/python tools/release/build_release.py --check
git diff --check
```

## 范围与限制

- 未运行完整 Python discover，不将 526 项定向回归称为全仓全量通过。
- 未部署 demo、未真实模型/Provider 回放；原始 `Request was aborted` 的取消发起来源仍未知。
- 告警是有界词法诊断，不是完整语义审查；实际用户字段、唯一性和错误语义仍应由原生澄清解决。不会自动修写 Spec 或批准选择。
- task projection 依赖真实 host session/assignment 记录；缺少可靠观察时不伪造子任务或批准。查询投影不能证明隐藏 backend 上下文为空或模型理解正确。
- 来源接收只关联证据，不绕过已有审批、评审、验证、单写入者和 done 门禁；不自动重试、回滚、推送或执行历史调用。

## 工作区保护

C/D 前基线：`/tmp/cao-pre-contract-repair-20261106.patch` 与 `/tmp/cao-pre-contract-repair-20261106.json`。50 个既有修改/未跟踪文件均保留，35 个保持原样，15 个作本批必要增量修改；没有既有文件丢失。A/B 验证文档保持原历史内容。

没有提交、重置、推送或更新 demo 安装及运行状态。实际应用新版时仍须遵守现有安装重启和托管指令预览/更新流程，不覆盖用户自定义配置。
