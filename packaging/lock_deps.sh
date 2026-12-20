#!/usr/bin/env bash
# 重新生成 requirements-lock-windows.txt（安装包组件的固定版本，说明见那个文件开头）。
# 用 uv 按 Windows + Python 3.12（和 release-workflow.yml 里的一样）解析，在 Linux / Mac 上跑也是 Windows 的结果。
# 用法：bash packaging/lock_deps.sh            —— 取现在能装到的版本
#       bash packaging/lock_deps.sh 2026-12-04T16:18:59Z —— 只看这个时间之前发布的（重现某次打包）
set -euo pipefail
cd "$(dirname "$0")/.."
command -v uv >/dev/null || { echo "先装 uv：pip install uv" >&2; exit 1; }
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
printf 'pip\npytest>=8.0\nziglang==0.17.1\n' > "$tmp/extra.txt"            # build.ps1 另外装的三样（ziglang 版本和 build.ps1 里钉的一致）
args=(requirements.txt requirements-voice.txt requirements-desktop.txt "$tmp/extra.txt"
      --python-platform x86_64-pc-windows-msvc --python-version 3.12 --no-header --no-annotate -o "$tmp/out.txt")
[ $# -ge 1 ] && args+=(--exclude-newer "$1")
uv pip compile "${args[@]}"
{ sed -n '/^#/p;/^$/q' requirements-lock-windows.txt; cat "$tmp/out.txt"; } > requirements-lock-windows.txt.new
mv requirements-lock-windows.txt.new requirements-lock-windows.txt
echo "已更新 requirements-lock-windows.txt（$(grep -c '==' requirements-lock-windows.txt) 个组件）"
