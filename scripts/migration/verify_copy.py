#!/usr/bin/env python3
"""コピー元とコピー先を照合する（読み取りだけ）。

使い方: python3 verify_copy.py <元> <先> [--full]
通常は全ファイルの有無とサイズ、--full は中身も全部読んで比べる。
"""
import collections
import hashlib
import os
import sys
import unicodedata

SKIP = {".Spotlight-V100", ".fseventsd", ".Trashes", ".TemporaryItems", ".DocumentRevisions-V100"}


def norm(path):
    return unicodedata.normalize("NFD", path)


def scan(root):
    files, errors = {}, []
    for base, dirs, names in os.walk(root, onerror=lambda e: errors.append(str(e))):
        dirs[:] = [d for d in dirs if d not in SKIP]
        for name in names:
            if name == ".DS_Store":  # Finder の表示設定。中身ではない
                continue
            full = os.path.join(base, name)
            try:
                files[norm(os.path.relpath(full, root))] = (full, os.lstat(full).st_size)
            except OSError as e:
                errors.append(str(e))
    return files, errors


def digest(path):
    if os.path.islink(path):
        return os.readlink(path)
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(8 << 20):
            h.update(chunk)
    return h.hexdigest()


def main():
    args = [a for a in sys.argv[1:] if a != "--full"]
    full = "--full" in sys.argv
    if len(args) != 2:
        sys.exit(__doc__)
    src, errs = scan(args[0])
    dst, errs2 = scan(args[1])
    errs += errs2

    groups = collections.defaultdict(list)
    for key in src:
        groups[key.casefold()].append(key)
    clashes = [g for g in groups.values() if len(g) > 1]
    missing = [k for k in src if k not in dst]
    differ = [k for k in src if k in dst and src[k][1] != dst[k][1]]
    if full and not (errs or missing or differ):
        for i, key in enumerate(src, 1):
            print(f"\r中身を照合中 {i}/{len(src)}", end="", flush=True)
            if digest(src[key][0]) != digest(dst[key][0]):
                differ.append(key)
        print()

    total = sum(size for _, size in src.values())
    left = sum(src[k][1] for k in missing + differ)
    print(f"元: {len(src)}件 {total / 1e9:.1f}GB / 残り: {len(missing) + len(differ)}件 {left / 1e9:.1f}GB")
    for title, items in (("読めない", errs), ("先に無い", missing), ("内容が違う", differ)):
        for item in items[:10]:
            print(f"  {title}: {item}")
        if len(items) > 10:
            print(f"  {title}: ほか {len(items) - 10}件")
    for group in clashes:
        print("  大文字小文字だけ違う同名（片方が上書きされる。元の名前を変えてください）: " + " / ".join(group))
    if errs or missing or differ or clashes or not src:
        print("照合NG: 元のディスクはまだ消さないでください")
        sys.exit(1)
    print("照合OK" + ("（中身まで一致）" if full else "（件数とサイズが一致）"))


if __name__ == "__main__":
    main()
