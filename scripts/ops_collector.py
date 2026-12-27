#!/usr/bin/env python3
"""Collect foreground & background progress for Lagado Ops dashboard (lagado.jp/ops/).

- Reads live metrics from mishiranu-app (land-stock readings & wave2) and omikuji-bunko-work (ruby_cache.sqlite).
- Checks running worker processes (land_neon_agy, ruby_work_auto neon/codex).
- Writes ops-dashboard/status.json.
- Sends iPhone notification via ~/.config/heian-notify/notify.sh when a task completes or stops.
- With --upload, uploads ops-dashboard/index.html and status.json to Sakura www/ops/ (https://lagado.jp/ops/).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import ssl
import subprocess
import sys
import time
from datetime import datetime, timezone, timedelta
from ftplib import FTP, FTP_TLS, error_perm
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OPS_DIR = ROOT / "ops-dashboard"
STATUS_JSON = OPS_DIR / "status.json"
ENV_FILE = ROOT / ".lolipop-private-auth" / "sakura-ftp.env"
STATE_FILE = Path.home() / ".lagado" / "ops-dashboard-state.json"
NOTIFY_SH = Path.home() / ".config" / "heian-notify" / "notify.sh"

MISHIRANU_LAND = ROOT / "mishiranu-app" / "docs" / "land-stock"
OMIKUJI_ROOT = Path.home() / "Projects" / "omikuji-bunko-work"
OMIKUJI_DB = OMIKUJI_ROOT / "server" / "data" / "ruby_cache_v2.sqlite"  # 作り直し版（2026-12-21）
OMIKUJI_BATCH_IN = OMIKUJI_ROOT / "docs" / "omikuji" / "argon_batches_v2" / "1_Geminiに貼る"
OMIKUJI_TOTAL_WORKS = 13328

JST = timezone(timedelta(hours=9))


def pgrep_running(pattern: str) -> bool:
    return subprocess.run(["pgrep", "-f", pattern], capture_output=True).returncode == 0


def collect_mishiranu_readings() -> dict:
    lex = MISHIRANU_LAND / "readings" / "speech-lexicon.tsv"
    pend = MISHIRANU_LAND / "readings" / "pending-names.txt"
    done = 0
    if lex.exists():
        done = sum(1 for ln in lex.read_text(encoding="utf-8", errors="ignore").splitlines() if "\t" in ln and not ln.startswith("#"))
    remaining = 0
    if pend.exists():
        remaining = sum(1 for ln in pend.read_text(encoding="utf-8", errors="ignore").splitlines() if ln.strip() and not ln.startswith("#"))
    total = done + remaining
    pct = (done / total * 100.0) if total else 100.0
    running = pgrep_running(r"land_neon_agy\.py.*(readings|until-limit)")
    if total > 0 and remaining == 0:
        status = "done"
    elif running:
        status = "running"
    else:
        status = "stopped"
    return {
        "id": "mishiranu-readings",
        "title": "見知らぬ駅 · 音読み辞書",
        "worker": "裏: Gemini Neon (land_neon_agy.py)",
        "done": done,
        "total": total,
        "unit": "語",
        "percent": round(pct, 1),
        "status": status,
        "note": "稼働中" if running else ("全語完了" if status == "done" else "ワーカー停止中"),
    }


def collect_mishiranu_wave2() -> dict:
    raw_dir = MISHIRANU_LAND / ".gemini-web" / "raw"
    paste_dir = MISHIRANU_LAND / "paste-neon"
    raw_files = list(raw_dir.glob("*-neon.txt")) if raw_dir.exists() else []
    valid = 0
    for p in raw_files:
        txt = p.read_text(encoding="utf-8", errors="ignore")
        if "stationIntro" in txt and "readings" in txt:
            valid += 1
    paste_count = len(list(paste_dir.glob("*.txt"))) if paste_dir.exists() else 0
    total = max(valid, paste_count, 26)
    pct = (valid / total * 100.0) if total else 100.0
    running = pgrep_running(r"land_neon_agy\.py.*(wave2|until-limit)")
    if valid >= total and total > 0:
        status = "done"
    elif running:
        status = "running"
    else:
        status = "stopped"
    return {
        "id": "mishiranu-wave2",
        "title": "見知らぬ駅 · Wave2 土地文",
        "worker": "裏: Gemini Neon (wave2)",
        "done": valid,
        "total": total,
        "unit": "パック",
        "percent": round(pct, 1),
        "status": status,
        "note": "形式チェック通過済み" if status == "done" else ("生成中" if running else "未完パックあり・停止中"),
    }


def count_omikuji_passages() -> tuple[dict[str, int], int]:
    """作品タイトル → 断片数, 断片総数（ruby_work_auto.py と同じ入力 1_Geminiに貼る/*.txt）。"""
    per_title: dict[str, int] = {}
    total = 0
    if OMIKUJI_BATCH_IN.exists():
        for p in sorted(OMIKUJI_BATCH_IN.glob("*.txt")):
            text = p.read_text(encoding="utf-8", errors="ignore")
            for m in re.finditer(r"^【(\d+)】([^\n]+)\n", text, re.M):
                title = m.group(2).strip()
                per_title[title] = per_title.get(title, 0) + 1
                total += 1
    return per_title, total


def collect_omikuji_ruby() -> dict:
    per_title, total_passages = count_omikuji_passages()
    done_works: set[str] = set()
    if OMIKUJI_DB.exists():
        con = sqlite3.connect(f"file:{OMIKUJI_DB}?mode=ro", uri=True)
        try:
            done_works = {r[0] for r in con.execute("SELECT DISTINCT work FROM work_surfaces").fetchall()}
        except sqlite3.OperationalError:
            done_works = set()
        finally:
            con.close()

    done = sum(per_title.get(w, 0) for w in done_works)
    total = total_passages or 1
    total_works = len(per_title) or OMIKUJI_TOTAL_WORKS
    done_work_count = sum(1 for w in done_works if w in per_title)
    pct = (done / total * 100.0) if total else 0.0
    neon_on = pgrep_running(r"ruby_(work_auto|quota_watch)\.py.*--worker neon")
    codex_on = pgrep_running(r"ruby_(work_auto|quota_watch)\.py.*--worker codex")
    any_on = neon_on or codex_on or pgrep_running(r"ruby_work_auto\.py")

    if done >= total:
        status = "done"
    elif any_on:
        status = "running"
    else:
        status = "stopped"

    worker_parts = [
        f"Neon:{'稼働' if neon_on else '停止'}",
        f"Codex:{'稼働' if codex_on else '停止'}",
    ]
    return {
        "id": "omikuji-ruby",
        "title": "おみくじ文庫 · 作品別ルビ精査",
        "worker": "裏: Gemini Neon + Codex",
        "done": done,
        "total": total,
        "unit": "断片",
        "percent": round(pct, 1),
        "status": status,
        "note": f"完了作品 {done_work_count:,} / {total_works:,} 作品 · " + " / ".join(worker_parts),
    }


def collect_omikuji_v2_build() -> dict:
    log_path = OMIKUJI_ROOT / "work" / "build-full.log"
    final_db = OMIKUJI_ROOT / "server" / "omikuji_v2.sqlite"
    tmp_db = OMIKUJI_ROOT / "server" / "omikuji_v2.sqlite.tmp"
    long_running = pgrep_running(r"rebuild_long_v2\.py")
    if long_running:
        total = 15305
        done = 0
        long_cnt = 0
        term_log = Path("/Users/awaashima/.grok/agent-host-daemon/projects/Users-awaashima-Projects-laggard-institute/terminals/224826.txt")
        if term_log.exists():
            for ln in reversed(term_log.read_text(encoding="utf-8", errors="ignore").splitlines()):
                m = re.search(r"progress:\s*(\d+)/(\d+)\s+works,\s+long=([\d,]+)", ln)
                if m:
                    done = int(m.group(1))
                    total = int(m.group(2))
                    long_cnt = int(m.group(3).replace(",", ""))
                    break
        size_mb = tmp_db.stat().st_size / (1024 * 1024) if tmp_db.exists() else 0.0
        pct = min(99.9, (done / total * 100.0)) if total else 0.0
        note = (
            f"6コア並列稼働中 · 長文 {long_cnt:,} 件 · 一時DB {size_mb:.0f}MB"
            if done > 0
            else f"6コア並列抽出中 (0〜2000作品目) · 一時DB {size_mb:.0f}MB"
        )
        return {
            "id": "omikuji-v2-build",
            "title": "おみくじ文庫 · 長文1000年化 (v2再構築)",
            "worker": "裏: rebuild_long_v2.py (6コア並列)",
            "done": done,
            "total": total,
            "unit": "作品",
            "percent": round(pct, 1),
            "status": "running",
            "note": note,
        }
    total = 18530
    fetched = 0
    inserted = 0
    note_extra = ""
    if log_path.exists():
        lines = log_path.read_text(encoding="utf-8", errors="ignore").splitlines()
        for ln in reversed(lines):
            m = re.search(r"fetched=(\d+)\s+inserted=(\d+)", ln)
            if m:
                fetched = int(m.group(1))
                inserted = int(m.group(2))
                break
        if any("EXIT=0" in ln for ln in lines[-5:]):
            fetched = total
    running = pgrep_running(r"omikuji_v2_build\.py")
    if final_db.exists() and not running:
        status = "done"
        done = total
        size_mb = final_db.stat().st_size / (1024 * 1024)
        note_extra = f"完了 ({size_mb:.0f}MB)"
    else:
        status = "running" if running else "stopped"
        done = fetched
        size_mb = tmp_db.stat().st_size / (1024 * 1024) if tmp_db.exists() else 0.0
        note_extra = f"登録済 {inserted:,} 作品 · DB {size_mb:.0f}MB · " + ("稼働中" if running else "停止中")
    pct = min(100.0, (done / total * 100.0)) if total else 0.0
    return {
        "id": "omikuji-v2-build",
        "title": "おみくじ文庫 · v2 フルビルド",
        "worker": "裏: omikuji_v2_build.py (青空文庫全件)",
        "done": done,
        "total": total,
        "unit": "作品",
        "percent": round(pct, 1),
        "status": status,
        "note": note_extra,
    }


def collect_omikuji_explanations() -> dict:
    db = OMIKUJI_ROOT / "server" / "explanations.sqlite"
    ja = 0
    en = 0
    if db.exists():
        con = sqlite3.connect(db)
        try:
            for lang, cnt in con.execute("SELECT IFNULL(lang,'ja'), COUNT(*) FROM explanations GROUP BY lang"):
                if lang == "ja":
                    ja = cnt
                elif lang == "en":
                    en = cnt
        except sqlite3.OperationalError:
            pass
        finally:
            con.close()
    done = min(ja, en)
    total = 421939  # 作り直し版の断片数
    pct = (done / total * 100.0) if total else 0.0
    running = pgrep_running(r"explanations_claude_auto\.py")
    status = "done" if done >= total else ("running" if running else "stopped")
    return {
        "id": "omikuji-explanations",
        "title": "おみくじ文庫 · AI解説文章",
        "worker": "裏: Codex / ChatGPT Plus (explanations_claude_auto.py --backend codex)",
        "done": done,
        "total": total,
        "unit": "断片",
        "percent": round(pct, 1),
        "status": status,
        "note": f"日 {ja:,} / 英 {en:,} · " + ("稼働中" if running else "枠回復待ち"),
    }


def collect_mishiranu_stations() -> dict:
    done = 0
    if MISHIRANU_LAND.exists():
        for p in MISHIRANU_LAND.glob("*.md"):
            if p.name.startswith("PROMPT-") or p.name == "README.md":
                continue
            done += len(re.findall(r"^###\s+", p.read_text(encoding="utf-8", errors="ignore"), re.M))
    total = 9000
    pct = (done / total * 100.0) if total else 0.0
    running = pgrep_running(r"land_neon_agy\.py.*wave2")
    status = "done" if done >= total else ("running" if running else "stopped")
    return {
        "id": "mishiranu-stations",
        "title": "見知らぬ駅 · 駅紹介文",
        "worker": "裏: Gemini Neon (land-stock)",
        "done": done,
        "total": total,
        "unit": "駅",
        "percent": round(pct, 1),
        "status": status,
        "note": f"残り {max(0, total - done):,} 駅 · " + ("稼働中" if running else "待機中"),
    }


def collect_personal_radio() -> dict:
    json_path = Path.home() / "Projects" / "personal-radio" / "sakura" / "lib" / "data" / "space-intros-neon.json"
    done = 0
    if json_path.exists():
        try:
            d = json.loads(json_path.read_text(encoding="utf-8"))
            tracks = d.get("tracks", {})
            done = len(tracks) if isinstance(tracks, (dict, list)) else 0
        except Exception:
            done = 0
    total = max(done, 1000)  # 宇宙チャンネル目標: 1,000曲（2026/12/21 決定）
    pct = (done / total * 100.0) if total else 0.0
    running = pgrep_running(r"(pregen_space_intros|make_space_discover)")
    status = "running" if running else "stopped"
    return {
        "id": "personal-radio",
        "title": "ランデヴーラジオ · 宇宙チャンネル曲紹介",
        "worker": "裏: 優先②（見知らぬ駅より先に 300 曲完成予定）",
        "done": done,
        "total": total,
        "unit": "曲",
        "percent": round(pct, 1),
        "status": status,
        "note": f"登録済 {done:,} 曲 · " + ("稼働中" if running else "おみくじ文庫の次に最優先で完成予定"),
    }


def launchd_loaded(label: str) -> bool:
    r = subprocess.run(
        ["launchctl", "list"],
        capture_output=True, text=True
    )
    return any(line.endswith(f"\t{label}") or line.strip() == label for line in r.stdout.splitlines())


def collect_local_members() -> list[dict]:
    """端末内の単純作業メンバー。自己復旧では再起動しない。"""
    alive = False
    busy = False
    detail = "Splash が止まっている"
    try:
        import urllib.request
        with urllib.request.urlopen("http://127.0.0.1:8010/v1/models", timeout=2) as res:
            alive = res.status == 200
            detail = "http://127.0.0.1:8010/" if alive else f"応答 {res.status}"
    except Exception:
        alive = False
    if alive:
        try:
            established = subprocess.run(
                ["lsof", "-nP", "-iTCP:8010", "-sTCP:ESTABLISHED"],
                capture_output=True,
                text=True,
            )
            busy = established.returncode == 0 and any(
                line.strip() for line in established.stdout.splitlines()[1:]
            )
        except Exception:
            busy = False
    if not alive:
        doing = "止まっている。文章は書いていない。"
    elif busy:
        doing = "いま、渡された文章の下書きを書いている。"
    else:
        doing = "起動しているが、いまは文章を書いていない。頼まれた下書きを待っている。"
    return [{
        "id": "qwen4",
        "name": "Qwen4",
        "role": "単純な下書き",
        "ok": alive,
        "busy": busy,
        "detail": detail,
        "doing": doing,
        "note": doing,
    }]


def collect_watchers() -> list[dict]:
    """自動再開・監視ジョブの状態を収集する。"""
    readings_la = launchd_loaded("jp.lagado.mishiranu-readings-auto")
    land_la = launchd_loaded("jp.lagado.mishiranu-land-resume")
    omikuji_orch = launchd_loaded("com.awaashima.ai-quota-orchestrator")
    omikuji_watch = pgrep_running(r"ruby_quota_watch\.py")
    omikuji_work = pgrep_running(r"ruby_work_auto\.py")
    ops_la = launchd_loaded("jp.lagado.ops-dashboard")
    codex_ruby = pgrep_running(r"ruby_work_auto\.py.*--worker codex")
    codex_expl = pgrep_running(r"explanations_claude_auto\.py.*--backend codex")
    codex_exec = pgrep_running(r"codex exec")
    codex_active = codex_ruby or codex_expl or codex_exec
    codex_jobs = []
    if codex_ruby:
        codex_jobs.append("ルビ精査")
    if codex_expl:
        codex_jobs.append("AI解説")
    if codex_exec and not codex_jobs:
        codex_jobs.append("codex exec")
    codex_state = f"稼働中（{'・'.join(codex_jobs)}）" if codex_active else "待機中"
    codex_detail = "ChatGPT Plus · codex exec 実行中" if codex_exec else "ChatGPT Plus · 自動再開対象"

    return [
        {
            "name": "Codex CLI（ChatGPT Plus）",
            "active": codex_active,
            "state": codex_state,
            "detail": codex_detail,
        },
        {
            "name": "見知らぬ駅 · 音読み辞書",
            "active": readings_la,
            "state": "再開監視中（launchd）" if readings_la else "監視なし",
            "detail": "jp.lagado.mishiranu-readings-auto",
        },
        {
            "name": "見知らぬ駅 · Wave2 土地文",
            "active": land_la,
            "state": "再開監視中（launchd）" if land_la else "監視なし",
            "detail": "jp.lagado.mishiranu-land-resume",
        },
        {
            "name": "おみくじ文庫 · ルビ＆解説",
            "active": omikuji_orch or omikuji_watch or omikuji_work,
            "state": "再開監視中（launchd）" if omikuji_orch else ("再開監視中" if omikuji_watch else ("ワーカー稼働中" if omikuji_work else "監視なし")),
            "detail": "com.awaashima.ai-quota-orchestrator" if omikuji_orch else ("ruby_quota_watch.py" if omikuji_watch else "ruby_work_auto.py"),
        },
        {
            "name": "進捗更新 ＆ iPhone 停止通知",
            "active": ops_la,
            "state": "監視中（2分間隔）" if ops_la else "停止中",
            "detail": "jp.lagado.ops-dashboard",
        },
    ]


def collect_agy_quota() -> list[dict]:
    """Read current Antigravity CLI quota remaining percentages."""
    import shutil
    agy_bin = shutil.which("agy") or os.path.expanduser("~/.local/bin/agy")
    if not os.path.exists(agy_bin):
        return []
    try:
        proc = subprocess.run([agy_bin, "usage"], capture_output=True, text=True, timeout=15)
        if proc.returncode != 0:
            return []
    except Exception:
        return []

    quotas: list[dict] = []
    for line in proc.stdout.splitlines():
        cols = [c.strip() for c in line.split("\t")]
        if len(cols) < 3:
            continue
        group, kind, pct_str = cols[0], cols[1], cols[2]
        m = re.search(r"(\d{1,3})\s*%", pct_str)
        if not m:
            continue
        rem = int(m.group(1))
        short_group = "Gemini" if "gemini" in group.lower() else ("Claude/GPT" if ("claude" in group.lower() or "gpt" in group.lower()) else group)
        short_kind = "5時間枠" if "five" in kind.lower() else ("週間枠" if "weekly" in kind.lower() else kind)
        quotas.append({
            "label": f"{short_group} · {short_kind}",
            "remaining": rem,
            "reset": cols[3] if len(cols) >= 4 else "",
        })
    return quotas


def collect_codex_quota() -> list[dict]:
    """Read latest Codex CLI rate_limits (5h & weekly) from ~/.codex/sessions."""
    import glob
    session_files = sorted(
        glob.glob(os.path.expanduser("~/.codex/sessions/**/*.jsonl"), recursive=True),
        key=os.path.getmtime,
        reverse=True,
    )
    rl = None
    for path in session_files[:50]:
        try:
            with open(path, encoding="utf-8", errors="ignore") as f:
                lines = f.readlines()[-120:]
            for line in reversed(lines):
                if "rate_limits" not in line:
                    continue
                obj = json.loads(line)
                cand = (obj.get("payload") or {}).get("rate_limits")
                if isinstance(cand, dict) and (cand.get("primary") or cand.get("secondary")):
                    rl = cand
                    break
            if rl:
                break
        except Exception:
            continue
    if not rl:
        return []

    def fmt_reset(ts) -> str:
        if not ts:
            return ""
        try:
            dt = datetime.fromtimestamp(int(ts), tz=JST)
            return dt.strftime("%m/%d %H:%M")
        except Exception:
            return ""

    now_ts = datetime.now(JST).timestamp()
    sec_entry = rl.get("secondary")
    weekly_exhausted = (
        isinstance(sec_entry, dict)
        and sec_entry.get("used_percent") is not None
        and float(sec_entry["used_percent"]) >= 99.0
    )

    out: list[dict] = []
    for key, label in (("primary", "Codex · 5時間枠"), ("secondary", "Codex · 週間枠")):
        if key == "primary" and weekly_exhausted:
            continue  # 週間枠が上限のあいだは使えるように見える5時間枠を出さない
        entry = rl.get(key)
        if not isinstance(entry, dict) or entry.get("used_percent") is None:
            continue
        resets_at = entry.get("resets_at")
        if resets_at and float(resets_at) <= now_ts:
            rem = 100
            rst = "リセット済"
        else:
            rem = max(0, min(100, int(round(100.0 - float(entry["used_percent"])))))
            if key == "secondary" and weekly_exhausted:
                rem = 0
            rst = fmt_reset(resets_at)
        out.append({
            "label": label,
            "remaining": rem,
            "reset": rst,
        })
    return out


def collect_git_repo(name: str, repo_path: Path) -> dict:
    if not (repo_path / ".git").exists():
        return {"name": name, "branch": "-", "dirtyCount": 0, "lastCommit": "リポジトリ未検出"}
    branch = subprocess.run(
        ["git", "-C", str(repo_path), "rev-parse", "--abbrev-ref", "HEAD"],
        capture_output=True, text=True
    ).stdout.strip() or "-"
    dirty = subprocess.run(
        ["git", "-C", str(repo_path), "status", "--short"],
        capture_output=True, text=True
    ).stdout.splitlines()
    last = subprocess.run(
        ["git", "-C", str(repo_path), "log", "-1", "--pretty=%h %s (%cr)"],
        capture_output=True, text=True
    ).stdout.strip()
    return {
        "name": name,
        "branch": branch,
        "dirtyCount": len(dirty),
        "lastCommit": last,
    }


LAND_LAST_LOG = Path("/tmp/mishiranu-land-resume.out")
OMIKUJI_LOG = OMIKUJI_ROOT / "docs" / "omikuji" / "work_ruby" / "auto_progress.log"


def _find_quota(quotas: list[dict], *keys: str) -> dict | None:
    for q in quotas:
        if all(k in q["label"] for k in keys):
            return q
    return None


PAUSE_CODEX = Path.home() / ".lagado" / "pause-codex"


def planned_ai(task: dict) -> str:
    """Card label for the AI this job is set to use."""
    tid = str(task.get("id") or "")
    title = str(task.get("title") or "")
    worker = str(task.get("worker") or "")
    if tid == "omikuji-ruby":
        if PAUSE_CODEX.exists():
            return "gemini-4-neon-high · Codex gpt-5.6-sol（停止中）"
        return "gemini-4-neon-high · Codex gpt-5.6-sol"
    if tid in {"mishiranu-stations", "mishiranu-readings", "mishiranu-wave2"}:
        return "gemini-4-neon-high"
    if tid == "personal-radio":
        return "gemini-4-neon"
    if tid in {"omikuji-v2-build", "grok-cursor-icloud-backup"}:
        return "なし"
    if tid in {"omikuji-explanations", "grok-sorakara-backyard-order-fix", "grok-past-today-codex-review"}:
        return "Codex gpt-5.6-sol"
    if "Qwen4" in title:
        return "Qwen4 · Grok Build"
    if "gemma3" in title:
        return "gemma3:27b · Grok Build"
    if "Claude" in worker or "GPT" in worker or "Claude" in title:
        return "Claude / GPT"
    if worker.startswith("Grok") or title.startswith("Grok"):
        return "Grok Build"
    if "Gemini" in worker:
        return "gemini-4-neon-high"
    if "Codex" in worker:
        return "Codex gpt-5.6-sol"
    return "なし"


def annotate_planned_ai(tasks: list[dict]) -> None:
    for task in tasks:
        task["ai"] = planned_ai(task)


def annotate_stop_reasons(tasks: list[dict], quotas: list[dict]) -> None:
    """停止中のタスクに「なぜ止まっているか」を付ける（ログ・クォータの実測から判定）。"""
    g5 = _find_quota(quotas, "Gemini", "5時間")
    for t in tasks:
        if t["status"] != "stopped":
            t["reason"] = ""
            continue

        if t["id"] == "omikuji-ruby":
            reason = "Neon・Codex の両ワーカーが未稼働"
            # Codex の ChatGPT 上限（最新の作品のエラーに「try again at」がある場合）を優先表示
            wroot = Path.home() / "Projects" / "omikuji-bunko-work" / "docs" / "omikuji" / "work_ruby_v2"
            errs = sorted(wroot.glob("*/last_error.txt"), key=lambda q: q.stat().st_mtime, reverse=True)[:1]
            if errs:
                body = errs[0].read_text(encoding="utf-8", errors="ignore")
                hits = re.findall(r"ERROR: You've hit your usage limit.*?try again at ([^.\n]+)", body)
                if hits:
                    reason = f"Codex（ChatGPT Plus）の利用上限で停止中。{hits[-1].strip()} 頃に再開見込み（その後は自動再開）"
                    t["reason"] = reason
                    continue
            if OMIKUJI_LOG.exists():
                tail = OMIKUJI_LOG.read_text(encoding="utf-8", errors="ignore").splitlines()[-30:]
                quota_line = next((ln for ln in reversed(tail) if "quota reached" in ln), None)
                if quota_line:
                    gw = next((q for q in quotas if q.get("label") == "Gemini · 週間枠"), None)
                    rst = _parse_reset_dt(gw.get("reset", ""), datetime.now(JST)) if gw else None
                    rst_txt = f"{rst.strftime('%m/%d %H:%M')} 頃" if rst else "未定"
                    reason = f"Gemini（Neon）の個人クォータ上限で停止中。週間枠の回復見込み {rst_txt}。Codex（ChatGPT Plus）は別枠で稼働継続"
            t["reason"] = reason
            continue

        if t["id"] == "omikuji-explanations":
            t["reason"] = "ルビ検品（全作品）の完了後に、Codex（ChatGPT Plus）で自動開始。それまで待機中"
            continue

        if t["id"] == "personal-radio":
            t["reason"] = "待機中（優先②：おみくじ文庫の次・見知らぬ駅より先に、目標1,000曲へ拡充予定）"
            continue

        # 見知らぬ駅（Gemini Neon / agy）
        if g5 and g5["remaining"] <= 0:
            t["reason"] = f"Gemini 5時間枠の上限に到達（残り0%・リセット {g5['reset'] or '不明'}）。リセット後に再開が必要"
        elif LAND_LAST_LOG.exists():
            last = datetime.fromtimestamp(LAND_LAST_LOG.stat().st_mtime, JST).strftime("%m/%d %H:%M")
            avail = f"Gemini 5時間枠は残り {g5['remaining']}% で再開可能" if g5 else "クォータ状態は未取得"
            t["reason"] = f"ワーカー未起動。最後の実行は {last} で終了（ログに停止理由の記録なし）。{avail}"
        else:
            t["reason"] = "ワーカー未起動（実行プロセスなし・実行ログなし）"


def send_iphone_notify(message: str) -> None:
    if NOTIFY_SH.exists() and os.access(NOTIFY_SH, os.X_OK):
        subprocess.run([str(NOTIFY_SH), message], check=False)


def check_and_notify(tasks: list[dict]) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    prev: dict[str, str] = {}
    if STATE_FILE.exists():
        try:
            prev = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            prev = {}

    next_state: dict[str, str] = {}
    for t in tasks:
        tid = t["id"]
        st = t["status"]
        next_state[tid] = st
        old = prev.get(tid)
        if old and old != st:
            if st == "done":
                send_iphone_notify(f"完了: {t['title']}（{t['done']}/{t['total']}{t['unit']}）")
            elif st == "stopped" and old == "running":
                send_iphone_notify(f"停止検知: {t['title']}（{t['done']}/{t['total']}{t['unit']}）")

    STATE_FILE.write_text(json.dumps(next_state, ensure_ascii=False, indent=2), encoding="utf-8")


def load_env(path: Path) -> dict[str, str]:
    env: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s or s.startswith("#") or "=" not in s:
            continue
        k, v = s.split("=", 1)
        env[k.strip()] = v.strip().strip('"').strip("'")
    return env


def upload_to_sakura() -> None:
    if not ENV_FILE.exists():
        raise FileNotFoundError(f"Missing FTP env: {ENV_FILE}")
    env = load_env(ENV_FILE)
    host = env["SAKURA_FTP_HOST"]
    user = env["SAKURA_FTP_USER"]
    passwd = env["SAKURA_FTP_PASS"]
    port = int(env.get("SAKURA_FTP_PORT", "21"))
    use_tls = env.get("SAKURA_FTP_TLS", "1") != "0"

    if use_tls:
        ftp: FTP = FTP_TLS(context=ssl.create_default_context())
    else:
        ftp = FTP()

    ftp.connect(host, port, timeout=60)
    ftp.login(user, passwd)
    if use_tls and isinstance(ftp, FTP_TLS):
        try:
            ftp.prot_p()
        except Exception:
            pass
    ftp.set_pasv(True)

    # Locate www root (same pattern as upload-sakura-orikata.sh)
    for base in ("www", f"/home/{user}/www", "."):
        try:
            ftp.cwd(base)
            break
        except error_perm:
            continue

    try:
        ftp.mkd("ops")
    except error_perm:
        pass
    ftp.cwd("ops")

    for fname in ("index.html", "status.json", "org-chart.html"):
        fpath = OPS_DIR / fname
        if fpath.exists():
            with fpath.open("rb") as f:
                ftp.storbinary(f"STOR {fname}", f)
    ejp_dir = OPS_DIR / "ejp"
    if ejp_dir.is_dir():
        try:
            ftp.mkd("ejp")
        except error_perm:
            pass
        ftp.cwd("ejp")
        for icon in sorted(ejp_dir.iterdir()):
            if icon.is_file() and icon.suffix.lower() in {".svg", ".txt"}:
                with icon.open("rb") as f:
                    ftp.storbinary(f"STOR {icon.name}", f)
        ftp.cwd("..")
    trigger = OPS_DIR / "server" / "trigger.php"
    if trigger.exists():
        with trigger.open("rb") as f:
            ftp.storbinary("STOR trigger.php", f)
    ftp.quit()


# ---- 「再開をお願いする」ボタンの受付処理（さくらの queue.json を読んで実行） ----
QUEUE_URL = "https://lagado.jp/ops/queue.json"
REQUEST_STATE = Path.home() / ".lagado" / "ops-requests-state.json"
ORCH_DIR = Path.home() / ".local" / "bin"


def _uid() -> int:
    return os.getuid()


def _kickstart(label: str) -> bool:
    r = subprocess.run(["launchctl", "kickstart", f"gui/{_uid()}/{label}"], capture_output=True, text=True)
    return r.returncode == 0


def _start_detached(cmd: list[str], cwd: Path, log_path: Path) -> None:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    f = log_path.open("a", encoding="utf-8")
    subprocess.Popen(cmd, cwd=str(cwd), stdout=f, stderr=subprocess.STDOUT,
                     stdin=subprocess.DEVNULL, start_new_session=True)


def _fetch_queue() -> list[dict]:
    import urllib.request
    try:
        req = urllib.request.Request(f"{QUEUE_URL}?t={int(time.time())}", headers={"Cache-Control": "no-cache", "User-Agent": "Mozilla/5.0 (Macintosh; LagadoOps) AppleWebKit/537.36"})
        with urllib.request.urlopen(req, timeout=20) as r:
            data = json.loads(r.read().decode("utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _handle_request(job: str) -> str:
    sys.path.insert(0, str(ORCH_DIR))
    import ai_quota_orchestrator as orch  # type: ignore

    usage = orch.parse_agy_usage()
    g5 = usage.get("gemini_5h", 0)
    gw = usage.get("gemini_wk", 0)
    c5 = usage.get("claude_5h", 0)
    cw = usage.get("claude_wk", 0)
    omikuji = OMIKUJI_ROOT
    omikuji_log = omikuji / "docs" / "omikuji" / "work_ruby"

    if job == "omikuji-ruby":
        msgs = []
        if pgrep_running(r"ruby_work_auto\.py.*--worker neon"):
            msgs.append("Neon は稼働中")
        elif g5 > 0 and gw > 0:
            _start_detached(["/usr/bin/python3", "-u", "scripts/ruby_work_auto.py", "--worker", "neon", "--max-works", "100000"],
                            omikuji, omikuji_log / "auto_progress.log")
            msgs.append("Neon を起動")
        else:
            msgs.append(f"Neon は枠切れのため待機（5時間枠 {g5}%・週間 {gw}%）")
        if pgrep_running(r"ruby_work_auto\.py.*--worker codex"):
            msgs.append("Codex は稼働中")
        else:
            _start_detached(["/usr/bin/python3", "-u", "scripts/ruby_work_auto.py", "--worker", "codex",
                             "--backend", "codex", "--timeout", "900", "--max-works", "100000"],
                            omikuji, omikuji_log / "codex_progress.log")
            msgs.append("Codex を起動")
        return " / ".join(msgs)

    if job == "omikuji-explanations":
        return "AI解説文章は行いません（2026-12-26 決定）"

    if job in ("mishiranu-readings", "mishiranu-stations", "mishiranu-wave2"):
        if g5 <= 0:
            return f"見知らぬ駅は Gemini 5時間枠切れのため待機（残り {g5}%）"
        label = "jp.lagado.mishiranu-readings-auto" if job == "mishiranu-readings" else "jp.lagado.mishiranu-land-resume"
        if pgrep_running(r"land_neon_agy\.py"):
            return "見知らぬ駅は稼働中（別の Neon ジョブが実行中）"
        ok = _kickstart(label)
        return f"見知らぬ駅ジョブを起動（{label}）" if ok else f"起動に失敗（{label}）"

    return f"未知のジョブ: {job}"


def process_requests() -> list[str]:
    now = int(time.time())
    if not REQUEST_STATE.exists():
        REQUEST_STATE.parent.mkdir(parents=True, exist_ok=True)
        REQUEST_STATE.write_text(json.dumps({"last_ts": now}), encoding="utf-8")
        return []
    last = int(json.loads(REQUEST_STATE.read_text(encoding="utf-8")).get("last_ts", 0))
    queue = [q for q in _fetch_queue() if int(q.get("ts", 0)) > last]
    results: list[str] = []
    newest = last
    for q in sorted(queue, key=lambda x: int(x.get("ts", 0))):
        job = str(q.get("job", ""))
        try:
            msg = _handle_request(job)
        except Exception as e:  # keep the loop alive
            msg = f"エラー: {type(e).__name__}: {e}"
        results.append(f"{job}: {msg}")
        newest = max(newest, int(q.get("ts", 0)))
    if queue:
        REQUEST_STATE.write_text(json.dumps({"last_ts": newest}), encoding="utf-8")
        send_iphone_notify("Lagado Ops: " + " / ".join(results))
    return results


def _parse_reset_dt(reset_str: str, now: datetime) -> Optional[datetime]:
    if not reset_str:
        return None
    s = reset_str.strip()
    try:
        if "T" in s:
            dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
            return dt.astimezone(JST)
        # "MM/DD HH:MM"
        m = re.match(r"(\d{1,2})/(\d{1,2})\s+(\d{1,2}):(\d{2})", s)
        if m:
            mo, da, hr, mi = map(int, m.groups())
            dt = datetime(now.year, mo, da, hr, mi, tzinfo=JST)
            if dt < now - timedelta(days=30):
                dt = dt.replace(year=now.year + 1)
            return dt
    except Exception:
        return None
    return None


def _add_quota_wait(work_min: float, q5_rem: int, q5_reset: Optional[datetime], now: datetime, burst_min: float = 120.0) -> tuple[float, float]:
    """Add 5-hour quota cooldown wait time on top of pure active work minutes."""
    rem_burst = burst_min * max(0.0, min(100.0, float(q5_rem))) / 100.0
    if work_min <= rem_burst:
        return work_min, 0.0
    if q5_reset and q5_reset > now:
        until_reset = (q5_reset - now).total_seconds() / 60.0
    else:
        until_reset = 300.0
    first_leg = max(rem_burst, until_reset)
    left = work_min - rem_burst
    full_cycles = int(left // burst_min)
    tail = left % burst_min
    total_min = first_leg + full_cycles * 300.0 + tail
    wait_min = max(0.0, total_min - work_min)
    return total_min, wait_min


def _fmt_dur(minutes: float) -> str:
    if minutes < 60:
        return f"約{int(round(minutes))}分"
    if minutes < 48 * 60:
        h = int(minutes // 60)
        m = int(round(minutes % 60))
        return f"約{h}時間{m}分" if m else f"約{h}時間"
    return f"約{minutes / 1440.0:.1f}日"


def annotate_etas(tasks: list[dict], quotas: list[dict], now: datetime) -> None:
    """Estimate completion time (ETA) including 5h AI quota wait times."""
    hist_path = Path.home() / ".lagado" / "ops-history.json"
    hist_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        hist = json.loads(hist_path.read_text(encoding="utf-8")) if hist_path.exists() else {}
    except Exception:
        hist = {}

    now_ts = now.timestamp()
    cutoff = now_ts - 7200  # keep 2 hours

    # Extract 5h quota info for Codex and Gemini
    qmap: dict[str, tuple[int, Optional[datetime]]] = {}
    for q in quotas:
        lbl = q.get("label", "")
        if "5時間枠" in lbl:
            key = "codex" if "Codex" in lbl else ("gemini" if "Gemini" in lbl else lbl)
            qmap[key] = (int(q.get("remaining", 0)), _parse_reset_dt(q.get("reset", ""), now))

    def fmt_eta(total_min: float, with_wait: bool = False) -> str:
        if total_min <= 1:
            return "まもなく完了"
        target = now + timedelta(minutes=total_min)
        tag = "枠待ち込み · " if with_wait else ""
        if total_min < 60:
            return f"{target.strftime('%H:%M')} 頃（{tag}残り{_fmt_dur(total_min)}）"
        if total_min < 48 * 60:
            return f"{target.strftime('%m/%d %H:%M')} 頃（{tag}残り{_fmt_dur(total_min)}）"
        return f"{target.strftime('%m/%d %H:%M')} 頃（{tag}残り{_fmt_dur(total_min)}）"

    ruby_eta_target: Optional[str] = None

    for t in tasks:
        tid = t["id"]
        done = int(t.get("done") or 0)
        total = int(t.get("total") or 0)
        unit = t.get("unit") or ""
        status = t.get("status")

        samples = [s for s in hist.get(tid, []) if isinstance(s, list) and len(s) == 2 and s[0] >= cutoff]
        if not samples or (now_ts - samples[-1][0]) >= 50:
            samples.append([now_ts, done])
        hist[tid] = samples[-60:]

        if status == "done" or done >= total:
            t["eta"] = "完了"
            t["rate"] = ""
            continue
        if status != "running":
            if tid == "omikuji-explanations" and ruby_eta_target:
                t["eta"] = f"ルビ完了後（{ruby_eta_target}〜）に自動開始"
            else:
                t["eta"] = "停止中（再開後に算出）"
            t["rate"] = ""
            continue

        # Special accurate work-based ETA for omikuji-ruby (remaining works are smaller than early works)
        if tid == "omikuji-ruby":
            wr_dir = OMIKUJI_ROOT / "docs" / "omikuji" / "work_ruby"
            results = list(wr_dir.glob("*/result.json")) if wr_dir.exists() else []
            done_works = len(results)
            rem_works = max(0, OMIKUJI_TOTAL_WORKS - done_works)
            recent_works = sum(1 for p in results if (now_ts - p.stat().st_mtime) <= 1800)
            works_per_min = recent_works / 30.0 if recent_works > 0 else 0.0
            if works_per_min > 0:
                work_min = rem_works / works_per_min
                # Combine Codex + Gemini 5h quotas (use higher remaining; ~135m active burst per 5h cycle with both)
                c_rem, c_rst = qmap.get("codex", (50, None))
                g_rem, g_rst = qmap.get("gemini", (0, None))
                if g_rem >= c_rem and g_rst:
                    q_rem, q_rst = g_rem, g_rst
                else:
                    q_rem, q_rst = c_rem, c_rst
                total_min, wait_min = _add_quota_wait(work_min, q_rem, q_rst, now, burst_min=135.0)
                t["eta"] = fmt_eta(total_min, with_wait=(wait_min > 1))
                t["rate"] = f"実稼働{_fmt_dur(work_min)} + 待機{_fmt_dur(wait_min)} · 約{works_per_min:.1f}作品/分"
                ruby_eta_target = (now + timedelta(minutes=total_min)).strftime("%m/%d %H:%M 頃")
            else:
                t["eta"] = "計測中（進捗待ち）"
                t["rate"] = ""
            continue

        # 1) Rolling history rate (oldest sample within 60m with dt >= 60s)
        rate_per_min = 0.0
        for ts_old, done_old in samples:
            dt = now_ts - ts_old
            if 60 <= dt <= 3600 and done > done_old:
                rate_per_min = (done - done_old) / (dt / 60.0)
                break

        # 2) Fallback on first run before history accumulates
        if rate_per_min <= 0 and tid == "omikuji-v2-build":
            ac_dir = OMIKUJI_ROOT / "work" / "aozora_cache"
            if ac_dir.exists():
                recent = sum(1 for p in ac_dir.iterdir() if (now_ts - p.stat().st_mtime) <= 3600)
                if recent > 0:
                    rate_per_min = recent / 60.0

        if rate_per_min > 0:
            rem = max(0, total - done)
            work_min = rem / rate_per_min
            uses_ai = tid != "omikuji-v2-build"
            if uses_ai:
                q_key = "codex" if tid == "omikuji-explanations" else "gemini"
                q_rem, q_rst = qmap.get(q_key, (50, None))
                total_min, wait_min = _add_quota_wait(work_min, q_rem, q_rst, now, burst_min=120.0)
                t["eta"] = fmt_eta(total_min, with_wait=(wait_min > 1))
                rate_str = f"約{rate_per_min:.1f}{unit}/分" if rate_per_min < 10 else f"約{int(round(rate_per_min))}{unit}/分"
                t["rate"] = f"実稼働{_fmt_dur(work_min)} + 待機{_fmt_dur(wait_min)} · {rate_str}"
            else:
                t["eta"] = fmt_eta(work_min, with_wait=False)
                rate_str = f"約{rate_per_min:.1f}{unit}/分" if rate_per_min < 10 else f"約{int(round(rate_per_min))}{unit}/分"
                t["rate"] = f"枠待ちなし · {rate_str}"
        else:
            t["eta"] = "計測中（進捗待ち）"
            t["rate"] = ""

    try:
        hist_path.write_text(json.dumps(hist), encoding="utf-8")
    except Exception:
        pass


def collect_grok_tasks() -> list[dict]:
    """Grok Build で進行中のタスク（自動検知 + ~/.lagado/grok-ops-tasks.json）を返す。"""
    out: list[dict] = []

    # 1. Cursor state.vscdb iCloud バックアップ（今日分または進行中の最新 MANIFEST.txt）
    icloud_backup = Path.home() / "Library/Mobile Documents/com~apple~CloudDocs/LagadoBackup"
    if icloud_backup.exists():
        manifests = sorted(
            icloud_backup.glob("Cursor-state.vscdb-*/MANIFEST.txt"),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        today_str = datetime.now(JST).strftime("%Y-%m-%d")
        for mf in manifests[:1]:
            try:
                kv: dict[str, str] = {}
                for line in mf.read_text(encoding="utf-8", errors="ignore").splitlines():
                    if "=" in line and not line.startswith("state.vscdb.part."):
                        k, v = line.split("=", 1)
                        kv[k.strip()] = v.strip()
                st_raw = kv.get("status", "")
                if st_raw != "IN_PROGRESS" and today_str not in mf.parent.name:
                    continue
                total_b = int(kv.get("total_bytes", "0") or 0)
                prog_b = int(kv.get("progress_bytes", "0") or 0)
                chunk_b = int(kv.get("chunk_bytes", str(2 * 1024**3)) or 2 * 1024**3)
                parts_done = int(kv.get("parts", "0") or 0)
                parts_total = max(1, (total_b + chunk_b - 1) // chunk_b) if total_b else 1
                pct = round(min(100.0, (prog_b / total_b * 100.0)) if total_b else 0.0, 1)
                running = pgrep_running(r"chunk_backup\.py|cursor-state-backup/watchdog\.sh")
                if st_raw == "COMPLETE":
                    status = "done"
                    note = f"完了 ({total_b / (1024**3):.1f}GiB · 全{parts_done}分割)"
                elif running:
                    status = "running"
                    note = f"{prog_b / (1024**3):.1f} / {total_b / (1024**3):.1f} GiB · {parts_done}/{parts_total}分割"
                else:
                    status = "stopped"
                    note = f"中断中 ({parts_done}/{parts_total}分割 · {pct}%)"
                out.append({
                    "id": "grok-cursor-icloud-backup",
                    "title": f"Grok · Cursor state.vscdb iCloud バックアップ ({mf.parent.name.replace('Cursor-state.vscdb-', '')})",
                    "worker": "Grok Build / Terminal (chunk_backup.py)",
                    "done": parts_done,
                    "total": parts_total,
                    "unit": "分割",
                    "percent": pct,
                    "status": status,
                    "note": note,
                })
            except Exception:
                pass

    # 2. 汎用 Grok 進捗ファイル (~/.lagado/grok-ops-tasks.json)
    grok_file = Path.home() / ".lagado" / "grok-ops-tasks.json"
    if grok_file.exists():
        try:
            items = json.loads(grok_file.read_text(encoding="utf-8"))
            if isinstance(items, list):
                for item in items:
                    if isinstance(item, dict) and item.get("id") and item.get("title"):
                        out.append({
                            "id": str(item["id"]),
                            "title": str(item["title"]),
                            "worker": str(item.get("worker", "Grok Build")),
                            "done": int(item.get("done", 0)),
                            "total": int(item.get("total", 100)),
                            "unit": str(item.get("unit", "%")),
                            "percent": round(float(item.get("percent", 0.0)), 1),
                            "status": str(item.get("status", "running")),
                            "note": str(item.get("note", "")),
                        })
        except Exception:
            pass

    return out


HEALTH_STATE_FILE = Path.home() / ".lagado" / "ops-health-state.json"

SELF_HEAL_SERVICES = [
    {"label": "com.lagado.bot", "name": "LINE / 秘書 bot", "kind": "daemon", "pattern": r"secretary|bot\.py|uvicorn.*8000"},
    {"label": "com.lagado.tunnel", "name": "LINE トンネル (cloudflared)", "kind": "daemon", "pattern": r"cloudflared"},
    {"label": "com.awashima.ollama-serve", "name": "Ollama (ローカルLLM)", "kind": "daemon", "pattern": r"ollama serve"},
    {"label": "com.awaashima.ai-quota-orchestrator", "name": "AI利用枠監視 (自動再開)", "kind": "interval", "pattern": r""},
]


def _load_health_state() -> dict:
    if HEALTH_STATE_FILE.exists():
        try:
            data = json.loads(HEALTH_STATE_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {}


def _save_health_state(state: dict) -> None:
    HEALTH_STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    HEALTH_STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def _launchd_status(label: str) -> tuple[bool, int | None, int | None]:
    """(loaded, pid, last_exit) を返す。"""
    r = subprocess.run(["launchctl", "list", label], capture_output=True, text=True)
    if r.returncode != 0:
        return (False, None, None)
    pid = None
    last_exit = None
    for ln in r.stdout.splitlines():
        m_pid = re.search(r'"PID"\s*=\s*(\d+)', ln)
        if m_pid:
            pid = int(m_pid.group(1))
        m_ex = re.search(r'"LastExitStatus"\s*=\s*(-?\d+)', ln)
        if m_ex:
            last_exit = int(m_ex.group(1))
    return (True, pid, last_exit)


def run_self_heal(now: datetime) -> dict:
    """5分おきに常駐サービスを確認し、止まっていれば自動再起動を試みる。"""
    state = _load_health_state()
    last_ts = float(state.get("last_heal_ts", 0))
    now_ts = now.timestamp()
    due = (now_ts - last_ts) >= 300 or not state.get("last_heal_result")

    if not due:
        return state["last_heal_result"]

    uid = os.getuid()
    services_out: list[dict] = []
    events: list[dict] = list(state.get("heal_events", []))[-10:]
    restarted_names: list[str] = []
    failed_names: list[str] = []

    for svc in SELF_HEAL_SERVICES:
        label = svc["label"]
        name = svc["name"]
        kind = svc["kind"]
        plist = Path.home() / "Library" / "LaunchAgents" / f"{label}.plist"
        loaded, pid, last_exit = _launchd_status(label)

        healthy = False
        if kind == "daemon":
            healthy = loaded and (pid is not None or (svc["pattern"] and pgrep_running(svc["pattern"])))
        else:
            healthy = loaded and (last_exit in (None, 0))

        action = "ok"
        detail = f"稼働中 (PID {pid})" if pid else ("登録済・待機中" if healthy else "停止検知")

        if not healthy and plist.exists():
            if not loaded:
                r = subprocess.run(["launchctl", "bootstrap", f"gui/{uid}", str(plist)], capture_output=True, text=True)
            else:
                r = subprocess.run(["launchctl", "kickstart", "-k", f"gui/{uid}/{label}"], capture_output=True, text=True)
            time.sleep(1.0)
            loaded2, pid2, last_exit2 = _launchd_status(label)
            recovered = loaded2 and (pid2 is not None if kind == "daemon" else last_exit2 in (None, 0))
            ts_str = now.strftime("%m/%d %H:%M")
            if recovered:
                action = "restarted"
                healthy = True
                detail = f"{ts_str} に自動復旧 (PID {pid2})" if pid2 else f"{ts_str} に自動復旧"
                restarted_names.append(name)
                events.append({"at": ts_str, "service": name, "result": "restarted", "note": "停止を検知して自動再起動"})
            else:
                action = "failed"
                err = (r.stderr or r.stdout or "").strip()[:80]
                detail = f"{ts_str} 復旧失敗 ({err or 'exit ' + str(r.returncode)})"
                failed_names.append(name)
                events.append({"at": ts_str, "service": name, "result": "failed", "note": detail})
        elif not healthy and not plist.exists():
            action = "missing"
            detail = "plist 未配置"

        services_out.append({
            "label": label,
            "name": name,
            "ok": healthy,
            "action": action,
            "detail": detail,
        })

    if restarted_names:
        send_iphone_notify(f"自己復旧: {', '.join(restarted_names)} を自動再起動しました")
    if failed_names:
        send_iphone_notify(f"要確認: {', '.join(failed_names)} の自動復旧に失敗しました")

    result = {
        "intervalMin": 5,
        "checkedAt": now.strftime("%m/%d %H:%M"),
        "allOk": all(s["ok"] for s in services_out),
        "services": services_out,
        "events": events[-5:],
    }
    state["last_heal_ts"] = now_ts
    state["last_heal_result"] = result
    state["heal_events"] = events[-10:]
    _save_health_state(state)
    return result


GB = 1000**3  # Finder と同じ 10進 GB で表示する


def _finder_free_gb(path: Path) -> float | None:
    """Finder / ストレージ設定の「空き」（パージ可能領域を含む）を 10進GB で返す。失敗時 None。"""
    jxa = (
        'ObjC.import("Foundation");'
        'var r = $.NSURL.fileURLWithPath(' + repr(str(path)).replace("'", '"') + ')'
        '.resourceValuesForKeysError(["NSURLVolumeAvailableCapacityForImportantUsageKey"], null);'
        'ObjC.unwrap(r.objectForKey("NSURLVolumeAvailableCapacityForImportantUsageKey"))'
    )
    try:
        out = subprocess.run(["osascript", "-l", "JavaScript", "-e", jxa],
                             capture_output=True, text=True, timeout=15).stdout.strip()
        if not out:
            return None
        bytes_free = float(out)
        # 外付け APFS（Lagado SSD など）ではこのキーが 0 を返す。0 は「取得できなかった」とみなし、
        # 呼び出し側がすぐ使える空き（statvfs）へ落とす。
        if bytes_free <= 0:
            return None
        return round(bytes_free / GB, 1)
    except Exception:
        return None


def _disk_metric(path: Path, label: str, warn_pct: float = 85.0, crit_pct: float = 92.0) -> dict:
    if not path.exists():
        return {"id": f"disk-{label}", "name": label, "status": "warn", "value": "未接続", "detail": str(path)}
    st = os.statvfs(str(path))
    total = st.f_blocks * st.f_frsize
    avail = st.f_bavail * st.f_frsize
    used = total - avail
    used_pct = (used / total * 100.0) if total else 0.0
    avail_gb = avail / GB          # 今すぐ書き込める空き（確実な空き）
    total_gb = total / GB
    finder_gb = _finder_free_gb(path)  # Finder 表示の空き（パージ可能領域を含む）
    if used_pct >= crit_pct or avail_gb < 15:
        status = "error"
    elif used_pct >= warn_pct or avail_gb < 30:
        status = "warn"
    else:
        status = "ok"
    # 円グラフの中央は Finder の空き。使用率も同じ基準に揃える。
    # 警告は、今すぐ書き込める空きが少ないときだけ出す。
    shown_free_gb = finder_gb if finder_gb is not None else avail_gb
    shown_used_pct = ((total_gb - shown_free_gb) / total_gb * 100.0) if total_gb else 0.0
    shown_used_pct = max(0.0, min(100.0, shown_used_pct))
    if finder_gb is not None:
        value = f"空き {finder_gb:.0f}GB（すぐ使える {avail_gb:.0f}GB）"
    else:
        value = f"空き {avail_gb:.0f}GB"
    return {
        "id": f"disk-{label}",
        "name": label,
        "status": status,
        "percent": round(shown_used_pct, 1),
        "value": value,
        "detail": f"使用 {shown_used_pct:.0f}% / 全 {total_gb:.0f}GB",
    }


def _schedule_metric(now: datetime) -> dict:
    inbox = Path.home() / "Library/Mobile Documents/iCloud~md~obsidian/Documents/メモリ/インボックス/iPhone→Cursor.md"
    if not inbox.exists():
        return {"id": "schedule", "name": "予定・インボックス", "status": "ok", "value": "確認済", "detail": "インボックス未検出"}
    try:
        text = inbox.read_text(encoding="utf-8", errors="ignore")
        todos = [ln.strip()[6:].strip() for ln in text.splitlines() if ln.strip().startswith("- [ ] ")]
        today_key = now.strftime("%m/%d")
        today_key2 = f"{now.month}/{now.day}"
        today_hits = [ln.strip() for ln in text.splitlines() if (today_key in ln or today_key2 in ln) and not ln.startswith("#")]
        if today_hits:
            return {
                "id": "schedule",
                "name": "予定・インボックス",
                "status": "ok",
                "value": f"本日 {len(today_hits)} 件",
                "detail": today_hits[0][:40] + (f" · 未処理 {len(todos)} 件" if todos else ""),
            }
        return {
            "id": "schedule",
            "name": "予定・インボックス",
            "status": "ok",
            "value": f"未処理 {len(todos)} 件" if todos else "予定なし",
            "detail": todos[0][:40] if todos else "本日の予定・依頼なし",
        }
    except Exception:
        return {"id": "schedule", "name": "予定・インボックス", "status": "ok", "value": "確認済", "detail": "読込スキップ"}


def _memory_metric() -> dict:
    """macOS のメモリ使用量。空き＋inactive＋投機＋パージ可能を『すぐ使える』とみなす。"""
    total = int(subprocess.check_output(["sysctl", "-n", "hw.memsize"], text=True).strip())
    vm = subprocess.check_output(["vm_stat"], text=True)
    page = 16384
    m = re.search(r"page size of (\d+) bytes", vm)
    if m:
        page = int(m.group(1))

    def pages(label: str) -> int:
        hit = re.search(rf"^{re.escape(label)}:\s+(\d+)", vm, re.M)
        return int(hit.group(1)) if hit else 0

    free = pages("Pages free")
    inactive = pages("Pages inactive")
    speculative = pages("Pages speculative")
    purgeable = pages("Pages purgeable")
    compressed = pages("Pages occupied by compressor")
    avail = (free + inactive + speculative + purgeable) * page
    used = max(0, total - avail)
    used_pct = (used / total * 100.0) if total else 0.0

    swap_used_mb = 0.0
    try:
        swap = subprocess.check_output(["sysctl", "-n", "vm.swapusage"], text=True)
        sm = re.search(r"used\s*=\s*([0-9.]+)M", swap)
        if sm:
            swap_used_mb = float(sm.group(1))
    except Exception:
        pass

    if used_pct >= 95 or swap_used_mb >= 8192:
        status = "error"
    elif used_pct >= 85 or swap_used_mb >= 2048:
        status = "warn"
    else:
        status = "ok"

    used_gb = used / (1024 ** 3)
    total_gb = total / (1024 ** 3)
    avail_gb = avail / (1024 ** 3)
    detail = f"使用 {used_gb:.1f} / {total_gb:.0f} GB"
    return {
        "id": "memory",
        "name": "メモリ",
        "status": status,
        "percent": round(used_pct, 1),
        "value": f"{used_pct:.0f}%",
        "detail": detail,
    }


def collect_system_health(now: datetime) -> dict:
    """30分おきに CPU・ディスク・ネットワーク・予定を確認し、異常時だけ iPhone に通知する。"""
    state = _load_health_state()
    last_ts = float(state.get("last_health_ts", 0))
    now_ts = now.timestamp()
    cached = state.get("last_health_result") or {}
    cached_ids = {c.get("id") for c in (cached.get("checks") or []) if isinstance(c, dict)}
    due = (now_ts - last_ts) >= 1800 or not cached or "memory" not in cached_ids

    if not due:
        # CPU などは30分おきのまま。ディスクだけは毎回測り直し、掃除の直後も表示を合わせる。
        result = dict(cached)
        fresh_disks = [
            _disk_metric(Path("/"), "内蔵 SSD"),
            _disk_metric(Path("/Volumes/Lagado SSD"), "Lagado SSD", warn_pct=88.0, crit_pct=94.0),
            _disk_metric(Path("/Volumes/buffalo_4T"), "buffalo_4T", warn_pct=95.0, crit_pct=98.0),
        ]
        rebuilt: list[dict] = []
        inserted = False
        for check in result.get("checks") or []:
            if str(check.get("id") or "").startswith("disk-"):
                if not inserted:
                    rebuilt.extend(fresh_disks)
                    inserted = True
                continue
            rebuilt.append(check)
        if not inserted:
            rebuilt.extend(fresh_disks)
        alerts = [f"{c['name']}: {c['value']}（{c['detail']}）" for c in rebuilt if c.get("status") == "error"]
        result["checks"] = rebuilt
        result["alerts"] = alerts
        result["status"] = "error" if alerts else ("warn" if any(c.get("status") == "warn" for c in rebuilt) else "ok")
        return result

    checks: list[dict] = []

    # 1. CPU 負荷
    try:
        load1, load5, _ = os.getloadavg()
        cores = os.cpu_count() or 8
        ratio = load5 / cores
        cpu_pct = min(100.0, round(ratio * 100.0, 1))
        cpu_st = "error" if ratio >= 1.5 else ("warn" if ratio >= 1.0 else "ok")
        checks.append({
            "id": "cpu",
            "name": "CPU",
            "status": cpu_st,
            "percent": cpu_pct,
            "value": f"{cpu_pct:.0f}%",
            "detail": f"{load5:.2f} / {cores}core",
        })
    except Exception as e:
        checks.append({"id": "cpu", "name": "CPU", "status": "warn", "percent": 0, "value": "-", "detail": str(e)[:40]})

    # 1b. メモリ使用量（使用中 = 総量 − 空き − 回収できるキャッシュ）
    try:
        checks.append(_memory_metric())
    except Exception as e:
        checks.append({"id": "memory", "name": "メモリ", "status": "warn", "percent": 0, "value": "-", "detail": str(e)[:40]})

    # 2. ディスク（内蔵 SSD & 外付け Lagado SSD）
    checks.append(_disk_metric(Path("/"), "内蔵 SSD"))
    checks.append(_disk_metric(Path("/Volumes/Lagado SSD"), "Lagado SSD", warn_pct=88.0, crit_pct=94.0))
    # Time Machine は空きが減っても古いバックアップを消して回すので、警告は高めに置く
    checks.append(_disk_metric(Path("/Volumes/buffalo_4T"), "buffalo_4T", warn_pct=95.0, crit_pct=98.0))

    # 3. ネットワーク疎通
    net_ok = False
    net_ms = 0
    net_detail = ""
    try:
        import socket
        t0 = time.monotonic()
        with socket.create_connection(("lagado.jp", 443), timeout=5.0):
            net_ms = int((time.monotonic() - t0) * 1000)
            net_ok = True
            net_detail = f"lagado.jp {net_ms}ms"
    except Exception as e:
        net_detail = f"接続失敗: {str(e)[:40]}"
    checks.append({
        "id": "network",
        "name": "通信",
        "status": "ok" if net_ok else "error",
        "percent": 100.0 if net_ok else 0.0,
        "ms": net_ms,
        "value": f"{net_ms}ms" if net_ok else "切断",
        "detail": net_detail,
    })

    # 4. 予定・インボックス
    checks.append(_schedule_metric(now))

    alerts = [f"{c['name']}: {c['value']}（{c['detail']}）" for c in checks if c["status"] == "error"]
    prev_alerts: list[str] = state.get("prev_health_alerts", [])

    # 異常があるときだけ通知（同じ内容の連投は防ぐ）、回復時は1回だけ通知
    if alerts and alerts != prev_alerts:
        send_iphone_notify("定期監視 異常検知: " + " / ".join(alerts))
    elif not alerts and prev_alerts:
        send_iphone_notify("定期監視 回復: Mac mini の状態は正常に戻りました")

    overall = "error" if alerts else ("warn" if any(c["status"] == "warn" for c in checks) else "ok")
    result = {
        "intervalMin": 30,
        "checkedAt": now.strftime("%m/%d %H:%M"),
        "status": overall,
        "alerts": alerts,
        "checks": checks,
    }
    state["last_health_ts"] = now_ts
    state["last_health_result"] = result
    state["prev_health_alerts"] = alerts
    _save_health_state(state)
    return result


DISK_HISTORY_FILE = Path.home() / ".lagado" / "disk-history.json"
DISK_LOW_THRESHOLD_GB = 30.0
DISK_KEEP_DAYS = 90


def _free_gb(path: Path) -> tuple[float, float, float | None] | None:
    """(空きGB, 容量GB, Finder表示の空きGB) を 10進GB で返す。マウントされていなければ None。"""
    if not path.exists():
        return None
    st = os.statvfs(str(path))
    total = st.f_blocks * st.f_frsize / GB
    avail = st.f_bavail * st.f_frsize / GB
    return (round(avail, 1), round(total, 1), _finder_free_gb(path))


def record_disk_history(now: datetime) -> dict:
    """30分おきに空き容量を記録し、直近7日の傾向から「あと何日で低下ラインに届くか」を出す。"""
    data: dict = {}
    if DISK_HISTORY_FILE.exists():
        try:
            data = json.loads(DISK_HISTORY_FILE.read_text(encoding="utf-8"))
        except Exception:
            data = {}
    series: list[dict] = list(data.get("series", []))

    # 旧データは GiB（2進）で記録されていた。10進GB に1回だけ換算して単位を揃える
    for p in series:
        if not p.get("unitGB"):
            for key in ("internalFreeGB", "internalTotalGB", "lagadoFreeGB"):
                if p.get(key) is not None:
                    p[key] = round(p[key] * 1024**3 / GB, 1)
            p["unitGB"] = True

    now_ts = now.timestamp()
    last_ts = float(series[-1]["ts"]) if series else 0.0
    internal = _free_gb(Path("/"))
    lagado = _free_gb(Path("/Volumes/Lagado SSD"))
    jumped = False
    if internal and series:
        prev_free = series[-1].get("internalFreeGB")
        if prev_free is not None and abs(float(internal[0]) - float(prev_free)) >= 1.0:
            jumped = True
    if now_ts - last_ts >= 1800 or not series or jumped:
        if internal:
            series.append({
                "ts": round(now_ts, 0),
                "label": now.strftime("%m/%d %H:%M"),
                "internalFreeGB": internal[0],
                "internalTotalGB": internal[1],
                "internalFinderFreeGB": internal[2],
                "lagadoFreeGB": lagado[0] if lagado else None,
                "unitGB": True,
            })

    # 90日より古い点は捨てる
    cutoff = now_ts - DISK_KEEP_DAYS * 86400
    series = [p for p in series if p["ts"] >= cutoff]
    DISK_HISTORY_FILE.parent.mkdir(parents=True, exist_ok=True)
    DISK_HISTORY_FILE.write_text(json.dumps({"series": series}, ensure_ascii=False), encoding="utf-8")

    # 直近7日で傾き（最小二乗）を計算。consumeGBPerDay が正 = 1日あたり減っている
    recent = [p for p in series if p["ts"] >= now_ts - 7 * 86400]
    consume_per_day = None
    days_to_low = None
    span_days = 0.0
    if len(recent) >= 2:
        span_days = (recent[-1]["ts"] - recent[0]["ts"]) / 86400.0
        if span_days >= 0.5:
            xs = [(p["ts"] - recent[0]["ts"]) / 86400.0 for p in recent]
            ys = [p["internalFreeGB"] for p in recent]
            n = len(xs)
            mx = sum(xs) / n
            my = sum(ys) / n
            den = sum((x - mx) ** 2 for x in xs)
            if den > 0:
                slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / den
                consume_per_day = round(-slope, 1)
                cur = series[-1]["internalFreeGB"]
                if consume_per_day > 0.05:
                    days_to_low = round((cur - DISK_LOW_THRESHOLD_GB) / consume_per_day, 0)

    # 1年後の予測（記録が3日分以上たまってから）
    projection = None
    if consume_per_day is not None and span_days >= 3 and series:
        total = series[-1]["internalTotalGB"]
        used_now = total - series[-1]["internalFreeGB"]
        used_year = min(total, max(0.0, used_now + consume_per_day * 365))
        projection = {
            "totalGB": round(total, 1),
            "usedNowGB": round(used_now, 1),
            "usedYearGB": round(used_year, 1),
            "freeYearGB": round(total - used_year, 1),
            "full": used_year >= total,
        }

    return {
        "lowThresholdGB": DISK_LOW_THRESHOLD_GB,
        "spanDays": round(span_days, 1),
        "consumeGBPerDay": consume_per_day,
        "daysToLow": days_to_low,
        "projection": projection,
        "series": series[-(30 * 48):],  # 直近30日（30分おき）
    }


def collect_morning_briefing(now: datetime) -> dict:
    """秘書の朝連絡と同じ内容を、ops 画面用に集める。"""
    path = Path.home() / ".lagado" / "secretary-board" / "morning_notice.py"
    try:
        import importlib.util

        spec = importlib.util.spec_from_file_location("morning_notice", path)
        if spec is None or spec.loader is None:
            raise RuntimeError("morning_notice.py を読めません")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        payload = mod.briefing_payload(now.date())
        if isinstance(payload, dict):
            return payload
    except Exception as e:
        return {"date": now.date().isoformat(), "title": "秘書 · 朝の連絡", "items": [], "error": str(e)}
    return {"date": now.date().isoformat(), "title": "秘書 · 朝の連絡", "items": [], "error": "形式が不正です"}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--upload", action="store_true", help="Upload ops-dashboard/ to lagado.jp/ops/")
    args = ap.parse_args()

    try:
        for line in process_requests():
            print(f"[request] {line}", flush=True)
    except Exception as e:
        print(f"[request] error: {e}", flush=True)

    now = datetime.now(JST)
    tasks = collect_grok_tasks() + [
        collect_omikuji_v2_build(),
        collect_omikuji_ruby(),
        collect_mishiranu_stations(),
        collect_mishiranu_readings(),
        collect_mishiranu_wave2(),
        collect_personal_radio(),
    ]
    overall_pct = sum(t["percent"] for t in tasks) / len(tasks) if tasks else 0.0
    quotas = sorted(
        collect_agy_quota() + collect_codex_quota(),
        key=lambda q: (
            0 if "5時間" in str(q.get("label") or "") else (1 if "週間" in str(q.get("label") or "") else 2),
            {"Gemini": 0, "Claude/GPT": 1, "Codex": 2}.get(str(q.get("label") or "").split("·")[0].strip(), 9),
            str(q.get("label") or ""),
        ),
    )
    watchers = collect_watchers()
    self_heal = run_self_heal(now)
    health = collect_system_health(now)
    disk_trend = record_disk_history(now)
    morning = collect_morning_briefing(now)
    annotate_planned_ai(tasks)
    annotate_stop_reasons(tasks, quotas)
    annotate_etas(tasks, quotas, now)

    payload = {
        "updatedAt": now.isoformat(),
        "updatedAtJst": now.strftime("%Y-%m-%d %H:%M:%S JST"),
        "overall": {
            "percent": round(overall_pct, 1),
        },
        "morningBriefing": morning,
        "tasks": tasks,
        "quotas": quotas,
        "health": health,
        "selfHeal": self_heal,
        "diskTrend": disk_trend,
        "watchers": watchers,
        "members": collect_local_members(),
        "foreground": [
            collect_git_repo("見知らぬ駅 / lagado.jp (laggard-institute)", ROOT),
            collect_git_repo("おみくじ文庫 (omikuji-bunko-work)", OMIKUJI_ROOT),
        ],
    }

    OPS_DIR.mkdir(parents=True, exist_ok=True)
    STATUS_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    check_and_notify(tasks)

    if args.upload:
        upload_to_sakura()
        print("Uploaded to https://lagado.jp/ops/")
    else:
        print(f"Wrote {STATUS_JSON} (overall={overall_pct:.1f}%)")


if __name__ == "__main__":
    main()
