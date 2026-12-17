#!/usr/bin/env bash
set -euo pipefail
: "${SAKURA_FTP_HOST:?}"
: "${SAKURA_FTP_USER:?}"
: "${SAKURA_FTP_PASS:?}"
: "${SECRETARY_BASIC_USER:?}"
: "${SECRETARY_BASIC_PASS:?}"
PORT="${SAKURA_FTP_PORT:-21}"
SRC="$(cd "$(dirname "$0")" && pwd)"
WORKDIR=$(mktemp -d)
trap 'rm -rf "$WORKDIR"' EXIT

curl -fsSL -u "${SECRETARY_BASIC_USER}:${SECRETARY_BASIC_PASS}" \
  "https://lagado.jp/secretary/board.json?ts=$(date +%s)" -o "$WORKDIR/board.json"

cp "$SRC/tonbo-reservations.json" "$WORKDIR/tonbo-reservations.json"
# enrich は同ディレクトリの tonbo-reservations.json を読む
cp "$SRC/situation_live.py" "$WORKDIR/situation_live.py"
cp "$SRC/enrich_board_json.py" "$WORKDIR/enrich_board_json.py"
python3 "$WORKDIR/enrich_board_json.py" "$WORKDIR/board.json"
cp "$SRC/index.html" "$WORKDIR/index.html"
cp "$SRC/tonbo.html" "$WORKDIR/tonbo.html"

if ! command -v lftp >/dev/null; then
  sudo apt-get update -qq && sudo apt-get install -y -qq lftp
fi

lftp -c "
set ftp:ssl-allow yes
set ssl:verify-certificate no
open -u ${SAKURA_FTP_USER},${SAKURA_FTP_PASS} -p ${PORT} ${SAKURA_FTP_HOST}
put ${WORKDIR}/index.html -o www/secretary/index.html
put ${WORKDIR}/tonbo.html -o www/secretary/tonbo.html
put ${WORKDIR}/board.json -o www/secretary/board.json
put ${WORKDIR}/tonbo-reservations.json -o www/secretary/tonbo-reservations.json
bye
"
echo "uploaded"

# verify
curl -fsSL -u "${SECRETARY_BASIC_USER}:${SECRETARY_BASIC_PASS}" \
  "https://lagado.jp/secretary/" | head -c 400
echo
curl -fsSL -u "${SECRETARY_BASIC_USER}:${SECRETARY_BASIC_PASS}" \
  "https://lagado.jp/secretary/board.json" | python3 -c 'import sys,json;d=json.load(sys.stdin);print(d.get("situation"));print({k:len(v) for k,v in (d.get("live") or {}).items()})'
