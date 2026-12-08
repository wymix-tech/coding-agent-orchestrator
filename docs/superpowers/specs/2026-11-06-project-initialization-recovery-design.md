# Pi 项目初始化恢复设计

## 目标与边界

修复 demo 的真实失败链：中文 Maven 显示名称无法保存；先生成 layered 草案、用户选择 modular-ddd 后，文档允许的输入编辑被无 Work 门禁拒绝。用户已要求制定方案后直接实施，本次在当前含既有改动的工作区增量执行，不提交、不更新 demo 安装副本或运行时状态。

## 方案比较

采用现有输入编辑与 validate/diff/apply 协议，修复 host 门禁遗漏。新增 draft --force 会引入内容覆盖及授权语义，不能解决普通输入编辑被拒的问题；自动创建临时 Work 会违反初始化前置条件。二者均不采用。

## 架构输入

主会话可以通过 write/edit/apply_patch 等明确目标且无分析诊断的文件编辑工具，修改 `.orchestrator/project/architecture-inputs/*.md` 和已有规则支持的 `architecture/custom/**/*.md`。域模块提供路径判定，host 组合权限，不在 Pi 适配器复制政策。所有目标都必须是架构输入；混合产品/受管状态写入不能借用豁免。拒绝目录、符号链接、硬链接、路径逃逸与分析不完整的操作。子会话不因该豁免获得编辑权限。Shell 命令、删除和移动工具不适用此豁免，避免命令替换隐藏额外写入。

重复 draft 保留旧输入并返回包含输入路径的编辑指引。草案编辑不等于接受，apply 继续验证真实用户选项、scope、技术栈与已接受版本的 CAS 哈希。用户选择已保存时不重复确认。

## 项目身份

`java-maven` 的 `name` 是 Maven 显示名称，允许非空、首尾无空白、可打印的 Unicode 文本（包括中文和内部空格）；生成 POM 时进行 XML 转义。普通 Java 与 Spring Boot Maven 脚手架均保留显示名称。此名称不用于路径、包名或 shell 命令。Gradle、npm、Python 等原有技术名称约束不扩大；group_id、artifact_id、namespace 的规则保留。

identity 输出明确名称用途与限制。保存失败继续停留在原字段；恢复诊断指向 identity 输入及 identity 命令，不错误指向尚不存在的 setup.json。成功保存的值和每字段真实用户证据跨会话复用。

## 验收

先写并观察失败回归，再实施。通过真实 host-event/CLI 路径在临时项目中复现 layered 草案、DDD 选择、编辑、validate/diff/apply，断言无 Work 且接受结果正确。覆盖产品文件、受管规则与凭证、混合目标、链接、子会话和未知 shell 的拒绝。身份回归验证中文选项、重启复用、POM XML 往返和技术标识拒绝。运行相关 Python 回归、编译、Pi 类型检查与适配器测试、发布清单检查，并记录实际结果。
