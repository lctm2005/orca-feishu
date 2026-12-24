# Orca Feishu

[English](README.md) · **简体中文**

[![测试](https://github.com/lctm2005/orca-feishu/actions/workflows/test.yml/badge.svg)](https://github.com/lctm2005/orca-feishu/actions/workflows/test.yml)
[![MIT 许可证](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

**在 Orca 桌面版发起任务，出门后用手机飞书接着做。** 一个 Orca Bot 绑定一个专属飞书机器人。你在手机上追问、查看进度或提交答案，回到电脑还能看到同一项任务。

[快速开始](#快速开始) · [手机演示](#用手机接着做) · [评审接力](#跨会话评审接力) · [部署架构](#部署架构) · [常用命令](#常用命令)

![Orca 桌面版和手机飞书里的同一个事项 #42。电脑发起排查，手机选择处理方式，结果回到 Orders。](docs/desktop-mobile.zh-CN.svg)

在电脑上问 `Orders`「为什么一次付款生成了两笔订单？」离开工位后，在手机飞书里打开「订单助手」。开启同步后就能收到调查结果。选「返回已有订单」并提交，回到桌面版就能在 **#42** 看到这次决定。

## 快速开始

先在 Orca 打开要绑定的 Bot 主会话（Home Chat）。在运行 Orca 的 **Linux 主机**上，用同一个系统账号执行安装命令。Mac 可以用作桌面客户端，安装器仅支持 Linux x86_64 和 ARM64。

```sh
npx orca-feishu@latest
```

需要 Node.js 18+（含 npx）、Python 3.11+、tar 和 sha256sum。npm 提示安装时输入 `y`。安装包已内置 [cc-connect](https://github.com/chenhg5/cc-connect) 所需组件，无需 sudo 或编译。

1. **选 Bot。** 在向导里选择 `Orders` 或你要接入的 Bot。向导会找到它的主会话。
2. **扫码绑定。** 选「扫码新建专用机器人」，确认飞书租户后扫码。打开终端提示的机器人，私聊发 `/panel`。如果向导给出一次性口令，就单独发送口令，别发到群里。
3. **启动并验证。** 按提示选择是否启用原生操作。看到面板后发送 `/connect`，确认提示「已连接」和正确的 Bot 名称。此后主会话的新回复会出现在这条私聊里。

> [!IMPORTANT]
> **只想看看就发 `/panel`。** 普通消息可能让 Bot 使用已有权限执行任务。开启同步后，从其他入口发起的任务也可能出现在这条私聊里。[了解数据和权限](SECURITY.zh-CN.md)

[其他安装方式](#安装与维护) · [升级已有安装](#升级已有安装) · [连接失败排查](docs/architecture.zh-CN.md#故障排查)

## 用手机接着做

安装时已经完成 **1:1 绑定**。`/connect` 只负责开启同步，不会新建会话或更换 Bot。

![18 秒飞书私聊演示。发送 /connect 后展开任务，比较方案，选择返回已有订单，提交到事项 42 并收到回执。](docs/demo.zh-CN.svg)

*18 秒循环演示，使用模拟数据。*

| 当前遇到的情况 | 在手机上怎么做 |
| --- | --- |
| 看到重复下单的原因，想先验证 | 回复「先补一条回归测试」。Bot 在原主会话里继续，已有日志和讨论都在。 |
| 想知道几个子任务分别在做什么 | 点进度卡右侧的数量，展开事项和子任务。查看耗时和最近进展，也可以点某个子任务旁的「停止」。需开启[实时控制](docs/runtime.zh-CN.md)。 |
| Bot 在等你选择处理方式 | 发 `/needs`，打开事项，比较方案。推荐项带星，默认不预选。[配对后](docs/native-answers.zh-CN.md)点「提交到原事项」，再核对回执。 |
| 另一个项目也想接入 | 在主机上运行 `orca-feishu setup`，再配一个专属机器人。不同 Bot 各用一条私聊。 |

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

**只有运行 Orca 的主机需要常在线。** 桌面版直接访问 Orca，手机通过飞书机器人访问同一个 Bot。Orca Feishu 和 Orca 装在一起，主动连接飞书，不需要公网入站端口。

![桌面版直连 Orca。手机经飞书和 cc-connect 网关连接同一主会话。评审接力通过 lark-cli 单独读取话题。](docs/deployment.zh-CN.svg)

内置的 [cc-connect](https://github.com/chenhg5/cc-connect) CLI 负责扫码创建机器人，[飞书网关](docs/cc-gateway.zh-CN.md)复用它的适配器收发消息和卡片。Orca Feishu 核对绑定、区分操作并同步回复。会话和任务由 Orca 管理。评审接力默认关闭，开启后通过 `lark-cli` 单独读取已登记的话题。

### 消息会发到哪里

发「先补一条测试」，`Orders` 会在主会话里继续处理。答题卡上的选项只有在你点「提交到原事项」后，才会写回对应事项。

![查看面板只更新卡片，普通私聊接续原会话，确认提交的答案写回原事项。](docs/message-flow.zh-CN.svg)

### 关掉电脑后会怎样

| 操作 | 对任务和消息的影响 |
| --- | --- |
| 关掉 Orca 桌面版 | 只要运行 Orca 和网关的 Linux 主机仍在线，手机就能继续收到回复。若这台电脑本身就是主机，休眠或关机会中断同步。 |
| 在飞书发 `/detach` | 仅暂停私聊同步。任务继续，设备授权和评审定时器仍有效。恢复同步后不补发暂停期间的回复。 |
| 重启 Orca Feishu | 保留配对。日志未重置时，从上次成功投递的位置继续同步。日志发生回退或重置时会暂停，请先核对原会话。 |

[组件与数据流](docs/architecture.zh-CN.md) · [配置和日志位置](docs/architecture.zh-CN.md#配置和日志) · [源码导航](docs/architecture.zh-CN.md#源码导航)

## 常用命令

启用[悬浮菜单与任务会话](docs/floating-menu.zh-CN.md)后，可在私聊查看 Needs you、切换到已核验的子任务并直接发消息。点 **↩ Home** 或发 `/home` 返回。群聊仍使用主会话。

在飞书私聊输入 `/` 打开菜单。首次发送普通消息也会开启同步。暂停后需先恢复同步，再重发消息。最后四条命令需要开启[实时控制](docs/runtime.zh-CN.md)。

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

## 安装与维护

命令不在 PATH 时，用 `~/.local/bin/orca-feishu`。向导优先使用 systemd 用户服务。前台运行时请保持终端打开。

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

[手动安装源码](docs/manual.zh-CN.md)时，请确保同一应用只有一个接收器。

## 可选功能

安装包已包含原生客户端。答题、图片和审批需要 Node.js 22.16+ 和本机 Orca 工作区访问权限。你可以先用基础模式，稍后再运行 `orca-feishu controls`。群聊默认关闭。

- [原生事项作答](docs/native-answers.zh-CN.md)与[实时控制](docs/runtime.zh-CN.md)
- [内部群聊与话题隔离](docs/groups.zh-CN.md)
- [跨会话评审接力](docs/review.zh-CN.md)与[版本兼容性](#评审接力兼容性)
- [附件、引用消息和进阶部署](docs/cc-gateway.zh-CN.md)

## 项目信息

感谢 chenhg5 和 [cc-connect](https://github.com/chenhg5/cc-connect) 社区提供飞书适配器和扫码工具。

Orca Feishu 是独立维护的实验性社区项目，与 Orca 和飞书官方均无隶属关系。

[架构设计](docs/architecture.zh-CN.md) · [更新日志](CHANGELOG.zh-CN.md) · [路线图](ROADMAP.zh-CN.md) · [贡献指南](CONTRIBUTING.zh-CN.md) · [安全说明](SECURITY.zh-CN.md) · [MIT 许可证](LICENSE)
