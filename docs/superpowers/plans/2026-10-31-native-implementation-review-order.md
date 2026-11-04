# Native Implementation and Review Order Implementation Plan

**Goal:** 修复 2026-10-31 身份证工具验证会话中的提前审查、重复启动额度和报告填写问题。

**Architecture:** 完成义务仍用于严格验收；当前动作导航单独识别尚未启动审查的原生实现阶段。显式 `review prepare/begin` 是进入审查的边界，不凭文件数量、后缀或测试成功猜测实现完成。插件明确声明的额度继续生效；CAO 不将默认调度额度描述为插件限制。

**Tech Stack:** Python 3.10+、unittest、现有 Pi 宿主协议。

## Constraints and decisions

- 用户已根据会话分析授权修复，在当前包含前轮修复的工作区继续；保留全部既有修改，不自动提交。
- 不放宽 verify/done 对独立审查、证据身份及新鲜度的检查。
- 原生已完成、审查已启动、已分类及过期票据继续走既有审查/恢复逻辑。
- 不将任意 Python/awk 命令加入只读白名单；未知 shell 的拒绝应提供可用的直接读取/诊断路径。

## Task 1: Preserve initial native implementation

- [x] 在 `tests/test_native_implementation_navigation.py` 添加真实 CLI 回归：SPEC in-progress 且未创建票据时，bind/next/bootstrap 返回先实现再审查的动作，新增测试和原生测试命令可继续；verify 仍拒绝缺失审查。
- [x] 先运行失败测试，再新增专用导航模块并接入 `scripts/lifecycle_contract.py`。仅在第一个完成阻断为缺失审查、没有当前审查票据且原生状态为 ready/in_progress 时使用该动作。
- [x] 覆盖 done SPEC、已启动审查、前置阻断和历史审查场景，确保不重新导入初次实现路径。

## Task 2: Correct delegation scheduling

- [x] 在 `tests/test_delegation_adapters.py` 先添加失败用例：默认契约允许新票据及多个独立层的启动；相同票据不能重复启动；明确声明每轮一次仍严格生效。
- [x] 修改 `scripts/delegation_adapters.py`、`scripts/review_packages.py`：缺省使用明确的 CAO 有界调度额度，保留显式契约限制；记录已启动票据，错误说明限制来源与恢复动作。
- [x] 默认额度不清除旧票据的身份/绑定检查；更换 manifest 也不得重复启动同一票据。

## Task 3: Actionable diagnostics and report guidance

- [x] 先为未知 shell 拒绝及 resolution-draft 的具体示例添加失败回归。
- [x] 修改宿主拒绝提示，区分未知效果和已知产品写入，保留门禁；提供 read、review diagnose 和恢复指令。
- [x] 草稿返回 test/static/manual 三种校验的完整结构，以及本次实际改动和已有执行的可复制引用；保留人工语义判断，禁止自动宣称修复通过。
- [x] 更新原生生命周期、审查及模块职责文档。

## Verification

按任务运行新增回归并保留先红后绿证据；随后运行审查、生命周期、委派、宿主工具策略关联测试，以及 `make check`、Pi 类型/测试和发布清单检查。完成后记录实际结果与环境限制，不沿用上一轮测试数字。


## Implementation record (2026-11-04)

初次实现动作已从完成义务中分离：尚未创建审查票据且 BMAD 为 ready/in-progress 时，SPEC bind、next、bootstrap 返回 `NATIVE_IMPLEMENTATION_CONTINUE`，并加载实施阶段指南。verify/done 继续要求真实独立审查；已开始、已完成、历史审查和更早阻断不进入该分支。

缺省调度额度改为明确标注的 CAO 32 次安全额度，显式契约额度继续生效。启动前检查票据身份、冻结原文、运行状态及当前输入；已绑定、同批重复、跨协调会话已预约的票据均拒绝。宿主先完成上下文检查再预约，未观察到的协调会话不可绕过计数。注册插件以 content 命名的冻结提示作为审查控制操作处理。

未知 shell 的拒绝补充效果不明原因及直接读取/diagnose 路径；保持门禁。修复报告同时在文件和响应内给出 manual/test/static 结构与当前引用，仅对新鲜执行提供实际执行引用，不自动填写已完成的语义验证。

独立复审发现并复现了扣额度先于拒绝、跨会话已绑定重放、缺失宿主会话及输入变化后仍启动等边界；修正后复审无剩余 Critical/Important 问题。新回归均保留先红后绿的运行记录。


## Final validation

- 最终关联回归：166 项全部通过（141.616 秒），覆盖初次实现导航、宿主启动准入、报告协议、委派、审查输入包/轮次/连续性、原生生命周期、启动与会话恢复。
- 需要监听本地端口的 OwnedSmokeTests：沙箱中 3 项因端口权限失败；获准在沙箱外运行后，3 项全部通过。
- Pi 类型检查通过；最终 Pi 适配器测试 39 项全部通过（45.864 秒）。
- `make check`、`git diff --check` 和发布清单检查通过；发布清单包含 215 个文件。
- 初次关联运行发现的测试夹具导入顺序问题已修正：先加载 caller 模块，再 mock 原生 review_inputs，避免模块首次导入保存 Mock 别名。旧启动夹具也改为真正的 running/unbound 票据。

以上为本次实际运行结果，测试组存在重叠，不累加为唯一测试总数；本次未运行全量 unittest。所有修改保留在当前工作区，未提交；未修改 demo 产品或其运行状态。
