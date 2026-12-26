#!/usr/bin/env python3
"""
Jules 夜間自動バグチェックスクリプト（試験運用）
- ~/Projects/ 配下から「過去24時間以内にコミットがあった GitHub リポジトリ」だけを自動抽出
- `jules remote new --repo <owner/repo> --session "<prompt>"` で無料枠（1日15タスク）の Jules へバグチェックを依頼
- コードは自動マージせず、Jules 側のレビュー・提案として残す（安全境界）
- 完了・起動時に iPhone（ntfy）へ通知

使い方:
  python3 scripts/jules_nightly_bugcheck.py --dry-run   # 対象確認のみ（送信しない）
  python3 scripts/jules_nightly_bugcheck.py             # 実際に Jules へ送信
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

PROJECTS_DIR = Path.home() / "Projects"
NOTIFY_SH = Path.home() / ".config" / "heian-notify" / "notify.sh"
JST = timezone(timedelta(hours=9))

PROMPT_TEMPLATE = (
    "過去24時間以内の最新コミット（git log --since='24 hours ago'）を中心に、"
    "バグ・クラッシュ要因・境界条件の見落とし・型やビルドの不整合がないか確認してください。"
    "問題が見つかった場合は原因と修正案を日本語で簡潔にまとめてください。"
    "（大きな仕様変更や不要なリファクタリングは行わないでください）"
)


def parse_github_repo(remote_url: str) -> str | None:
    """GitHub の remote URL から owner/repo を取り出す。"""
    m = re.search(r"github\.com[:/]([^/\s]+/[^/\s]+?)(?:\.git)?$", remote_url.strip())
    return m.group(1) if m else None


def find_today_changed_repos(hours: int = 24) -> list[dict]:
    """過去 N 時間以内にコミットがあった GitHub リポジトリを返す。"""
    found: list[dict] = []
    if not PROJECTS_DIR.exists():
        return found

    for p in sorted(PROJECTS_DIR.iterdir()):
        if not p.is_dir() or not (p / ".git").exists():
            continue

        # 過去 N 時間のコミット有無を確認
        log = subprocess.run(
            ["git", "-C", str(p), "log", f"--since={hours} hours ago", "--oneline", "-n", "5"],
            capture_output=True,
            text=True,
        )
        commits = [ln.strip() for ln in log.stdout.splitlines() if ln.strip()]
        if not commits:
            continue

        remote = subprocess.run(
            ["git", "-C", str(p), "remote", "get-url", "origin"],
            capture_output=True,
            text=True,
        )
        repo = parse_github_repo(remote.stdout)
        if not repo:
            continue

        branch = subprocess.run(
            ["git", "-C", str(p), "rev-parse", "--abbrev-ref", "HEAD"],
            capture_output=True,
            text=True,
        ).stdout.strip()

        found.append({
            "dir": p.name,
            "repo": repo,
            "branch": branch,
            "commits": commits,
        })
    return found


def notify_iphone(msg: str) -> None:
    if NOTIFY_SH.exists() and os.access(NOTIFY_SH, os.X_OK):
        subprocess.run([str(NOTIFY_SH), msg], check=False)


def find_jules_bin() -> str | None:
    found = shutil.which("jules")
    if found:
        return found
    for cand in (
        Path.home() / ".npm-global" / "bin" / "jules",
        Path("/opt/homebrew/bin/jules"),
        Path("/usr/local/bin/jules"),
    ):
        if cand.exists() and os.access(cand, os.X_OK):
            return str(cand)
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description="今日変更があったアプリだけ Jules で夜間バグチェック")
    parser.add_argument("--dry-run", action="store_true", help="対象表示のみで Jules へ送信しない")
    parser.add_argument("--hours", type=int, default=24, help="対象とする過去時間（デフォルト: 24）")
    parser.add_argument("--max-repos", type=int, default=5, help="1晩に投げる最大リポ数（無料枠15/日を守る）")
    args = parser.parse_args()

    targets = find_today_changed_repos(hours=args.hours)[: args.max_repos]
    now_str = datetime.now(JST).strftime("%Y-%m-%d %H:%M JST")
    print(f"[{now_str}] 過去{args.hours}時間に変更があった GitHub リポジトリ: {len(targets)} 件")

    if not targets:
        print("対象リポジトリなしのため終了します。")
        return 0

    for t in targets:
        print(f"  - {t['repo']} ({t['branch']}) : 直近コミット {len(t['commits'])} 件 ({t['commits'][0]})")

    if args.dry_run:
        print("\n[DRY-RUN] 実際の送信はスキップしました。")
        return 0

    jules_bin = find_jules_bin()
    if not jules_bin:
        print("エラー: `jules` CLI が見つかりません。先に `npm install -g @google/jules && jules login` を実行してください。", file=sys.stderr)
        return 1

    sent: list[str] = []
    failed: list[str] = []
    for t in targets:
        cmd = [jules_bin, "remote", "new", "--repo", t["repo"], "--session", PROMPT_TEMPLATE]
        print(f"\n送信中: {' '.join(cmd[:5])} ...")
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode == 0:
            sent.append(t["repo"])
            print(f"  OK: {r.stdout.strip()[:120]}")
        else:
            failed.append(t["repo"])
            print(f"  NG: {(r.stderr or r.stdout).strip()[:160]}", file=sys.stderr)

    summary = f"Jules夜間バグチェック: {len(sent)}件送信" + (f" / {len(failed)}件失敗" if failed else "")
    print(f"\n{summary}")
    notify_iphone(summary)
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
