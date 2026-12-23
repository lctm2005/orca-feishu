# 飞书评审话题接力

[English](review.md) · [返回项目](../README.zh-CN.md)

`orca-feishu review` 是可选的独立轮询任务。它把指定飞书话题的新反馈提醒投到原 Orca 开发会话。原派工已结束时，改投发起派工的 Bot 主会话。无需桌面端在线，也不需要第二条飞书事件连接。

## 信任边界

- 每份配置锁定一个本机 Bot、该 Bot 的 Home Chat、一个飞书 CLI 配置档、登录用户、发送应用、群和评审者。使用专用受信任账号。只读接口会以该用户身份读取登记话题，包括其中其他成员的消息。不要在不受信任的共享宿主启用。
- 仅识别上述主会话直接派发的本机开发会话。用 Orca 派工、任务、会话、工作区和日志代次确定归属。不会从消息正文、群名、MR 号或最近活跃终端推断目标。原任务仍在运行且会话正忙时排队。身份冲突、目标不明或日志格式改变时不猜测。
- 只读取指定群中由指定应用发送的根消息。其他应用和用户须列入 reviewers。同一应用的回声默认忽略。仅当本机 Botmux 的话题会话、群、应用、根、话题和最终投递证据匹配，才将同应用消息当作独立反馈。工作卡、控制卡、已撤回消息会被过滤。缺少 Botmux 记录时不推断。
- 只向 Orca 聊天发送固定的只读核对提醒，含话题 ID、原会话 ID 和数量。飞书正文、发件人名称、卡片内容均不进入提示词。不调用飞书写接口，不批准、不自动合入。原会话的回复仍可能通过现有私聊同步发给本人。该扩展不替代人工审批。
- 兼容范围是当前本机 Orca SQLite 的 dispatch_contexts、journal_chat_state 和 journal_items，以及 Botmux 的 sessions.db 和 turn-sends。数据库以只读方式打开。升级后先运行 preview。缺少 journal 数据、被截断的输出、未读回确认的发送和仅有 MR 链接的消息不自动接入。

## 开通

v0.2.0 仅识别 Claude Code 的 `Bash` 回执。使用 Codex 时，请先[验证送审登记](#验证送审登记)。定时器模板位于 `~/.local/share/orca-feishu-cli/current/docs/`。私聊发送 `/detach` 不会停用定时器。

1. 在 Linux 上准备 Python 3.11+、zstd、orca-ide、lark-cli。使用已登录且可以读取相应话题的配置档。每个实例独占一个 0700 私有目录。下面的标识符均为示例。

```sh
umask 077
D="$HOME/.local/state/orca-feishu/review-example"
mkdir -p "$D"
```

2. 在此目录新建权限为 0600 的 `review.toml`。bot 和 home 分别从本机 Orca 的 bot list 和 bot chats 获取。app 与 owner 来自该配置档的 auth status。reviewers 中机器人用应用 ID，真人用对应应用的 open ID。

```toml
bot = "00000000-0000-0000-0000-000000000001"
home = "00000000-0000-0000-0000-000000000002"
profile = "review"
app = "cli_example01"
owner = "ou_example01"
chat = "oc_example01"
reviewers = ["cli_example02"]
```

3. 执行预览，核对归属后初始化。首次运行只为前 24 小时内发现的送审建立基线，不补发旧反馈。每个话题按首次送审时间跟踪 14 天。配置发生变化时需使用新的状态目录，停用旧任务以免双投。

```sh
orca-feishu review preview --config "$D/review.toml"
orca-feishu review init --config "$D/review.toml"
```

4. 从本仓库 docs 目录安装[用户服务](orca-feishu-review@.service)和[定时器](orca-feishu-review@.timer)。核对服务中的 PATH 和 orca-feishu 可执行路径。独立于原 WebSocket 接收器，不需要重启 Botmux。

```sh
install -d "$HOME/.config/systemd/user"
install -m 600 docs/orca-feishu-review@.{service,timer} "$HOME/.config/systemd/user/"
systemctl --user daemon-reload
systemctl --user enable --now orca-feishu-review@review-example.timer
orca-feishu review status --config "$D/review.toml"
```

## 验证送审登记

当前源码支持 Orca 1.4.305 中 Claude Code 的 `Bash` 和 Codex 的 `shell` 日志。两者都要求命令已完成，若有退出码则必须为 0。普通聊天、读取文件、搜索、失败的命令和无法还原完整输出的记录均跳过。

在同一台 Linux 主机上配置好 `review.toml`，让开发会话完成一次送审，再从包含此改动的仓库根目录运行以下命令。首次预览只查最近 24 小时的送审，不会发送提醒。

```sh
python3 -B cli.py review preview --config "$D/review.toml"
```

在 `watches` 中核对 `root`（飞书根消息）、`worker`（开发会话）和 `task`（任务），确认 `error` 为空且没有冲突。升级 Orca 后请重新验证。预览不会升级已安装的服务。使用未发布源码时，初始化和定时器的 `poll` 也要调用同一份源码，例如将服务模板里的 `%h/.local/bin/orca-feishu` 换成 `/usr/bin/python3 -B /绝对路径/orca-feishu/cli.py`，按本机实际路径填写。

## 登记与去重

送审脚本返回完整的 `brr-send` 成功回执时，服务会自动识别。其他工具确认发送成功后，请让原开发会话单独执行以下命令并保留完整输出。Claude Code 和 Codex 分别通过 `Bash` 和 `shell` 记录调用。在独立终端执行只会打印回执。

```sh
orca-feishu review receipt --config "$D/review.toml" --root om_example01
```

服务按原始话题跟踪复评，识别新消息与同 ID 内容更新。约每分钟检查一次，六小时后空闲话题每十分钟，一天后每小时。新变化安静 90 秒后合并通知，每个话题两次通知至少间隔十分钟。旧的短期 wait 可以继续使用，二者不共享消费游标。已处理的待通知批次可用 `review ack --config … --root …` 确认。超出期限的未处理批次留在本机。

## 故障和停用

状态文件只记录身份、任务、时间、消息 ID、摘要指纹及投递状态，位于配置旁的 review-state.json。发送前原子落盘，拿到 Orca requestId 后推进去重记录。requestId 只表示已接受。若发送结果不明则显示 uncertain，先核对目标会话，再手动 ack，不盲目重发。conflict 表示多个派工争用同一根消息。close 关闭一条登记。可用以下命令停止整个实例，私有文件不会删除。

```sh
systemctl --user disable --now orca-feishu-review@review-example.timer
systemctl --user stop orca-feishu-review@review-example.service
```
