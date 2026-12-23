#!/bin/bash
# Neo 側で実行する。自作の自動ジョブを止め、再起動後も動かないようにする。
# 設定ファイルは消さない。確認だけなら DRY_RUN=1 を付ける。戻すときは --undo。
set -uo pipefail
D="gui/$(id -u)"
for f in "$HOME"/Library/LaunchAgents/{com.lagado,com.awashima,com.awaashima,com.chikuichi,jp.lagado}.*.plist; do
  [[ -f "$f" ]] || continue
  l="$(basename "$f" .plist)"
  if [[ "${DRY_RUN:-0}" == "1" ]]; then echo "対象: $l"; continue; fi
  if [[ "${1:-}" == "--undo" ]]; then
    launchctl enable "$D/$l"; launchctl bootstrap "$D" "$f" 2>/dev/null; echo "再開: $l"
  else
    launchctl disable "$D/$l"; launchctl bootout "$D/$l" 2>/dev/null; echo "停止: $l"
  fi
done
