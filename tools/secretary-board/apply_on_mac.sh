#!/usr/bin/env bash
# Mac 上で実行: 状況一眼のファイルを ~/.lagado/secretary-board に入れ、再生成→さくらへ
set -euo pipefail

SRC="$(cd "$(dirname "$0")" && pwd)"
DEST="${SECRETARY_BOARD_DIR:-$HOME/.lagado/secretary-board}"

if [[ ! -d "$DEST" ]]; then
  echo "無いです: $DEST （Mac の秘書ボード先が必要）" >&2
  exit 1
fi

cp -f "$SRC/index.html" "$DEST/index.html"
cp -f "$SRC/tonbo.html" "$DEST/tonbo.html"
cp -f "$SRC/situation_live.py" "$DEST/situation_live.py"
cp -f "$SRC/enrich_board_json.py" "$DEST/enrich_board_json.py"
cp -f "$SRC/tonbo-reservations.json" "$DEST/tonbo-reservations.json"

# upload-sakura.sh の build 直後に enrich を挟む
UPLOAD="$DEST/upload-sakura.sh"
if [[ -f "$UPLOAD" ]] && ! grep -q 'enrich_board_json.py' "$UPLOAD"; then
  /usr/bin/python3 - <<'PY' "$UPLOAD"
from pathlib import Path
import sys
p = Path(sys.argv[1])
t = p.read_text(encoding="utf-8")
needle = '/usr/bin/python3 "$BOARD_DIR/build_board.py"'
inject = needle + '\n/usr/bin/python3 "$BOARD_DIR/enrich_board_json.py" "$BOARD_DIR/board.json"'
if needle in t and "enrich_board_json.py" not in t:
    p.write_text(t.replace(needle, inject, 1), encoding="utf-8")
    print("upload-sakura.sh · enrich を追加")
else:
    print("upload-sakura.sh · 変更なし/済")
PY
fi

# tick.sh にも
TICK="$DEST/tick.sh"
if [[ -f "$TICK" ]] && ! grep -q 'enrich_board_json.py' "$TICK"; then
  if grep -q 'build_board.py' "$TICK"; then
    /usr/bin/python3 - <<'PY' "$TICK"
from pathlib import Path
import sys
p = Path(sys.argv[1])
t = p.read_text(encoding="utf-8")
if "enrich_board_json.py" in t:
    print("tick · 済")
else:
    # append enrich after any build_board line
    lines = []
    for line in t.splitlines(True):
        lines.append(line)
        if "build_board.py" in line and "enrich" not in line:
            indent = line[: len(line) - len(line.lstrip())]
            lines.append(f'{indent}/usr/bin/python3 "$BOARD_DIR/enrich_board_json.py" "$BOARD_DIR/board.json"\n')
    p.write_text("".join(lines), encoding="utf-8")
    print("tick.sh · enrich を追加")
PY
  fi
fi

# upload-sakura に tonbo ファイルを足す（未追加なら）
if [[ -f "$UPLOAD" ]] && ! grep -q 'tonbo.html' "$UPLOAD"; then
  /usr/bin/python3 - <<'PY' "$UPLOAD"
from pathlib import Path
import sys
p = Path(sys.argv[1])
t = p.read_text(encoding="utf-8")
needle = "put ${BOARD_DIR}/board.json -o www/secretary/board.json"
extra = (
    needle
    + "\nput ${BOARD_DIR}/tonbo.html -o www/secretary/tonbo.html"
    + "\nput ${BOARD_DIR}/tonbo-reservations.json -o www/secretary/tonbo-reservations.json"
)
if needle in t and "tonbo.html" not in t:
    p.write_text(t.replace(needle, extra, 1), encoding="utf-8")
    print("upload-sakura.sh · tonbo を追加")
else:
    print("upload-sakura.sh · tonbo 変更なし/済")
PY
fi

/usr/bin/python3 "$DEST/build_board.py"
/usr/bin/python3 "$DEST/enrich_board_json.py" "$DEST/board.json"
"$DEST/upload-sakura.sh" all

# tonbo は必ず追加アップロード（upload-sakura のパッチ漏れ対策）
LAGADO="${LAGADO_INSTITUTE:-$HOME/Projects/laggard-institute}"
ENV_FILE="${SAKURA_FTP_ENV:-$LAGADO/.lolipop-private-auth/sakura-ftp.env}"
if [[ -f "$ENV_FILE" ]] && command -v lftp >/dev/null; then
  set -a
  # shellcheck disable=SC1090
  source "$ENV_FILE"
  set +a
  lftp -c "
set ftp:ssl-allow yes
set ssl:verify-certificate no
open -u ${SAKURA_FTP_USER},${SAKURA_FTP_PASS} -p ${SAKURA_FTP_PORT:-21} ${SAKURA_FTP_HOST}
put ${DEST}/tonbo.html -o www/secretary/tonbo.html
put ${DEST}/tonbo-reservations.json -o www/secretary/tonbo-reservations.json
put ${DEST}/index.html -o www/secretary/index.html
put ${DEST}/board.json -o www/secretary/board.json
bye
"
  echo "tonbo + index を追加アップロード済"
fi

open -a Safari "https://lagado.jp/secretary/" || true
open -a Safari "https://lagado.jp/secretary/tonbo.html" || true
echo "DONE"
