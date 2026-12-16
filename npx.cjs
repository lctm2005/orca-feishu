#!/usr/bin/env node
"use strict";

// Keep the executable and service outside npm's disposable npx cache.
const fs = require("node:fs");
const path = require("node:path");
const { homedir } = require("node:os");
const { spawnSync } = require("node:child_process");

function run(program, args, env = process.env) {
  const child = spawnSync(program, args, { stdio: "inherit", env });
  if (child.error) {
    console.error("无法启动 " + program + "。请检查是否已安装且有执行权限。");
  }
  if (child.status !== 0) process.exit(child.status ?? 1);
}

if (process.platform !== "linux" || !["x64", "arm64"].includes(process.arch)) {
  console.error("请在运行 Orca 的 Linux x86_64 或 ARM64 主机上执行。");
  process.exit(1);
}

const args = process.argv.slice(2);
const current = path.join(homedir(), ".local/share/orca-feishu-cli/current");
const cli = path.join(current, "orca-feishu");
const versionFile = path.join(current, "VERSION");
const version = "v" + require("./package.json").version;
const bundled = path.join(__dirname, "bundles");
const installed = fs.existsSync(cli) && fs.existsSync(versionFile)
  ? fs.readFileSync(versionFile, "utf8").trim()
  : null;

// Management commands operate on the existing installation. Running setup
// from a newer release upgrades the files without restarting any service.
const setup = !args.length || ["setup", "--no-setup", "--foreground"].includes(args[0]);
const newer = installed && version.localeCompare(installed, "en", { numeric: true }) > 0;
if (!installed || (setup && newer)) {
  const env = { ...process.env };
  if (fs.existsSync(bundled)) env.ORCA_FEISHU_OFFLINE = bundled;
  run("bash", [path.join(__dirname, "install.sh"), "--no-setup"], env);
}
if (args[0] === "--no-setup") {
  if (installed && !newer) console.log("已安装 Orca Feishu " + installed);
} else {
  run(cli, args);
}
