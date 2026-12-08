# M2 实施与验证记录

后续评审修复见 [M1 / M2 评审修复记录](2026-11-10-cao-m1-m2-review-fixes.md)，包含跨 Work 冲突、原生损坏引用及托管报告验收条目覆盖。

范围：[实施计划 T5–T8](superpowers/plans/2026-11-10-cao-continuity-and-final-validation.md)。基于已完成的 [M1](2026-11-10-cao-m1-validation.md)，延续 `provider-owned-v1` 策略；历史策略不静默升级。本轮没有同步正式 demo，没有迁移其 Work，也没有提交 Git。M3 的全项目验证、升级与 demo 交付仍待实施。

## 实施结果

- **T5 关键记录与恢复包**：checkpoint 使用现有 outbox，返回 `event_id`，支持 `--event-id` 重试；同 Work、同 ID、同内容不重复追加，内容冲突拒绝，不同 Work 的相同 ID 互不影响。记录中断返回明确失败与补录命令，不宣称完成。checkpoint、handoff 与主会话评审记录包含事件、Work、代次、时间、来源和引用；缺失的 Host/session/run 身份不补造。评审元信息与结果仍是信息性记录。恢复包保留当前进度、下一原生动作和未决运行，agent 输出沿用 24 KiB 预算，完整记录通过 `--full-json` 获取。
- **T6 暂停与任务一致性**：真实暂停意图先写入 Work，再更新会话；会话写入中断也不能丢失暂停。提问不会解除暂停，新的真实执行意图才恢复。激活、恢复和自动继续使用通用运行冲突事实，active 子会话标签不等于正在写入。异步写入未结束时禁止冲突切换；迟到结果沿用调用时的 Work 和代次。解除运行不确定性不会误报产品输入变化。新策略的自动继续不依赖某个 provider 的实施阶段，仍受真实用户 turn、暂停、待答问题和一次继续限制约束。
- **T7 原生证据映射**：新增只读映射模块，`lifecycle bind --report PATH --mapping FILE|-` 支持 JSON Pointer。保留原文件字节与 SHA，unknown 不视为通过；映射不能覆盖原有失败、非零退出、失败测试、错误 Work/需求或损坏引用。复用已有 criterion coverage 校验。映射与真实执行回执分别保留，补充字段解释不会伪造执行事实。修正映射可以恢复因旧映射失败而暂停的报告绑定，结果相同的新选择器也会保存。
- **T8 报告与产品输入分域**：新策略的 `report-draft` 默认生成 `.orchestrator/evidence/WORK/GENERATION/EVENT.json`，`report-record` 创建不可变修订，保留来源、输入快照及真实执行引用。不能通过修订替换回执、code_snapshot 或引用。托管输出必须属于当前 Work 的受控注册范围，拒绝路径重定向。修补报告无需重跑仍有效的测试；源码、测试、验证配置和 provider 目录内运行 YAML 仍使技术结果过期。旧的显式输出 prepare/draft/bind 保持兼容。

新增职责模块为 `checkpoint_records.py`、`json_inputs.py`、`native_evidence_mapping.py`、`derived_evidence.py`，CLI 负责参数与分发。已更新模块归属、Work schema、连续性与报告操作说明。

## 使用入口

```bash
cao checkpoint --event-id CHECKPOINT_ID --summary "当前进度" --next "下一原生动作"
cao sdd review announce --input -
cao sdd review record --review REVIEW_ID --input -
cao runtime settle-effect --host pi --session SESSION --call CALL \
  --resolution observed-stopped --reason "实际检查依据" --evidence -
cao lifecycle bind --report NATIVE_REPORT --mapping -
cao lifecycle report-draft --log CAPTURED_NATIVE_LOG
cao lifecycle report-record --draft RETURNED_DRAFT_PATH --input -
```

`--input -`、`--evidence -` 和 `--mapping -` 仅改变 JSON 传输方式。空输入与非法 JSON 拒绝；原有引用范围与身份校验不放宽。评审结果中的仓库外引用仍标记为 unavailable，不因此新增评审门禁。文件与 stdin 输入均保留原始内容摘要，输入上限为 1 MiB。

报告草稿中原生检查初始为 pending，需主会话依据原生结果补充判断；判断本身不能代替真实技术回执。使用 stdin 补映射或判断，避免在有效测试后新增产品文件造成输入变化。完整参数见 [原生报告说明](../references/native-report-drafts.md)。

## 验证证据

日志与实施前差异位于 `/private/tmp/cao-m2/`，包括 `before.patch`、`before-status.txt`、`before-untracked.txt` 和原实现副本。以下按实际测试批次列出，存在交集，不相加当作不重复测试总数。

| 验证批次 | 结果 | 日志 |
| --- | --- | --- |
| 四个 M2 核心测试模块：节点记录、任务切换、只读映射、托管报告 | 33 项通过 | `m2-closeout-core.log` |
| 连续性、切换事务、会话继续、handoff、主会话评审及输出预算 | 82 项通过 | `continuity-regression-final.log` |
| 原生完成、原生生命周期、快照范围与证据完整性 | 77 项通过 | `evidence-regression-final.log` |
| 生命周期、provider 完成、协议与模块边界兼容 | 41 项通过 | `compatibility-final.log` |
| 映射修正重试、selector 持久化、失败来源及报告修订 | 26 项通过 | `mapping-retry-green.log` |
| Pi 适配器 | 46 项通过，0 失败、0 跳过 | `pi-final.log` |
| Python 编译、TypeScript 检查 | 通过 | `compile-closeout.log`、`ts-closeout.log` |
| 发行清单 | 238 个运行时文件有效 | `release-closeout.log` |

核心测试命令：

```bash
PYTHONDONTWRITEBYTECODE=1 PATH="$PWD/.venv/bin:$PATH" PYTHONPATH=tests:. TMPDIR=/private/tmp \
  .venv/bin/python -m unittest tests.test_continuity_milestones \
  tests.test_provider_owned_switch tests.test_native_evidence_mapping \
  tests.test_native_report_outputs -v
```

其余批次分别运行日志中列出的测试模块。Pi 使用 `npm run check:pi` 和 `PATH="$PWD/.venv/bin:$PATH" TMPDIR=/private/tmp CAO_TEST_PYTHON="$PWD/.venv/bin/python" npm run test:pi`；Python 编译使用 `PATH="$PWD/.venv/bin:$PATH" make check`；清单使用 `.venv/bin/python tools/release/build_release.py --check`。`git diff --check` 与 schema JSON 解析检查通过。

## 场景与复核

- 重复与中断 checkpoint、跨 Work 同 ID、无 session、声明不授予通过、stdin 非法/空输入及实际存在的仓库外评审引用。
- A 压缩→暂停→遇到真实写入冲突→结束写入→切换 B→返回 A，需求与原生进度保留；独立测试 A/B 不同代次下迟到结果归属。复用现有 switch 事务逐写入点前后故障注入与恢复测试，保留 prepared/applying 日志与冲突保护。
- BMAD、OpenSpec、Spec Kit 所属路径的映射前后字节不变；未识别结果保持 unknown。错误身份、canonical failed、数组内错误 Work、失败测试计数不能被自定义成功字段隐藏。
- 真实执行回执→待补报告→不可变修订→bind→conformance→verify→done；原生检查 criterion 与回执关联仍校验，不通过修改 code_snapshot 解除错误。
- 报告补录与映射修正不改变有效产品快照；产品和运行配置改变仍失效；未注册或重定向的托管路径拒绝。

只读代码复核发现的跨 Work 检查点冲突、暂停持久化顺序、迟到结果代次、原生失败被映射遮蔽和 criterion coverage 缺失已修复并回归。另修复了运行恢复误报输入变化、超长 checkpoint 输出、映射重试暂停与映射等价判断遗漏。

## 验证边界

本轮未运行全仓 `make test`，不将定向回归视为全仓通过。M1 记录的三项既有失败未在 M2 宣称清除；全量结果与遗留项核对属于 T9。

测试使用本地构造的 provider 原生产物与真正执行的 unittest，不代表上游 SDD 模型流程端到端验证。Pi 结果来自适配器与 Host 协议测试，未运行真实 pi-subagents 模型进程链。正式 demo 安装、项目本地入口核对、隔离业务重放和正式同步属于 T10，本轮未执行。
