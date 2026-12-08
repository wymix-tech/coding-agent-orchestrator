# C/D：原生契约、请求连续性与有界上下文

日期：2026-11-06。用户已要求继续实施既有方案 C/D，沿用当前目录，不自动提交或部署。A/B 已有 309 项 Python、46 项 Pi 回归通过，本批保留这些修改。

## C：契约统一

### context 路径

frontmatter context 同时接受仓库相对路径与精确 `{project-root}/` 前缀。只解析这一个原生占位符；未知占位符、逃逸和仓库外符号链接被拒绝；不展开环境变量或 shell。保留 Spec 原始字节，错误同时指出声明路径与解析目标。普通 Markdown 链接以 Spec 所在目录为基准，并兼容既有仓库相对引用；显式 ../ 链接只按文档相对解析，不退回其他文件。

### 选项证据与初始化

继续使用已观察的实际问卷结果。证据必须关联 host/session/tool call 与具体 question/option；重复标签若不能确定问题则不附加描述。只记录被选中的选项，不能从未选候选项制造授权。架构目录输出可直接用于提问的 label/description，描述含精确 rule_id。初始化导航只推荐与已接受 language/build/test 兼容的 setup rule，不将 architecture rule 作为 setup rule；未知栈继续显式计划，不静默选型。保留逐项身份询问和原始字段来源。

### 请求跨重启恢复

显式 `--request-source` 与默认恢复使用相同验证。跨会话安装恢复要求匹配的原始 pending source，且新会话具有真实 provider 资源重载观察；不能仅凭同一 host 或“继续”接管来源。无宿主身份的文件式 start 保持 requirement-file 来源。已创建 Work 的原请求继续保留；如需显式绑定同一原来源到新接收会话，必须有当前 Work/requirement/generation 的实际 handoff reception 记录。关联只证明来源和接收，不证明审批或续跑授权。

## D：Spec 就绪诊断与有界执行上下文

### Spec

机械检查仍由已有 context、Open Questions、意图 hash 与原生批准负责。新增只读、定位到行的未决细节诊断，识别 frozen intent/业务验收正文中“待确认”“按确认后的规则”等高信号空白，跳过代码围栏和注释。诊断永远是 warning，不以关键词直接产生审批/完成结论或新的硬门禁。通过 route check/propose/state/approval 的既有输出暴露，指导原生规划/业务评审解决具体输入、约束和可测试错误行为。

### 输出

默认超预算输出给出有界、完整的定向 next 查询，不再自动引导 status --full-json；完整 JSON 仍由显式参数获取。保留错误码、Work 身份和可执行 argv，不截断命令。

已观察的 child 调用 bootstrap/status/next 时返回与其已分配任务相符的精简视图：绑定 Work、Spec 或 frozen reviewer ticket、当前绑定诊断和下一步。不能加载协调器完整需求、历史评审、所有 Work 或重跑项目初始化。实际工具权限仍由 A/B 及既有领域门禁决定；视图不授权写入。无法验证的 child 只得到缺失绑定诊断。CLI 查询中的宿主身份来自现有可靠 session 观察，不能从任意任务文本推断角色。

宿主中立核心政策保留；不新增 provider、模型、通用变量引擎、语义批准器或第二套存储。基线与源证据不因展示精简而改变。

## 验收与回归

- 原生占位符有效；未知变量/逃逸/外部符号链接拒绝；Spec 不被改写。
- 多问题重名选项不会串用描述；架构选择包含准确标识；初始化导航区分两类 rule 并复用身份。
- 实际重载可恢复原请求；未重载、foreign host、unbound source、已消费来源不可被新 Work 认领；已接收 handoff 不能转移到别的 Work。
- 未决业务细节产生 warning；合法代码样例不被当成未决需求；Open Questions 与批准门禁保持原行为。
- 默认输出合法 UTF-8 JSON 且不超过现有 24 KiB；默认修复 argv 不要求 full-json；显式 full-json 保留机器数据。
- 子查询不泄露协调器状态，不重新附着到别的 active Work，不改变原生任务或证据权威。
- 最后重跑 C/D 与 A/B 的相关 Python/Pi 回归、编译、发布清单与 diff 检查；明确未执行的全量/真实模型验证。
