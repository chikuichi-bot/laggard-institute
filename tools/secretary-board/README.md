# 秘書ボード · 状況一眼 + トンボ台帳

開いただけで状況が分かる看板（状況カード → 要対応 → **トンボ次CI** → 今日/今週/近日 → 実行中 → 最近）。

## Mac で適用（正本）

```bash
cd ~/Projects/laggard-institute
git fetch origin && git checkout cursor/secretary-situation-board-c654 && git pull
bash tools/secretary-board/apply_on_mac.sh
```

`~/.lagado/secretary-board/` に HTML / enrich / `tonbo-reservations.json` を入れ、
再生成してさくらへ上げ、Safari を開きます。

## ファイル

| ファイル | 役割 |
|---|---|
| `index.html` | 状況一眼 UI（次のトンボ CI 枠つき） |
| `tonbo.html` | トンボ予約台帳ページ |
| `tonbo-reservations.json` | 予約データ正本（秘書ページ用） |
| `situation_live.py` | `situation` + `live` + `tonbo` |
| `enrich_board_json.py` | 既存 `board.json` に載せる |
| `apply_on_mac.sh` | Mac 一発適用 |
