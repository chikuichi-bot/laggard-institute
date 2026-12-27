#!/usr/bin/env python3
"""
夜間バグチェック（Claude）
- ~/Projects/ 配下から「過去24時間以内にコミットがあった GitHub リポジトリ」だけを自動抽出
- Jules は 2026-11-11 以降読み取り専用で、2026-12-31 に終了する。新規の依頼はしない
- 各リポジトリの直近変更を Antigravity の Claude（claude-sonnet-5-5-medium）で確認する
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
AGY_CANDIDATES = (
    Path.home() / ".local/bin/agy",
    Path("/opt/homebrew/bin/agy"),
)
CLAUDE_MODEL = "claude-sonnet-5-5-medium"
DIFF_LIMIT = 240_000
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
            ["git", "-C", str(p), "log", f"--since={hours} hours ago", "--format=%H"],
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

        stamp = subprocess.run(
            ["git", "-C", str(p), "log", "-1", "--format=%ct"],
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
            "head_time": int(stamp) if stamp.isdigit() else 0,
        })
    # 同じ GitHub リポジトリのフォルダが複数あっても、新しい側を1回だけ見る
    best: dict[str, dict] = {}
    order: list[str] = []
    for item in found:
        repo = item["repo"]
        prev = best.get(repo)
        if prev is None:
            best[repo] = item
            order.append(repo)
        elif item["head_time"] > prev["head_time"]:
            best[repo] = item
    return [best[repo] for repo in order]


def notify_iphone(msg: str) -> None:
    if NOTIFY_SH.exists() and os.access(NOTIFY_SH, os.X_OK):
        subprocess.run([str(NOTIFY_SH), msg], check=False)


def find_agy_bin() -> str | None:
    for cand in AGY_CANDIDATES:
        if cand.exists() and os.access(cand, os.X_OK):
            return str(cand)
    return None


def extract_review(stdout: str) -> str:
    """確認結果の本文を取る。"""
    return stdout.strip()


def collect_diff(target: dict) -> str:
    """24時間内のコミット差分。未コミットの変更は含めない。"""
    repo = target["path"]
    shas = target["shas"]
    oldest = shas[-1]
    parent = subprocess.run(
        ["git", "-C", repo, "rev-parse", f"{oldest}^"],
        capture_output=True,
        text=True,
    )
    if parent.returncode == 0 and parent.stdout.strip():
        cmd = ["git", "-C", repo, "diff", f"{parent.stdout.strip()}..HEAD"]
    else:
        # 最古が初回コミットなら、親が無い。空の木と比べて、範囲内の変更を全部見る
        cmd = ["git", "-C", repo, "diff", "4b825dc642cb6eb9a060e54bf8d69288fbee4904", "HEAD"]
    res = subprocess.run(cmd, capture_output=True, text=True)
    diff = res.stdout or ""
    if len(diff) > DIFF_LIMIT:
        diff = diff[:DIFF_LIMIT] + "\n\n[diff truncated]\n"
    return diff


def diff_was_truncated(diff: str) -> bool:
    return diff.endswith("[diff truncated]\n")


def finding_headline(review: str) -> str:
    lines = [ln.strip() for ln in review.splitlines() if ln.strip()]
    if not lines:
        return "指摘なし"
    first = re.sub(r"[。．.\s]+$", "", lines[0])
    if first in ("指摘なし", "問題なし"):
        for ln in lines[1:]:
            if re.match(r"\d+[\.\)]", ln) or ln.startswith("指摘"):
                return ln[:180]
    return lines[0][:180]


def has_finding(review: str) -> bool:
    if not review or not review.strip():
        return False
    first = next((ln.strip() for ln in review.splitlines() if ln.strip()), "")
    first_core = re.sub(r"[。．.\s]+$", "", first)
    numbered = bool(re.search(r"^\s*\d+[\.\)]\s+\S", review, flags=re.M))
    if first_core in ("指摘なし", "問題なし"):
        # 先頭が指摘なしでも、後から番号付きの指摘が続くなら見逃さない
        return numbered
    # 本文の途中に no findings と書いてあっても、先頭が指摘なら指摘として扱う
    low_first = first.lower()
    clean_markers = (
        "no actionable",
        "no findings",
        "without introducing an identifiable functional regression",
    )
    if any(marker in low_first for marker in clean_markers) and not numbered:
        return False
    if re.search(r'"findings"\s*:\s*\[\s*\]', review) and not numbered:
        return False
    return True


def run_review(agy: str, target: dict) -> tuple[bool, str]:
    diff = collect_diff(target)
    if not diff.strip():
        return True, "指摘なし"
    truncated_note = ""
    if diff_was_truncated(diff):
        truncated_note = "diff は途中で切れています。読めた範囲だけ指摘し、先頭にその旨を書いてください。\n"
    prompt = (
        "次の git diff だけを読んで、バグ・クラッシュ・境界条件の見落としだけを日本語で短く書いてください。"
        "問題がなければ先頭に「指摘なし」とだけ書いてください。"
        "ファイルは変更しないでください。大きな仕様変更やリファクタは提案しないでください。\n"
        f"{truncated_note}\n"
        f"リポジトリ: {target['repo']}\n"
        f"ブランチ: {target['branch']}\n\n"
        f"{diff}"
    )
    cmd = [
        agy,
        f"-p={prompt}",
        "--model", CLAUDE_MODEL,
        "--sandbox",
        "--mode", "plan",
        "--print-timeout", f"{REVIEW_TIMEOUT_SEC}s",
        "--output-format", "text",
    ]
    try:
        res = subprocess.run(
            cmd,
            cwd=target["path"],
            capture_output=True,
            text=True,
            timeout=REVIEW_TIMEOUT_SEC + 30,
        )
    except subprocess.TimeoutExpired:
        return False, "確認が時間内に終わりませんでした"
    review = extract_review(res.stdout or "")
    if res.returncode != 0 or not review:
        detail = ((res.stderr or "") + "\n" + (res.stdout or "")).strip().replace("\n", " ")
        return False, detail[:180] or "確認結果を読めませんでした"
    return True, review


def main() -> int:
    parser = argparse.ArgumentParser(description="今日変更があったアプリだけ、Claude で夜間バグチェック")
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

    agy = find_agy_bin()
    if not agy:
        print("エラー: `agy` が見つかりません。", file=sys.stderr)
        return 1

    checked = 0
    findings = 0
    failed: list[str] = []
    for t in targets:
        name = t["repo"].split("/")[-1]
        print(f"\n確認中: {name}")
        ok, review = run_review(agy, t)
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
        printed = 0
        seen_headline = False
        for ln in review.splitlines():
            s = ln.strip()
            if not s:
                continue
            if not seen_headline:
                seen_headline = True
                continue
            print(f"  {s[:240]}")
            printed += 1
            if printed >= 11:
                break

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
