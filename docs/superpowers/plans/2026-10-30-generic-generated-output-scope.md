# 通用生成产物边界修复方案

> 执行时使用 executing-plans，逐项实施和核验。本文件是待实施方案。

**目标：** 已声明的构建、测试、覆盖率和报告输出，无论包含什么扩展名，都不因正常生成而阻塞 CAO；已知源码、测试和验证输入继续受到保护。

**架构：** 以显式输出路径和真实输入身份决定快照边界。输出内容不参与业务代码快照，但输出声明、规则和边界策略参与证据绑定。所有宿主和技术栈共用 `snapshot_scope`，适配器不复制判断逻辑。

**技术：** Python 3.10+、unittest、现有 Pi TypeScript 适配器；不新增依赖。

## 已确认根因

Pi 会话中的配置为 `verification.outputs: ["target/"]`、`generated_output_suffixes: {}`。
`code_snapshot()` 先调用 `validate_scope()`，后排除输出目录。前者递归扫描输出目录，把 JaCoCo 的 `sort.js` 按源码扩展名判为受保护输入，因此尚未执行排除就失败。
这同样会影响其他工具生成的 JS、Python、Markdown、YAML 和源码展示文件。

## 方案选择

1. 为报告工具或技术栈逐个增加例外：改动小，但无法覆盖自定义报告和未来工具。
2. 增加 report/build 等用途标签：便于展示，但标签本身无法证明文件来源；仍需通用输入边界。
3. **推荐：统一生成输出契约。** 已接受的输出声明确定生成区域，使用明确的输入身份检测冲突，取消对区域内部文件按扩展名猜测源码。

本次不要求用户为已有输出补充用途标签，也不新增工具名称或报告路径白名单。

## 行为契约

- `verification.outputs` 保持原有文件和目录语法；目录内部允许任意普通文件扩展名、名称及层级。
- 声明路径仍须位于仓库内，禁止根目录、穿越、非法路径、链接逃逸；保持遍历资源上限和链接检查。
- 输出声明与已知输入发生包含或相等关系时，返回结构化冲突；不能通过声明输出隐藏输入。
- 已知输入包括 Git 跟踪路径、项目架构声明的源码/测试根、验证命令实际依赖的脚本、显式规则文件、需求/原生证据绑定和 CAO 管理路径。沿用现有命令身份解析能力，不声称可以解析任意 shell 的全部依赖。
- 架构根须使用所在 scope 的真实路径；覆盖嵌套模块、自定义源码目录和无 Git 项目。缺少架构声明时沿用已有源码根保护，但不从输出文件后缀推断来源。
- `snapshot.exclude_paths` 保持跟踪文件优先的现有语义；`outputs` 与跟踪输入冲突仍报错，二者不混为一个配置项。
- 输出之外的新建源码仍进入快照；输出内新增普通生成文件不改变代码快照。真正用于验收的报告仍由证据绑定记录内容哈希，修改已绑定报告必须使对应证据失效。
- 边界限制：未跟踪、未声明、也未被规则或证据引用的文件若放在输出目录内，就按生成内容处理。仅凭后缀无法可靠辨别手写源码。手写代码必须位于输入范围，或先调整输出声明。

## 实施任务

### 1. 统一输入冲突与输出内容判定

文件：`scripts/snapshot_scope.py`、`scripts/project_architecture.py`、`tests/test_snapshot_scope.py`。

- [ ] 增加最小回归：声明 `artifacts/` 后创建 `artifacts/report/assets/viewer.js`，快照应保持不变；修复前应复现当前错误。
- [ ] 将声明路径保护、实际输入冲突、输出内部链接/资源检查分开。保留显式输入保护，移除输出内部的通用后缀否决。
- [ ] 汇集已有输入身份；解析架构 source_roots/test_roots 时复用现有 scope 路径解析，避免快照函数之间递归调用。
- [ ] 将“输出内任意 hidden.py 必须失败”的旧用例改为两类：普通生成文件允许；跟踪、规则或源码根声明的真实输入冲突拒绝。
- [ ] 用冲突路径、输入来源和匹配的输出声明生成诊断，避免只返回一个无法解释的文件名。

运行：`python3 -m unittest discover -s tests -p 'test_snapshot_scope.py' -v`。

### 2. 配置与既有项目兼容

文件：`scripts/setup_rules.py`、`scripts/project_setup.py`、`scripts/cao_verification.py`、`scripts/snapshot_scope.py`、相关项目初始化测试。

- [ ] 现有 `outputs: ["target/"]` 直接获得修正语义，无须添加 exclude-path 或重复批准相同输出路径。
- [ ] 保留读取 `generated_output_suffixes` 的兼容能力，但它不再决定生成文件是否被允许；停止为新项目生成技术栈专属后缀例外。
- [ ] 不自动删除旧配置字段、不重写既有验证命令；保留声明变更的显式确认与失效规则。
- [ ] 检查首次配置、项目初始化、已有基线、嵌套 scope 四条入口，保证输出规则一致。
- [ ] 验证未声明的目录仍参与快照，不因名为 target、dist、coverage 就自动获得豁免。

运行相关 `test_project_context_acceptance.py`、`test_review_convergence.py` 与 `test_snapshot_scope.py` 测试。

### 3. 证据版本与故障恢复

文件：`scripts/snapshot_version.py`、`scripts/cao_snapshot.py`、`scripts/evidence_domains.py`、`scripts/cao_host_events.py`、`tests/test_sdd_repair_loop.py`、`tests/test_evidence_domains.py`。

- [ ] 显式绑定新的边界策略版本；旧快照证据不得被静默视为满足新策略。确定现有版本机制的影响并补充兼容用例。
- [ ] 保持输出声明和验证命令原样；策略升级只要求受影响证据重新生成，不伪造基线审批或成功结果。
- [ ] 在旧配置和既有报告文件同时存在时，通过 host pre-tool → 原生修复/审查 → 验证链路检查不会再陷入本次阻塞。
- [ ] 真实冲突时保证诊断可达、指出配置冲突及既有修复命令；不把删除报告、清空锁或重启当作恢复要求。
- [ ] 已绑定报告被修改时证据失效；普通报告资源变化不使业务代码快照失效。

运行上述三组回归及现有宿主生命周期测试；涉及 Pi 适配器修改时追加 `npm run check:pi`、`npm run test:pi`。

### 4. 跨技术栈验收与文档

文件：`tests/test_snapshot_scope.py`、`tests/test_sdd_repair_loop.py`、`docs/snapshot-and-pi-gate-integrity-report.md`、`references/native-lifecycle.md`。

- [ ] 参数化覆盖 Java 的 target、前端的 coverage/dist、Python 的 htmlcov、.NET 的 TestResults，以及任意自定义 artifacts 路径。测试使用文件夹具，不依赖安装各技术栈。
- [ ] 每组覆盖 JS/CSS/HTML、Markdown/YAML、生成源码展示文件，以及重复生成、修改和删除产物。
- [ ] 每组验证真实源码变化仍使快照变化；另测自定义源码根、嵌套模块、Git 跟踪冲突、显式规则输入、外部链接和验证脚本冲突。
- [ ] 补充文档：输出声明的信任边界、输入与输出冲突说明、旧配置兼容、证据刷新方式。
- [ ] 执行 `make check`、`make test` 和 `git diff --check`；记录实际结果，失败时定位后再确认完成。

## 完成标准

本次会话的既有 `target/` 输出声明无需修改即可继续执行；上述其他技术栈及自定义输出目录行为一致。正常报告生成不阻塞门禁，真实输入冲突仍有可解释的诊断；未运行原生审查或最终验证时不得将 Work 标为完成。

## 实施记录

已实施通用输出边界、架构源码/测试根保护、原始及物化验证命令身份保护、显式规则冲突检查；删除 JVM 资源复制特例，停止生成技术栈后缀例外。旧后缀字段仍可读取。快照格式已升级为 5，相关版本断言及文档同步更新。

验证使用 Python 3.11 与 `TMPDIR=/private/tmp`（系统默认 Python 3.9 不满足项目要求）：

- `test_snapshot_scope.py`：23 项通过，包含跨栈报告、多种扩展名、自定义目录、显式输入和架构根冲突、真实验证执行器重复生成 JS 报告。
- `test_sdd_repair_loop.py`：3 项通过，包含本次 JaCoCo 路径的宿主 pre-tool 回归。
- `test_evidence_domains.py`：3 项通过；`test_snapshot_integrity.py`：8 项通过。
- `test_project_context_acceptance.py`：20 项通过；`test_review_convergence.py`：20 项通过；`test_repair_r1_r9.py`：16 项通过。
- `python3.11 -m compileall -q scripts tests`、`git diff --check` 通过。
- 全量 unittest 已尝试，发现 `test_real_cli_story_handoff_retains_prior_native_review` 的审查夹具缺少 `changes.diff` 读取观察后中止。独立运行其所在模块同样失败：27 项，1 失败、1 跳过。该失败来自当前工作区此前引入的审查完整性要求，本次未调整该夹具。因此没有宣称全量通过。

当前修改保留在工作区；未提交，未修改 Pi 验证项目或其会话状态。
