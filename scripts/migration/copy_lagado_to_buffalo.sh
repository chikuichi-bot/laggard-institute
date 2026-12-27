#!/bin/bash
# Lagado SSD → buffalo_4T。足りない分だけコピーして照合する。元データは読むだけ。
# 使い方: bash copy_lagado_to_buffalo.sh ["Finder でコピーした先のフォルダ"]
set -uo pipefail
SRC="/Volumes/Lagado SSD"
DST="${1:-/Volumes/buffalo_4T/Lagado_SSD_移行}"; DST="${DST%/}"
[[ "$DST" == /Volumes/buffalo_4T* ]] || { echo "コピー先は buffalo_4T の中を指定してください: $DST"; exit 1; }
HERE="$(cd "$(dirname "$0")" && pwd)"

[[ -d "$SRC" ]] || { echo "Lagado SSD がつながっていません"; exit 1; }
[[ -d "/Volumes/buffalo_4T" ]] || { echo "buffalo_4T がつながっていません"; exit 1; }
mkdir -p "$DST" || { echo "書き込めません。ターミナルのフルディスクアクセスを確認してください。"; exit 1; }

caffeinate -i rsync -avh --partial --progress \
  --exclude=".Spotlight-V100" --exclude=".fseventsd" --exclude=".Trashes" \
  --exclude=".TemporaryItems" --exclude=".DocumentRevisions-V100" --exclude=".DS_Store" \
  "$SRC/" "$DST/"
rc=$?

if (( rc == 0 )) && python3 "$HERE/verify_copy.py" "$SRC" "$DST"; then
  "$HOME/.config/heian-notify/notify.sh" "完了: Lagado SSD → buffalo（照合OK）" 2>/dev/null || true
else
  echo "まだ完了ではありません。Lagado SSD は消さずに、もう一度実行してください。"
  "$HOME/.config/heian-notify/notify.sh" "要確認: Lagado SSD → buffalo が未完了" 2>/dev/null || true
  exit 1
fi
