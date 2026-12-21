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
OMIKUJI_DB = OMIKUJI_ROOT / "server" / "data" / "ruby_cache.sqlite"
OMIKUJI_BATCH_IN = OMIKUJI_ROOT / "docs" / "omikuji" / "argon_batches" / "1_Geminiに貼る"
OMIKUJI_TOTAL_WORKS = 4292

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
    total = 48028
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
    agy_bin = "/opt/homebrew/bin/agy"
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
    for path in session_files[:5]:
        try:
            with open(path, encoding="utf-8", errors="ignore") as f:
                lines = f.readlines()[-80:]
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

    out: list[dict] = []
    for key, label in (("primary", "Codex · 5時間枠"), ("secondary", "Codex · 週間枠")):
        entry = rl.get(key)
        if not isinstance(entry, dict) or entry.get("used_percent") is None:
            continue
        rem = max(0, min(100, int(round(100.0 - float(entry["used_percent"])))))
        out.append({
            "label": label,
            "remaining": rem,
            "reset": fmt_reset(entry.get("resets_at")),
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


def annotate_stop_reasons(tasks: list[dict], quotas: list[dict]) -> None:
    """停止中のタスクに「なぜ止まっているか」を付ける（ログ・クォータの実測から判定）。"""
    g5 = _find_quota(quotas, "Gemini", "5時間")
    for t in tasks:
        if t["status"] != "stopped":
            t["reason"] = ""
            continue

        if t["id"] == "omikuji-ruby":
            reason = "Neon・Codex の両ワーカーが未稼働"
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

    for fname in ("index.html", "status.json"):
        fpath = OPS_DIR / fname
        if fpath.exists():
            with fpath.open("rb") as f:
                ftp.storbinary(f"STOR {fname}", f)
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
        if pgrep_running(r"explanations_claude_auto\.py"):
            return "AI解説は稼働中"
        if c5 > 0 and cw > 0:
            _start_detached(["/usr/bin/python3", "-u", "scripts/explanations_claude_auto.py",
                             "--model", "claude-sonnet-5-5-medium", "--batch-size", "3", "--timeout", "300"],
                            omikuji, omikuji / "docs" / "omikuji" / "explanations_claude.log")
            return f"AI解説を起動（Claude/GPT 5時間枠 {c5}%）"
        return f"AI解説は枠切れのため待機（Claude/GPT 5時間枠 {c5}%・週間 {cw}%）"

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
    tasks = [
        collect_omikuji_v2_build(),
        collect_omikuji_ruby(),
        collect_omikuji_explanations(),
        collect_mishiranu_stations(),
        collect_mishiranu_readings(),
        collect_mishiranu_wave2(),
        collect_personal_radio(),
    ]
    overall_pct = sum(t["percent"] for t in tasks) / len(tasks) if tasks else 0.0
    quotas = collect_agy_quota() + collect_codex_quota()
    watchers = collect_watchers()
    annotate_stop_reasons(tasks, quotas)
    annotate_etas(tasks, quotas, now)

    payload = {
        "updatedAt": now.isoformat(),
        "updatedAtJst": now.strftime("%Y-%m-%d %H:%M:%S JST"),
        "overall": {
            "percent": round(overall_pct, 1),
        },
        "tasks": tasks,
        "quotas": quotas,
        "watchers": watchers,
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
