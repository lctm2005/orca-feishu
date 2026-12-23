# Orca Feishu

[English](README.md) · **简体中文**

[![测试](https://github.com/lctm2005/orca-feishu/actions/workflows/test.yml/badge.svg)](https://github.com/lctm2005/orca-feishu/actions/workflows/test.yml)
[![MIT 许可证](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

**一个 Orca Bot，绑定一个专属飞书机器人。** 想找哪个 Bot，就在飞书里私聊对应的机器人。你可以接着主会话聊、查看子任务进度、回答问题。代码送审后，隔天才到的评审意见也有人跟进。

[快速开始](#快速开始) · [部署架构](#部署架构) · [常用命令](#常用命令) · [可选功能](#可选功能) · [故障排查](docs/architecture.zh-CN.md#故障排查) · [更新日志](CHANGELOG.zh-CN.md)

## 私聊哪个机器人，就找哪个 Orca Bot

比如，你在安装时把飞书机器人「订单助手」和 Orca Bot `Orders` **1:1 绑定**。以后在飞书里私聊「订单助手」，消息就发到 `Orders` 的主会话（Home Chat），不用每次选 Bot 或复制会话 ID。

在电脑上让 `Orders` 排查重复下单后，你可以在「订单助手」里发 `/connect`，接收主会话的新回复。看到原因后，直接回「先补一条回归测试」，`Orders` 就能接着做。

![18 秒飞书私聊演示。发送 /connect 后展开任务，比较方案，选择返回已有订单，提交到事项 42 并收到回执。](docs/demo.zh-CN.svg)

*18 秒循环演示，使用模拟数据。展开进度和提交答案需要配对客户端。*

- **只看进度**时发 `/panel`，浏览面板不会启动任务。
- **需要拍板**时发 `/needs`，打开待处理事项。[配对客户端](docs/native-answers.zh-CN.md)后，点「提交到原事项」并核对回执。配对前仅可预览。
- 开启[实时控制](docs/runtime.zh-CN.md)后，点进度卡右侧的**事项数或活跃数**，查看事项状态、子任务耗时和最新进展，也可以单独停止子任务。

## 跨会话评审接力

周一发到飞书群里的修复，周二才有人问「并发重试怎么办？」启用[评审接力](docs/review.zh-CN.md#开通)后，Orca Feishu 会跟踪已登记的话题 14 天，自动提醒负责的会话。无需手动转发，也不会自动合并代码。

![飞书评审话题示意图。周一发出修复，周二评审者追问并发重试。](docs/review-handoff.zh-CN.svg) ![任务还在进行时，等原开发会话空闲再提醒。任务结束后，提醒发起任务的 Bot。](docs/review-routing.zh-CN.svg)

### 评审接力兼容性

| Orca Feishu 版本 | Claude Code | Codex |
| --- | --- | --- |
| v0.3.0 | 支持 | 支持 |
| v0.2.0 | 支持 | 不支持 |

仅限主会话直接派发的本机开发会话。登记需要完整送审回执，已验证 Orca 1.4.305 的 `Bash` 和 `shell` 日志。此限制不影响私聊同步。[验证登记](docs/review.zh-CN.md#验证送审登记)

## 部署架构

**只需在运行 Orca 的主机上安装 Orca Feishu。** 手机和电脑用飞书即可。主机主动连接飞书，无需开放公网入站端口或部署中继服务。

![飞书私聊通过长连接与 Orca 双向同步。可选的评审接力通过 lark-cli 读取已登记的话题。两项服务与 Orca 在同一台 Linux 主机上。](docs/deployment.zh-CN.svg)

扫码创建机器人用内置的 [cc-connect](https://github.com/chenhg5/cc-connect) CLI。运行时，[飞书网关](docs/cc-gateway.zh-CN.md)复用它的飞书适配器收发消息和卡片。

评审接力默认关闭，开启后独立检查评审话题。私聊发送 `/detach` 不会停止评审提醒。[查看数据流和权限](docs/architecture.zh-CN.md)

## 快速开始

> [!IMPORTANT]
> **普通私聊消息可能触发 Bot 在其权限范围内执行任务。** 首次体验建议发送 `/panel`，浏览面板不会启动新任务。开启同步后，主会话中所有新增的可见回复都可能发到私聊，包括从其他入口发起的任务。接入前请了解[服务读取和保存的数据](SECURITY.zh-CN.md)。

**一键安装仅支持 Linux（x86_64 或 ARM64）。** 你可以在 Mac 上用飞书和已部署的 Bot 聊天。如果 Orca 只运行在 Mac 上，当前的 [v0.3.0 发布包](https://github.com/lctm2005/orca-feishu/releases/tag/v0.3.0) 不适用，`npx` 和安装脚本都会在 macOS 上退出。

先在 Orca 打开助手的主会话，再用运行 Orca 的系统账号执行以下命令。需要 Node.js 18+（含 npx）、Python 3.11+、tar 和 sha256sum。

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

### 升级已有安装

以下命令只更新本机文件，不会重新配对或重启正在运行的服务。

```sh
npx orca-feishu@0.3.0 --no-setup
~/.local/bin/orca-feishu --version
```

使用向导配置的服务，运行 `orca-feishu restart` 并选择要切换到新版本的 Bot。多个 Bot 请逐个重启。手动部署的服务请参考[迁移指南](docs/cc-gateway.zh-CN.md)。

### 下次怎么用

| 我想做什么 | 在主机终端运行 |
|---|---|
| 为另一个 Orca Bot 配对专属飞书机器人，或继续上次扫码 | `orca-feishu setup` |
| 看已配置的助手和服务状态 | `orca-feishu status` |
| 检查 Orca、网关和 Node.js | `orca-feishu doctor` |
| 停止服务，保留配对 | `orca-feishu stop` |
| 重启服务 | `orca-feishu restart` |
| 以后再开通原生答题、审批和图片 | `orca-feishu controls` |

**已有飞书自建应用？** 在第 2 步选「绑定已有自建应用」。仅此路径需要管理员提供应用凭据。先停掉这个应用的其他接收器，确保机器人已发布并订阅消息和卡片回调。向导通过私聊识别本人，自动填写用户、租户和会话信息。

**已有旧版部署？** 保持当前实例运行即可。请先看[升级和回退说明](docs/cc-gateway.zh-CN.md)，避免用同一飞书应用启动第二个接收器。需要自行部署源码时可参考[手动安装](docs/manual.zh-CN.md)。

## 常用命令

在飞书私聊输入 `/` 打开菜单。最后四条命令需要开启[实时控制](docs/runtime.zh-CN.md)。

| 私聊命令 | 作用 |
| --- | --- |
| `/panel` | 打开交互面板。浏览不会启动任务或改变同步状态。 |
| `/help` | 查看命令帮助。 |
| `/needs` | 列出需要你回答的事项。 |
| `/active` | 查看进行中的事项。 |
| `/closed 2` | 查看已关闭事项的第 2 页。省略页码从第 1 页开始。 |
| `/item 42` | 打开第 42 号事项。配对前只能预览答案。 |
| `/plans` | 查看自动化计划和运行记录。 |
| `/ideas` | 查看 Orca 的建议。 |
| `/connect` | 开启或恢复已绑定主会话的同步，不改变绑定关系。 |
| `/detach` | 暂停私聊同步，正在执行的任务继续运行。 |
| `/status` | 查看状态摘要。开启实时控制后可查看任务详情和待审批请求。 |
| `/stop` | 选择要停止的当前任务或子任务。 |
| `/queue` | 查看排队中的消息。 |
| `/cancel` | 选择一条可撤回的排队消息。 |
| `/steer 先补测试` | 同步开启时，向正在运行的任务补充要求。 |

<details>
<summary>菜单里找不到命令？</summary>

首次验证应用绑定时，服务会补齐缺失的菜单项，保留已有命令的名称和描述。注册菜单需要 `application:app_slash_command:read` 和 `application:app_slash_command:write` 权限。没有这些权限时，仍可手动输入完整命令。

</details>

首次发送普通消息也会开启同步，并将消息转交给主会话。发送 `/detach` 后，接收器会拒绝转交普通消息。请先发送 `/connect`，再重新发送消息。恢复同步时只接收新的回复，不补发暂停期间的内容。**暂停同步不会停止正在执行的任务，也不会撤销授权。**

## 可选功能

安装包已包含原生客户端。答题、图片和审批需要 Node.js 22.16+ 和本机 Orca 工作区访问权限。你可以先用基础模式，稍后再运行 `orca-feishu controls`。群聊默认关闭。

- [原生事项作答](docs/native-answers.zh-CN.md)与[实时控制](docs/runtime.zh-CN.md)
- [内部群聊与话题隔离](docs/groups.zh-CN.md)
- [跨会话评审接力](docs/review.zh-CN.md)与[版本兼容性](#评审接力兼容性)
- [附件、引用消息和进阶部署](docs/cc-gateway.zh-CN.md)

## 项目信息

每个实例绑定一个飞书应用、一位使用者、一个 Orca Bot 和一个主会话。

> **飞书接入依赖 [cc-connect](https://github.com/chenhg5/cc-connect)，安装包已内置所需组件，无需另装。**
>
> 向导通过 cc-connect CLI 扫码创建机器人。[飞书网关](docs/cc-gateway.zh-CN.md)基于 cc-connect 的飞书适配层构建，负责长连接、消息收发、卡片和附件。Orca Feishu 负责主会话同步、面板、答题和审批，Orca 负责管理会话和执行任务。
>
> 感谢 chenhg5 和 cc-connect 社区的开源贡献。

Orca Feishu 是独立维护的实验性社区项目，与 Orca 和飞书官方均无隶属关系。

[架构设计](docs/architecture.zh-CN.md) · [路线图](ROADMAP.zh-CN.md) · [贡献指南](CONTRIBUTING.zh-CN.md) · [安全说明](SECURITY.zh-CN.md) · [MIT 许可证](LICENSE)
