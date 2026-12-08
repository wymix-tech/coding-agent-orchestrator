# Pi 子智能体名称发现修复

会话先启用 subagent，随后猜测 `agent: pi`，遇到 Unknown agent 后才读取 Host 技能并改用 worker。实际没有 pi 定义。

进一步定位：本机 `pi-subagents@0.88.0` 的启用响应只附带 opt-in advertised agents；没有广告条目时仍提示 `call it now`。agent 字段说明也没有区分注册名称与宿主名称。

已在本机插件修复 6 个文件，涵盖启用响应、工具描述 mandatory guidance、agent 字段、技能及实际发布 bundle：优先使用当前项目已确认的注册名称，否则先调用 `subagent({action:'list'})`；不能从 Pi 宿主推导 pi agent；未知名称错误后从真实返回列表选择。保留既有广告、调度、授权及能力限制，没有创建 pi 别名或给 CAO 添加子智能体门禁。

可重复应用的版本限定补丁和测试保存在 `tools/host-patches/pi-subagents-agent-discovery/`。补丁在修改前验证全部上下文，备份原文件，重复应用为空操作。安装路径为 `/Users/wymix/.pi/agent/npm/node_modules/pi-subagents`，因此覆盖使用该安装的 demo 会话，无须修改 demo 的 SDD provider 或 CAO 副本。

验证：原安装运行测试失败；临时副本及正式安装修复后各 8 项通过，包括无广告名称、保留自定义广告名、工具不可用分支，以及 source/bundle 实际启用函数。5 个修改后的 JS 文件语法检查通过，diff 检查通过。测试隔离了 Pi API，并未启动真实模型，不保证模型永远不会猜名称。

日志位于 `/private/tmp/cao-agent-discovery/`；原文件备份在 `/private/tmp/pi-subagents-discovery-backup-nl34_8jo/`。升级或重装插件会覆盖本地补丁，应重新检查上游行为。需要重新加载 Pi，才能更新当前会话缓存的工具描述；没有声称用户已完成 reload。
