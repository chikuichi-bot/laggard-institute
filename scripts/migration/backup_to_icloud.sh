#!/bin/bash
# 移行の「最初の一歩」：Cursor と Grok Build を iCloud Drive に保存する。
# 必ず Cursor と Grok Build を ⌘Q で終了してから、Terminal.app で実行します。
# （Cursor の中のターミナルから実行すると、Cursor を終了したときに止まります）
#
# 保存先: LagadoBackup/移行前_YYYY-MM-DD/
#   cursor.part.NNN … ~/Library/Application Support/Cursor（キャッシュ除く・約124GB）
#   grok.part.NNN   … ~/.grok（約52GB）
# 部品は 2GiB ずつ、iCloud へ送りながら書きます（Neo の空きは少ないため）。
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
PY="$HERE/stream_to_icloud.py"
ICLOUD="$HOME/Library/Mobile Documents/com~apple~CloudDocs/LagadoBackup"
DEST="$ICLOUD/移行前_$(date +%Y-%m-%d)"
AS="$HOME/Library/Application Support"

# --- 1. 動いているアプリがないか（書いている途中のデータを避ける）---
if pgrep -x Cursor >/dev/null || pgrep -f "Cursor Helper" >/dev/null; then
  echo "中止: Cursor が動いています。⌘Q で終了してから、もう一度実行してください。"
  exit 1
fi
if pgrep -x grok-agents >/dev/null; then
  echo "中止: Grok Build が動いています。⌘Q で終了してから、もう一度実行してください。"
  exit 1
fi

# --- 2. iCloud の空き（約300GB以上あるか）---
quota="$(brctl quota 2>/dev/null | awk '{print $1}' | head -1)"
if [[ -z "${quota:-}" || "$quota" -lt 300000000000 ]]; then
  echo "中止: iCloud の空きが足りないか、確認できません（brctl quota: ${quota:-不明}）。"
  exit 1
fi

# --- 3. 保存先 ---
mkdir -p "$DEST"
echo "保存先: $DEST"
echo "iCloud の残り: $((quota / 1000000000)) GB"

# --- 4. Cursor（キャッシュは再生成されるので除く）---
echo "== Cursor を保存します（時間がかかります）"
tar -C "$AS" -cf - Cursor \
  --exclude='Cursor/Cache' --exclude='Cursor/CachedData' --exclude='Cursor/GPUCache' \
  --exclude='Cursor/Code Cache' --exclude='Cursor/DawnGraphiteCache' --exclude='Cursor/DawnWebGPUCache' \
  --exclude='Cursor/Crashpad' --exclude='Cursor/logs' --exclude='Cursor/Shared Dictionary' \
  --exclude='Cursor/blob_storage' \
  | python3 "$PY" "$DEST" cursor
rc=("${PIPESTATUS[@]}")
if [[ ${rc[0]} -gt 1 || ${rc[1]} -ne 0 ]]; then
  echo "失敗: Cursor の保存（tar=${rc[0]} 書き込み=${rc[1]}）。ログ: $DEST/backup.log"
  exit 1
fi

# --- 5. Grok Build ---
echo "== Grok Build を保存します"
tar -C "$HOME" -cf - .grok | python3 "$PY" "$DEST" grok
rc=("${PIPESTATUS[@]}")
if [[ ${rc[0]} -gt 1 || ${rc[1]} -ne 0 ]]; then
  echo "失敗: Grok Build の保存（tar=${rc[0]} 書き込み=${rc[1]}）。ログ: $DEST/backup.log"
  exit 1
fi

echo "書き込みは完了しました。"
echo "次は、iCloud の送信が終わるまで待ちます（Finder の iCloud Drive の雲マークが消えるまで）。"
echo "送信が終わったら、Neo の「Lagado SSD を消去」に進んでください。"
