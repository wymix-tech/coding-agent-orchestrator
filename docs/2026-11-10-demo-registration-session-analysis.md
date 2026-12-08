# demo 注册功能会话：摩擦与卡点分析

分析来源：`/Users/wymix/.pi/agent/sessions/--Users-wymix-Projects-demo--/2026-11-09T00-56-42-923Z_01a1bdce-b4aa-7319-8c3a-39a0923decb7.jsonl`。

范围为第 627–1225 行，即用户提出“新增注册功能”之后；北京时间 2026-11-10 08:48:48–09:51:02，共约 62 分钟。行号均为原 JSONL 的物理行号。只读分析了会话、当前 Work 和相关实现，没有修改 demo 或运行新的业务测试。

## 结果与整体成本

注册功能最终交付，Work `002-requirement---2026-11-10-d99e5ff7` 为 completed。会话最后的真实工具结果显示 conformance、verify 和 done 成功，最终报告为 10 个测试通过。

这一段有 307 条 toolResult，其中 50 条 isError（约 16.3%）。包含 138 次 bash、93 次 read、25 次带 --help 的工具调用、8 次用户问答和两次上下文压缩。isError 混合了合理拒绝、接口误用及协议摩擦，不能全部算作 CAO 缺陷。两次压缩的 tokensBefore 分别约 255,786 和 255,636，不能相加当作实际计费 token；它们说明流程已两次撑满上下文。

## 1. 最高优先级：实施结果完成，CAO 交接仍不闭合

证据链：

- 第 816–817 行，09:12:13–09:17:53：同步 worker 实现完成并返回 9 个测试通过。
- 第 840 行：主会话 implementation_launch 已是 `finished: true`、`is_error: false`，但没有 child_session_id；runtime status 同时显示 unresolved effects 为 0。
- 第 838、846、862、870、882、889、919 等行：主会话测试、整理评审输入等动作仍被 CHILD_REQUIRED 拒绝。
- 第 974–994 行：尝试自然语言 evidence、/dev/stdin、数组 observations 等格式，分别被拒绝；最终写项目内 JSON、改 observations 为字符串，才 settle 成功，耗至 09:27:06。
- settle 只解除 launch 未决状态，没有产生 native_implementation，后续仍报 HANDOFF_REQUIRED。
- 第 1087–1088 行：再次派发实施 worker，返回完成；主会话再次被拦，需第二次 settle。
- 第 1111 行，09:41:43：通过已有 `--allow-unverified --reason` 例外继续，随后修补成功。当前 Work 仍无 native_implementation，workflow.unverified.allowed 为 true。

因此不能把它描述为“刷新会话后自动恢复”。最终交付带着明确的宿主观测例外。

代码对应 `implementation_handoff.initial_child_guard`：即使 finished，缺失 child 仍阻塞；`native_obligations.implementation_state` 又独立要求子会话证据。settle-launch 的职责与后者不同，所以用户会连续撞到两道门。

当前 Pi 配置已清空 CAO 默认子代理扩展，实施结果也确实未被绑定。结合实现判断，移除 reviewer 扩展注入后，实施交接仍依赖子会话观测，存在集成缺口。具体是启动配置未加载、插件未传递还是其他事件缺失，还需对子会话启动参数和事件作复现；主日志已足够确认状态闭环失败，不能单凭它断言唯一的事件丢失原因。

建议：为明确的实施委派提供可验证的 Host 结果关联和结束路径；检测无法观测子会话时提前暴露能力缺失，给出一条可执行恢复路径。不要重新给所有 reviewer 注入 CAO，也不要用自由文本完成声明替代实际执行证据。

## 2. 评审发现问题，却被引向“基线失败修复”

第 1014–1016 行评审发现 BCrypt 字节限制、Unicode 空白用户名、资料字段传递覆盖等问题。主会话 edit 被 HANDOFF_REQUIRED 拒绝后，尝试 `lifecycle repair --kind product`。

第 1054、1062、1068 行连续出现 FAILED_BASELINE_REQUIRED。几次 verification check 正常通过仍不能开启 repair，因为该接口处理的是“技术验证失败后的分类修复”，而当前是“测试通过但评审发现产品问题”。这是场景错配，不应通过故意制造失败基线解决。

建议：保持真实失败分类规则，同时让评审后普通修补沿既有原生任务继续，不依赖技术测试先失败。HANDOFF_REQUIRED 应指向实施观测缺失的恢复，不应把用户导向错误的基线修复接口。

## 3. 原生验收报告有明显的格式与快照循环

第 1125 行起，原生验证执行已成功；到第 1216 行才完成证据绑定。09:44–09:50 的重试依次涉及：

- 缺 checks/gates。
- evidence 需要非空数组。
- evidence 元素需要具体引用对象。
- 引用不是已观测执行输出。
- 三次 WRONG_SNAPSHOT。
- report-draft 同一 output 再执行时 OUTPUT_EXISTS。

第 1203–1216 行最终走通：先 report-prepare 注册输出，执行验证，report-draft 生成 pending 草稿，再编辑完整 checks 并绑定。

结合 `native_report_draft.py` 和 `acceptance_inputs.py`，提前注册报告输出关系到技术快照边界。晚写、未注册或手工移到执行目录的报告，可能改变输入快照；仅修改报告里的 code_snapshot 不能解决整个证据链。原生报告引用要求本身有价值，但导航未提前给出完整顺序，导致代理通过多次错误学习协议。

建议：从 next/bind 错误直接给出当前 Work 的 prepare → execute → draft → fill → bind 命令，并列明全部缺失 gate；支持在同一个草稿中添加多项 check，或明确一次性生成后编辑，不让用户靠第二次调用试出不可追加语义。

## 4. 无 Git 基线与伪 diff 降低了评审质量

第 649、655 行已确认项目不是 Git 仓库。第 861 行尝试把当前所有文件与 /dev/null 比较，受到实施交接拦截；之后改为手工写 diff。第 998 行的所谓 diff 包含 `@@` 和自然语言摘要，并非真实行级变更。

第 1003 行 Blind Hunter 明确指出输入不是可操作 unified diff。部分评审仍从完整文件发现了真实边界问题，但不能把整轮都视为基于准确变更集的复核。

建议：没有版本控制时，在实施前保存受控文件前像以生成真实差异；若缺少前像，明确执行当前文件审查及其局限，不把摘要包装成 diff。无需为了评审擅自初始化 Git。

## 5. Host 调度与 CLI 易用性仍有可减少的试错

- 第 1002 行一次发出三个独立 subagent 调用，第 1004–1005 行有两个被 Host 拒绝。随后改为一个 parallel workflow 才成功。这是 Host 调用限制，不是 CAO 评审票据门禁。
- 第 921 行 includeFinished 为无效选项；第 963 行把 mission ID 当作 run ID 查询失败，且所用 mission ID 还与实际返回值不同。应按结构化结果区分 mission、run、session。
- 第 957 行 `--input -` 被当文件名；/dev/stdin 对 review 输入可用，却被 runtime inspection 的项目内路径限制拒绝。不同命令的输入形式不一致。
- 09:03 已询问并获得 SPEC 批准，09:08 在 CAO approval request 建立后再次询问同样批准（747–748、781–786 行）。这是批准记录的时序不一致，不能推断用户两次改变了需求。
- 第 800 行计划写入被拒绝，第 806 行 TODO 仍被标为 completed；第 834 行读该计划才发现不存在。工具失败与任务完成状态未正确关联。
- 第 739–740 行纯 read_text/统计脚本被 NATIVE_ROUTE_REQUIRED 拦截；其他 shell 检查因未知副作用被当作潜在写入。应改善只读工具识别和替代指令，保持真实产品写入保护。

## 上一轮改动的效果

本轮实际调用使用项目内 CAO；没有证据显示主要执行再次回到开发仓库。新 announce/record 已运行，缺失或负面评审结果没有直接拦截 done，旧 prepare 调用得到退役说明。这两项方向生效。

但整体执行摩擦没有消失，而是集中到实施观测/恢复，以及技术验收报告的导航和快照边界。优先处理实施闭环，其次处理报告生成顺序和基于评审发现的修补路径；然后完善非 Git 输入、Host 调度及命令帮助。无需恢复 CAO 对 SDD reviewer、模型、提示词或评审结论的控制。
