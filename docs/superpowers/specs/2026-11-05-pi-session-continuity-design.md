# Pi 会话连续性与 CAO 阶段导航修复方案

日期：2026-11-05。状态：已获用户批准并实施；验证结果与已知限制见 `docs/2026-11-05-pi-session-continuity-validation.md`。

## 目标与证据

让“开发一个 JSON 格式化工具”在完成原生规划和路由登记后，可靠进入实现、原生评审和验证；跨压缩恢复时保留真实用户目标，使用当前 Work 状态重新计算下一步。

依据为 demo 会话北京时间 2026-11-05 13:05–13:18 的第 403–564 行。技能入口、关键策略模块与 Pi 适配器安装副本已与当前仓库比对一致。

| 现象 | 证据 | 修复归属 |
| --- | --- | --- |
| 门禁阶段限制变成摘要中的原始请求 | L430 用户要求开发；L562 的 Original Request 却要求只规划 | 阶段指引、压缩恢复 |
| 路由接受后结束，提醒未续跑 | L561 ready=true；L563 结束；L564 提醒继续实现 | 状态转换输出、宿主策略 |
| SPEC 引用不存在的设计文件 | L488、L518 写入被拒；L523 仍引用；当前文件不存在 | 技能衔接、原生产物完整性 |
| 旧查询关联到新 Work | L437 pending_request 是功能查询；startup-request.json 最终关联 JSON Work | 请求来源与消费 |
| 两次列表输出各约 4.97 万字符 | L409、L438 包含历史评审与快照 | CLI 展示边界 |
| JSON 漏逗号、三次修复文本不匹配 | L542–557 | 编辑指引、解析诊断 |

摘要污染与提前结束之间存在很强的行为关联，但日志不能证明它是唯一原因。压缩前 256756 tokens 包含历史上下文，不能全部归因于本次列表输出。

## 方案选择

1. **推荐：先修状态与来源，再增加有界纠偏。** 复用 current_work_action、现有用户输入证据、原生 SPEC 和输出预算；将宿主续跑作为单独交付，保留正常暂停行为。
2. 只增加技能提示。改动小，但难以解决旧请求绑定、列表膨胀和压缩后缺少新鲜状态，不能作为完整修复。
3. Work 未完成就禁止结束。容易造成等待批准、暂停或依赖故障时反复续跑，且违反当前测试与技能约定，不采用。

全局边界：核心政策保持宿主中立；Pi 只转换事件和执行已计算的控制结果。Python 3.10+，Pi Node.js 22.18+，沿用现有依赖。业务逻辑进入所属模块，不放进 cao.py 或 CLI facade。CAO 原生评审、验证、新鲜度与审批门禁保持独立。

## 一、阶段限制必须带有效条件，成功响应立即给出新阶段

修改 scripts/cao_native_sync.py、scripts/cao_guidance.py、scripts/native_review_navigation.py 及相关参考文档。

路由准备指引明确表达：

> 以下限制仅在当前 Work 的路由未就绪时有效：先完成原生规划、绑定 SPEC 并提交路由。路由成功后重新读取当前 action；如果进入 implementation，继续原生 Implement 阶段。此限制不改变用户的开发目标。

`sdd route propose` 成功和 unchanged 两条分支均返回统一领域层计算的 `next_action` 与 `guidance`，保留现有 `next` 字符串以兼容调用方。不得只返回泛化的“同步进度”。

每份会话指引增加来源标签和有效条件：Work ID、route decision ID、阶段、reason。有效条件由当前业务状态决定，不使用会因工具观察频繁变化的存储 revision 充当阶段版本。

示例语义：

```json
{
  "source": "cao-derived-navigation",
  "work_id": "example-work",
  "route_decision_id": "example-route",
  "stage": "execution",
  "reason": "NATIVE_IMPLEMENTATION_CONTINUE",
  "instruction": "读取原生 oneshot 的 Implement 部分并继续；实现及原生检查完成后再准备评审。"
}
```

这些标签只描述导航，不授予写权限，也不证明审批、评审或测试通过。dispatch 的 Open Questions 或批准仍由现有领域动作决定，不能因 route accepted 自动放行。

验收：同一业务状态下 route propose、next、bootstrap 和 host guidance 返回一致阶段；首次 oneshot 路由接受后提示实现，verify/done 仍拒绝缺失的原生评审。

## 二、压缩后重新读取状态，不依赖摘要保留控制指令

修改 hosts/pi/coding-orchestrator.ts、scripts/cao_host_events.py、scripts/cao_guidance.py，必要时同步 protocol/host-event.schema.json 与 docs/cao-module-structure.md。

当前本地 Pi 1.1.0 类型声明存在 `session_compact`，可在压缩成功后发出恢复观察事件。保留 `session_before_compact` 的交接职责；成功后重新生成精简上下文，通过原有独立 custom message 通道投递，保持工具结果原样。

恢复上下文分为三项：

- **请求来源**：已绑定的真实用户输入引用、需求文件与哈希；未绑定来源时明确缺失，不把摘要或 CAO 指令补成用户原话。
- **当前状态**：实际 Work、原生 SPEC、当前路由、当前 action 和阻塞原因。
- **恢复规则**：当前用户的新指令优先；历史阶段限制必须重新核对有效条件；压缩摘要仅用于背景；先执行当前 action。

不替换 Pi 自身压缩器，不修改历史摘要，不依赖跨宿主未验证的事件。压缩取消或失败不标记恢复成功；无 active Work 时不虚构任务；子评审会话沿用输入隔离，只恢复其已分配任务。

在首次恢复后工具调用前复用领域层检查，确保旧路由期间保存的准备提示不会继续被当作现行规则。只读恢复不会批准门禁或重锚证据。

验收：构造“摘要说只规划、当前路由已接受”的夹具，恢复消息必须指向当前实施动作。测试保证新鲜状态注入和提示来源；模型是否持续完成实现需要真实宿主回放，单元测试不宣称证明模型行为。

## 三、保留结束提醒契约，单独设计有限续跑

现有 tests/test_host_lifecycle_contract.py 明确要求 unfinished Work 在 before_settle 仅提醒；SKILL.md 与宿主实现也沿用这一约定。因此第一阶段保留 `decision: allow`，先完成前两项修复。

第二阶段新增独立的 `continuation` 建议字段，避免复用表示写入拒绝的 deny。决策在独立领域模块 scripts/session_continuation.py 中，宿主只消费结果。

触发条件必须全部满足：

1. 当前用户请求的执行范围已被显式记录为 execute，并关联真实输入；不能从 active Work、route accepted 或“继续”三个字单独推断新的授权。
2. 本轮发生了已确认的路由阶段转换或压缩恢复，且当前动作可由代理执行。
3. 没有待用户回答、待原生审批、暂停/取消、宿主重启、未解决运行或硬阻塞；无法确定这些条件时仅提醒。
4. Pi 声明 canContinue，当前真实用户回合尚未消费纠偏次数。

最多一次纠偏，任务是重新核对当前 action 并按已有执行范围继续。计数按宿主真实用户消息或明确请求轮次记录；自动续跑和压缩不重置，不能只依赖 before_agent_start 触发次数。进程重启或无法恢复轮次时保守退回提醒。

执行范围来源由请求绑定记录承载，标注 agent 声明与 host 观察的区别；用户问题、只规划、暂停、取消或无法分类的输入都使自动续跑资格失效。其作用仅限续跑政策，绝不能作为任何审批证据。

这项必须与协议、技能中的结束说明、宿主测试同步交付；在等待/中断信号未覆盖前不启用。无可靠自动续跑能力的宿主继续使用提醒。

## 四、将设计内容落到原生 SPEC，避免双流程断裂

修改 SKILL.md、references/work-intake.md、references/provider-bmad.md、references/task-continuity.md；引用校验扩展所属原生产物模块。

当用户选择 BMAD 后，业务澄清和设计由已选原生流程承接。通用 brainstorming 方法可用于思考，但交付物优先写入真实 BMAD SPEC；不再机械创建一份 docs/superpowers 设计后又重复生成原生 SPEC。CAO 的 Work 创建应在非豁免路径写入前完成。

本例的原生 SPEC 必须自足地包含 format/compact、字段顺序、所有 JSON 顶层类型、空输入异常、现有 Jackson 与不新增接口/依赖等已确认约束。oneshot 仍保留原生精简结构，将这些内容置于 Intent 和 Implementation Notes，不强制套用完整模板。

引用处理分两层：

- required_artifacts 与原生已声明的必读 context 路径必须存在、可读且符合路径边界；缺失时给出准确路径和修复动作。
- 普通正文中的可识别本地文档引用给出诊断，不把所有 Markdown 链接自动升级成新的完成门禁。重要设计内容要么自足，要么声明为必读依赖。

写入被拒后，代理必须按拒绝结果修复流程，不能写“详见”来假定文档存在。保留 docs/ 和托管状态现有写权限；不为任何通用设计目录开全局豁免。用户明确要求额外文档时，在当前写入权限允许后创建，并验证成功结果再引用。

## 五、启动恢复请求与新 Work 来源分离

修改 scripts/startup_request.py、scripts/cao_host_events.py、scripts/cao_work_commands.py、scripts/cao_bootstrap.py、scripts/cao_cli.py，复用 scripts/project_sources.py 已观察的用户输入证据。

现有 capture_request 的“保留首条待处理请求”对安装重启有价值，不能简单改成最后一条消息覆盖，否则“继续”或技术选型回答会覆盖真正需求。

设计如下：

- 原始 prompt 继续作为 host 观察事实保存，返回 evidence ID。它不自动获得“开发需求”身份。
- startup pending 明确标为安装恢复候选。仅在确需 provider 安装/重启恢复时捕获该用途；已就绪项目的普通查询不再进入这条消费链。
- 新增 `cao start --request-source <observed-id>`，由代理选择实际开发请求。start 验证来源存在、host/session 归属或显式交接关系，并记录关联需求哈希。验证关联不代表机器能证明自然语言内容与需求语义完全一致。
- 最新输入是“继续”或选型回答时，沿用已选择的开发请求，回答作为补充来源；不自动替换根请求。
- 没有可验证的来源时，允许现有文件式 start 工作流，但标为 requirement-file 来源，不能把无关 pending 文本强行绑定为用户原话，也不具备自动续跑资格。
- 只有显式选择或已经绑定到当前启动流程的请求才可 consume；对有歧义的旧版 pending 保留历史并给诊断，不追认成新 Work 的用户目标。

本次旧记录修复须通过受控命令与审计记录重新绑定，保留原关联历史，不手改 startup-request.json 或 Work。实现时新增来源字段必须兼容旧 Work，并补充相应 schema。

验收同时覆盖：查询→开发、安装→重启→继续、选择技术栈、跨会话交接、无宿主 CLI、错误来源 ID、旧记录读取；观察真实输入不等于批准其未表达的技术选择。

## 六、限制日常查询输出，改善 JSON 失败诊断

### 输出

修改 scripts/cao_cli.py、scripts/cli_output.py；日常展示使用专用轻量投影，不直接收缩可能被索引等内部消费者依赖的 work_summary。

`list` 纳入 agent 输出边界，逐项显示 id/title/status/step/profile/route/verification/阻塞计数及下一条检查命令。完整 sdd、评审历史、文件清单与快照不进入默认列表；`--full-json` 保留完整机器数据。

复用现有 24 KiB 总预算，超大列表返回明确截断计数与可执行的按 Work 检查入口；保留 active Work 的身份和下一步。不得产生半截 JSON、半条命令或误导性的全量条数。bootstrap/start 的日常导航同样评估是否进入这一边界，host protocol 与用于编辑的 route 草稿保持完整 schema。

### JSON

修改 references/native-route-contract.md 和 scripts/cao_native_sync.py 的解析错误响应。推荐读取完整 route 对象后通过标准 JSON 序列化写回，保留 rule 命令生成的原文及哈希；若宿主只能文本编辑，写后先运行 route check。

JSONDecodeError 保留稳定错误码，并补充文件路径、行、列、解析原因。文本替换失败后重新读取准确区域，不连续猜测字符串。任何失败均不变更已接受 route；修复后仍执行 check/propose。

本轮不新增通用 JSON 编辑命令。若上述修复后仍反复出现机械编辑失败，再单独评估领域专用更新接口。

## 交付顺序与回归

| 批次 | 可独立评审的产物 | 重点测试 |
| --- | --- | --- |
| A | 阶段限制明确有效条件；route 成功返回当前动作 | test_native_implementation_navigation.py、test_pi_route_guidance.py、test_native_route_sync.py |
| B | 压缩后恢复当前状态；保持子评审隔离 | test_host_lifecycle_contract.py、test_continuity_view.py、test_pi_adapter.mjs |
| C | 请求来源绑定与启动恢复拆分 | test_demo2_usage_flow.py、test_provider_restart.py、test_continuity_operations.py |
| D | 原生 SPEC 自足与声明依赖检查；JSON 诊断 | test_intake_route_recovery.py、test_route_inputs.py、test_native_route_sync.py |
| E | 默认列表和导航输出收敛 | test_agent_output_budget.py、test_review_upgrade_output.py、test_host_output.py |
| F | 有界续跑协议，依赖 B、C 的可靠来源与事件 | test_host_lifecycle_contract.py、test_pi_adapter.mjs，新增 test_session_continuation.py |

每批先加入对应故障回归并确认失败，再实现、运行定向检查。行为夹具使用临时仓库和脱敏的最小会话序列，不提交用户完整聊天或 demo 的运行状态。批次 F 必须保留“普通 unfinished Work 只提醒”的回归，只对满足新契约的场景增加续跑。

合并前完整验证：

```bash
make check
make test
npm run check:pi
npm run test:pi
python3 tools/release/build_release.py --check
```

模型级验收在隔离测试项目完成：查询现有功能→提出 JSON 工具→确认需求→创建 Work→原生 SPEC→接受路由→压缩→实现→原生评审→验证→关闭。另测只规划、暂停、等待回答、未知运行和 canContinue=false 均不会强制执行。首轮可先验证 A–E 的导航改善，再启用 F 验证一次纠偏及无进展时退出。

验收标准：恢复后保持开发目标；来源绑定正确；无失效必读依赖；路由接受不被误认成任务完成；默认输出合法且受限；原生评审不能绕过；不会因 unfinished 状态产生无限续跑。

## 升级和现场恢复

发布并升级技能及适配器后，按已有 host restart 协议确认已加载新代码。在 demo 上通过正常 bootstrap/next 恢复 Work 005，核对真实需求、SPEC 和已接受路由。修复设计引用时遵守原生 frozen Intent 的限制；若只在 Implementation Notes 补齐已确认内容，按修改后的实际字节重新绑定并刷新适用证据。只有真实需求变化才走 amend。

无需重新创建 Work、重跑技术选型、清空状态或伪造设计文件成功写入。现场恢复属于后续执行步骤，本文未对 demo 状态作修改。
