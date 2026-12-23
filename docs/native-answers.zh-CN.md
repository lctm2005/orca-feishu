# 在飞书中回答 Orca 事项

[English](native-answers.md) · **简体中文**  /  [项目首页](../README.zh-CN.md)

适用于 `/needs` 中包含结构化问题的事项，每份表单最多包含 5 道题。配对客户端前只能预览。运行中会话的提问和工具审批见[实时控制](runtime.zh-CN.md)。

## 看懂方案和选项

方案对比中，P0、P1 等标签与各自的说明放在同一个底块里。收起对比后仍可看到建议和答案。实际可选答案以题目下方的下拉框为准。选项较多或文字较长时，卡片会逐行展示完整答案，推荐项置顶并标星。按对应字母在下拉框选择，默认不预选。选项超过 8 个或卡片空间不足时使用紧凑布局。

## 填写并提交答案

1. 发送 `/needs`，打开最新的事项卡片。旧卡片可能只支持预览。
2. 选择已有选项，或选择 **其他（自填）** 并在该题下方填写答案。多选题可同时选择已有选项并添加一个自填答案。默认不预选任何选项。
3. 按需填写表单末尾的备注。备注适用于整份表单，不会替换任何一道题的答案。
4. 单击 **提交到原事项** 即可提交，任务可能随之恢复执行。旧版卡片若显示 **核对答案**，还需单独确认。
5. 确认卡片显示 **已提交** 和 Orca 事件 ID。若未收到回执，请先在 Orca 中核对原事项。

## 构建客户端

在运行 Orca **1.4.305** 的 Linux 主机上使用 Node.js 22.16+ 和未修改的上游源码。构建会引入 [Orca 客户端和答案格式化代码](https://github.com/stablyai/orca/tree/v1.4.305/src/shared)，遵循[上游许可证](../native/orca-api.LICENSE)。

```sh
src="$HOME/.local/share/orca-feishu"
upstream="$HOME/.local/share/orca-answer-source"
git clone --filter=blob:none --sparse --depth 1 --branch v1.4.305 https://github.com/stablyai/orca.git "$upstream"
git -C "$upstream" sparse-checkout set src/shared src/main/bots src/main/sqlite src/main/native-chat/agent-session-attachments src/main/diagnostics
npm ci --prefix "$src/native" --ignore-scripts
bash "$src/native/test-store.sh" "$upstream"
```

脚本会构建客户端，并使用内存数据库运行测试。测试不会打开正在运行的实例，也不会发送消息。

## 在 Orca 主机上配对

> [!WARNING]
> **配对会授予工作区访问权限。** 持有 `answer.link` 的人可以使用该授权。请保护系统账号，为不同信任范围分别配对，并避免将配对链接写入日志或聊天记录。

确认服务端已固定使用 `--bind 127.0.0.1`。在其他配置下创建链接可能扩大监听范围。客户端仅接受本机回环地址直连，不申请桌面控制权限。

先运行 `orca-ide pair devices --environment local`。Orca 可能复用未使用的配对邀请，请勿占用留给其他用户或服务的邀请。获得运维人员授权后，关闭 Shell 命令跟踪，在私有实例目录中通过管道将邀请直接传给客户端。

```sh
(
  set -e
  cd "$HOME/.local/state/orca-feishu/demo"
  umask 077
  test ! -e answer.link
  orca-ide pair --environment local --address 127.0.0.1 --json |
    node "$src/native/client.cjs" pair
)
```

收到 `ok` 后，在 Orca 的有效连接中核对新增设备。接收器创建下一张卡片时会检测已保存的配对文件。重新发送 `/needs`，确认卡片上出现提交按钮。

## 取消配对

停止实例，在 Orca 中撤销对应设备，再移除本地 `answer.link`。重启实例并打开新卡片，确认已恢复预览模式。发送 `/detach` 后设备授权仍然有效。

## 提交校验与限制

| 阶段 | 校验内容 |
| --- | --- |
| 卡片回调 | 核对应用、租户、本人身份、私聊、原消息和卡片引用的有效性，将选项标识还原为原始标签。 |
| 提交前 | 复核事项归属、会话、版本和问题摘要。客户端重新读取事项，按 Orca 的规则格式化答案。 |
| 写入与回执 | 将事项 UID、问题事件 ID 和可用于去重的请求 ID 传给[原生用户接口](https://github.com/stablyai/orca/blob/v1.4.305/src/main/runtime/rpc/methods/bots-items-owner-comment.ts)。Orca 拒绝已被替换的问题，并对重复请求去重。 |

缺少回执时，服务会尽可能通过事项动态核实结果。若仍无法确认，服务会阻止再次提交。请由事项负责人在 Orca 中核对原事项。
