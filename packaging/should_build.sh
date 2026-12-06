#!/usr/bin/env bash
# 公开的安装包仓库每半小时跑一次（packaging/windows/release-workflow.yml 的 check）：要不要做新的安装包。
# 看这个仓库 main 的最新提交和上一个 Release 说明末尾记的提交；中间改了程序要用的文件才做（只改文档、测试的不做）。
# 输出（GITHUB_OUTPUT）：sha=要做的提交，go=true/false。
# 环境变量：GH_TOKEN（公开仓库自己的）、SOURCE_TOKEN（读这个私有仓库）、RELEASE_REPO、FORCE=true（手动点的：一定做）。
set -euo pipefail
SOURCE_REPO="${SOURCE_REPO:-alaxeecc/alaxee-YuanDai}"
RELEVANT='^(yuandai/|skills/|evals/|money/|world/|stock/|config\.yaml|launch\.py|requirements|packaging/|远黛\.pyw)'

src=$(GH_TOKEN="$SOURCE_TOKEN" gh api "repos/$SOURCE_REPO/commits/main" -q .sha)
body=$(gh release view --repo "$RELEASE_REPO" --json body -q .body 2>/dev/null || true)
last=$(printf '%s' "$body" | grep -oE '<!-- sha:[0-9a-f]+' | head -1 | sed 's/<!-- sha://' || true)
go=false
if [ "${FORCE:-}" = "true" ] || [ -z "$last" ]; then
  go=true
elif [ "$src" != "$last" ]; then
  files=$(GH_TOKEN="$SOURCE_TOKEN" gh api "repos/$SOURCE_REPO/compare/$last...$src" -q '.files[].filename' || echo "packaging/")
  if printf '%s\n' "$files" | grep -qE "$RELEVANT"; then go=true; fi
fi
# 记忆考试的分数掉了不出包（packaging/exam_gate.py 退出码 3；连不上云端、还没有分数、关卡自己出错都照常出）
# EXAM_GATE=off：测试里不连网
if [ "$go" = "true" ] && [ "${EXAM_GATE:-on}" != "off" ]; then
  gate=$(dirname "$0")/exam_gate.py
  rc=0
  [ -f "$gate" ] && { python3 "$gate" || rc=$?; }
  if [ "$rc" = "3" ]; then go=false; fi
fi
echo "main=$src 上一版=${last:-没有} 要做=$go"
echo "sha=$src" >> "$GITHUB_OUTPUT"
echo "go=$go" >> "$GITHUB_OUTPUT"
