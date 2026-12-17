#!/usr/bin/env python3
"""既存 board.json に situation / live を載せる（クラウド or Mac）。"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# same directory import
sys.path.insert(0, str(Path(__file__).resolve().parent))
from situation_live import enrich_board  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("board", type=Path, help="board.json path")
    ap.add_argument("-o", "--out", type=Path, default=None)
    args = ap.parse_args()
    board = json.loads(args.board.read_text(encoding="utf-8"))
    enriched = enrich_board(board)
    out = args.out or args.board
    out.write_text(
        json.dumps(enriched, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    sit = enriched.get("situation") or {}
    live = enriched.get("live") or {}
    tonbo = enriched.get("tonbo") or {}
    nxt = tonbo.get("next") or []
    nxt_label = ""
    if nxt:
        d = str(nxt[0].get("check_in") or "")
        names = "／".join(str(x.get("guest") or "") for x in nxt)
        nxt_label = f"{d} {names}".strip()
    print(
        f"OK · mode={sit.get('mode')} · headline={sit.get('headline')} · "
        f"running={len(live.get('running') or [])} · "
        f"queued={len(live.get('queued') or [])} · "
        f"recent={len(live.get('recent') or [])} · "
        f"tonbo_next={nxt_label or '—'}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
