#!/usr/bin/env bash
set -eu
root=$(cd "$1" && pwd)
test "$(git -C "$root" rev-parse HEAD)" = 03d73f1932d9edb85841a0f37ae602948c528900
git -C "$root" diff --exit-code HEAD -- src/shared >/dev/null
cd "$(dirname "$0")"
"${ESBUILD:-./node_modules/.bin/esbuild}" orca-api.ts --alias:orca="$root/src/shared" --format=cjs --platform=node --target=node22 --bundle --packages=external --outfile=orca-api.cjs --legal-comments=inline
cp "$root/LICENSE" orca-api.LICENSE
