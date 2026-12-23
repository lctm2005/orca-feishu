# 架构与故障排查

[English](architecture.md) · **简体中文**  /  [项目首页](../README.zh-CN.md)

每个实例将一个飞书机器人与一个 Orca Bot 1:1 绑定，私聊仅对绑定用户开放。`/connect` 和 `/detach` 只切换同步状态，不会改绑。服务常驻 Orca 主机，桌面客户端离线时仍可投递消息。遇到安装或运行问题，可直接查看[故障排查](#故障排查)。

![飞书私聊通过长连接与 Orca 双向同步。可选的评审接力通过 lark-cli 读取已登记的话题。两项服务与 Orca 在同一台 Linux 主机上。](deployment.zh-CN.svg)

## 独立服务架构

服务主动建立 WebSocket 连接并由飞书认证。Node.js 接收器或 [Go 网关](cc-gateway.zh-CN.md)核对应用、发送者和会话类型。网关在 cc-connect 处理会话路由前保留原始卡片回调。Python 路由核验绑定关系，区分面板操作和会话消息后再分发。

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
