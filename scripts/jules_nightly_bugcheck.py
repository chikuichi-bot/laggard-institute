#!/usr/bin/env python3
"""
夜間バグチェック（この Mac で確認）
- ~/Projects/ 配下から「過去24時間以内にコミットがあった GitHub リポジトリ」だけを自動抽出
- Jules は 2026-11-11 以降読み取り専用で、2026-12-31 に終了する。新規の依頼はしない
- 各リポジトリの直近変更を `codex exec review` で読み取り専用確認する
- コードは自動マージしない
- 完了時に iPhone（ntfy）へ通知

使い方:
  python3 scripts/jules_nightly_bugcheck.py --dry-run
  python3 scripts/jules_nightly_bugcheck.py
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

PROJECTS_DIR = Path.home() / "Projects"
NOTIFY_SH = Path.home() / ".config" / "heian-notify" / "notify.sh"
CODEX_CANDIDATES = (
    Path.home() / ".local/bin/codex",
    Path("/opt/homebrew/bin/codex"),
    Path("/usr/local/bin/codex"),
)
JST = timezone(timedelta(hours=9))
REVIEW_TIMEOUT_SEC = 8 * 60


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

        log = subprocess.run(
            ["git", "-C", str(p), "log", f"--since={hours} hours ago", "--format=%H", "-n", "50"],
            capture_output=True,
            text=True,
        )
        shas = [ln.strip() for ln in log.stdout.splitlines() if ln.strip()]
        if not shas:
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
        subject = subprocess.run(
            ["git", "-C", str(p), "log", "-1", "--format=%h %s"],
            capture_output=True,
            text=True,
        ).stdout.strip()

        found.append({
            "dir": p.name,
            "path": str(p),
            "repo": repo,
            "branch": branch,
            "shas": shas,
            "commits": [subject] if subject else shas[:1],
        })
    return found


def notify_iphone(msg: str) -> None:
    if NOTIFY_SH.exists() and os.access(NOTIFY_SH, os.X_OK):
        subprocess.run([str(NOTIFY_SH), msg], check=False)


def find_codex_bin() -> str | None:
    for cand in CODEX_CANDIDATES:
        if cand.exists() and os.access(cand, os.X_OK):
            return str(cand)
    return None


def review_base(repo_path: str, shas: list[str]) -> list[str]:
    """24時間内の変更を見るための review 引数。親が無ければ最新コミット単体。"""
    oldest = shas[-1]
    parent = subprocess.run(
        ["git", "-C", repo_path, "rev-parse", f"{oldest}^"],
        capture_output=True,
        text=True,
    )
    if parent.returncode == 0 and parent.stdout.strip():
        return ["--base", parent.stdout.strip()]
    return ["--commit", shas[0]]


def extract_review(stdout: str) -> str:
    """Codex の出力から、最後のレビュー本文だけを取る。"""
    text = stdout.strip()
    if not text:
        return ""
    marker = "\ncodex\n"
    idx = text.rfind(marker)
    if idx >= 0:
        text = text[idx + len(marker):].strip()
    lines = [ln.rstrip() for ln in text.splitlines()]
    kept: list[str] = []
    for ln in lines:
        if ln.startswith("Review comment:"):
            continue
        kept.append(ln)
    return "\n".join(kept).strip()


def finding_headline(review: str) -> str:
    for ln in review.splitlines():
        s = ln.strip()
        if s:
            return s[:180]
    return "指摘なし"


def has_finding(review: str) -> bool:
    low = review.lower()
    if not review:
        return False
    clean_markers = (
        "no actionable",
        "no findings",
        "問題なし",
        "指摘なし",
        "without introducing an identifiable functional regression",
    )
    if any(marker in low or marker in review for marker in clean_markers):
        return False
    if re.search(r'"findings"\s*:\s*\[\s*\]', review):
        return False
    return True


def working_tree_dirty(repo_path: str) -> bool:
    res = subprocess.run(
        ["git", "-C", repo_path, "status", "--porcelain"],
        capture_output=True,
        text=True,
    )
    return bool(res.stdout.strip())


def review_commands(target: dict) -> list[list[str]]:
    """未コミットの変更が混ざらないよう、汚れているときはコミット単位で見る。"""
    if working_tree_dirty(target["path"]):
        return [["--commit", sha] for sha in target["shas"][:5]]
    return [review_base(target["path"], target["shas"])]


def run_review(codex: str, target: dict) -> tuple[bool, str]:
    reviews: list[str] = []
    for extra in review_commands(target):
        cmd = [codex, "exec", "review", *extra, "-c", 'sandbox_mode="read-only"']
        try:
            res = subprocess.run(
                cmd,
                cwd=target["path"],
                capture_output=True,
                text=True,
                timeout=REVIEW_TIMEOUT_SEC,
            )
        except subprocess.TimeoutExpired:
            return False, "確認が時間内に終わりませんでした"
        review = extract_review(res.stdout or "")
        if res.returncode != 0 or not review:
            detail = ((res.stderr or "") + "\n" + (res.stdout or "")).strip().replace("\n", " ")
            return False, detail[:180] or "確認結果を読めませんでした"
        reviews.append(review)
    return True, "\n".join(reviews)


def main() -> int:
    parser = argparse.ArgumentParser(description="今日変更があったアプリだけ、この Mac で夜間バグチェック")
    parser.add_argument("--dry-run", action="store_true", help="対象表示のみで確認しない")
    parser.add_argument("--hours", type=int, default=24, help="対象とする過去時間（デフォルト: 24）")
    parser.add_argument("--max-repos", type=int, default=5, help="1晩に確認する最大リポ数")
    args = parser.parse_args()

    targets = find_today_changed_repos(hours=args.hours)[: args.max_repos]
    now_str = datetime.now(JST).strftime("%Y-%m-%d %H:%M JST")
    print(f"[{now_str}] 過去{args.hours}時間に変更があった GitHub リポジトリ: {len(targets)} 件")

    if not targets:
        print("対象リポジトリなしのため終了します。")
        return 0

    for t in targets:
        print(f"  - {t['repo']} ({t['branch']}) : 直近コミット {len(t['shas'])} 件 ({t['commits'][0]})")

    if args.dry_run:
        print("\n[DRY-RUN] 実際の確認はスキップしました。")
        return 0

    codex = find_codex_bin()
    if not codex:
        print("エラー: `codex` が見つかりません。", file=sys.stderr)
        return 1

    checked = 0
    findings = 0
    failed: list[str] = []
    for t in targets:
        name = t["repo"].split("/")[-1]
        print(f"\n確認中: {name}")
        ok, review = run_review(codex, t)
        if not ok:
            failed.append(name)
            print(f"  NG: {review}")
            continue
        checked += 1
        if has_finding(review):
            findings += 1
            print(f"指摘: {finding_headline(review)}")
        else:
            print("指摘: なし")
        for ln in review.splitlines()[1:12]:
            if ln.strip():
                print(f"  {ln.strip()[:240]}")

    summary = f"夜間バグチェック: {checked}件確認"
    if findings:
        summary += f" / 指摘 {findings}件"
    if failed:
        summary += f" / {len(failed)}件失敗"
    print(f"\n{summary}")
    notify_iphone(summary)
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
