# 飞书悬浮菜单与任务会话

[English](floating-menu.md) · **简体中文** · [项目首页](../README.zh-CN.md)

在机器人私聊点 **Needs you** 查看待处理事项，点编号打开操作卡。第二个菜单显示当前会话的子任务和后台活动。Orca 确认没有任务时，第二个菜单会隐藏。

## 为一个应用启用菜单

1. 使用专用飞书应用，完成本人私聊配对，启用 [cc-connect 网关](cc-gateway.zh-CN.md)和[原生控制](runtime.zh-CN.md)。网关和 Python 服务使用同一版代码，一个应用只运行一个接收器。
2. 在飞书开发者后台启用[机器人悬浮菜单](https://open.feishu.cn/document/client-docs/bot-v3/bot-customized-menu)。默认「面板」选择**推送事件**，标识填 `orca_panel`。在原长连接订阅 `application.bot.menu_v6`，保留消息和卡片订阅。
3. 开通 `application:bot.menu:write`，上传图标另需 `im:resource` 或 `im:resource:upload`。发布后确认版本生效。下一步会替换当前应用为绑定人设置的个性化菜单，不会修改权限或代为发布应用。
4. 使用包含此功能的安装包，运行 `orca-feishu menu "Orders"`，把 Orders 换成实际助手名。命令会临时停止已运行的用户服务，退出时重新启动。手动部署时先停止接收器，在私有实例目录执行 `python3 "$SRC/provision_menu.py"`，再启动服务。Python 脚本可加 `--no-icons` 跳过上传。
5. 打开机器人私聊，已暂停同步时发送 `/connect`。核对菜单和 `/status`。客户端更新可能需要几分钟，菜单尚未出现时仍可用命令和卡片。

## 消息和操作

- **切换任务**。点子任务，收到带任务名的切换提示后，后续私聊消息进入对应的原会话，回复从切换时开始同步。点 **↩ Home** 或发 `/home`，从离开主会话的位置恢复同步。两种视图共用一个飞书私聊，群里 @ 仍交给主会话。
- **失效保护**。服务重启后保留当前选择。网关核对应用、租户、本人、私聊、会话版本和派工关系。任务已结束或无法验证时，不会把消息自动改投主会话。请主动返回 Home。`/detach` 暂停同步并退出当前任务。
- **状态**。两个空闲任务显示 `2 workers`。一个运行、一个空闲时显示 `1 running`，两行都可以查看。等待、失败、子代理和后台命令分别显示。时间按最近一次状态变化计算。父会话空闲时，子会话仍可能有后台命令。
- **处理事项**。使用两层菜单和一张操作卡。可选查看／作答、稍后提醒、完成或取消。提醒时间按北京时间计算。点选完成或取消会关闭 Orca 原事项，可能结束关联任务。这些操作走本机配对接口，不向普通会话发送指令。
- **数据范围**。飞书会收到精简的任务标题、数量和状态。私有实例目录保存图标标识、会话选择、同步位置和卡片回执。详见[安全说明](../SECURITY.zh-CN.md)。

## 重建状态显示模块

仓库中的 `native/orca-dock.cjs` 包含 Orca v1.4.319 的展示函数，安装包附带 [MIT 许可](../native/orca-dock.LICENSE)。本地 Orca 仓库需包含 v1.4.305 和 v1.4.319 两个版本。请从本项目根目录运行以下命令。

```sh
export ORCA_SRC=/path/to/orca
npm ci --prefix native --ignore-scripts
python3 native/check-orca.py
python3 native/build-orca.py
bash native/test-store.sh "$ORCA_SRC"
```

数据库测试要求检出固定的 v1.4.305。展示模块单独从 Git 读取固定版本，不会切换检出目录。升级前可向检查脚本传入已拉取的新修订号，核对状态和计数规则。
