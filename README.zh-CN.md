# Orca Feishu

[English](README.md) · **简体中文**

[![测试](https://github.com/lctm2005/orca-feishu/actions/workflows/test.yml/badge.svg)](https://github.com/lctm2005/orca-feishu/actions/workflows/test.yml)
[![MIT 许可证](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

通过飞书私聊连接 Orca Bot 的主会话（Home Chat）。离开电脑后，你可以查看待办事项、跟进任务进度，并在同一个会话里补充要求。

Orca Feishu 部署在运行 Orca 的主机上，通过 WebSocket 主动连接飞书。每个实例绑定一个飞书应用、一位使用者、一个 Orca Bot 和一个主会话。只要主机在线，就能持续接收回复，无需开放公网入站端口或部署中继服务。

> **飞书接入依赖 [cc-connect](https://github.com/chenhg5/cc-connect)，安装包已内置所需组件，无需另装。**
>
> 向导通过 cc-connect CLI 扫码创建机器人。[飞书网关](docs/cc-gateway.zh-CN.md)基于 cc-connect 的飞书适配层构建，负责长连接、消息收发、卡片和附件。Orca Feishu 负责主会话同步、面板、答题和审批，Orca 负责管理会话和执行任务。
>
> 感谢 chenhg5 和 cc-connect 社区的开源贡献。

[快速开始](#快速开始) · [常用命令](#常用命令) · [可选功能](#可选功能) · [故障排查](docs/architecture.zh-CN.md#故障排查) · [更新日志](CHANGELOG.zh-CN.md)

> [!IMPORTANT]
> **普通私聊消息可能触发 Bot 在其权限范围内执行任务。** 首次体验建议发送 `/panel`，浏览面板不会启动新任务。开启同步后，主会话中所有新增的可见回复都可能发到私聊，包括从其他入口发起的任务。接入前请了解[服务读取和保存的数据](SECURITY.zh-CN.md)。

## 快速开始

**在运行 Orca 的 Linux 主机上，用同一个系统账号执行以下命令。** 支持 x86_64 和 ARM64。请先在 Orca 里打开一个助手的主会话。需要 Node.js 18+（含 npx）、Python 3.11+、tar 和 sha256sum。

```sh
npx orca-feishu@latest
```

首次运行时，如果 npm 提示安装，请输入 `y`。安装器会校验本机架构对应的文件，安装到当前账号下并打开中文向导。npm 包包含两个架构的程序，无需 sudo、编译或额外访问 GitHub。

1. **选助手。** 输入列表里的序号。向导会自动找到它的主会话。
2. **扫码。** 选「扫码新建专用机器人」，用准备接收消息的飞书账号扫描终端里的二维码。公司和个人账号请先确认当前租户。
3. **确认私聊。** 打开终端提示的机器人，私聊发送 `/panel`。如果向导显示一次性口令，请复制那一行单独发送。不要发到群里。
4. **启动。** 按提示选择是否允许原生操作。向导自动保存配对并启动服务。看到面板后，随时可以用 `/connect` 开始同步。

安装后的命令是 `orca-feishu`。如果终端提示找不到命令，用 `~/.local/bin/orca-feishu` 替代。默认使用 systemd 用户服务。没有用户服务时会在前台运行，请保持终端打开。

<details>
<summary>没有 npx？用 curl 安装</summary>

安装脚本会从 GitHub 下载对应架构的[发布包](https://github.com/lctm2005/orca-feishu/releases/latest)，校验后启动同一个向导。基础模式无需 Node.js。

```sh
curl -fsSL https://github.com/lctm2005/orca-feishu/releases/latest/download/install.sh | bash
```

</details>

<details>
<summary>主机无法访问 npm 和 GitHub？离线安装</summary>

在能访问 GitHub 的电脑上打开[最新发布页](https://github.com/lctm2005/orca-feishu/releases/latest)，从同一版本下载 `install.sh`、`SHA256SUMS` 和一个压缩包。在 Orca 主机执行 `uname -m` 查看架构。若结果是 `x86_64`，选 `orca-feishu-linux-amd64.tar.gz`，若是 `aarch64`，选 `orca-feishu-linux-arm64.tar.gz`。

把三个文件放在 Orca 主机的同一个目录中，进入该目录执行以下命令。安装器会校验本地压缩包，随后进入同一个向导。配对和运行仍需访问飞书。

```sh
ORCA_FEISHU_OFFLINE="$PWD" bash install.sh
```

</details>

### 下次怎么用

| 我想做什么 | 在主机终端运行 |
|---|---|
| 再配一个助手，或继续上次扫码 | `orca-feishu setup` |
| 看已配置的助手和服务状态 | `orca-feishu status` |
| 检查 Orca、网关和 Node.js | `orca-feishu doctor` |
| 暂停或重启服务，保留配对 | `orca-feishu stop` 或 `orca-feishu restart` |
| 以后再开通原生答题、审批和图片 | `orca-feishu controls` |

**已有飞书自建应用？** 在第 2 步选「绑定已有自建应用」。仅此路径需要管理员提供应用凭据。先停掉这个应用的其他接收器，确保机器人已发布并订阅消息和卡片回调。向导通过私聊识别本人，自动填写用户、租户和会话信息。

**已有旧版部署？** 保持当前实例运行即可。请先看[升级和回退说明](docs/cc-gateway.zh-CN.md)，避免用同一飞书应用启动第二个接收器。需要自行部署源码时可参考[手动安装](docs/manual.zh-CN.md)。

## 常用命令

在私聊中输入 `/` 可查看 15 个常用命令。首次验证应用绑定时，服务会补齐缺失的菜单项，保留已有命令的名称和描述。注册菜单需要 `application:app_slash_command:read` 和 `application:app_slash_command:write` 权限。没有这些权限时，仍可手动输入完整命令。

| 在私聊中发送 | 作用 |
| --- | --- |
| `/panel` · `/help` | 打开交互面板或命令帮助。浏览面板不改变同步状态。 |
| `/needs` · `/active` · `/closed 2` | 分别查看待本人处理的事项、进行中的事项或已关闭事项的第 2 页。 |
| `/item 42` | 打开第 42 号事项。客户端配对前，答案仅供预览。 |
| `/plans` · `/ideas` | 查看自动化运行记录或建议。 |
| `/status` | 查看文字摘要。启用实时控制后可查看任务详情。 |
| `/connect` · `/detach` | 开启或暂停同步。已连接时重复发送 `/connect` 会保留当前同步位置。 |

首次发送普通消息也会开启同步，并将消息转交给主会话。发送 `/detach` 后，接收器会拒绝转交普通消息。请先发送 `/connect`，再重新发送消息。恢复同步时只接收新的回复，不补发暂停期间的内容。**暂停同步不会停止正在执行的任务，也不会撤销授权。**

## 可选功能

安装包已包含原生客户端。答题、图片和审批需要 Node.js 22.16+ 和本机 Orca 工作区访问权限。你可以先用基础模式，稍后再运行 `orca-feishu controls`。群聊默认关闭。

- [原生事项作答](docs/native-answers.zh-CN.md)与[实时控制](docs/runtime.zh-CN.md)
- [内部群聊与话题隔离](docs/groups.zh-CN.md)
- [跨会话评审接力](#跨会话评审接力)
- [附件、引用消息和进阶部署](docs/cc-gateway.zh-CN.md)

### 跨会话评审接力

开发会话结束后，谁来接收迟到的评审意见？启用 `orca-feishu review` 后，服务会跟踪已登记的飞书话题 14 天。原派工仍在进行时，服务等开发会话空闲再提醒。派工结束后，提醒交给发起任务的 Bot 主会话。

已有安装可运行 `npx orca-feishu@0.2.0 --no-setup` 升级文件，不会重启服务。定时器模板随安装包提供，位于 `~/.local/share/orca-feishu-cli/current/docs/`。

该功能默认关闭。它通过已登录的 `lark-cli` 只读轮询，不会再开一条飞书长连接。提醒只包含标识符和数量。按[部署指南](docs/review.zh-CN.md)准备配置后，先预览匹配到的话题，再启用独立定时器。原有私聊的 `/detach` 不会停用此定时器。

```sh
orca-feishu review preview --config "$HOME/.local/state/orca-feishu/review-example/review.toml"
```

## 项目信息

Orca Feishu 是独立维护的实验性社区项目，与 Orca 和飞书官方均无隶属关系。

[架构设计](docs/architecture.zh-CN.md) · [路线图](ROADMAP.zh-CN.md) · [贡献指南](CONTRIBUTING.zh-CN.md) · [安全说明](SECURITY.zh-CN.md) · [MIT 许可证](LICENSE)
