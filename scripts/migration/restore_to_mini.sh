#!/bin/bash
# Mac mini 側で実行する。backup_critical.sh のコピーをホームへ戻す。
# 使い方: bash "/Volumes/Lagado SSD/Mac移行_重要データ/home/Projects/laggard-institute/scripts/migration/restore_to_mini.sh" "/Volumes/Lagado SSD"
# 自動ジョブ（LaunchAgents）は二重実行を防ぐため、ここでは有効にせず ~/LaunchAgents_移行待ち に置く。
set -uo pipefail

SRC="${1:-}/Mac移行_重要データ"
[[ -f "$SRC/MANIFEST.txt" ]] || { echo "バックアップが見つかりません: $SRC"; exit 1; }
grep -q '^status=COMPLETE' "$SRC/MANIFEST.txt" || { echo "このバックアップは完了していません。Neo でやり直してください。"; exit 1; }

want="$(sed -n 's/^user=//p' "$SRC/MANIFEST.txt")"
if [[ "$want" != "$(whoami)" ]]; then
  echo "ユーザー名が違います（Neo: $want / この Mac: $(whoami)）。自動ジョブや履歴のパスが合わなくなるので中止します。"; exit 1
fi
if [[ -e "$HOME/Library/Application Support/Cursor/User/globalStorage/state.vscdb" && "${RESUME:-0}" != "1" ]]; then
  echo "この Mac にはもう Cursor のデータがあります。上書きを避けるため中止します。"
  echo "（この復元が途中で止まっただけなら、先頭に RESUME=1 を付けて再実行してください）"; exit 1
fi

if ! caffeinate -i rsync -a --partial --exclude='/Library/LaunchAgents' "$SRC/home/" "$HOME/"; then
  echo "コピー中にエラーが出ました。RESUME=1 を付けてもう一度実行してください。"; exit 1
fi
if [[ -d "$SRC/home/Library/LaunchAgents" ]]; then
  mkdir -p "$HOME/LaunchAgents_移行待ち"
  rsync -a "$SRC/home/Library/LaunchAgents/" "$HOME/LaunchAgents_移行待ち/" || exit 1
fi
echo "復元が終わりました。次に Cursor と Grok Build をインストールしてください。"
