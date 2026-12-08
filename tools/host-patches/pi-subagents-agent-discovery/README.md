# Pi 子智能体名称发现提示补丁

针对本机安装的 `pi-subagents@0.88.0`。修复启用工具后没有可用名称却提示直接调用的问题；主会话先使用当前确认过的注册名称，否则调用 `subagent({action:'list'})`。明确宿主和模型名称不是 agent 名称，不新增 `pi` 别名，不改变调度或权限规则。

补丁覆盖 source、实际发布 bundle、agent 参数说明和插件技能。所有工具描述模式沿用 mandatory guidance。保留已有 advertise 行为和原失败处理，不强制广告未选择公开的 agent。

检查并应用：

```sh
python3 tools/host-patches/pi-subagents-agent-discovery/apply.py /path/to/pi-subagents
python3 tools/host-patches/pi-subagents-agent-discovery/apply.py /path/to/pi-subagents --apply
PI_SUBAGENTS_ROOT=/path/to/pi-subagents node --test tools/host-patches/pi-subagents-agent-discovery/test.mjs
```

应用前完整检查版本及替换上下文；自动发现发布 chunk，重复应用不再修改。修改前逐文件备份到 `/private/tmp/pi-subagents-discovery-backup-*`，结果 JSON 包含备份路径和原摘要。回滚时将备份中的同名文件复制回插件目录。插件升级/重装会覆盖本地补丁，升级后应检查上游行为，不能对其他版本强套此补丁。

这是 Host 插件的本地兼容补丁，未放入 CAO 的领域规则或 demo SDD provider。应用后重新加载 Pi，使缓存的工具描述更新。
