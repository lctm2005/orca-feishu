# 手动安装 Node.js 接收器

> 仅适用于维护旧版或手动部署。首次使用请走[命令行向导](../README.zh-CN.md#快速开始)。

在运行 Orca 的 Linux 主机上准备好 Git、Python 3.11+、Node.js 22、npm 和 `orca-ide`。请使用运行 Orca 的系统账号执行以下命令。下文使用 Node.js 接收器。如需在私聊中传输文件或引用图片，请参阅 [cc-connect 网关指南](cc-gateway.zh-CN.md)。

当前适配 [Orca 1.4.305](https://github.com/stablyai/orca/tree/v1.4.305)。服务依赖 Orca 的本地数据格式，升级 Orca 后请重新运行本地检查。飞书面板和命令回执使用中文。

## 1. 安装接收器

```sh
src="$HOME/.local/share/orca-feishu"
git clone https://github.com/lctm2005/orca-feishu.git "$src"
cd "$src"
npm ci --ignore-scripts
```

## 2. 确认主会话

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

## 3. 创建专用飞书应用

在[飞书开放平台](https://open.feishu.cn/app)创建企业自建应用，启用机器人能力，将可用范围限制为本人。授予应用接收私聊消息和以机器人身份发送消息的权限。

选择长连接方式，订阅**消息事件** `im.message.receive_v1` 和**卡片回调** `card.action.trigger`。如果平台要求先建立连接才能保存订阅，请先完成第 4 步，启动接收器后再回来保存。测试前请发布应用并确认本人可用。

**扫码创建应用（可选）**

如已安装 cc-connect CLI，也可以按[扫码配对指南](cc-gateway.zh-CN.md#扫码配对与菜单设置)在第 4 步的实例目录中运行 `python3 "$src/pair_feishu.py"`。使用目标账号扫描 `auth/qr.png`。凭据保存在 `auth/config.toml`，仍需填写实例的 `config.toml` 并启动服务。若要复用已保存的凭据补齐菜单，可运行 `python3 "$src/pair_feishu.py" --existing-only`。

## 4. 配置并启动服务

将[配置文件](../config.example.toml)保存在仓库之外。在同一个终端里创建私有实例目录，打开配置文件。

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

## 5. 验证连接

终端出现 `WS_READY` 后，在飞书私聊中向机器人发送 `/panel`。打开任意列表再返回，原卡片应随之更新，Orca 不会启动新一轮对话。发送 `/connect` 即可开始接收新回复。

<details>
<summary>使用 systemd 用户服务常驻运行 Node.js 接收器</summary>

先按 Ctrl+C 停止前台进程。[服务文件](orca-feishu@.service)使用上面的安装路径，以下命令启动名为 `demo` 的实例。同一个飞书应用只能运行一个接收器。

```sh
install -D -m 644 "$src/docs/orca-feishu@.service" "$HOME/.config/systemd/user/orca-feishu@.service"
systemctl --user daemon-reload
systemctl --user enable --now orca-feishu@demo
systemctl --user status orca-feishu@demo
```

</details>
