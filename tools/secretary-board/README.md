# 秘書ボード · 状況一眼

開いただけで状況が分かる看板（状況カード → 要対応 → 予定 → 実行中 → 最近）。

## Mac で適用（正本）

```bash
cd ~/Projects/laggard-institute/tools/secretary-board   # またはこのディレクトリ
bash apply_on_mac.sh
```

`~/.lagado/secretary-board/` に `index.html` / `situation_live.py` / `enrich_board_json.py` を入れ、
`build_board.py` のあとに enrich してさくらへ上げ、Safari を開きます。

## ファイル

| ファイル | 役割 |
|---|---|
| `index.html` | 状況一眼 UI |
| `situation_live.py` | `situation` + `live`（runs/queue） |
| `enrich_board_json.py` | 既存 `board.json` に載せる |
| `apply_on_mac.sh` | Mac 一発適用 |
