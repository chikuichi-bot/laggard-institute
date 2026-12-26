#!/bin/bash
# 重要データの保険コピー。元データは読むだけで、削除も移動もしない。
# 使い方: bash backup_critical.sh "/Volumes/buffalo_4T"
#         bash backup_critical.sh "/Volumes/Lagado SSD"
# 途中で止まっても、同じコマンドで続きから再開できる。
set -uo pipefail

VOL="${1:-}"
if [[ -z "$VOL" || ! -d "$VOL" ]]; then
  echo "保存先のディスクが見つかりません: ${VOL:-（未指定）}"; exit 1
fi
if [[ "${SKIP_RUNNING_CHECK:-0}" != "1" ]]; then
  if pgrep -x Cursor >/dev/null; then
    echo "Cursor がまだ動いています。Cursor と Grok Build を終了（⌘Q）してから、もう一度実行してください。"; exit 1
  fi
  if pgrep -x grok-agents >/dev/null; then
    # 画面を閉じても裏方（grok-agents）が残ることがある
    read -r -p "Grok Build の裏方がまだ動いています。Grok Build を終了済みなら y を押すと止めて続けます [y/N]: " ans || ans=""
    [[ "$ans" == "y" ]] || { echo "中止しました。"; exit 1; }
    pkill -TERM -x grok-agents; sleep 5
    pgrep -x grok-agents >/dev/null && { echo "止まりませんでした。Mac を再起動し、何も開かずにもう一度実行してください。"; exit 1; }
  fi
fi

DST="$VOL/Mac移行_重要データ"
CUR="Library/Application Support/Cursor"
DB="$CUR/User/globalStorage/state.vscdb"
FAILED=()

mkdir -p "$DST/home" || { echo "書き込めません。ターミナルのフルディスクアクセスを確認してください。"; exit 1; }
echo "status=RUNNING" > "$DST/MANIFEST.txt"

# --delete: 前回の古い -wal が残ると、新しい DB と組み合わさって壊れるため、控えの中だけ掃除する
copy() { # copy <ホームからの相対パス> [rsyncの追加引数...]
  local rel="$1"; shift
  [[ -e "$HOME/$rel" ]] || { echo "-- なし（スキップ）: $rel"; return 0; }
  echo "== $rel"
  mkdir -p "$DST/home/$(dirname "$rel")"
  if [[ -d "$HOME/$rel" ]]; then
    mkdir -p "$DST/home/$rel"
    caffeinate -i rsync -a --partial --delete "$@" "$HOME/$rel/" "$DST/home/$rel/" || FAILED+=("$rel")
  else
    caffeinate -i rsync -a --partial "$HOME/$rel" "$DST/home/$rel" || FAILED+=("$rel")
  fi
}

if [[ -f "$HOME/$DB" ]]; then
  echo "== Cursor の本体DB（いちばん時間がかかります）"
  mkdir -p "$DST/home/$(dirname "$DB")"
  rm -f "$DST/home/$DB.partial"
  if caffeinate -i rsync -a "$HOME/$DB" "$DST/home/$DB"; then
    for suf in -wal -shm; do
      if [[ -f "$HOME/$DB$suf" ]]; then
        caffeinate -i rsync -a --partial "$HOME/$DB$suf" "$DST/home/$DB$suf" || FAILED+=("$DB$suf")
      else
        rm -f "$DST/home/$DB$suf"
      fi
    done
    sqlite3 "$DST/home/$DB" "select count(*) from sqlite_master;" >/dev/null || FAILED+=("$DB")
  else
    FAILED+=("$DB")
  fi
fi

copy "$CUR" --exclude='state.vscdb' --exclude='state.vscdb-wal' --exclude='state.vscdb-shm' \
  --exclude='state.vscdb.partial' --exclude='/Cache' --exclude='/CachedData' --exclude='/GPUCache' --exclude='*.sock'
copy ".grok" --exclude='*.sock'
copy ".cursor" --exclude='*.sock'
copy ".codex" --exclude='*.sock' --exclude='/tmp'
for d in .lagado .config .gemini .claude .local/bin .npm-global bin ai-secretary Library/Python Library/LaunchAgents; do
  copy "$d" --exclude='*.sock'
done
for f in .zshrc .zprofile .gitconfig; do copy "$f"; done
command -v brew >/dev/null && { brew bundle dump --force --tap --formula --cask --file="$DST/home/Brewfile" || FAILED+=("Brewfile"); }
copy "Projects" --exclude='node_modules' --exclude='.next' --exclude='DerivedData'
# 署名・鍵（iCloud の実体をリンクを辿ってコピー。Xcode/署名_Secrets は iCloud へのリンクのため）
SECRETS="$HOME/Library/Mobile Documents/com~apple~CloudDocs/LagadoBackup/Secrets"
if [[ -d "$SECRETS" ]]; then
  echo "== 署名_Secrets（iCloud の実体）"
  mkdir -p "$DST/home/署名_Secrets"
  caffeinate -i rsync -aL --partial "$SECRETS/" "$DST/home/署名_Secrets/" || FAILED+=("署名_Secrets")
else
  echo "-- なし（スキップ）: 署名_Secrets"
fi

{
  echo "date=$(date '+%F %T')"
  echo "user=$(whoami)"
  if (( ${#FAILED[@]} )); then
    echo "status=FAILED"; printf 'failed=%s\n' "${FAILED[@]}"
  else
    echo "status=COMPLETE"
  fi
} > "$DST/MANIFEST.txt"

if (( ${#FAILED[@]} )); then
  echo; echo "失敗した項目があります。同じコマンドをもう一度実行してください:"; printf ' - %s\n' "${FAILED[@]}"
  "$HOME/.config/heian-notify/notify.sh" "失敗: 重要データのバックアップ（${#FAILED[@]}件）" 2>/dev/null || true
  exit 1
fi
echo; echo "完了: $DST"
"$HOME/.config/heian-notify/notify.sh" "完了: 重要データのバックアップ" 2>/dev/null || true
