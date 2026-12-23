#!/usr/bin/env python3
"""stdin（tar の出力など）を 2GiB ずつの部品にして、保存先フォルダへ書き出す。

- ローカルの空きが少ないときは、部品を iCloud へ送り終えるまで待つ（brctl evict で手元から外す）。
- 部品ごとに SHA-256 とサイズを MANIFEST に書く。全体の SHA-256 も書く。
- 途中で止まったら、保存先の同名ファイルを消してからやり直す（再開はしない・安全側）。

使い方: tar -cf - ... | python3 stream_to_icloud.py <保存先フォルダ> <名前>
テスト用の環境変数: CHUNK_BYTES, MIN_FREE_BYTES
"""
from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import time
from pathlib import Path

CHUNK = int(os.environ.get("CHUNK_BYTES", str(2 * 2**30)))
MIN_FREE = int(os.environ.get("MIN_FREE_BYTES", str(6 * 2**30)))
PIECE = 8 * 2**20


def free_bytes() -> int:
    st = os.statvfs("/System/Volumes/Data")
    return st.f_bavail * st.f_frsize


def log(dest: Path, msg: str) -> None:
    line = time.strftime("%Y-%m-%d %H:%M:%S ") + msg
    print(line, flush=True)
    with (dest / "backup.log").open("a", encoding="utf-8") as f:
        f.write(line + "\n")


def evict(path: Path) -> None:
    subprocess.run(["brctl", "evict", str(path)], capture_output=True)


def wait_for_space(dest: Path, name: str, prev_parts: list[Path]) -> None:
    while free_bytes() < MIN_FREE:
        log(dest, f"[{name}] 空き {free_bytes()/2**30:.1f}GiB。送信済みの部品を手元から外して待ちます")
        for p in prev_parts:
            evict(p)
        time.sleep(60)


def write_manifest(dest: Path, name: str, parts: list[tuple[str, int, str]], total: int, overall: str, done: bool) -> None:
    tmp = dest / f"{name}.MANIFEST.tmp"
    with tmp.open("w", encoding="utf-8") as mf:
        mf.write(f"name={name}\n")
        mf.write(f"total_bytes={total}\n")
        mf.write(f"chunk_bytes={CHUNK}\n")
        mf.write(f"parts={len(parts)}\n")
        mf.write(f"overall_sha256={overall}\n")
        mf.write(f"updated={time.strftime('%Y-%m-%dT%H:%M:%S')}\n")
        mf.write("status=COMPLETE\n" if done else "status=IN_PROGRESS\n")
        for pname, size, digest in parts:
            mf.write(f"{pname}\t{size}\tsha256={digest}\n")
    os.replace(tmp, dest / f"{name}.MANIFEST.txt")


def main() -> int:
    if len(sys.argv) != 3:
        print("使い方: tar ... | stream_to_icloud.py <保存先> <名前>", file=sys.stderr)
        return 2
    dest = Path(sys.argv[1]).expanduser()
    name = sys.argv[2]
    dest.mkdir(parents=True, exist_ok=True)

    if (dest / f"{name}.MANIFEST.txt").exists() or any(dest.glob(f"{name}.part.*")):
        print(f"中止: {dest} に {name} の控えが既にあります。確認してから消してください。", file=sys.stderr)
        return 3

    log(dest, f"[{name}] 開始 部品={CHUNK/2**30:.0f}GiB 空き={free_bytes()/2**30:.1f}GiB")
    stdin = sys.stdin.buffer
    overall = hashlib.sha256()
    parts: list[tuple[str, int, str]] = []
    part_paths: list[Path] = []
    total = 0
    idx = 0

    while True:
        wait_for_space(dest, name, part_paths)
        part_name = f"{name}.part.{idx:03d}"
        part_path = dest / part_name
        digest = hashlib.sha256()
        size = 0
        with part_path.open("wb") as out:
            while size < CHUNK:
                piece = stdin.read(min(PIECE, CHUNK - size))
                if not piece:
                    break
                out.write(piece)
                digest.update(piece)
                overall.update(piece)
                size += len(piece)
            out.flush()
            os.fsync(out.fileno())
        if size == 0:
            part_path.unlink(missing_ok=True)
            break
        parts.append((part_name, size, digest.hexdigest()))
        part_paths.append(part_path)
        total += size
        idx += 1
        write_manifest(dest, name, parts, total, overall.hexdigest(), done=False)
        log(dest, f"[{name}] {part_name} {size/2**30:.2f}GiB 書き込み完了 合計={total/2**30:.2f}GiB")
        if size < CHUNK:
            break

    if total == 0:
        log(dest, f"[{name}] 中止: 入力が空でした")
        return 4

    write_manifest(dest, name, parts, total, overall.hexdigest(), done=True)
    restore = dest / "RESTORE.txt"
    if not restore.exists():
        restore.write_text(
            "移行前の控え（Cursor / Grok Build）\n\n"
            "1) 部品を順番に連結して、全体の SHA-256 が MANIFEST の overall_sha256 と一致するか確かめる\n"
            "   cat <name>.part.* | shasum -a 256\n"
            "2) 展開する（cursor は ~/Library/Application Support/ に、grok は ~/ に）\n"
            "   cat <name>.part.* | tar -C <展開先> -xpf -\n"
            "※ 展開先に同名のフォルダがあるときは、先に別名に退避してから展開する。\n",
            encoding="utf-8",
        )
    log(dest, f"[{name}] 完了 部品={idx} 合計={total} バイト overall_sha256={overall.hexdigest()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
