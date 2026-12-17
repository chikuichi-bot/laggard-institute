"""秘書ボード用 · 状況一眼 + 実行中ジョブ.

build_board.py から import するか、enrich_board_json.py が単体で使う。
"""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

DISPATCH = Path.home() / ".lagado/secretary-dispatch"
QUEUE = DISPATCH / "queue"
RUNS = DISPATCH / "runs"
BOARD_DIR = Path.home() / ".lagado/secretary-board"
TONBO_JSON = BOARD_DIR / "tonbo-reservations.json"

FINISHED = frozenset(
    {"ok", "failed", "timeout", "error", "auth_required", "bad_cwd"}
)


def _short(text: str, n: int = 60) -> str:
    s = " ".join(str(text or "").split())
    if len(s) <= n:
        return s
    return s[: n - 1].rstrip() + "…"


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    return data if isinstance(data, dict) else None


def load_live(
    *,
    queue_dir: Path | None = None,
    runs_dir: Path | None = None,
    recent_limit: int = 12,
) -> dict[str, list[dict[str, Any]]]:
    qdir = queue_dir or QUEUE
    rdir = runs_dir or RUNS

    runs: dict[str, dict[str, Any]] = {}
    if rdir.is_dir():
        for p in rdir.glob("*.json"):
            item = _read_json(p)
            if not item:
                continue
            rid = str(item.get("id") or p.stem)
            runs[rid] = item

    running: list[dict[str, Any]] = []
    for item in runs.values():
        if item.get("status") == "running":
            running.append(
                {
                    "id": item.get("id"),
                    "dept": item.get("dept") or "",
                    "prompt": _short(item.get("prompt") or ""),
                    "kind": item.get("kind") or "",
                    "started_at": item.get("started_at") or "",
                    "status": "running",
                }
            )

    queued: list[dict[str, Any]] = []
    if qdir.is_dir():
        for p in sorted(qdir.glob("*.json")):
            job = _read_json(p)
            if not job:
                continue
            jid = str(job.get("id") or p.stem)
            run = runs.get(jid)
            if run and run.get("status") in FINISHED:
                continue
            if run and run.get("status") == "running":
                # already in running
                continue
            dept = job.get("dept") or {}
            title = ""
            if isinstance(dept, dict):
                title = dept.get("title") or dept.get("id") or ""
            else:
                title = str(dept)
            queued.append(
                {
                    "id": jid,
                    "dept": title,
                    "prompt": _short(job.get("prompt") or ""),
                    "kind": job.get("kind") or "dispatch",
                    "status": "queued",
                }
            )

    recent_src: list[dict[str, Any]] = [
        item for item in runs.values() if item.get("status") in FINISHED
    ]

    def sort_key(item: dict[str, Any]) -> str:
        return str(item.get("finished_at") or item.get("started_at") or "")

    recent_src.sort(key=sort_key, reverse=True)
    recent: list[dict[str, Any]] = []
    for item in recent_src[:recent_limit]:
        recent.append(
            {
                "id": item.get("id"),
                "dept": item.get("dept") or "",
                "prompt": _short(item.get("prompt") or ""),
                "status": item.get("status") or "",
                "elapsed_s": item.get("elapsed_s"),
                "finished_at": item.get("finished_at") or "",
                "kind": item.get("kind") or "",
            }
        )

    return {"running": running, "queued": queued, "recent": recent}


def build_situation(
    *,
    requested: list[Any] | None = None,
    shop_queue: list[Any] | None = None,
    live: dict[str, list[dict[str, Any]]] | None = None,
    today_items: list[str] | None = None,
    near_events: list[dict[str, Any]] | None = None,
    status: dict[str, Any] | None = None,
) -> dict[str, Any]:
    requested = requested or []
    shop_queue = shop_queue or []
    live = live or {"running": [], "queued": [], "recent": []}
    today_items = today_items or []
    near_events = near_events or []
    status = status or {}

    bullets: list[str] = []
    n_req = len(requested)
    n_shop = len(shop_queue)
    n_run = len(live.get("running") or [])
    n_q = len(live.get("queued") or [])

    if n_req or n_shop:
        mode = "attention"
        parts = []
        if n_req:
            parts.append(f"要判断 {n_req}")
        if n_shop:
            parts.append(f"買い物待ち {n_shop}")
        headline = " · ".join(parts)
        if n_req:
            bullets.append(f"ゆるメモ依頼 {n_req}件")
        if n_shop:
            want = ""
            first = shop_queue[0]
            if isinstance(first, dict):
                want = str(first.get("want") or "")
            bullets.append("買い物: " + (want or f"{n_shop}件"))
    elif n_run or n_q:
        mode = "running"
        headline = f"作業中 {n_run + n_q}件"
        if n_run:
            r0 = (live.get("running") or [{}])[0]
            bullets.append(f"実行中 · {r0.get('dept', '')} {r0.get('prompt', '')}".strip())
        if n_q:
            bullets.append(f"待ち {n_q}件")
    elif today_items:
        mode = "scheduled"
        headline = f"今日 {len(today_items)}件"
        bullets.append(today_items[0])
    elif near_events:
        mode = "scheduled"
        nxt = near_events[0]
        d = str(nxt.get("date") or "")
        md = d[5:].replace("-", "/") if len(d) >= 10 else d
        title = str(nxt.get("title") or "")
        headline = f"次は {md}"
        bullets.append(title)
    else:
        mode = "calm"
        headline = "いま判断は不要"
        bullets.append("ゆるメモか LINE に1行で動きます")

    if near_events and mode != "scheduled":
        nxt = near_events[0]
        d = str(nxt.get("date") or "")
        md = d[5:].replace("-", "/") if len(d) >= 10 else d
        bullets.append(f"次の予定 {md}")

    health = []
    if status.get("line_bot") is True:
        health.append("LINE稼働")
    elif status.get("line_bot") is False:
        health.append("LINE停止")
    if status.get("disk_warn"):
        health.append("ディスク注意")
    if health and len(bullets) < 3:
        bullets.append(" · ".join(health))

    return {
        "mode": mode,
        "headline": headline,
        "bullets": bullets[:3],
    }


def situation_from_board(board: dict[str, Any], live: dict[str, list] | None = None) -> dict[str, Any]:
    live = live or board.get("live") or load_live_safe()
    cols = board.get("columns") or {}
    lists = board.get("lists") or {}
    president = board.get("president") or {}
    return build_situation(
        requested=cols.get("requested") or [],
        shop_queue=board.get("shop_queue") or [],
        live=live,
        today_items=lists.get("today") or [],
        near_events=president.get("near_week") or board.get("upcoming") or [],
        status=board.get("status") or {},
    )


def load_live_safe() -> dict[str, list[dict[str, Any]]]:
    try:
        return load_live()
    except Exception:
        return {"running": [], "queued": [], "recent": []}


def _parse_iso(s: str) -> date | None:
    try:
        y, m, d = str(s).split("-")
        return date(int(y), int(m), int(d))
    except Exception:
        return None


def load_tonbo(
    *,
    path: Path | None = None,
    today: date | None = None,
) -> dict[str, Any]:
    """トンボ予約台帳 → next + upcoming（チェックイン日順）。"""
    today = today or date.today()
    p = path or TONBO_JSON
    # tools/ 同梱の相対パスも探す（クラウド検証・初回コピー前）
    if not p.exists():
        alt = Path(__file__).resolve().parent / "tonbo-reservations.json"
        if alt.exists():
            p = alt
    raw = _read_json(p) if p.exists() else None
    items = list((raw or {}).get("reservations") or [])
    items.sort(key=lambda r: str(r.get("check_in") or ""))

    upcoming: list[dict[str, Any]] = []
    for r in items:
        ci = _parse_iso(str(r.get("check_in") or ""))
        if ci is None:
            continue
        if ci < today:
            continue
        upcoming.append(r)

    next_items = [r for r in upcoming if r.get("kind") != "event"]
    # 同じ日の滞在はまとめて「次」
    next_group: list[dict[str, Any]] = []
    if next_items:
        day0 = next_items[0].get("check_in")
        next_group = [r for r in next_items if r.get("check_in") == day0]

    return {
        "updated_at": (raw or {}).get("updated_at") or "",
        "next": next_group,
        "upcoming": upcoming,
        "all": items,
    }


def enrich_board(board: dict[str, Any]) -> dict[str, Any]:
    live = load_live_safe()
    tonbo = load_tonbo(today=_parse_iso(str(board.get("today") or "")) or date.today())
    board = dict(board)
    board["live"] = live
    board["tonbo"] = tonbo
    board["situation"] = situation_from_board(board, live)
    # 状況 bullets に次のトンボ CI を足す（空きがあれば）
    sit = board["situation"]
    bullets = list(sit.get("bullets") or [])
    if tonbo.get("next") and len(bullets) < 3:
        n0 = tonbo["next"][0]
        d = str(n0.get("check_in") or "")
        md = d[5:].replace("-", "/") if len(d) >= 10 else d
        names = "／".join(str(x.get("guest") or "") for x in tonbo["next"] if x.get("guest"))
        line = f"トンボ次CI {md} {names}".strip()
        if line not in bullets:
            bullets.append(line)
            sit["bullets"] = bullets[:5]
    return board
