# 更新日志

[English](CHANGELOG.md) · **简体中文** · [项目首页](README.zh-CN.md)

## [0.3.0](https://github.com/lctm2005/orca-feishu/releases/tag/v0.3.0) · 2026-12-23

- 评审接力支持 Codex 和 Claude Code，均可通过送审脚本自动登记或使用显式回执。
- 进度卡和 `/status` 现在一起显示开放事项与子任务，状态图标与 `/panel` 一致。
- 答题卡为每个方案提供独立底块，推荐项置顶并标星。默认不预选，仍需本人点击提交。
- 中英文首页增加 18 秒交互演示和部署架构图。

运行 `npx orca-feishu@0.3.0 --no-setup` 更新文件，再按[升级说明](README.zh-CN.md#升级已有安装)逐个重启。评审接力仍默认关闭。

## [0.2.0](https://github.com/lctm2005/orca-feishu/releases/tag/v0.2.0) · 2026-12-22

### 新增

- [跨会话评审接力](docs/review.zh-CN.md)可将迟到的飞书评审反馈提醒交给原开发会话或协调者。服务可以自动识别已确认的送审回执，其他工作流也可以显式登记回执。
- 可选的 systemd 定时器跟踪每个登记话题 14 天。首次启用只记录已有回复，后续合并新回复和编辑。投递结果不明确时暂停重发，等待核对。
- 同一飞书应用发出的 Botmux 回复必须有匹配的话题和投递证据。提醒不携带群消息正文。

### 升级说明

运行 `npx orca-feishu@0.2.0 --no-setup` 升级本机文件。现有部署默认行为不变。评审接力需要独立私有配置、已登录的 Lark CLI 配置档和 zstd。启动定时器前，请先预览绑定结果。

## [0.1.0](https://github.com/lctm2005/orca-feishu/releases/tag/v0.1.0) · 2026-12-16

- 新增 Linux 安装向导和飞书配对流程。
