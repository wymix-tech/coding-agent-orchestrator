# 审查输入交付与输出连续性修复方案

**状态：** 待实施设计。范围为 CAO 核心审查流程，适用于所有宿主、委派插件和技术栈。

**目标：** 审查者从启动时即可发现并读取授权输入；恢复会话不会丢失已有 findings，且不能用一次补读加确认消息绕过完整审查。

## 已确认的触发链

1. `review_packages.render()` 仅替换原生提示中的 `{diff_file}`。本次模板只有“检查当前工作树”，没有占位符，因此生成提示没有必读 diff 路径，但冻结策略仍要求读取它。
2. 审查者尝试根目录、manifest 和产品文件，被盲审上下文限制拒绝。父代理粘贴产品内容不能产生冻结 diff 的读取证据，分类被正确拒绝。
3. `review_observation.observe()` 每次结束消息都覆盖 `review_output_sha256` 和 `review_message_artifact`。补读后的“已读取”确认替换 findings；旧文件虽然仍在磁盘，`validate_source()` 和 `recover_message()` 已不接受它。
4. 当前 `completion_ready` 只检查读取/阶段与存在输出哈希，可能把没有 findings 的确认消息报告为可继续，后续 draft 又报格式错误。

## 方案比较与选择

- 修改每个原生模板：能修当前提示，但无法保证其他 Provider、自定义模板或旧安装包的一致性。
- 让审查者访问整个仓库并始终使用最后回复：操作简单，但破坏上下文边界，输出覆盖问题仍存在。
- **采用核心统一输入说明与不可变输出历史。** 从同一冻结策略渲染启动说明、控制读取和诊断；记录每次观察到的输出及其来源，明确哪条消息能用于报告。

## 输入交付契约

`review_packages.render()` 先构造完整策略，再统一生成提示；两者在绑定同一 run/layer/input hash 后冻结。

无论原生模板是否含占位符，提示都必须包含：

- 当前审查层、冻结 `changes.diff` 的仓库相对路径和明确的读取顺序；
- 本层必读输入、可选的授权输入、允许的搜索根；
- 原生审查目标和输出格式；
- 未提供的整库目录不属于授权输入；输入读取失败时向父代理报告具体路径。

层级限制保持：盲审只获 diff 与本层指令；edge 的 claims 按既有阶段解锁；gap 使用冻结的产品清单和允许搜索根。无需将完整 SPEC、其他层指令或历史会话加入盲审。

`delegation launch` 必须使用已冻结的提示原文。启动前验证每个必读路径均能通过本层授权检查，失败时在创建子代理前给出具体冲突，禁止生成“能启动却无法完成必读”的任务。

原生模板的“直接检查工作树”若与盲审策略不一致，CAO 包装说明应明确将 CONTENT 解析为冻结 diff；保持原生评审目标与 findings 格式。

## 输出历史与来源契约

在绑定的 reviewer session 中新增版本化 `review_outputs` 历史。每次成功观察结束消息记录：

`event_id`、观察序号、run/layer/input hash、绑定会话身份、原始消息 SHA-256、原始文件引用、提取后 findings 引用与哈希、当时读取与阶段是否齐备。

- 重复投递同一事件须幂等；同一内容在补读后再次输出须保留新的观察序号，不能只按内容哈希去重。
- 原文与提取结果分别绑定，保留现有 transport envelope 的合法提取规则；磁盘文件存在不能代替可信观察记录。
- 后续确认回复进入历史，不删除、覆盖或自动取代此前已选 findings。
- 利用现有 findings 解析器判断候选结果是否满足格式；允许契约支持的显式零 findings，禁止用“已读取”等非结果文本作为候选。
- 新的有效 findings 可以成为新候选；如存在多个不同候选，已有报告保持原来源，切换须显式选择观察过的 `--source`，并使旧分类与裁决失效。
- 来源校验始终要求相同 run/layer/input hash/绑定 reviewer；不得从父代理粘贴、其他会话或已重启票据借用结果。

## 补读后的时间顺序

保留 findings 不等于赋予其完成资格。

若输出发生时缺少必读输入，该输出只能作为待续审的历史候选。父代理恢复原 reviewer，明确要求读取缺失路径、复核原发现并再次输出完整 findings。补读后只有一条确认消息时，诊断返回“输入已齐备，仍需重新提交 findings”，不再显示 `completion_ready: true`。

同一 findings 原文在补读后重新输出，形成新的可信观察事件；可复用其内容和文件哈希，但必须绑定新的观察序号。这样无需重启票据，也不把补读前的结论追认为补读后的审查。

已满足读取要求并提交有效 findings 的审查，不会被之后的普通确认消息降级。若输入内容变化，仍按现有新轮次/失效机制处理。

## 诊断与恢复

`review diagnose` 区分：缺少输入、已有输出但格式不可用、已有候选但提交早于必读完成、存在多个候选、已选结果可用于分类。

诊断列出候选原文和 findings 路径、哈希、观察时间/序号、选择状态和不可用原因；`completion_ready` 同时要求输入齐备、结果格式有效、观察时序正确及来源完整。

`draft`、`recover`、`review_resume` 共同读取输出历史，接受其中可信且完整的来源，不再仅比较最后消息哈希。已有报告固定其来源观察事件；切换输出不能悄悄沿用旧裁决。

恢复提示必须包含确切缺读路径，并要求复核后返回完整结果。恢复中的插件 run ID 变化只作为运输信息；CAO 仍校验 reviewer session 的票据绑定。无法证明原身份连续时拒绝继承，不能按 session 文件路径或代理名称猜测身份。

## 旧会话兼容

- 旧单值字段可以转换为一条历史记录，保留其原始绑定；不能补造未知的先后顺序。
- 对旧会话中仍保留的原始消息文件或宿主归档，仅在可验证原 session/ticket/观察来源时恢复；仅有文件哈希不足以继承资格。
- 无法证明 findings 在必读完成后提交时，恢复同一审查者补读并重发完整 findings；不要求重跑整个工作流。
- 冻结提示不原地修改。未绑定的旧任务由显式 prepare/restart 更新；已经运行的旧票据通过补读继续。新生成任务使用新版本提示与策略。
- 输出元数据升级不自动撤销其他层的有效审查，也不将旧票据结果绑定到新票据。

## 实施任务与文件

### 1. 统一输入说明及启动自检

文件：`scripts/review_packages.py`、`scripts/delegation_adapters.py`、`tests/test_review_context_packages.py`、`tests/test_delegation_adapters.py`。

- [ ] 先复现：原生模板无占位符，启动任务缺少 `changes.diff` 路径。
- [ ] 按冻结策略统一生成输入说明，保持每层的上下文限制和读取顺序。
- [ ] 启动前检查必读输入的授权一致性；测试损坏包、路径冲突与提示篡改。
- [ ] 验证 plugin、manual/external 的提示来源一致；不加入 Pi 特有模板修补。

### 2. 不可变输出历史及候选选择

文件：`scripts/review_observation.py`、`scripts/review_resume.py`、`scripts/review_dispatch.py`、`scripts/review_resolution.py`、`tests/test_review_resume.py`。

- [ ] 先复现 findings → 确认消息 → 旧 findings 无法校验的问题。
- [ ] 记录输出事件历史，支持事件幂等和相同内容在不同观察序号重新提交。
- [ ] 修改来源校验、归档恢复和候选选择，保留原文/提取内容的分别校验。
- [ ] 切换输出时使已有分类失效；拒绝跨票据、跨输入和篡改文件。

### 3. 时序资格与恢复诊断

文件：`scripts/review_observation.py`、`scripts/review_resume.py`、`scripts/review_diagnostics.py`、`tests/test_review_convergence.py`、`tests/test_review_resume.py`。

- [ ] 测试补读前 findings → 补读 → 仅确认：保留历史，但仍不得分类。
- [ ] 测试补读后重发相同 findings：同一票据可继续分类，无需 restart。
- [ ] 测试完整有效 findings → 普通确认：原结果仍可用于报告。
- [ ] 诊断提供下一步所需路径与候选信息；消除 completion_ready 与 draft 格式校验互相矛盾的状态。
- [ ] 覆盖恢复插件 run ID 改变但 reviewer session 保持的场景，以及身份无法验证的拒绝场景。

### 4. 兼容、集成与文档

文件：`tests/helpers.py`、`tests/test_bmad_stable_compatibility.py`、`tests/test_host_lifecycle_contract.py`、`references/bmad-review-dispatch.md`、`references/delegation-adapters.md`、`references/native-lifecycle.md`。

- [ ] 修正现有测试夹具，真实读取冻结 diff 并记录宿主观察后再提交 findings，不绕过完整性检查。
- [ ] 覆盖旧单值输出、可信归档恢复、未知时序要求重发、不同 layers 并存。
- [ ] 将本次两轮重启的会话链压缩为单票据集成回归，包含初次启动即发现必读输入以及中断后继续。
- [ ] 更新恢复说明：保留 findings、补读复核、重发结果、分类；不得为普通确认消息重启审查。

验证命令（使用 Python 3.10+；本机选择 python3.11）：

```sh
TMPDIR=/private/tmp python3.11 -m unittest discover -s tests -p 'test_review*.py' -v
TMPDIR=/private/tmp python3.11 -m unittest discover -s tests -p 'test_delegation_adapters.py' -v
TMPDIR=/private/tmp python3.11 -m unittest discover -s tests -p 'test_bmad_stable_compatibility.py' -v
TMPDIR=/private/tmp python3.11 -m unittest discover -s tests -p 'test_host_lifecycle_contract.py' -v
python3.11 -m compileall -q scripts tests
git diff --check
```

相关回归通过后执行全量 unittest；若修改 Pi 适配层，再运行 `npm run check:pi` 与 `npm run test:pi`。记录实际结果及失败原因，不将阶段通过表述为 Work 已完成。

## 验收标准

新任务启动时已含正确可读的必读路径。审查完整性门禁继续拒绝缺读和不可信输出。恢复确认不丢失 findings；需要补读时，在同一可信票据下补读复核并重新输出即可继续。诊断、draft 与来源校验对同一候选给出一致结果；原生格式、层级隔离及显式零 findings 仍受各自契约约束。
