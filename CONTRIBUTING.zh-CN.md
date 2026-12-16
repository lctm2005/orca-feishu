# 贡献指南

[English](CONTRIBUTING.md) · **简体中文**  /  [项目首页](README.zh-CN.md)

测试、示例和截图请使用模拟数据。离线测试无需 Orca 账号或飞书凭据。

## 运行离线测试

在仓库根目录执行以下命令。建议使用与 [CI 工作流](.github/workflows/test.yml)一致的 Node.js 22 和 Python 3.11 或 3.13。

```sh
npm ci --ignore-scripts
python3 -B -m unittest discover
node --test test_receive.cjs
```

修改配对客户端时，还需运行[原生客户端存储测试](docs/native-answers.zh-CN.md#构建客户端)。需要在线验证时，请使用独立的测试租户和 Bot。

## 提交拉取请求

1. 说明问题、预期行为和复现步骤。每个拉取请求聚焦一项改动。
2. 补充回归测试。修改卡片回调时，验证过期卡片、身份不符或伪造操作都无法向会话发送指令。修改消息同步时，覆盖重试逻辑和同步位置的推进时机。
3. 列出验证命令和结果。修改文档时，请同步更新中英文版本并检查链接。
4. 检查变更中是否含有凭据、真实标识符、聊天记录或私有路径。

安全问题请通过[私密渠道报告](SECURITY.zh-CN.md#报告安全漏洞)。贡献内容遵循 [MIT 许可证](LICENSE)。
