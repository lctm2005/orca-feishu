# 架构与故障排查

[English](architecture.md) · **简体中文**  /  [项目首页](../README.zh-CN.md)

每个实例将一个飞书机器人与一个 Orca Bot 1:1 绑定，私聊仅对绑定用户开放。`/connect` 和 `/detach` 只切换同步状态，不会改绑。服务常驻 Orca 主机，桌面客户端离线时仍可投递消息。遇到安装或运行问题，可直接查看[故障排查](#故障排查)。

![桌面版直连 Orca。手机经飞书和 cc-connect 网关连接同一主会话。评审接力通过 lark-cli 单独读取话题。](deployment.zh-CN.svg)

## 谁负责哪一步

| 组件 | 在哪里运行 | 职责 |
| --- | --- | --- |
| Orca 桌面版 | 你的电脑 | 打开 Bot 的主会话，发起任务，查看事项和答案。 |
| 飞书客户端 | 手机或电脑 | 在配对机器人的私聊里接收回复、查看进度、操作卡片。 |
| 飞书网关 | Linux 主机，每个服务实例一个 | 复用 cc-connect 的飞书适配器建立长连接，收发消息、卡片和附件。 |
| Orca Feishu 接收服务 | 同一主机，每个绑定独立运行 | 核对身份，按命令、正文和卡片回调分流，保存同步位置。 |
| Orca Bot | Orca 主机 | 持有会话上下文、执行任务、处理原生操作。 |

**为什么按 Bot 绑定？** 桌面版发起的排查已经有日志、工作区和讨论。手机上的消息交给同一主会话，就能沿用这些信息。若想把项目或权限分开，请为不同 Bot 分别运行 `orca-feishu setup`。群聊是可选入口，和私聊共用主会话的上下文与权限，详见[群聊说明](groups.zh-CN.md)。

**评审接力**另用可选的 systemd 定时器，通过 `lark-cli` 只读检查已登记的话题。提醒只包含话题 ID、会话 ID 和数量，不把评审正文当作指令。[查看登记与去重规则](review.zh-CN.md#登记与去重)

## 消息流向

启用[悬浮菜单与任务会话](floating-menu.zh-CN.md)后，私聊可切换到已核验的任务，群聊继续走主会话。点 **↩ Home** 或发 `/home` 返回。

![查看面板只更新卡片，普通私聊接续原会话，确认提交的答案写回原事项。](message-flow.zh-CN.svg)

服务主动建立 WebSocket 连接并由飞书认证。Node.js 接收器或 [Go 网关](cc-gateway.zh-CN.md)核对应用、发送者和会话类型。网关在 cc-connect 处理会话路由前保留原始卡片回调。Python 路由核验绑定关系，区分面板操作和会话消息后再分发。

<details>
<summary>查看命令、群聊和原生操作的完整路径</summary>

```mermaid
flowchart TD
  DM["飞书私聊"] --> WS["接收器与持久化收件箱"]
  G["内部群提及"] -->|可选| WS
  WS --> R{"Python 路由"}
  R -->|普通消息或已核验的群请求| H["Orca Home Chat"]
  H -->|本地日志| F["可见回复"]
  F --> DM
  H -->|核验回执后回复原话题| G
  R -->|命令或回调| P["面板"]
  P -->|更新卡片| DM
  P -->|确认提交| C["配对客户端"]
  C --> I["原事项"]
  C <-->|实时控制与图片| H
```

</details>

## 数据来源与用途

| 组件 | 职责 |
| --- | --- |
| [消息路由](../special.py) | 通过 Orca CLI 核对 Bot 和主会话，将普通消息发送到绑定会话。[实时客户端](runtime.zh-CN.md)处理图片和实时操作。斜杠命令中仅 `/steer` 的参数会成为会话输入。 |
| [日志读取器](../visible.py) | 以只读方式打开 `~/.orca/agent-session-domain.db`，过滤子智能体、隐藏条目和工具调用内容。 |
| [面板](../panel.py) | 从 `~/.orca/bot-look-around.json` 读取建议和计划运行记录。使用默认本地配置时，以只读方式从 `~/.orca/profiles/local-default/profile-state.db` 读取 Look around 和 Tidy memory 开关。读取失败时省略暂停标记。 |
| [事项作答](native-answers.zh-CN.md) | 校验原问题、本人身份、事项版本、会话和操作凭据。预览不会发送答案。[Orca 的权限校验](https://github.com/stablyai/orca/blob/v1.4.305/src/main/runtime/rpc/methods/bots-caller-gates.ts)会拒绝智能体通过 CLI 代为执行此类操作，因此仅在本人明确提交时通过配对客户端写入。 |

这些本地存储格式可能随 Orca 版本变化。升级后请重新检查兼容性。

## 消息投递与去重

- **接收事件**。分发前记录事件 ID。结果不明时保留记录供核查，避免重复发送可能触发任务的指令。
- **同步回复**。固定应用、租户、发送者和私聊。日志版本变化或日志回退时暂停同步。完整回复发送成功后才推进同步位置。稳定的 UUID 可在飞书去重窗口内减少重复，仍有重复投递的可能。
- **额度提醒**。一次同步期间，同一服务提供方在同一重置周期内的独立 5 小时额度提醒只转发一次。倒计时变化会被忽略，同步位置仍会推进。普通回复和 Orca 的子任务唤醒逻辑不受影响。

## 配置和日志

向导把各个 Bot 的数据隔离在 `~/.local/state/orca-feishu/bot-<16 位标识>/`。以下路径相对于这个目录。手动部署请以自己的服务工作目录为准。

| 位置 | 什么时候查 |
| --- | --- |
| `config.toml` | 核对绑定的 Bot 和主会话。含应用凭据，排错时不要粘贴完整文件。 |
| `data/events.sqlite`、`data/inbox/` | 记录私聊、消息去重、卡片和同步位置。排错时只读检查。 |
| `data/service.log` | 查看向导管理的 systemd 服务是否启动、网关是否已连接。前台运行请看终端输出。 |
| `answer.link`、`runtime.enabled` | 核对配对授权和实时控制开关。`answer.link` 是凭据，请勿分享。 |
| `groups.enabled` | 控制可选群聊入口，修改后重启对应实例。 |

用户服务在 `~/.config/systemd/user/orca-feishu-bot-<16 位标识>.service`。通过 `orca-feishu status` 确认目标，再用 `orca-feishu restart` 选择单个 Bot。重启会短暂断开飞书连接，原会话和派工由 Orca 继续管理。

## 源码导航

| 想修改的行为 | 入口 |
| --- | --- |
| 安装、扫码、绑定 | [npx.cjs](../npx.cjs)、[cli.py](../cli.py)、[pair_feishu.py](../pair_feishu.py) |
| 接收消息与分派命令 | [cc_relay.py](../cc_relay.py)、[commands.py](../commands.py)、[special.py](../special.py) |
| 面板和事项答题 | [panel.py](../panel.py)、[cards.py](../cards.py)、[answers.py](../answers.py) |
| 实时进度和停止操作 | [live.py](../live.py)、[live_cards.py](../live_cards.py)、[原生客户端](../native/runtime.cjs) |
| 送审登记与延迟提醒 | [review_source.py](../review_source.py)、[review.py](../review.py) |

## 插件适用范围

Orca 1.4.305 的[插件清单](https://github.com/stablyai/orca/blob/v1.4.305/docs/reference/plugin-manifest.md)支持受信任的 Node 工作进程和常驻状态栏。[宿主 API](https://github.com/stablyai/orca/blob/v1.4.305/docs/reference/plugin-host-api.md)提供智能体状态，但会话历史不包含对话正文，也缺少主会话日志、事项问题和用户作答的公开接口。

未来可通过权限受限的本地接口，在插件中展示配置、健康状态和同步开关，不开放任意 Shell 命令执行能力。服务仍由主机管理。待上游提供限定范围的事件流后，可替换当前依赖具体版本的读取器。

## 故障排查

| 现象 | 优先检查 | 处理方法 |
| --- | --- | --- |
| 本地检查失败 | CLI 路径、Bot ID、有效主会话和日志兼容性 | 停止实例，在私有目录中重新运行对应入口的 `--check`。 |
| 无法连接 | 应用状态、密钥、出站网络和重复运行的接收器 | 每个应用只启动一个接收器，等待 WebSocket 连接就绪。 |
| 卡片不更新 | 应用发布版本、`card.action.trigger`、原私聊和卡片有效期 | 发送 `/panel` 打开新卡片。 |
| 收不到回复 | 服务日志中的读取错误和当前主会话 | 核对主会话后发送 `/connect`，从当前位置恢复同步。 |
| 事项仍待处理 | 新卡片上是否有 **提交到原事项** | 未配对时在 Orca 的 Needs you 页面作答。已提交过则先核对原事项。 |

示例部署可使用 `systemctl --user stop orca-feishu@demo` 停止服务。回滚前先在本地备份私有状态。启动其他版本前，重新核对 Bot 和日志结构。
