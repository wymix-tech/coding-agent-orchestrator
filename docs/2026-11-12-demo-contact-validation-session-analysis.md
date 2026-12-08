# demo 2026-11-12 会话分析：联系方式校验的恢复、评审和收尾

今天的联系方式校验 Work 已正式完成；最需要改进的是恢复提示把“继续”导向重新 intake，以及评审输入和 finding 分流的可靠性。测试和 CAO 完成记录确实成功，但仍有一个被错误驳回的联系方式边界问题。

## 分析范围与证据

时间采用 Asia/Shanghai。本次读取两段今天新建的 Pi 主会话、六份 reviewer 会话、demo 当前 Work、原生 SPEC、执行日志和 Surefire XML，并对照 demo 实际安装的 CAO 实现。

- 短会话 A：[原始 JSONL](/Users/wymix/.pi/agent/sessions/--Users-wymix-Projects-demo--/2026-11-12T00-59-10-295Z_01a1cd44-0855-742d-b7df-ea94cabf02b9.jsonl)，11 行。
- 主会话 B：[原始 JSONL](/Users/wymix/.pi/agent/sessions/--Users-wymix-Projects-demo--/2026-11-12T01-00-05-794Z_01a1cd44-e122-73b6-827c-2830381709de.jsonl)，167 行。下文未另说明的 L 行号均指 B 的物理行号。
- Work：`004-requirement---2026-11-11-c7628dc3`，需求是昨天创建的“用户联系方式格式校验”，策略为 `provider-owned-v1`，生命周期合同为 2。
- SPEC：[spec-user-contact-validation.md](/Users/wymix/Projects/demo/_bmad-output/implementation-artifacts/spec-user-contact-validation.md)。
- 分析提取文件、评审输入和 Java 复现程序保存在 `/private/tmp/cao-20261112-analysis/`。

demo 本地 CAO 安装清单 digest 为 `e7cf4817cfc18b12d85d086e8ea806788bb0a5a393ae8a573202876ffc4cc7b2`。239 个清单文件的当前哈希全部匹配；相关 `cao_host_events`、`cao_work_commands`、`native_report_draft`、`native_reports`、`lifecycle_contract` 和 Pi adapter 与分析时开发仓库内容一致。

本次未修改 demo 的代码、SPEC 或 `.orchestrator/` 状态，未重新执行 Maven 或关闭 Work。额外验证仅包括：解析已有日志/XML、检查 reviewer 实际读到的 diff、推导门禁集合，以及将当前三个领域源文件和独立 Java 探针编译到临时目录后执行。

## 实际结果与成本

L157 的 conformance、L159 的 verify、L161 的 acceptance status 均成功；L163 的 `cao done` 返回 `ok: true, status: completed`，完成时间为 09:15:50。当前 Work 的 verification 是 passed，三个项目检查分别是编译、框架加载和全量测试。

真实 Maven 捕获回执 L133 观测到 22 项测试；现存五份 Surefire XML 合计也是 22 项，失败、错误和跳过均为 0。这里确认的是会话当时的验证结果，不等于本次分析重新运行了整套测试。

主会话从用户 09:00:11 的“继续”到 09:16:00 最终答复，约 15 分 49 秒。共有 87 条 toolResult，其中 11 条 `isError`，约 12.6%；包含 37 次 bash、26 次 read、10 次 edit、3 次 write。8 次工具调用包含 `--help`。两轮同步三路评审共启动六名 reviewer，没有问答工具等待，也没有 compaction。

| 时间 | 进展与成本 |
| --- | --- |
| 08:59:30–09:00:00 | A 收到“继续”，随后发生传输错误和请求中止，未执行工具 |
| 09:00:11–09:02:38 | B 恢复资料、重复 start、确认无 Git、准备第一版评审输入 |
| 09:02:38–09:05:11 | 第一轮三路评审，约 2 分 33 秒 |
| 09:05:56–09:07:35 | 重写和多次修补手工 diff |
| 09:07:35–09:10:28 | 第二轮三路评审，约 2 分 53 秒 |
| 09:11:13–09:12:53 | 补充测试、修正 JDK、分流 findings、完成原生工作流 |
| 09:13:11–09:15:51 | 捕获执行、声明和绑定证据、正式检查、关闭 Work |

两次评审调用等待合计约 5 分 26 秒；从最初写评审输入到第二轮结果约 8 分 20 秒。评审发现了有效的测试缺口，这段时间不能全部算作浪费，更不能全部归因于 CAO 门禁。

## 1. 高优先级：恢复提示同时要求继续 Work 和重新 start

B 的 L4、L7 已注入同一个 active Work、昨日实现摘要、无 blocker、原生 SPEC 和继续评审/验收/收尾的动作。L7 结尾却又追加了：

> Select the actual development request with cao start --request-source <id>.

用户本轮仅说“继续”。代理在 L15 按这个提示执行 start，L16 得到 `REQUIREMENT_SELECTION_REQUIRED`，候选集还混入 `_bmad/render/` 下的流程说明和 README；L19 指定原需求重试，L20 又得到 `WORK_ITEM_ALREADY_ACTIVE`。直到 L21 改用 next 才回到原任务。

根因在 [cao_host_events.py](/Users/wymix/Projects/coding-agent-orchestrator/scripts/cao_host_events.py:365)：主会话只要有 `latest_user_source` 就追加 start 提示，没有区分已有 Work 的继续执行和新需求选择。`cao_work_commands.py` 又先解析需求文件，之后才检查已有 active Work，因此第一次错误没有直接把恢复会话引回当前任务。

这是可由原始注入内容和代码共同确认的导航冲突。改进应优先使已有 Work 的继续请求指向当前动作；实际出现新需求或明确重绑定时才进入 intake。需求候选还应避免把 SDD 安装和渲染说明呈现成用户需求。不要把所有新输入都自动绑定为当前需求，也不应通过 replace 或重建 Work 消除这两次报错。

## 2. 高优先级：手工 diff 污染两轮评审，分流又驳回了真实问题

项目没有 Git。L26、L29 两次 Git 检查失败；L43 的目录结果进一步确认没有 `.git`。原生 review 指令允许在无 VCS 时尽力判断变更，但本轮没有拿到可验证的修改前像。

L52 将中文功能摘要写成 `.diff`：内容有不带范围的 `@@`，后续文件头被加上 `+`。第一轮的 blind 和 edge reviewer 因而把摘要当成 Java 源码并报告编译失败。verification-gap reviewer 则实际读取源码和测试，给出了更新 API、重建和构造归一化三个有效覆盖缺口。

代理之后共三次 write、四次 edit 操作这个临时 diff，其中两次 edit 失败。第二轮仍含额外 `+`、省略号测试体和不匹配的 hunk 范围。读取子会话中 reviewer 真正拿到的字节后，`git apply --numstat` 对第二轮输入返回 `corrupt patch ...:23`。第一轮输入却返回成功且只识别出一个文件的 `0/0` 改动，说明只检查解析退出码也不足以确认评审覆盖。

L113 的 triage 把这些结果归因于 reviewer 对 `++` 和省略号的误解。但实际 `User.java` 的 import、if 行并没有额外的源码 `+`，测试文件也没有省略号；这些字符由主会话构造评审材料时引入。可以驳回“实际项目因此不能编译”的结论，但应同时承认并修正评审输入失真。

更严重的是 L81 的 edge finding：控制字符被 trim 成空字符串后，领域模型可能保存空字符串而不是 null。L113 将它判为 false，理由是 reviewer 引用了不存在的 `normalized.isEmpty()` 守卫。该字段实际给出的是建议守卫，仅凭守卫不存在不能推翻 finding 描述的结果。

本次使用 Java 17 将当前 `User`、`ContactFormatUtils` 和 `InvalidUserException` 源文件编译到临时目录，用单个 U+0000 字符分别调用工具类和 `User.create`，实际输出为：

```text
raw.isBlank=false
trim.length=0
direct.email=false
direct.phone=false
user.email.isNull=false, length=0
user.phone.isNull=false, length=0
```

原因是 [User.java](/Users/wymix/Projects/demo/src/main/java/org/wymix/demo/user/domain/model/User.java:77) 先对原值调用 `isBlank`，再 trim，随后工具类把 trim 后的空串视为允许的未填写值，最后领域模型返回了空串。这个结果与 reviewer 描述一致。是否将此输入拒绝或归一化为 null，仍应由原生需求语义决定；本报告确认的是工具类与领域路径不一致，以及原 false 判定缺少反证。未对 HTTP 层和持久化路径另作复现。

改进重点应放在 SDD/Host 评审输入和 triage：无前像时明确按真实文件做现状审查，保留文件列表和内容；有前像时机械生成 diff，检查文件覆盖和内容一致性。验证 finding 时针对其触发条件和结果，不能用建议修复代码不存在来否定结果。无需为此增加 CAO reviewer 许可门禁。

## 3. 中优先级：JDK 和已配置检查入口未在恢复后复用

L98 的定向测试成功后，L100 直接执行 `mvn -q test`。L101 明确失败于 `ApplicationTests.contextLoads`：要求 Java 17，实际 Maven 使用 Java 27。L103 的 `java -version` 是 17，但 L105 的 `mvn -version` 是 Homebrew Java 27，说明 Java 可执行文件和 Maven 所选运行时不同。

L107 显式设置 JAVA_HOME 后全量测试成功。项目实际早已有设置 JDK 17 的 test wrapper：`.orchestrator/scripts/verification/root/check-773d523a94ff7df475ec.py`。

L125 随后把另一种带绝对 JDK/PATH 的 Maven 拼写交给 lifecycle execute，L126 被 `NATIVE_EXECUTION_COMMAND_UNBOUND` 拒绝。该响应已经列出可用 wrapper 和 next_commands；代理这次在 L127 读取 wrapper、L132 使用它捕获，L133 成功，未再改写 SPEC 来接纳机器环境命令。

这部分主要是恢复时遗漏已有项目执行入口。可把已配置的验证命令纳入恢复时的可执行导航；保持项目选定 JDK 和 runner，不需要放宽未绑定命令检查。

## 4. 中优先级：显式扩大 bind 门禁，造成可避免的补报告循环

L138 使用默认 report-draft，L139 返回 `integration_verification` 和 `sdd_acceptance` 两个待判断检查；L140 记录结果后成功。L142 却额外指定了 `--gate tests --gate verification`，L143 因 `tests` 缺少检查记录而失败。L144–L147 再生成和确认 tests 声明，L148 第二次 bind 才成功。

代码核对和日志中的集合计算得到：

| 集合 | 内容 |
| --- | --- |
| Work required_gates | tests、verification、integration_verification、sdd_acceptance |
| 默认 draft 的原生门禁 | integration_verification、sdd_acceptance |
| Maven 日志观测覆盖 | verification |
| 默认 bind 的原生门禁缺口 | 无 |
| 显式请求四门禁后的缺口 | tests |

因此不能把这次错误定性为默认 draft 漏项。`native_report_draft.py:49` 与 `lifecycle_contract.py:453` 使用相同的原生门禁集合，tests 另有项目基线检查。默认 `bind --report <revision>` 无需重复指定四个门禁；这是根据实际代码和错误内容确认的覆盖关系，本次没有在 demo 上重跑 bind。

可改进 [native_reports.py](/Users/wymix/Projects/coding-agent-orchestrator/scripts/native_reports.py:273) 的失败导航：解释哪些门禁来自用户显式参数、哪些已由项目基线负责；确需额外原生声明时给出 draft 的具体操作。不要默认把所有项目门禁塞入原生报告，也不要自动把待判断项标为 passed。

## 5. 中优先级：完成记录里没有六次真实评审的元信息和结果

两轮 reviewer 的调用和结果在 Host 日志中真实存在，SPEC 也保存了 triage。但主会话没有执行 `sdd review announce` 或 `sdd review record`；L163 的完成响应中 reviews 为空、history_count 为 0。

项目安装指南要求主会话在启动评审前 announce、返回后 record，并支持通过 stdin 传 JSON。当前实现允许补录，评审记录保持 informational；本次缺失影响跨会话可追溯性，不影响已成功的技术验证，也不能据此说没有做过独立评审。

可将记录动作融入 SDD 主会话的评审步骤，保留实际轮次、输入来源、结论和失败情况。修复应完善记录导航，继续由 SDD/Host 决定 reviewer、分类和重试。

## 外部故障与已改善的行为

A 第 8 行是 provider transport 的 WebSocket error，发生在消息流开始前；第 10 行为 `Request was aborted`。没有工具执行或未知写入证据，不能归因于 CAO 写入门禁，也不能从 aborted 推断是谁取消了请求。CAO 随后保存 handoff，B 仍恢复原 Work。

本轮没有观察到昨天的 shell/PATH 被当作非法冲突路径、仓库外临时文件并行写冲突、WRONG_SNAPSHOT 循环或重复 done 失败。这里只能说明本轮未再触发；尤其 done 只调用一次，不能据此验证幂等修复。

已有改进得到实际使用：未绑定命令错误提供了可运行的 next_commands，主会话复用了已配置 wrapper；托管 report-draft → report-record → bind 保持同一代码快照，没有手改派生状态；done 成功后给出了交付说明。

后续优先处理恢复提示冲突、评审材料真实性和已复现 finding 的重新分流；再完善验证入口与 bind 修复导航、评审记录留存。CAO 的完成状态应继续表达“当前声明和技术证据满足合同”，评审结论是否正确仍需回到原始输入与实际行为验证。
