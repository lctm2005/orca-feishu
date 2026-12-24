#!/usr/bin/env bash
set -eu
root=$(cd "$1" && pwd)
cd "$(dirname "$0")"
bash build.sh "$root"
git -C "$root" diff --exit-code HEAD -- src/main/bots src/main/sqlite src/main/native-chat/agent-session-attachments src/main/diagnostics >/dev/null
temp=$(mktemp -d)
trap 'rm -f "$temp/store.cjs"; rmdir "$temp"' EXIT
./node_modules/.bin/esbuild "$root/src/main/bots/bot-items-store.ts" --platform=node --bundle --packages=external --outfile="$temp/store.cjs"
NODE_PATH="$PWD/node_modules" ORCA_STORE_MODULE="$temp/store.cjs" node --test test_client.cjs test_store.cjs test_runtime.cjs test_manage.cjs test_dock.cjs
