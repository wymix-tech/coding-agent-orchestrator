# Pi 项目初始化恢复实施与验证

设计：[初始化恢复设计](superpowers/specs/2026-11-06-project-initialization-recovery-design.md)。
实施清单：[初始化恢复计划](superpowers/plans/2026-11-06-project-initialization-recovery.md)。

## 已实施

- 主会话的 write/edit/apply_patch 等文件编辑工具可以修改安全的架构草案与自定义模板输入，不依赖业务 Work。所有写入目标必须属于该输入范围；目录、符号链接、硬链接、混合目标和子会话不能借用豁免。
- 重复 draft 保留原内容，错误包含实际输入路径及 edit/validate/diff/apply 恢复步骤。真实用户架构选择、scope/stack 校验、已接受版本的 CAS 哈希仍由 apply 验证。
- Maven name 明确为显示名称，支持中文、内部空格和可打印文本；技术标识保持原规则。普通 Java Maven 和 Spring Boot POM 均进行 XML 转义，名称不参与路径和命令构造。
- 身份字段错误指向 identity 输入及字段指导，恢复命令继续身份问答，不再引导修改不存在的 setup.json。
- 项目背景指引要求先读取架构指引、提供选择，再生成提案。已有真实用户选项在恢复时复用，不要求用户接受旧提案来消除冲突。

## 回归与审查

新建 14 项回归。最初执行观察到合法草案编辑拒绝、中文名称校验失败、错误恢复路径、链接/目录输入判定缺口；实施后通过。临时项目通过真实 CLI 和 Pi host-event 回放 layered 草案、DDD 选项、输入编辑、validate/diff/apply；断言最终接受 DDD、旧哈希不能再次接受、全程无业务 Work。身份测试使用绑定选项的实际用户证据，确认跨 reload 保存、字段续问及 POM XML 往返。

独立审查发现初版豁免可能允许 shell 命令替换隐藏额外写入；新增回归先观察失败，再收窄到明确的文件编辑工具。bash/exec_command 的 `$()`、反引号和普通重定向均不能借用架构输入权限。复核未发现遗留问题。

## 验证环境

Python 使用项目 `.venv` 的 3.11，`TMPDIR=/private/tmp`。同时将 `.venv/bin` 放到 PATH 首位，使测试生成的 `python3` 子进程使用相同版本。初轮 184 项有一项缓存位置断言失败：系统 Python 3.9 把缓存放在 `/Users/wymix/Library/Caches/com.apple.python`，而夹具检查项目内 `__pycache__`。统一 PATH 后该项单独及最终集合均通过，无需改动生产代码或该夹具。

```bash
PATH="$PWD/.venv/bin:$PATH" TMPDIR=/private/tmp PYTHONPATH="$PWD/tests:$PWD" \
  .venv/bin/python -m unittest \
  tests.test_project_initialization_recovery tests.test_project_architecture \
  tests.test_project_choice_contract tests.test_bootstrap_identity_baseline_recovery \
  tests.test_bootstrap_context_refinement tests.test_project_setup_lifecycle \
  tests.test_project_context_acceptance tests.test_project_verification_bootstrap \
  tests.test_pi_bootstrap_repairs tests.test_host_lifecycle_contract \
  tests.test_local_experiment_repairs tests.test_cao_module_boundaries \
  tests.test_agent_output_budget tests.test_no_work_guard \
  tests.test_intake_deadlock tests.test_orch_state_guard tests.test_skill_guidance -q
PATH="$PWD/.venv/bin:$PATH" TMPDIR=/private/tmp \
  CAO_TEST_PYTHON="$PWD/.venv/bin/python" npm run test:pi
PATH="$PWD/.venv/bin:$PATH" make check
npm run check:pi
.venv/bin/python tools/release/build_release.py --check
git diff --check
```

## 最终结果与范围

- Python 定向回归：234 项通过，131.194 秒。
- Pi 适配器：46 项通过，无失败、取消或跳过。
- Python 编译、TypeScript 类型检查通过。
- 发布清单检查通过：226 个文件；`git diff --check` 通过。
- 未运行全仓库测试、真实模型 OA 开发或新的 Maven/JDK 编译；此次 POM 改动以 XML 解析往返验证。

保留当前工作区原有改动，未提交或推送。本次未更新 demo 安装副本，也未修改 demo 的草案、用户证据或运行时状态；后续使用需先同步安装代码，并沿用已有架构授权及项目名称证据恢复初始化。
