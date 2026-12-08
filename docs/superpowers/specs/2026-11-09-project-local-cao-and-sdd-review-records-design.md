# 项目内 CAO 执行与 SDD 评审记录方案

## 目标

按用户明确要求解决两个问题：

1. 项目执行使用该项目 `.agents/skills/coding-agent-orchestrator/` 内的完整技能副本，CLI、宿主扩展、指引和资源来自同一副本。
2. SDD 独立拥有评审执行。CAO 仅由主会话登记计划执行的评审元信息，并在 SDD 评审结束后记录结果；不拦截评审、不约束 Host 子代理选择，也不重建自己的评审流程。

本文件是待实施方案，未修改运行代码或 demo 配置。

## 当前证据与根因

demo 的 `.pi/settings.json` 注册 `../../coding-agent-orchestrator`，子代理默认扩展也指向开发仓库。会话同时读取项目副本的指引，形成两套来源。

`scripts/cao_instructions.py` 的 `package_root_dir()` 优先使用当前 Python 模块所在目录，`install_host_adapter()` 把这个目录注册到 Pi；从开发仓库执行安装便会把开发仓库绑定到目标项目。`cao_invocation()`、`agent_guidance()` 与宿主桥接也需要统一解析，不能只修复一次 settings.json。

`scripts/cao_host_events.py` 在 pre_tool 中调用 review launch_guard，检查冻结提示词并预留票据；子会话又受 review_ticket/execution_binding 约束。`native_obligations.py` 等模块把模型、清单和快照校验连到评审及完成条件。实际会话出现提示词不匹配、宿主拒绝并发后重复票据、报告注册失败等重试。

## 方案选择

采用“项目本地运行 + 主会话声明与结果记录”。

- 仅增加评审门禁开关会保留两套执行语义及隐藏的完成依赖，不满足退出评审执行的目标。
- 仅修改 Pi 适配器不能解除 CLI、生命周期、其他 Host 的评审门禁。
- 因此从领域层移除评审执行控制，所有 Host 使用相同记录模型；保留原生 SDD 文档与结果引用。

## 一、项目本地运行契约

### 解析与入口

新增 `scripts/project_installation.py`，集中提供项目运行目录与命令解析。项目根来自现有明确 `--repo` 或仓库发现，不从 CAO 源码位置推断产品根。

- 目标根固定为 `<project>/.agents/skills/coding-agent-orchestrator`。
- 该路径必须是项目内实际副本，不能通过符号链接回到开发仓库或其他项目。
- 校验 `cao`、`scripts/`、`SKILL.md`、`hosts/` 和所需资源完整性；输出安装版本或内容摘要以便诊断。
- 主会话 CLI、Host bridge、恢复命令、模板里的调用路径和 read-before-action 指引统一使用此根。
- 移动项目后重新按项目根解析，Pi package 使用项目相对路径 `../.agents/skills/coding-agent-orchestrator`（相对于 `.pi/settings.json`）。
- 项目副本缺失时给出安装/同步动作，不静默退回全局 cao、开发仓库或其他项目。
- 从外部 CAO 启动项目命令时，入口在加载项目领域逻辑前转交到项目副本，保留参数、stdin、cwd、退出码；用明确标记防止递归。若副本不可用，只返回安装诊断。
- CAO 仓库自身的研发、测试、构建发布不经过项目运行转交；明确区分开发工具入口与产品项目入口。

### 安装与升级

安装工具可以来自开发仓库，但它只负责把发布清单里的运行文件落到项目副本，再调用副本内的 host install/init。复制整棵源码树的做法停止使用：不把 `.worktrees`、Git、缓存、虚拟环境、egg-info 和开发杂项带进技能目录。

升级先暂存并校验完整发布文件集，记录原副本备份及安装清单，再替换副本。只移除旧安装清单确认归属且新版本取消的文件，保留未知本地文件并报告冲突。状态文件属于产品项目，不能由包同步重建。

Host 安装把旧 CAO 注册替换为项目副本，同时消除重复 CAO 注册；其他插件配置保留。所有代码加载型升级在完成同步后提示一次 Host reload，避免本轮混用旧扩展与新 CLI。

## 二、SDD 评审的职责边界

| 事项 | 责任方 |
| --- | --- |
| 评审种类、范围、轮次和是否需要重评 | SDD 工作流与主会话 |
| 代理类型、模型、并发、提示词、任务启动和上下文 | Host / SDD |
| 收集发现、分类、修补、验证修补与最终评审结论 | SDD |
| 主会话登记计划元信息、保存结果摘要和原始引用 | CAO |
| 展示计划中/已完成/失败/取消/未回填情况 | CAO |

CAO 不生成评审票据、冻结提示词、预留启动次数或验证子代理身份；不要求 reviewer 注册 CAO session，不向 reviewer 注入 CAO 审批或评审步骤。

CAO 不再因评审尚未登记、未启动、结果未回填、评审失败、模型不同、报告快照变化等条件拦截 Host 工具调用、代码修补、后续 SDD 步骤或 done。记录缺失和失败只产生状态提示，不伪装成 passed。

需求批准、真实构建/测试、一般产品写入权限及 CAO 受管状态保护仍由各自领域处理；它们不能借“评审期间”重新要求票据、分类完成或 reviewer 身份。评审工具调用不能被泛化到实现子代理交接门禁。技术验证失败仍按既有技术验证规则处理。

## 三、主会话记录接口

建议新增两个命令（以下是拟议接口，不是当前可运行指令）：

```text
cao sdd review announce --work <work-id> --input <metadata.json>
cao sdd review record --work <work-id> --review <review-id> --input <result.json>
cao sdd review status --work <work-id>
```

announce 接受一批评审，返回每项稳定 ID。这些 ID 仅用于关联记录，不是 Host 启动凭证。

元信息示例：

```json
{
  "request_id": "user-crud-review-round-1",
  "provider": "bmad",
  "reviews": [
    {"key": "blind-hunter", "name": "盲审", "scope": "用户 CRUD 实现", "source": "_bmad/render/review-step.md"},
    {"key": "edge-case-hunter", "name": "边界检查", "scope": "输入、分页与持久化边界"},
    {"key": "verification-gap", "name": "验证缺口", "scope": "测试与验收覆盖"}
  ]
}
```

provider、名称、范围及幂等 request_id 为必需项；工作流引用、代码版本、Host/代理描述为可选描述字段。CAO 不据此限制代理能力、调用形式或评审数量。

结果示例：

```json
{
  "request_id": "user-crud-review-round-1-edge-result",
  "status": "completed",
  "outcome": "changes_requested",
  "summary": "发现分页上限和通配符处理问题，已交回 SDD 修补。",
  "findings_summary": {"total": 2},
  "references": [{"path": "_bmad-output/reviews/edge-case.md"}]
}
```

- 执行状态：announced、completed、failed、cancelled；结论：approved、changes_requested、inconclusive。执行完成和结论通过分开。
- 结果摘要必填；原生文件、Host 消息等引用可选。路径可读时记录摘要用于追溯，引用不可用时标明 unavailable，不因此拒绝整个结果或重跑评审。
- 不复制原生报告正文，不要求 findings 逐项转成 CAO verdict/disposition/resolution；CAO 不重新裁定严重程度或结论。
- 主会话可以记录 failed/cancelled；重试生成新记录并引用 supersedes，不抢占旧记录的“票据”。
- 相同 request_id 和相同内容幂等；同一 request_id 的不同内容提示冲突，只影响记录写入。修订采用追加历史并引用前一记录，避免覆盖原始结果。
- 如果主会话漏掉前置登记，允许 record 补录元信息并标为 late_recorded。不能为了记录流程缺项要求重做已经完成的 SDD 评审。
- 记录标明来源为 coordinator_reported；不得声称 CAO 独立观察了 reviewer、复核了报告或认证了评审独立性。
- 主会话身份复用现有会话上下文，不新增评审握手；无宿主上下文的人工 CLI 记录标为 manual，已知子会话不能改写主会话记录。此约束只保护记录接口，不控制子代理执行。

## 四、存储、导航与完成语义

新增 `scripts/sdd_review_records.py`，负责 schema 校验、幂等追加、主会话来源标注及摘要投影。记录存于 `.orchestrator/review-records/<work-id>/`，复用 repo_transaction 和原子写入。Work 只持有记录索引，保留 SDD 原生文件引用。

移除 review_integrity、ticket/launch binding、先 classify 全层才可修补、强制 resolve、评审报告注册和模型比较对导航/verify/done 的门禁作用。全路径审计 lifecycle_contract、native_obligations、cao_native_sync、completion_policy、conformance 与 dashboard，避免只移除 pre_tool 而保留隐藏拦截。

导航以 SDD 当前步骤为准：主会话准备评审时提示 announce，评审结束后提示 record。提示不要求在调用 reviewer 之前等待 CAO 批准。done 展示评审记录概况；缺失或负面结果如实展示，由 SDD 决定是否继续修补或结束。CAO 的完成判定不自行推导“评审已通过”。

## 五、现有状态和 Host 迁移

新政策明确标识为 `review_policy: coordinator-records-v1`。它用于迁移识别，不提供默认仍启用旧门禁的双轨运行开关。

- 老 Work 的 native_reviews、票据和原始报告保留为历史，转换出只读摘要并标注 legacy_import，不重新认证旧证据。
- 旧 running/reserved 且未有结果的评审标为“历史未完成/待主会话回填”，不能变成阻塞，也不自动标为通过。
- 老 completed Work 保持完成；迁移不重开、不伪造新评审。进行中的 Work 迁移后立即摆脱旧评审拦截。
- 旧 prepare/begin/launch/classify/resolve 等执行控制接口给出已退役说明及新记录接口；不能暗中再签发执行票据。历史 status/diagnose 仍可读取旧记录。
- Pi 不再为评审强制安装 defaultSubagentOnlyExtensions。迁移仅清理确定由 CAO 安装的评审扩展项，保留其他 Host 插件；误继承 CAO 的 reviewer 也不能触发评审门禁或协调器流程。
- 实现子代理与评审子代理分别梳理。移除评审控制不能让实现交接丢失所需上下文，也不能反过来把所有 reviewer 都判成 implementation child。
- 安装绑定与状态迁移均可预览、备份、幂等执行；不通过删除 `.orchestrator` 或重新初始化项目恢复。

## 六、实施分批及文件范围

1. **项目本地安装与解析**：新增 project_installation.py；修改 cao 入口、cao_instructions.py、cao_guidance.py、Pi bridge、其他 Host 配置渲染、安装工具与 templates/AGENTS.md、templates/CLAUDE.md。统一完整副本发布清单与入口诊断。
2. **评审记录领域**：新增 sdd_review_records.py 及协议 schema；CLI 仅注册 announce/record/status，领域模块处理记录。为历史 Work 编写幂等迁移和摘要投影。
3. **移除评审执行控制**：修改 cao_host_events.py、review_packages.py、review_binding.py、review_dispatch.py、review_observation.py、delegation_adapters.py 和 Pi 子会话配置；停止准备/校验/保留评审执行凭证。
4. **解除间接门禁**：梳理 native_obligations.py、native_review_navigation.py、cao_native_sync.py、lifecycle_contract.py、native_completion.py、completion_policy.py、conformance 与完成证据消费者。评审状态不再提供执行许可或完成阻塞。
5. **文档、兼容与 demo 迁移**：更新 BMAD/OpenSpec/Spec Kit 指引和 Host 模板，清理“精确提示词/同模型/绑定 reviewer”等 CAO 要求；同步发布副本，修正 demo Pi 注册并提示 reload。

前三批与第四批必须作为同一发布交付，不能发布“记录接口已新增、旧门禁仍拦截”的中间状态。

## 七、验收标准

- 从开发仓库执行针对 demo 的安装，只注册 demo 内副本；随后 CLI、指引与宿主桥接全部来自副本。移走开发仓库后 demo 仍能使用 CAO。
- 项目路径包含空格、项目搬迁、全局安装多个 CAO 版本、已有外部 CAO 注册时，解析结果仍唯一且可解释；副本缺失时不静默跨目录运行。
- 主会话 announce 后，任意 Host 支持的 reviewer、模型和串并行形式都不受 CAO 评审判断约束；无需精确提示词、票据或 reviewer 注册。
- Host 自己拒绝一次启动后可以按 Host 规则重试，CAO 不留下“已占用”评审状态。
- 未 announce 的评审也不会被拦截；结束后可补录。读报告、整理结果、修补和原生工作流推进不依赖 CAO 分类或报告注册。
- 完成、不通过、取消、失败、缺失结果均如实显示；没有任何路径根据这些记录产生评审执行门禁或 done 阻塞。
- 一般受管状态保护和技术验证规则仍工作，且不会要求评审票据或子代理身份来通过这些规则。
- 旧 Work 和已完成 demo 可迁移，历史保留；重复迁移/回填不产生重复记录。

实施时新增对应真实 CLI/Host 集成回归、运行受影响测试和发布检查。当前阶段只完成方案，不运行测试或变更 demo。
