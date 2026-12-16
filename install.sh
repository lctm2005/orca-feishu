#!/usr/bin/env bash
# Install the signed-in user's local copy. This script never edits shell startup files.
set -euo pipefail
umask 077
fail() { printf '安装未完成：%s\n' "$*" >&2; exit 1; }
[[ "$(uname -s)" == Linux ]] || fail "请在运行 Orca 的 Linux 主机上执行。"
case "$(uname -m)" in
    x86_64|amd64) arch=amd64 ;;
    aarch64|arm64) arch=arm64 ;;
    *) fail "暂不支持此架构。支持 Linux x86_64 和 ARM64。" ;;
esac
if [[ -z "${ORCA_FEISHU_OFFLINE:-}" ]]; then
    command -v curl >/dev/null || fail "找不到 curl，请先安装。"
fi
for cmd in tar sha256sum python3; do
    command -v "$cmd" >/dev/null || fail "找不到 $cmd，请先安装。"
done
python3 -c 'import sys; sys.exit(sys.version_info < (3,11))' || fail "需要 Python 3.11 或更新版本。"
dest="$HOME/.local/share/orca-feishu-cli"
bin="$HOME/.local/bin"
mkdir -p "$dest/releases" "$bin"
tmp=$(mktemp -d "$dest/.download.XXXXXXXX")
trap 'rm -rf -- "$tmp"' EXIT
url="https://github.com/lctm2005/orca-feishu/releases/latest/download"
file="orca-feishu-linux-$arch.tar.gz"
download() {
    if [[ -n "${ORCA_FEISHU_OFFLINE:-}" ]]; then
        cp "$ORCA_FEISHU_OFFLINE/$1" "$tmp/$1"
    else
        curl --proto '=https' --proto-redir '=https' --retry 2 --connect-timeout 15 -fsSL "$url/$1" -o "$tmp/$1" || fail "下载 $1 失败，请检查到 GitHub 的连接。"
    fi
}
echo "正在安装 Orca Feishu · Linux $arch"
download SHA256SUMS
download "$file"
digest=$(awk -v f="$file" '$2==f {print $1}' "$tmp/SHA256SUMS")
[[ "$digest" =~ ^[0-9a-f]{64}$ ]] || fail "校验清单中没有当前平台的软件包。"
(cd "$tmp"; printf '%s  %s\n' "$digest" "$file" | sha256sum --check --status -) || fail "文件校验失败，未替换原版本。"
mkdir "$tmp/app"
tar --no-same-owner -xzf "$tmp/$file" -C "$tmp/app"
release="$dest/releases/$digest"
"$tmp/app/bin/cc-feishu-gateway" --version >/dev/null
"$tmp/app/bin/cc-connect" --version >/dev/null
python3 -B "$tmp/app/cli.py" --version
if [[ -e "$bin/orca-feishu" || -L "$bin/orca-feishu" ]]; then
    [[ -L "$bin/orca-feishu" && "$(readlink "$bin/orca-feishu")" == "$dest/current/orca-feishu" ]] || fail "已存在其他 orca-feishu 命令，未覆盖。"
fi
if [[ ! -d "$release" ]]; then mv -T "$tmp/app" "$release"; fi
ln -s "$release" "$tmp/current"
mv -Tf "$tmp/current" "$dest/current"
if [[ ! -L "$bin/orca-feishu" ]]; then ln -s "$dest/current/orca-feishu" "$bin/orca-feishu"; fi
echo "✓ 安装完成。命令路径：$bin/orca-feishu"
case ":$PATH:" in *":$bin:"*) ;; *) echo '当前终端可执行 export PATH="$HOME/.local/bin:$PATH" 或使用完整路径。';; esac
if [[ "${1:-}" == --no-setup ]]; then exit 0; fi
if [[ -t 0 ]]; then
    "$bin/orca-feishu" setup "$@"
elif ( : </dev/tty ) 2>/dev/null; then
    "$bin/orca-feishu" setup "$@" </dev/tty
else
    echo '请在交互式终端运行 ~/.local/bin/orca-feishu setup'
fi
