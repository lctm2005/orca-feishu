# Orca Feishu

[English](README.md) · **简体中文**

[![测试](https://github.com/lctm2005/orca-feishu/actions/workflows/test.yml/badge.svg)](https://github.com/lctm2005/orca-feishu/actions/workflows/test.yml)
[![MIT 许可证](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

通过飞书私聊连接 Orca Bot 的主会话（Home Chat）。离开电脑后，你可以查看待办事项、跟进任务进度，并在同一个会话里补充要求。

Orca Feishu 部署在运行 Orca 的主机上，通过 WebSocket 主动连接飞书。每个实例绑定一个飞书应用、一位使用者、一个 Orca Bot 和一个主会话。只要主机在线，就能持续接收回复，无需开放公网入站端口或部署中继服务。

[快速开始](#快速开始) · [常用命令](#常用命令) · [可选功能](#可选功能) · [故障排查](docs/architecture.zh-CN.md#故障排查)

> [!IMPORTANT]
> **普通私聊消息可能触发 Bot 在其权限范围内执行任务。** 首次体验建议发送 `/panel`，浏览面板不会启动新任务。开启同步后，主会话中所有新增的可见回复都可能发到私聊，包括从其他入口发起的任务。接入前请了解[服务读取和保存的数据](SECURITY.zh-CN.md)。

## 快速开始

在运行 Orca 的 Linux 主机上准备好 Git、Python 3.11+、Node.js 22、npm 和 `orca-ide`。请使用运行 Orca 的系统账号执行以下命令。下文使用 Node.js 接收器。如需在私聊中传输文件或引用图片，请参阅 [cc-connect 网关指南](docs/cc-gateway.zh-CN.md)。

当前适配 [Orca 1.4.305](https://github.com/stablyai/orca/tree/v1.4.305)。服务依赖 Orca 的本地数据格式，升级 Orca 后请重新运行本地检查。飞书面板和命令回执使用中文。

### 1. 安装接收器

```sh
src="$HOME/.local/share/orca-feishu"
git clone https://github.com/lctm2005/orca-feishu.git "$src"
cd "$src"
npm ci --ignore-scripts
```

### 2. 确认主会话

从第一条命令的结果中选择一个未暂停的 Bot。将第二条命令中的 `YOUR_BOT_NAME` 替换为它的**名称**，并记下配置所需的两个 **ID**。

```sh
orca-ide bot list --json
orca-ide bot chats --bot 'YOUR_BOT_NAME' --json
```

| 配置项 | 填写内容 |
| --- | --- |
| `orca.bot` | 第一条命令中所选 Bot 的 `id` |
| `orca.home` | 第二条命令中标记为 `home=true`、`closed=false` 的会话 ID |
| `orca.label` | 便于识别该实例的显示名称 |

### 3. 创建专用飞书应用

在[飞书开放平台](https://open.feishu.cn/app)创建企业自建应用，启用机器人能力，将可用范围限制为本人。授予应用接收私聊消息和以机器人身份发送消息的权限。

选择长连接方式，订阅**消息事件** `im.message.receive_v1` 和**卡片回调** `card.action.trigger`。如果平台要求先建立连接才能保存订阅，请先完成第 4 步，启动接收器后再回来保存。测试前请发布应用并确认本人可用。

**扫码创建应用（可选）**

如已安装 cc-connect CLI，也可以按[扫码配对指南](docs/cc-gateway.zh-CN.md#扫码配对与菜单设置)在第 4 步的实例目录中运行 `python3 "$src/pair_feishu.py"`。使用目标账号扫描 `auth/qr.png`。凭据保存在 `auth/config.toml`，仍需填写实例的 `config.toml` 并启动服务。若要复用已保存的凭据补齐菜单，可运行 `python3 "$src/pair_feishu.py" --existing-only`。

### 4. 配置并启动服务

将[配置文件](config.example.toml)保存在仓库之外。在同一个终端里创建私有实例目录，打开配置文件。

```sh
inst="$HOME/.local/state/orca-feishu/demo"
install -d -m 700 "$inst"
cd "$inst"
test -e config.toml || install -m 600 "$src/config.example.toml" config.toml
vi config.toml
```

在 `[orca]` 中填入第 2 步的配置。在 `[feishu]` 中填写 `app_id`、`app_secret` 和 `owner_open_id`。其中 `owner_open_id` 必须使用本人在**这个应用下**的 Open ID。

```sh
python3 "$src/special.py" --check && python3 -Bu "$src/special.py"
```

`--check` 在本地检查 Bot 绑定、主会话日志、事项和自动化记录，不会连接飞书。检查通过后，接收器在前台启动。如果找不到 Orca CLI，请将环境变量 `ORCA_CLI_COMMAND` 设为可执行文件的绝对路径。

### 5. 验证连接

终端出现 `WS_READY` 后，在飞书私聊中向机器人发送 `/panel`。打开任意列表再返回，原卡片应随之更新，Orca 不会启动新一轮对话。发送 `/connect` 即可开始接收新回复。

<details>
<summary>使用 systemd 用户服务常驻运行 Node.js 接收器</summary>

先按 Ctrl+C 停止前台进程。[服务文件](docs/orca-feishu@.service)使用上面的安装路径，以下命令启动名为 `demo` 的实例。同一个飞书应用只能运行一个接收器。

```sh
install -D -m 644 "$src/docs/orca-feishu@.service" "$HOME/.config/systemd/user/orca-feishu@.service"
systemctl --user daemon-reload
systemctl --user enable --now orca-feishu@demo
systemctl --user status orca-feishu@demo
```

</details>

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

| 功能 | 启用后可以做什么 |
| --- | --- |
| [事项作答](docs/native-answers.zh-CN.md) | 配对客户端后，点击**提交到原事项**，将结构化答案写回对应的 Orca 事项。 |
| [实时控制与图片](docs/runtime.zh-CN.md) | 处理审批、发送截图，使用 `/stop`、`/queue`、`/cancel` 管理任务与队列。用 `/steer 补充说明` 向当前轮次追加指令，只有命令后的正文会进入会话。 |
| [内部群聊](docs/groups.zh-CN.md) | 本人在群里 @ 机器人，服务核对任务归属后在原话题回复。群任务与主会话共享上下文。 |
| [cc-connect 网关](docs/cc-gateway.zh-CN.md) | 用 Go 网关替换 Node.js 接收器，支持 CardKit 流式更新、原生表格、图片引用和私聊文件传输。构建需要 Go 1.26、Python 3.11+、Git 和 tar。 |

<details>
<summary>从源码构建 cc-connect 网关</summary>

在仓库根目录运行以下命令。构建脚本会在临时目录中检出 [cc-connect 的固定版本](https://github.com/chenhg5/cc-connect/tree/4105ea7920a59da6de14f034214597d065a886f9)。

```sh
python3 gateway/build.py ./cc-feishu-gateway
./cc-feishu-gateway --version
```

按[安装与升级指南](docs/cc-gateway.zh-CN.md)部署生成的文件，通过 `cc_relay.py` 启动网关。切换前请停止同一应用的 Node.js 接收器。

</details>

## 项目信息

Orca Feishu 是独立维护的实验性社区项目，与 Orca 和飞书官方均无隶属关系。

[架构设计](docs/architecture.zh-CN.md) · [路线图](ROADMAP.zh-CN.md) · [贡献指南](CONTRIBUTING.zh-CN.md) · [安全说明](SECURITY.zh-CN.md) · [MIT 许可证](LICENSE)
