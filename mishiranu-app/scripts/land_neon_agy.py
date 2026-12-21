#!/usr/bin/env python3
"""Run mishiranu-eki Wave2 station prose and readings lexicon via Antigravity CLI (agy) + Gemini 4 Neon.

Same pattern as omikuji-bunko's ruby_run_neon_agy.py:
- Uses `agy -p=<prompt> --model gemini-4-neon-high` (no browser automation).
- Resumable per pack (skips already-saved raw outputs unless --force).
- Stops cleanly if agy returns an error or hits quota limit.

Usage:
  python3 scripts/land_neon_agy.py wave2                   # Run remaining Wave2 packs (T6, T8..T13) + ingest
  python3 scripts/land_neon_agy.py wave2 --packs T6        # Run only T6 + ingest
  python3 scripts/land_neon_agy.py readings --from 1 --to 10
  python3 scripts/land_neon_agy.py readings --all
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LAND = ROOT / "docs" / "land-stock"
PASTE_NEON = LAND / "paste-neon"
WAVE2_RAW = LAND / ".gemini-web" / "raw"
READINGS_DIR = LAND / "readings"
READINGS_RAW = READINGS_DIR / "raw"

DEFAULT_WAVE2_PACKS = ["T6", "T8", "T9", "T10", "T11", "T12", "T13"]
DEFAULT_MODEL = "gemini-4-neon-high"


def call_agy(prompt: str, model: str, timeout: int) -> tuple[int, str, str]:
    proc = subprocess.run(
        ["agy", f"-p={prompt}", "--model", model],
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    return proc.returncode, proc.stdout, proc.stderr


def clean_wave2_output(raw: str) -> str:
    text = raw.strip()
    # Strip outer markdown code fences if the model wrapped the whole output.
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z0-9_-]*\n?", "", text)
        text = re.sub(r"\n?```$", "", text)
    return text.strip() + "\n"


def run_wave2(packs: list[str], model: str, timeout: int, force: bool, no_ingest: bool) -> None:
    WAVE2_RAW.mkdir(parents=True, exist_ok=True)
    for pack in packs:
        prompt_path = PASTE_NEON / f"{pack}.txt"
        if not prompt_path.exists():
            print(f"[{pack}] missing prompt: {prompt_path}", flush=True)
            sys.exit(1)

        raw_path = WAVE2_RAW / f"{pack}-neon.txt"
        if raw_path.exists() and raw_path.stat().st_size > 200 and not force:
            print(f"[{pack}] cached raw found: {raw_path.name} ({raw_path.stat().st_size} bytes)", flush=True)
        else:
            prompt = prompt_path.read_text(encoding="utf-8")
            print(f"[{pack}] calling agy --model {model} ...", flush=True)
            t0 = time.time()
            rc, out, err = call_agy(prompt, model=model, timeout=timeout)
            dt = time.time() - t0
            if rc != 0:
                print(f"[{pack}] FAILED rc={rc} ({dt:.1f}s)", flush=True)
                if err.strip():
                    print(err.strip()[:500], flush=True)
                if out.strip():
                    print(out.strip()[:500], flush=True)
                sys.exit(1)

            cleaned = clean_wave2_output(out)
            if "stationIntro" not in cleaned or "readings" not in cleaned:
                print(f"[{pack}] unexpected output ({dt:.1f}s), missing stationIntro/readings:", flush=True)
                print(cleaned[:400], flush=True)
                sys.exit(1)

            raw_path.write_text(cleaned, encoding="utf-8")
            print(f"[{pack}] saved {raw_path.name} ({len(cleaned)} chars, {dt:.1f}s)", flush=True)

        if not no_ingest:
            print(f"[{pack}] ingesting via land-wave2-ingest.py ...", flush=True)
            subprocess.check_call(
                [sys.executable, str(ROOT / "scripts" / "land-wave2-ingest.py"), pack, str(raw_path)],
                cwd=str(ROOT),
            )
            print(f"[{pack}] ingest OK", flush=True)


def extract_readings_prompt(md_path: Path) -> str:
    text = md_path.read_text(encoding="utf-8")
    m = re.search(r"```\n([\s\S]*?)\n```", text)
    if not m:
        raise ValueError(f"code block not found in {md_path}")
    return m.group(1).strip()


def run_readings(start: int, end: int, model: str, timeout: int, force: bool, no_merge: bool) -> None:
    READINGS_RAW.mkdir(parents=True, exist_ok=True)
    for num in range(start, end + 1):
        md_path = READINGS_DIR / f"PROMPT-Y{num}.md"
        if not md_path.exists():
            print(f"[Y{num}] missing prompt: {md_path} (stop)", flush=True)
            break

        raw_path = READINGS_RAW / f"Y{num}-agy.tsv"
        if raw_path.exists() and raw_path.stat().st_size > 20 and not force:
            print(f"[Y{num}] cached: {raw_path.name}", flush=True)
            continue

        prompt = extract_readings_prompt(md_path)
        print(f"[Y{num}] calling agy --model {model} ...", flush=True)
        t0 = time.time()
        rc, out, err = call_agy(prompt, model=model, timeout=timeout)
        dt = time.time() - t0
        if rc != 0:
            print(f"[Y{num}] FAILED rc={rc} ({dt:.1f}s)", flush=True)
            if err.strip():
                print(err.strip()[:500], flush=True)
            if out.strip():
                print(out.strip()[:500], flush=True)
            sys.exit(1)

        cleaned = re.sub(r"^```[a-zA-Z0-9_-]*\n?", "", out.strip())
        cleaned = re.sub(r"\n?```$", "", cleaned).strip() + "\n"
        lines = [ln for ln in cleaned.splitlines() if "\t" in ln or ":" in ln or "：" in ln]
        if not lines:
            print(f"[Y{num}] unexpected output ({dt:.1f}s): {cleaned[:300]}", flush=True)
            sys.exit(1)

        raw_path.write_text(cleaned, encoding="utf-8")
        print(f"[Y{num}] saved {raw_path.name} ({len(lines)} lines, {dt:.1f}s)", flush=True)

        if not no_merge:
            subprocess.check_call(
                ["node", str(ROOT / "scripts" / "land-readings-merge.mjs"), str(raw_path)],
                cwd=str(ROOT),
            )


def run_until_limit(
    wave2_packs: list[str],
    model: str,
    wave2_timeout: int,
    readings_timeout: int,
    force: bool,
    apply_changes: bool = False,
) -> None:
    if wave2_packs:
        print(f"=== Phase 1: Wave2 ({', '.join(wave2_packs)}) ===", flush=True)
        run_wave2(wave2_packs, model, wave2_timeout, force=force, no_ingest=not apply_changes)

    if apply_changes:
        print("=== Phase 2: Refresh missing readings prompts ===", flush=True)
        subprocess.check_call(
            ["node", str(ROOT / "scripts" / "land-readings-prepare.mjs")],
            cwd=str(ROOT),
        )
    else:
        print("=== Phase 2: Skip prompt refresh (raw-only mode; run --apply on foreground to ingest/prepare) ===", flush=True)

    print("=== Phase 3: Readings packs (Y1..end) until limit ===", flush=True)
    run_readings(1, 999, model, readings_timeout, force=force, no_merge=not apply_changes)
    print("=== All Wave2 & Readings packs completed! ===", flush=True)


def show_diff() -> None:
    """Step 2: Show pending background outputs and git diff status without mutating foreground files."""
    wave2_raws = sorted(WAVE2_RAW.glob("*-neon.txt")) if WAVE2_RAW.exists() else []
    reading_raws = sorted(READINGS_RAW.glob("*-agy.tsv")) if READINGS_RAW.exists() else []
    print(f"=== Background raw artifacts ===")
    print(f"Wave2 raw files   : {len(wave2_raws)} ({', '.join(p.name for p in wave2_raws) or 'none'})")
    print(f"Readings raw files: {len(reading_raws)} ({', '.join(p.name for p in reading_raws[:10])}{' ...' if len(reading_raws) > 10 else ''})")
    print("\n=== Git diff stat (foreground files) ===")
    proc = subprocess.run(
        ["git", "status", "--short", "docs/land-stock", "lib/mishiranu-area-depth.ts", "lib/mishiranu-speech-speakable.ts", "../mishiranu-ios/MishiranuEki/Core/SpeechSpeakable.swift"],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
    )
    print(proc.stdout.strip() or "(clean)")


def show_metrics(check: bool = False) -> None:
    """Step 3: Print objective numeric metrics for accepting background outputs."""
    lexicon_path = READINGS_DIR / "speech-lexicon.tsv"
    pending_path = READINGS_DIR / "pending-names.txt"

    lexicon_count = 0
    if lexicon_path.exists():
        lexicon_count = sum(1 for ln in lexicon_path.read_text(encoding="utf-8").splitlines() if "\t" in ln and not ln.startswith("#"))

    pending_count = 0
    if pending_path.exists():
        pending_count = sum(1 for ln in pending_path.read_text(encoding="utf-8").splitlines() if ln.strip() and not ln.startswith("#"))

    wave2_raws = sorted(WAVE2_RAW.glob("*-neon.txt")) if WAVE2_RAW.exists() else []
    wave2_valid = 0
    for p in wave2_raws:
        txt = p.read_text(encoding="utf-8", errors="ignore")
        if "stationIntro" in txt and "readings" in txt:
            wave2_valid += 1

    reading_raws = sorted(READINGS_RAW.glob("*-agy.tsv")) if READINGS_RAW.exists() else []
    reading_valid_lines = 0
    reading_bad_lines = 0
    for p in reading_raws:
        for ln in p.read_text(encoding="utf-8", errors="ignore").splitlines():
            s = ln.strip()
            if not s or s.startswith("#"):
                continue
            if "\t" in s or ":" in s or "：" in s:
                reading_valid_lines += 1
            else:
                reading_bad_lines += 1

    total_names = lexicon_count + pending_count
    coverage = (lexicon_count / total_names * 100.0) if total_names else 100.0

    print("=== Acceptance Metrics ===")
    print(f"speech-lexicon.tsv entries : {lexicon_count}")
    print(f"pending-names.txt remaining: {pending_count}")
    print(f"lexicon coverage           : {coverage:.1f}% ({lexicon_count}/{total_names})")
    print(f"wave2 raw valid            : {wave2_valid}/{len(wave2_raws)}")
    print(f"readings raw files         : {len(reading_raws)} (valid lines: {reading_valid_lines}, malformed: {reading_bad_lines})")

    if check:
        ok = (wave2_valid == len(wave2_raws)) and (reading_bad_lines == 0)
        if not ok:
            print("CHECK FAILED: malformed or incomplete raw outputs detected.", file=sys.stderr)
            sys.exit(1)
        print("CHECK PASSED")


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_w2 = sub.add_parser("wave2", help="Run Wave2 station packs via agy (raw-only by default; pass --apply to ingest)")
    p_w2.add_argument("--packs", nargs="+", default=DEFAULT_WAVE2_PACKS)
    p_w2.add_argument("--model", default=DEFAULT_MODEL)
    p_w2.add_argument("--timeout", type=int, default=600)
    p_w2.add_argument("--force", action="store_true")
    p_w2.add_argument("--apply", action="store_true", help="Ingest raw outputs into lib/ and docs/ (foreground only)")
    p_w2.add_argument("--no-ingest", action="store_true", help=argparse.SUPPRESS)

    p_rd = sub.add_parser("readings", help="Run readings packs Y<n> via agy (raw-only by default; pass --apply to merge)")
    p_rd.add_argument("--from", dest="start", type=int, default=1)
    p_rd.add_argument("--to", dest="end", type=int, default=64)
    p_rd.add_argument("--all", action="store_true")
    p_rd.add_argument("--model", default=DEFAULT_MODEL)
    p_rd.add_argument("--timeout", type=int, default=300)
    p_rd.add_argument("--force", action="store_true")
    p_rd.add_argument("--apply", action="store_true", help="Merge raw TSVs into TS/Swift lexicons (foreground only)")
    p_rd.add_argument("--no-merge", action="store_true", help=argparse.SUPPRESS)

    p_ul = sub.add_parser("until-limit", help="Run Wave2 then Readings continuously until quota/error (raw-only by default)")
    p_ul.add_argument("--packs", nargs="*", default=DEFAULT_WAVE2_PACKS)
    p_ul.add_argument("--model", default=DEFAULT_MODEL)
    p_ul.add_argument("--wave2-timeout", type=int, default=600)
    p_ul.add_argument("--readings-timeout", type=int, default=300)
    p_ul.add_argument("--force", action="store_true")
    p_ul.add_argument("--apply", action="store_true", help="Ingest/merge into lib/ and Swift (foreground only)")

    sub.add_parser("diff", help="Show pending background raw artifacts and foreground git status")

    p_mt = sub.add_parser("metrics", help="Show numeric acceptance metrics (lexicon coverage, pending count, raw validity)")
    p_mt.add_argument("--check", action="store_true", help="Exit non-zero if any raw artifact is incomplete/malformed")

    args = ap.parse_args()
    if args.cmd == "wave2":
        no_ingest = (not args.apply) or args.no_ingest
        run_wave2(args.packs, args.model, args.timeout, args.force, no_ingest)
    elif args.cmd == "readings":
        end = 999 if args.all else args.end
        no_merge = (not args.apply) or args.no_merge
        run_readings(args.start, end, args.model, args.timeout, args.force, no_merge)
    elif args.cmd == "until-limit":
        run_until_limit(args.packs, args.model, args.wave2_timeout, args.readings_timeout, args.force, apply_changes=args.apply)
    elif args.cmd == "diff":
        show_diff()
    elif args.cmd == "metrics":
        show_metrics(check=args.check)


if __name__ == "__main__":
    main()
