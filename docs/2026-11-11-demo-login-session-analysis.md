# demo 今日登录会话：摩擦与卡点分析

来源：`/Users/wymix/.pi/agent/sessions/--Users-wymix-Projects-demo--/2026-11-11T04-19-43-058Z_01a1c8d5-4751-704e-a00b-56c28357e595.jsonl`，337 行。行号均为原 JSONL 的物理行号。时间采用北京时间。

本轮只读分析主会话、当前 Work、相关实现和子代理结果；未修改 demo、未重新运行业务测试。另以当前 Work 的内存副本和纯判定函数复现了路径解析异常，没有写入运行状态。分析中间数据位于 `/private/tmp/cao-20261111-analysis/`。

## 结果与前轮变化

登录 Work `003-requirement---2026-11-11-e4dc4013` 已 completed，策略为 `provider-owned-v1`。第 237 行真实 Maven 输出为 17 项通过，第 320、322、327 行分别确认 conformance、项目验证和 done 成功。当前 Work 没有 workflow.unverified。

项目本地安装清单摘要为 `78200e549a55f31206992da5003c2fbec5fecd81fad0fb06445b55c917e6ad78`，与 M3 交付一致。主会话实际工具调用中未发现开发仓库 `/Users/wymix/Projects/coding-agent-orchestrator` 路径。相关 runtime_conflicts、native_progress、cao_work_commands、runtime_host 文件也与当前开发实现一致。

相比注册会话，已经确认改善：

- 同步 worker 在第 133 行完成并返回 15 项测试通过；主会话此后能继续测试和修补，没有 CHILD_REQUIRED/HANDOFF_REQUIRED 闭环失败。
- SDD 自主运行三个 reviewer；主会话保存一批元信息和三份结果。没有 CAO 评审票据、模型绑定或分类门禁；负面结果没有禁止修补或最终完成。
- 最后 report-draft → report-record → bind 一次走通，没有 WRONG_SNAPSHOT 循环，没有手改 code_snapshot。

## 成本与时间边界

共 185 条 toolResult，16 条 isError，约 8.6%；包括 64 次 bash、70 次 read、5 次 subagent、6 次问答工具调用、4 次含 --help 的调用。另有一次压缩，tokensBefore 为 256115，这是压缩前上下文尺寸，不是总计费 token。

用户 12:20 提出登录需求，15:18 完成，不能将约三小时全部算作 CAO 摩擦。仅问答工具等待就约 72 分钟，方案选择还存在约 69 分钟的用户回复间隔。Work 14:20 创建，SPEC 14:47 获批，批准后约 31 分钟完成。

| 时间 | 会话进展 |
| --- | --- |
| 12:20–14:20 | 探索现有项目、选择 Session/保护范围/生命周期/失败语义和实现方案，包含长时间等待用户回答 |
| 14:20–14:47 | 建 Work、编写 SPEC、进一步确认 API/CSRF/ACTIVE 用户限制，等待批准 |
| 14:48–14:59 | worker 实施，返回 15 项测试通过 |
| 15:00–15:11 | 补充路由记录、三路原生评审、主会话修补与 17 项测试通过 |
| 15:11–15:18 | 补评审记录、处理验收文字、原生收尾、捕获回执、派生报告、正式验证和 done |

## 1. 高优先级：shell 参数被当成路径，触发通用门禁故障

第 156–157 行，命令组合了 JDK 环境、Maven 和三个已配置的验证 wrapper，仅执行 `.orchestrator/scripts/verification/...py` 却被提示“不要手改 CAO-managed state”。去掉 wrapper 后，第 160 行的 Maven 命令可以执行。

第 290–291 行，`lifecycle execute --command 'export JAVA_HOME=...; export PATH=...; mvn -B test'` 在进入领域命令之前被 Host 以 `RUNTIME_CONFLICT_PATH_INVALID` 拦截。第 296 行 runtime status 明确没有 unresolved effects，说明不能据此断言存在真实活跃 writer。

只读复现发现 `tool_effect` 将 `--command` 内整个 shell 字符串识别成候选文件名；`write_permission` 将它转成仓库相对字符串后，`runtime_conflicts._path` 因 PATH 中的冒号抛异常。对内存 active Work 副本执行同一判定可复现相同 ValueError。它是命令/路径协议不匹配，不是项目存在写入冲突。

涉及 `scripts/cao_tool_policy.py` 的 shell 目标识别、`scripts/runtime_conflicts.py:101` 的目标转换及 `_path` 校验。应识别项目本地 CAO 控制命令的 argv 边界，避免重新解释被引用的 `--command` 内容；未知目标必须保留 unknown，不应作为非法路径进入冲突判定。验证 wrapper 的执行与写入必须区分。

## 2. 高优先级：任务身份依赖完整文字，迫使代理恢复不准确的验收句子

第 206 行根据评审将验收文字从“响应、日志和数据库中不出现密码哈希”澄清为“数据库保存 BCrypt 哈希，响应/日志不泄露哈希”。这是有必要的语义澄清，但会改变已观测条目的字符串。

第 261 行 `sdd sync` 返回 `BMAD_SPEC_TASK_REMOVED`，没有说明是哪条消失、是否只是改写、如何按原生流程登记替换。第 266 行代理把旧句子恢复，转而在说明区解释；第 269 行再次同步才通过。结果是为满足 CAO 的字符串集合检查，保留了一条字面上仍然歧义的验收要求。

`scripts/native_progress.py:60–63` 将 descriptions 的多重集当作稳定任务身份，任一原文字串减少都视为删除。完整范围保护仍应保留，但需要稳定任务 ID 或明确的替换/修订证据入口，区分改写、删除和范围变更；不能诱导恢复错误文字。涉及批准范围的实质改变仍应回到原生批准流程。

## 3. 中优先级：最终证据路径限制导致重复测试与 SPEC 命令改写

第 278–279 行直接绑定 `target/surefire-reports/*.xml`，被 provider 目录边界拒绝。第 280、286 行为把报告移入 `_bmad-output` 两次重新跑 Maven，但输出目录参数没有生效，第 283、287 行目录仍不存在。

随后第 290 行尝试捕获原生执行，先遇到上述 shell 路径异常；第 301–302 行换成显式 env 命令，又因命令不在已认可集合而被拒绝。第 303–310 行最终把机器绝对路径的命令写入 SPEC、重新绑定/记录原生完成、declare，再成功捕获。

第 302 行其实已给出三个可复用的 admitted wrapper，主会话仍走了“改 SPEC 并新声明”路径。根因同时涉及导航消费和接口职责：构建工具的真实技术报告天然在 target/，并非 SDD 文档；重定位报告不是执行证据的必要条件。可优先引导复用已有测试 wrapper，并区分原生文档目录与真实技术输出路径。若将来支持直接绑定 JUnit XML，也必须保留来源、运行身份、输入新鲜度及失败检测，不能只凭 XML 中的成功字段放行。

第 313–318 行采用托管草稿和 stdin 判断后顺利绑定，这是已生效的 M2 改善；当前主要缺口在到达正确入口之前。

## 4. 中优先级：三个不同的临时记录写入发生互斥

第 244 行并行写入三个不同的 `/tmp/...review-...result.json`。第 245 行第一份成功，246–247 行另两份被 RUNTIME_WRITE_CONFLICT 拒绝；250–251 行读取随即 ENOENT。252–255 行改成串行重试即可完成。

结合 `runtime_host` 对仓库外目标的省略，以及 `runtime_conflicts` 对未知范围的保守判定，可解释为临时文件被归入未知写入范围后产生互斥。主日志没有证据表明这两次冲突来自 reviewer 未结束，因此不能把它误报为评审门禁。

短期可以直接在主会话使用已经支持的 `review record --input -`，避免临时文件。核心策略应区分“已知仓库外目标”和“无法确定影响范围”，同时保留真正未知 writer 的保护。不要通过注册 reviewer 或要求 child receipt 处理此问题。

## 5. 中优先级：重复 done 返回失败，掩盖成功终态

第 325 行发生压缩。第 326–327 行第一次 done 明确成功，接着重新读取四份完成指南；第 335–336 行重复 done 返回 `COMPLETION_BLOCKED: work status is completed`。第 337 行最终答复以这一错误为中心，而非登录功能交付说明。

没有证据表明压缩重复触发了已经执行过的首次 done：首次成功发生在压缩之后，第二次之前没有新的压缩。因此可以确认“终态动作被重复执行且接口非幂等”，但不能断言重复动作一定由压缩回调引发。

`cmd_done` 对 completed Work 仍进入 `completion_status` 的非 active 拒绝分支。可为同一 Work 的重复关闭返回明确 already_completed 状态、原完成结果和时间，不重复跑测试、不重新收集证据，也不重新认证完成后的外部变更；产品变更继续走显式 reopen。

## 6. Host/SDD 使用问题与评审质量限制

- 第 128–129 行使用不存在的 agent `pi`；改用 worker 后成功。第 198–199 行把 worktree 放入 parallel.tasks 内；移到正确层级后，三路 reviewer 均完成。第 208–209 行用 completed Mission ID 调用 async resume 被拒绝。这些属于子代理工具协议使用问题，不是 CAO 执行许可错误。
- 第 194、224 行都用 `unified_diff([], current_file)` 生成评审输入，对修改过的既有文件等同于“全文件新增”，没有真实前像。相较上轮手写摘要，它是合法 unified diff，但仍不是真实改动集。应在原生实施前记录前像；缺少前像时明确做现状审查，不能声称 review 仅覆盖本次变更。
- 主会话直到第 240–243 行才 announce，而 reviewer 已在第 201 行完成。这是事后补录，不是预告。虽然当前合同允许补录、不应设门禁，但主会话提示应把 announce 放在启动评审前、record 放在完成后。
- 第 231 行 `MockHttpSession` 的 1800 秒断言失败，实际值为 0；第 232 行调整测试配置与 Mock session 后通过。这是测试夹具行为与真实容器过期行为的区别，不是 CAO 应解除的阻塞。现有 17 项通过不等于已经用真实容器时钟验证 30 分钟闲置失效，不能从会话日志扩大验证结论。
- 方案确认期间存在通用 brainstorming 与原生 BMAD 规划叠加。问题本身大多有业务依据，但当前会话先做了一轮确认，再进入原生 SPEC 的补充问题。可复用已确认决策，在原生流程中集中呈现剩余未知项，减少重复加载和提问。

## 后续优先顺序

1. 修复控制命令、引用参数、验证 wrapper 的 shell/路径识别，补充本会话精确命令回归。
2. 为原生任务改写提供稳定身份或受控替换入口，避免为了通过校验恢复有问题的文字。
3. 让 completed Work 的重复 done 幂等返回终态，改善主会话收尾。
4. 优化已有测试入口的导航、技术报告路径接入和临时文件范围判定。
5. 在 Host/SDD 操作提示中修正子代理参数、保留实施前像、提前 announce；这些不应变成 CAO 新门禁。

本轮未实施修复。上述分析以真实会话与当前实现为依据；没有将所有 isError 当成产品缺陷，也没有把主会话完成结论扩大为完整的安全或真实模型端到端验证。
