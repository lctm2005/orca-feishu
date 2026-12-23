# 更新日志

[English](CHANGELOG.md) · **简体中文** · [项目首页](README.zh-CN.md)

## 未发布

- [跨会话评审接力](docs/review.zh-CN.md#验证送审登记)新增 Codex 的 `shell` 回执识别，支持自动登记和显式回执。保留 Claude Code 的 `Bash` 支持。

## [0.2.0](https://github.com/lctm2005/orca-feishu/releases/tag/v0.2.0) · 2026-12-22

### 新增

- [跨会话评审接力](docs/review.zh-CN.md)可将迟到的飞书评审反馈提醒交给原开发会话或协调者。服务可以自动识别已确认的送审回执，其他工作流也可以显式登记回执。
- 可选的 systemd 定时器跟踪每个登记话题 14 天。首次启用只记录已有回复，后续合并新回复和编辑。投递结果不明确时暂停重发，等待核对。
- 同一飞书应用发出的 Botmux 回复必须有匹配的话题和投递证据。提醒不携带群消息正文。

### 升级说明

运行 `npx orca-feishu@0.2.0 --no-setup` 升级本机文件。现有部署默认行为不变。评审接力需要独立私有配置、已登录的 Lark CLI 配置档和 zstd。启动定时器前，请先预览绑定结果。

## [0.1.0](https://github.com/lctm2005/orca-feishu/releases/tag/v0.1.0) · 2026-12-16

- 新增 Linux 安装向导和飞书配对流程。
