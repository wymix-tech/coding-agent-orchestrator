# 项目本地 CAO 与 SDD 评审记录：实施验收

## 交付行为

- 产品项目使用 `.agents/skills/coding-agent-orchestrator` 实际副本。外部新 CLI 在加载领域逻辑前转交本地副本；缺失或符号链接安装给出诊断。
- `project-install` 按发布清单暂存、校验、切换运行文件，失败恢复旧副本；保留未知文件，冲突通过显式 `--adopt` 及备份处理。
- Pi 使用相对 package 注册；其他 Host 的 hook 在运行时解析项目目录。管理指令使用项目相对调用，更新保留自定义内容。
- 主会话使用 `sdd review announce/record/status` 记录元信息、实际结论和引用。支持幂等、补录、追加修订、缺失引用标记及历史摘要；记录不认证 reviewer 独立性。
- 删除评审票据、模型、冻结提示词、报告注册、分类和 resolve 对 Host、修补、导航、verify、done 的执行权威。旧控制命令返回退役说明。
- 需求批准、受管状态保护、实际实施交接、真实技术验证及原生任务完成要求保留。已结束实施任务不会永久占用主会话后续修补权限。

## 验证范围

测试使用仓库 Python 3.11 环境，`PATH` 优先 `.venv/bin`，`TMPDIR=/private/tmp`。

- 79 项针对性 Python 回归通过：本地安装/评审记录、实施交接、子会话隔离、项目初始化、Host 生命周期。
- 69 项完成流程与安装回归通过：包括负面结果和未回填评审不阻塞 done、原生计划未完成仍阻塞、技术证据变化仍需验证。
- 最终指令、指引、路由、输出、本地安装及退役接口集成套件共 100 项：99 通过、1 跳过；含管理块更新和两项恢复的通用保护测试。
- Pi 适配器 46 项通过；TypeScript 检查、Python 编译及发布清单检查通过（232 个运行文件）。
- wheel 在源码目录外的独立环境安装并成功为含空格路径项目安装本地副本和 Pi 注册；npm pack 清单包含安装清单及运行模块。
- 安装切换故障恢复、跨目录搬迁后的实际 hook、管理指令幂等更新、自定义段落保留均有回归。
- 旧评审控制测试迁移：14 个模块保留为 `legacy_review_*` 历史；混合模块保留普通权限、审批、技术、知识库及 HTTP smoke。81 项相关测试经分批和针对修正重跑通过；HTTP smoke 在允许监听 localhost 的环境验证。
- 通用输出压缩及 OpenSpec/Spec Kit 导航隔离测试保留在 `test_general_presentation.py`，没有随旧票据控制退役。

以上是受影响范围的验证，不声称全仓库所有测试通过。全量发现曾用于定位旧协议断言，迁移后以定向套件验证；历史控制测试不再作为新策略的验收条件。

## demo 迁移

项目：`/Users/wymix/Projects/demo`。

- Pi package：`../.agents/skills/coding-agent-orchestrator`。
- 清除 CAO 自动注入的 reviewer 扩展项；保留其他配置。
- Work `001-requirement---2026-11-09-7ba6bfc7` 保持 `completed`，增加 `review_policy: coordinator-records-v1`。
- 旧 SDD 评审、完成结果及原生报告保持原样；重复迁移返回 `changed: false`。
- 本地 CLI 与外部入口转交均完成实际验收。
- 最终同步再次逐文件核对 232 个运行文件；指令更新预览为 `unchanged`，确认没有重复追加段落。
- 原运行副本备份于 `.orchestrator/backups/project-installation/`；Work 原始备份于 `.orchestrator/backups/review-policy/`；指令与 Host 设置有独立备份。
- 旧副本中未被安装清单归属的开发文件被保留，未通过全目录删除清理。

更新完成后须重载 Pi，使当前进程加载项目内的新扩展。未重开 Work，未重新执行已完成评审，未提交 Git 变更。
