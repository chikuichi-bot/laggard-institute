#!/bin/bash
# Mac mini 側で実行する。jobs_triage.tsv の「移す」だけを有効にする。
# 「要確認」は決めてから、表の判定を「移す」に変えてから実行する。
# 確認だけなら DRY_RUN=1 を付ける。
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
TSV="${TSV:-$HERE/jobs_triage.tsv}"
SRC="${SRC:-$HOME/LaunchAgents_移行待ち}"
DST="${DST:-$HOME/Library/LaunchAgents}"
U="gui/$(id -u)"
mkdir -p "$DST"
awk -F'\t' 'NR>1 && $2=="移す"{print $1}' "$TSV" | while read -r label; do
  f="$SRC/$label.plist"
  if [[ ! -f "$f" ]]; then echo "見つからない（スキップ）: $label"; continue; fi
  if [[ "${DRY_RUN:-0}" == "1" ]]; then echo "対象: $label"; continue; fi
  cp "$f" "$DST/" || { echo "コピー失敗: $label"; continue; }
  launchctl enable "$U/$label" 2>/dev/null
  launchctl bootout "$U/$label" 2>/dev/null
  if launchctl bootstrap "$U" "$DST/$label.plist"; then echo "開始: $label"; else echo "失敗: $label"; fi
done
