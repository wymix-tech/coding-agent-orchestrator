# CAO Review Recovery and Agent Output Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** 消除评审修复期间的错误完成导航、无必要重审和手工协议元数据搬运，使代理获得可执行、完整且有界的下一步信息。

**Architecture:** 沿用现有评审、执行凭据和完成门禁；增加共享的只读阶段投影及命令前置条件判断。证据存储保持完整，编辑接口仅代管机械字段，代理仍负责判断、修复说明和验证断言。

**Tech Stack:** Python 3.10+、unittest、Pi TypeScript/Node.js；使用 UV 执行 Python 脚本。

## Global Constraints

- 本文保留设计与任务清单；实际实现、验证结果和边界见文末实施记录。
- 修复对象是 CAO；demo 是验证场景，不修改其业务代码或已完成的 Work。
- 核心规则保持 host/provider/技术栈中立，Pi 只负责工具传输及展示。
- 原始 reviewer 输出、内容身份、已发布判断版本和历史凭据不可静默覆盖。
- 执行成功不等于某条 finding 已修复，也不等于原生工作流已完成。
- SPEC 完成元数据变化仍可要求刷新完成凭据，但不能因此撤销有效代码评审。
- 不扩大构建目录、测试目录或任意 shell 的全局豁免。
- 新命令及字段均为本方案拟议接口，不是当前 CLI 已有能力。

## 1. 证据与归因

会话：`/Users/wymix/.pi/agent/sessions/--Users-wymix-Projects-demo--/2026-10-31T05-47-52-198Z_01a19080-0805-74bd-954e-6ca95559f72a.jsonl`。
2026-11-04 复核时共 402 行，最后消息为北京时间 22:40:08。行号指 JSONL 记录行。

| 证据 | 观察 | 归因 |
|---|---|---|
| 287 → 289 → 291 | 检查通过后推荐 bind；bind 返回 NATIVE_REVIEW_REQUIRED；代理重启 reviewer | 导航与门禁不一致，加上代理恢复选择错误；不能声称 CAO 强制重启 |
| 262–275 | classify 后改报告，生产写入触发 TRIAGE_STALE；diagnose 又建议 draft | 冻结保护正确，但状态诊断与纠正路径不足 |
| 242–247、296–299 | 改写冻结 prompt 被拒，恢复精确内容后成功 | 身份检查正确，参数搬运接口易错 |
| 304–325 | 猜测输出文件身份、手算哈希失败；重新 draft 后 classify 成功 | 现有生成机制有效，但后续编辑仍暴露大量机械字段 |
| 359–375 | 修复报告路径、哈希、缺失 reason、JSON 编辑反复出错 | 代理操作错误被当前报告编辑方式放大 |
| 264–267 | 测试修改允许，生产修改被 TRIAGE_STALE 阻止 | scaffold 例外复用到评审阶段，导致门禁不一致 |
| 391–401 | SPEC done 后 refresh_code_review=false；刷新执行凭据、bind、verify、done 成功 | 既有完成连续性修复生效，必须保留 |
| 395 | bind 输出 115643 bytes；Pi 保留 51200 bytes，lastLinePartial=true | 输出协议缺乏端到端大小保证，代理收到不完整 JSON |

最终定向 10 项、全量 Maven 31 项测试通过，Work completed。成功关闭不能抵消中途重复评审与恢复成本，也不能把整个链路描述为死锁。

## 2. 根因与方案选择

### 2.1 导航层没有共享的阶段语义

`scripts/native_execution.py:execution_guidance` 在 fresh 分支直接生成 bind。
`scripts/lifecycle_contract.py:binding_command` 实际先调用 prerequisites。
`scripts/native_obligations.py:review_state` 将未 passed 的情况统一为 NATIVE_REVIEW_REQUIRED。
`scripts/review_guidance.py:enrich_review_output` 对 diagnose 只依据 completion_ready 推荐 draft；它与 status 使用的完整性检查不同。

问题不是少一句提示，而是多个入口分别推导“下一步”。增加只读、无副作用的阶段投影，由 next/status/diagnose/执行回执/失败响应共同使用；执行入口仍在事务中重新验证，避免导航后的状态变化绕过门禁。

### 2.2 机械字段与语义判断混在一个可编辑报告里

生成草稿已经能正确选择来源，但代理仍能重写完整 source、hash、path、snapshot。应提供结构化编辑入口，CAO 计算身份字段，代理只提交语义判断及明确选择的文件/执行引用。不能自动把一次成功测试映射成所有 finding 的修复证据。

### 2.3 输出压缩只有字段启发式，没有完整响应预算

`scripts/cli_output.py:agent_view` 使用部分键名压缩；bind 直接返回 evidence record，包含完整 domains、inputs、provenance。Pi 设置 agent 模式，但仅靠默认环境变量和局部压缩不足以保证响应不截断。需要同时验证模式实际生效和 evidence 结构投影；不要为缩短输出删除底层指纹记录。

### 2.4 选择

1. 只补提示文本：成本最低，但不同入口仍会分歧，不推荐。
2. **共享阶段判断 + 结构化报告编辑 + 有界输出：推荐。** 保留现有协议，针对本次暴露的边界修复。
3. 重写整个工作流状态机：迁移风险大，本次没有必要。

## 3. 目标协议

### 3.1 只读阶段投影

拟新增 `scripts/review_progress.py`，接口 `review_progress(repo, work) -> dict`。
返回 `phase`、`reason`、`layers`、`preserve_review`、`blocking_details`；不写状态、不调用展示导航、不触发子代理。

| phase | 意义 | 下一步 |
|---|---|---|
| implementation | 原生实现未完成且无可继续的评审 | 原生 Implement |
| review_missing | 到评审阶段但缺 ticket | prepare/launch |
| review_running | reviewer 未交付 | inspect/wait；不得重复 launch |
| classification_pending | 原始结果已交付，尚未分类 | draft → 完成判断 → classify |
| repair_pending | 所有必需层已分类，修复待完成 | 修复、执行检查、填写 resolution |
| review_submit_pending | 当前 resolution 已通过检查且仍新鲜 | submit/resolve |
| review_passed | 所有必需层通过 | 原生 finalize / 完成条件检查 |
| recovery_required | 来源或冻结记录完整性失败 | 精确恢复或受控判断修订 |
| loopback_required | 意图/规格缺口 | 原生 loopback |

多层结果按各层投影，不能因一个层已 classified 就开放全局 patch；完整性失败优先于普通 pending。旧 NATIVE_REVIEW_REQUIRED 可作为兼容字段保留，新增细分 reason，第一方消费者切换到 phase。

### 3.2 执行回执与完成绑定分开

执行响应同时返回执行事实、可用证据引用和流程下一步：

```json
{
  "ok": true,
  "execution_status": "passed",
  "review_phase": "repair_pending",
  "evidence_usage": ["review_resolution"],
  "completion_bind_ready": false,
  "preserve_review": true
}
```

只有完成绑定前置条件满足且凭据新鲜时才推荐 bind。评审修复阶段提供 execution ID 与 canonical report，指向当前 resolution；原生未 finalize 时指向 finalize。阻止 bind 的响应也返回同一份结构化恢复指令。

实现时拆开“状态评估”和“附加 next_commands”：不得让 execution_guidance → prerequisites → evidence_state → explain_receipt → execution_guidance 形成循环。现有 pre_verification 短路需测试确认，不能仅依赖碰巧不会递归。

### 3.3 结构化报告编辑

拟增加统一 `cao sdd review report-update --layer L --report P --patch-file U`，U 仅允许：

- finding ID、判断、处置、理由；不得修改 raw finding 内容。
- resolution 的 finding ID、实际变化路径与 reason。
- 验证种类、assertion、observed、明确选择的 execution ID 或 manual 证据路径。
- 必须包含预期报告版本/摘要，防止覆盖并发编辑。

CAO 填入当前 hash、snapshot、canonical refs；检查来源属于当前 Work、层及有效执行。未知字段拒绝，失败不写文件，成功原子写入新草稿版本。允许草稿不完整，但不得自动通过 report-check 或 submit。

refresh 保留人的判断与说明，将过期断言标成需重新确认，不自动更新哈希来伪装已重新验证。批量导入路径继续支持，但服从相同校验。

### 3.4 分类纠正与重审边界

classify 前完成对 reviewer 指控的核验；原始 reviewer 判断不等于事实。
新增显式 amendment 流程：保持 raw、reviewer、run_id、frozen inputs 不变，生成判断版本 N+1，要求 old revision、修改理由和证据。
若报告已被手工破坏，先从已保存版本恢复，再提交 amendment，不能把被篡改文件当权威。

- 已分类未提交：重新验证全部判断；失效受影响 finding 的 resolution 和 report-check 结果。
- 已 passed：本期拒绝 amendment，提示明确 reopen/restart；避免扩大完成后回退协议。
- 意图或原始输入发生实质变化：仍走原生 loopback/re-review。
- 仅修复代码变化：应优先续接 classified 修复流程，不能把它一概当作重开 reviewer 的理由。

对显式 restart 增强提示和审计：classified + 仅修复代码变化时，默认返回 continuation；真正需要替换票据时要求 restart reason 并保留历史。修复现有“输入完全相同才要求原因”的不足，但不禁止有根据的独立复审。

### 3.5 Agent 输出契约

agent 模式输出预算目标为 UTF-8 序列化后 24 KiB，低于本次 Pi 50 KiB 限制。摘要保留 ok/error、work/run/layer、phase/reason、freshness、canonical refs、首要 blocker 和完整可执行 next_commands。
manifest/history 使用 count、digest、有限样本和 inspect 指令；完整数据通过 full-json 或分页 inspect 读取。不得按字节硬切 JSON、截断 argv，或丢弃错误退出码。
优先压缩解释性详情；若单个合法命令本身超过预算，改为返回短 inspect 入口及明确的 oversized 标记，不能返回损坏命令。
报告作者接口与 host 协议不套用通用摘要，以免删掉协议必需字段。

### 3.6 Scaffold 例外按门禁范围授权

将“允许建立验证基础设施”和“允许修改待评审产品/测试”分开。
baseline 初始化阶段保留当前必要脚手架路径；进入评审后，产品测试同样受 classification/integrity/loopback 规则约束。
多目标写入只要包含不允许目标就整体拒绝；未知 shell 不借测试目录获得放行。规则基于用途与阶段，不追加 Java/JS/Python 目录特例。

## 4. 实施任务与验收

### Task 1 — 统一阶段投影与恢复原因（P1）

**Files:** 新增 `scripts/review_progress.py`、`tests/test_review_progress.py`；修改 `scripts/native_obligations.py`、`scripts/review_guidance.py`、`scripts/native_review_navigation.py`；更新 `release-manifest.txt`、`docs/cao-module-structure.md`。

- [x] 用表驱动 unittest 覆盖 missing/running/collected/classified/passed/stale/loopback 及多层混合状态；先运行确认缺少接口失败。
- [x] 从已有完整性、原始交付、分类状态提取投影；status/diagnose/next 使用同一评估，保留现有 first-implementation 行为。
- [x] 断言 classified 状态的 diagnose 不返回 draft/classify/restart；triage stale 返回具体受损引用，不建议覆盖重起草。
- [x] 运行 `uv run --no-sync python -m unittest tests.test_review_progress tests.test_review_guidance_commands tests.test_native_implementation_navigation -v`；保留独立回归覆盖。

### Task 2 — 执行导航与绑定入口一致（P1；依赖 Task 1）

**Files:** `scripts/native_execution.py`、`scripts/lifecycle_contract.py`、`scripts/cao_completion.py`；新增 `tests/test_execution_phase_guidance.py`。

- [x] 构造 classified + 成功执行场景：要求返回可引用凭据但没有 bind；用当前实现确认失败。
- [x] 抽取无导航副作用的完成前置条件评估；execution_guidance 与 binding_command 共用它，调用者负责装配命令。
- [x] 覆盖评审待提交、原生未完成、凭据过期、所有条件满足、其他 blocker 五种场景；相同状态下建议命令不得被同一前置门禁拒绝。
- [x] 加入评估调用次数/无递归回归，确认只读诊断不修改 Work；运行 `uv run --no-sync python -m unittest tests.test_execution_phase_guidance tests.test_receipt_explanation tests.test_review_lifecycle_continuity -v`；保留独立回归覆盖。

### Task 3 — 绑定响应与通用导航输出预算（P1，可独立交付）

**Files:** `scripts/cli_output.py`、`scripts/cao_cli.py`、`hosts/pi/coding-orchestrator.ts`、`tests/test_review_upgrade_output.py`、`tests/test_pi_adapter.mjs`；新增 `tests/test_agent_output_budget.py`。

- [x] 合成上千文件、长路径及中文元数据的 bind/execute/status/next 响应；断言 UTF-8 字节预算、JSON 可解析、关键字段和退出码保留。
- [x] 使用结构化 evidence 投影、受限样本及最终预算检查；调查并覆盖 agent 环境变量继承、显式 flags 优先级，避免将所有输出强制改成摘要。
- [x] 比较 full-json 与持久化证据内容一致；验证错误响应不被误写成成功，完整命令未被截断。
- [x] 运行 `uv run --no-sync python -m unittest tests.test_agent_output_budget tests.test_review_upgrade_output -v`、`npm run check:pi`、`uv run --no-sync npm run test:pi`；保留独立回归覆盖。

### Task 4 — 阶段限定的 scaffold 例外（P1，可独立交付）

**Files:** `scripts/cao_tool_policy.py`、`scripts/cao_host_events.py`；新增 `tests/test_review_scaffold_scope.py`。

- [x] 复现同一 TRIAGE_STALE 状态下测试写入允许、产品写入拒绝；写入不同语言测试路径应得到相同策略结果。
- [x] 将例外绑定到 baseline/setup 门禁；评审门禁不复用宽泛目录豁免。
- [x] 覆盖 baseline 缺失时允许建立真实测试、classified 完整时正常修复、stale 拦截、混合目标整体拒绝、未知 shell、符号链接逃逸。
- [x] 运行 `uv run --no-sync python -m unittest tests.test_review_scaffold_scope tests.test_review_launch_host_policy -v`；保留独立回归覆盖。

### Task 5 — 结构化报告更新（P2；依赖 Task 1）

**Files:** 新增 `scripts/review_report_editing.py`、`tests/test_review_report_editing.py`；接入 `scripts/cao_cli.py`、`scripts/cao_workflow_commands.py`，复用 `scripts/review_resolution.py`、`scripts/review_diagnostics.py`、`scripts/review_guidance.py`；更新协议文档及 release manifest。

- [x] 测试 patch 只接受语义字段，拒绝改 raw/source/hash；无效字段、错误 finding、跨 Work receipt、并发版本冲突均不写文件。
- [x] 实现 report-update：解析补丁、选择当前身份、执行局部校验、原子保存草稿；字段错误返回 JSON path、finding ID、expected/actual 和恢复命令。
- [x] 用删除文件、特殊字符路径、多个执行回执、失败/过期执行和 manual 检查验证引用构造；refresh 不自动确认旧断言。
- [x] 运行 `uv run --no-sync python -m unittest tests.test_review_report_editing tests.test_review_resolution tests.test_review_report_validation tests.test_review_report_registry -v`；保留独立回归覆盖。

### Task 6 — 审计式判断修订与续接优先（P2；依赖 Task 1、5）

**Files:** 新增 `scripts/review_amendment.py`、`tests/test_review_amendment.py`；修改 `scripts/review_dispatch.py`、`scripts/cao_cli.py`、`scripts/cao_workflow_commands.py`、`scripts/review_guidance.py`；更新 release manifest。

- [x] 场景：reviewer 提供错误校验结果，协调者分类后发现反证；amend 保留 run/raw，产生新判断版本，原版本仍可检查。
- [x] 实现显式 revision + reason + evidence 校验；仅失效受影响修复声明，重新执行整体提交校验；passed 状态拒绝修改。
- [x] 覆盖 classified 后代码修复再请求 restart：无明确替换理由时续接当前 round，有原因时保留审计及旧 ticket；意图变更仍走 loopback。
- [x] 运行 `uv run --no-sync python -m unittest tests.test_review_amendment tests.test_review_resume tests.test_review_round_integrity tests.test_review_lifecycle_continuity -v`；保留独立回归覆盖。

### Task 7 — Host 精确提交冻结任务（P2；在报告入口稳定后）

**Files:** `scripts/delegation_adapters.py`、`scripts/review_packages.py`、`hosts/pi/coding-orchestrator.ts`、`tests/test_review_launch_host_policy.py`、`tests/test_pi_adapter.mjs`。

- [x] 先验证 Pi 当前子代理工具能否接收 task/prompt 文件引用；不可假设插件有未声明能力。
- [x] 若支持，由适配器根据 ticket 读取并校验冻结包，发送原文；若不支持，保留精确 payload 获取与差异诊断，不放宽 prompt_matches，也不创建第二套子代理执行器。
- [x] 回归日期改写、单字符变化、路径缺段、重复启动、过期输入、当前 reviewer 已绑定；正确任务仅启动一次。
- [x] 运行对应 Python 测试与 Pi 类型/适配器测试；保留独立回归覆盖。

### Task 8 — 会话链路回放与发布验证（依赖前述交付）

**Files:** 新增 `tests/test_review_recovery_journey.py`；更新 `references/` 中对应评审操作说明。

- [x] 用临时仓库复现：实现 → reviewer → 分类 → 修复 → 成功检查 → resolution → submit → SPEC done → 刷新完成凭据 → bind → verify → done。
- [x] 断言 reviewer 仅一轮；SPEC 元数据更新后 refresh_code_review=false；每步 next_commands 与对应门禁一致；导航响应不超预算。
- [x] 插入 malformed JSON、triage 修改、失败执行、跨 Work 凭据、真实意图变化等负例，确认门禁未放松。
- [x] 执行 `uv run --no-sync python -m unittest discover -s tests -v`、`uv run --no-sync python -m compileall -q scripts tests`、`npm run check:pi`、`uv run --no-sync npm run test:pi`、`uv run --no-sync python tools/release/build_release.py --check`。
- [x] 明确区分 sandbox 限制与逻辑失败；记录实际通过数量及未运行检查。完成代码评审；本轮保留工作区变更，不自动提交、推送或替换 demo 安装。

## 5. 交付顺序及成功标准

第一批 Task 1–4 先解决直接误导航、信息截断和门禁不一致；第二批 Task 5–7 减少手工编辑和恢复成本；Task 8 随每批增加回归，最终整体运行。

验收以“同一有效 reviewer 可贯穿修复与完成”“推荐指令在相同状态下可通过对应前置门禁”“代理无需复制身份哈希”“错误可按字段局部恢复”“摘要完整可解析”为准，不以 demo 最终 done 作为唯一成功指标。

尚不能从一条会话推断所有 provider/host 都有同样表现，因此核心回归使用中立状态模型，Pi 加传输集成验证，其他 host 保持现有协议兼容。


## 6. 实施记录（2026-11-05）

### 已交付

- 共享 `review_progress` 投影接入状态、诊断和生命周期导航；首个实现阶段不受影响。旧 broad reason 保持兼容，第一方下一步使用细分 reason/phase。
- 执行成功与绑定就绪分离；回执返回 `execution_status`、`review_phase`、`evidence_usage`、`completion_bind_ready` 和 `preserve_review`。执行导航与 bind 共用只读 prerequisites。
- Agent 输出预算 24 KiB，保留短的有效命令、错误原因、当前 Work 和完整证据引用；清单压缩不改变持久化证据。独立审查发现的“大 blocker 丢失有效命令”已修正并复审通过。
- 初始 scaffold 仍可在路径评估前建立；开始评审后，测试与生产写入共享分类和完整性门禁。
- `report-update` 支持 `--patch-file` / `--patch-json` 二选一；输入仅语义字段，身份哈希由 CAO 填充。draft/update/amend 输出当前报告 sha256，支持并发版本检查。
- `amend` 保留原始 triage、reviewer、run 和输入身份，创建新判断版本；刷新 resolution 时仅清除受影响修复。passed 评审仍拒绝直接 amendment。
- 冻结任务身份检查保留；不匹配时给出精确 prompt 路径、首个差异行和摘要，失败不消耗启动配额。
- 新增完整 CLI + Pi pre-tool 回放：语义更新 → 分类 → 修复 → 检查 → submit → SPEC done → 刷新执行 → bind → verify → done；reviewer ID 和绑定全程不变。

### 实施细化

1. 全局只读阶段不运行 report-check，也不持久化一个可能过期的检查通过缓存。只有成功的显式 report-check 响应标记 `review_submit_pending`；普通 status 保守保留 `repair_pending`。这避免执行凭据诊断重新进入提交校验形成递归。
2. inline `--patch-json` 避免分类门禁关闭时先写补丁文件；文件接口仍支持。原始 reviewer 信息不允许通过任一入口重写。
3. 已检查 demo 的注册适配器和安装的 pi-subagents schema：公开 task 为字符串，没有 prompt_file/task_file 参数。因此采用方案允许的精确 payload + 差异诊断路径，不虚构插件能力或另建执行器。
4. release-manifest.txt 已包含 scripts/*.py 和 references/，新增模块及指南自动纳入，无需重复列举；release check 当前为 219 文件。
5. 工作继续在用户已有 `chore/uv-script-execution` 分支；代码未提交、推送或部署至 demo。AGENTS.md 未修改。

### 验证与限制

主流程 Python 检查通过 UV 执行，使用 `TMPDIR=/private/tmp` 避免 macOS `/var` 路径别名造成旧 fixture 的脚本路径识别错误。

- 完整 unittest discover：1547 项，1092.318 秒；首轮 6 失败、4 跳过。没有把这轮记录为全绿。
- 其中 4 项与恢复导航有关：修正失败票据恢复指引、保留输入过期描述，并更新冻结证据损坏应恢复而非重启的断言。最终关联回归 **183 项全部通过**（104.794 秒），覆盖全部这些用例及本轮新模块。
- Maven 真实工具链用例首次使用默认 JDK 27，与 fixture 声明的 JDK 17 不符；指定已安装 Microsoft JDK 17 后单独复验 **1 项通过**（12.969 秒），未修改系统 Java 配置或降低测试要求。
- 进程取消用例仍失败：预期退出码 130，实际 125，原因是 `VERIFICATION_PROCESS_CLEANUP_FAILED: Operation not permitted`。在沙箱外重试，并从修改前 HEAD `5e804070e5456d0414d98ec1f686e8d06a130ea9` 导出独立临时副本复现同样错误。此项是既有进程清理/权限问题，本方案未改写取消协议。
- 4 项跳过分别为缺官方 BMAD 源码、已安装 console CLI 时不适用的 fallback、缺 Go、缺 Gradle。
- Pi 最终重复检查 **39 项全部通过**，无失败或跳过。
- TypeScript check、Python compileall、release check（219 文件）、git diff --check 均通过。
- 独立代码审查：1 项 Important 输出边界问题已修复并复审，未建立其他未解决 Critical/Important 发现。

验证日志：`/private/tmp/cao-nov4-full-tests.log`、`/private/tmp/cao-nov4-final-focused.log`、`/private/tmp/cao-nov5-maven17.log`、`/private/tmp/cao-baseline-cancel-nov4.log`、`/private/tmp/cao-nov5-final-pi.log`。审查记录：`/private/tmp/cao-final-review-nov4.md`。
