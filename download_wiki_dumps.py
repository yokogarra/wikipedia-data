#!/usr/bin/env python3
"""
Wikipedia dump downloader (fixed for 2025 naming):
- Downloads <lang>wiki/latest/<lang>wiki-latest-pages-articles.xml.bz2
- Fetches MD5 from <lang>wiki/latest/<lang>wiki-latest-md5sums.txt
  (fallback: md5sums.txt)
- MD5 index lists *dated* filenames like: zhwiki-YYYYMMDD-pages-articles.xml.bz2
  We parse that entry and use its MD5 to verify the 'latest' file.
- Optional WikiExtractor extraction.

Usage:
  pip install requests tqdm
  (optional) pip install wikiextractor
  python download_wiki_dumps.py --langs zh ja --out ./wiki_dumps --skip-existing
  python download_wiki_dumps.py --langs zh --out ./wiki_dumps --run-extractor --processes 8
"""
import argparse
import hashlib
from pathlib import Path
import re
import sys
from datetime import datetime
from urllib.parse import urljoin

import requests
from tqdm import tqdm
import subprocess

DUMPS_ROOT = "https://dumps.wikimedia.org"

def human_size(n):
    for unit in ["B", "KB", "MB", "GB", "TB"]:
        if n < 1024.0:
            return f"{n:3.1f}{unit}"
        n /= 1024.0
    return f"{n:.1f}PB"

def latest_dump_file(lang: str) -> str:
    return f"{lang}wiki-latest-pages-articles.xml.bz2"

def md5_index_candidates(lang: str):
    base = f"{DUMPS_ROOT}/{lang}wiki/latest/"
    # Primary (seen on mirrors now)
    yield urljoin(base, f"{lang}wiki-latest-md5sums.txt")
    # Historical fallback
    yield urljoin(base, "md5sums.txt")

def get_urls(lang: str):
    base = f"{DUMPS_ROOT}/{lang}wiki/latest/"
    return urljoin(base, latest_dump_file(lang)), list(md5_index_candidates(lang))

def http_get(url, dest: Path, resume=True, timeout=30):
    headers = {}
    mode = "wb"
    existing = dest.exists() and dest.stat().st_size or 0
    with requests.Session() as s:
        h = s.head(url, allow_redirects=True, timeout=timeout)
        h.raise_for_status()
        total = int(h.headers.get("Content-Length", 0))
        if resume and existing and existing < total:
            headers["Range"] = f"bytes={existing}-"
            mode = "ab"
        elif existing and total and existing == total:
            return dest
        r = s.get(url, stream=True, headers=headers, allow_redirects=True, timeout=timeout)
        r.raise_for_status()
        with open(dest, mode) as f, tqdm(
            total=(total - (existing if "Range" in headers else 0) if total else None),
            unit="B", unit_scale=True, unit_divisor=1024,
            desc=f"Downloading {dest.name}",
        ) as pbar:
            for chunk in r.iter_content(chunk_size=1024 * 1024):
                if chunk:
                    f.write(chunk)
                    pbar.update(len(chunk))
    return dest

def fetch_first_ok(urls):
    last_err = None
    for u in urls:
        try:
            r = requests.get(u, timeout=30)
            r.raise_for_status()
            return u, r.text
        except Exception as e:
            last_err = e
            continue
    if last_err:
        raise last_err
    raise RuntimeError("No URL to fetch")

def md5sum(path: Path, chunk=1024 * 1024):
    h = hashlib.md5()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(chunk), b""):
            h.update(b)
    return h.hexdigest()

DATE_PAT = re.compile(rf"([a-z]{{2,}}wiki)-(\d{{8}})-(pages-articles(?:-multistream)?(?:\d+)?\.xml(?:-p\d+p\d+)?\.bz2)$")

def pick_md5_and_date(lang: str, md5_index_text: str):
    """
    From the md5 index text, pick the MD5 and the snapshot date for the
    pages-articles dump (the big single file). Accepts both split parts and the
    single bundle; we prefer the *single* 'pages-articles.xml.bz2' if present,
    falling back to the split parts or multistream single if needed.
    """
    entries = []
    for token in md5_index_text.split():
        # md5 index is like: "<md5> <filename> <md5> <filename> ..."
        # So we need to scan pairs; simpler: we rebuild pairs in a pass below.
        pass

    # rebuild pairs
    parts = md5_index_text.strip().split()
    pairs = list(zip(parts[0::2], parts[1::2]))  # (md5, filename)

    candidates = []
    for md5, fname in pairs:
        # Only this language
        if not fname.startswith(f"{lang}wiki-"):
            continue
        m = DATE_PAT.match(fname)
        if not m:
            continue
        _prefix, yyyymmdd, tail = m.groups()
        # Prefer the monolithic 'pages-articles.xml.bz2'
        score = 0
        if tail == "pages-articles.xml.bz2":
            score = 3
        elif tail.startswith("pages-articles") and "multistream" not in tail and "xml-p" in tail:
            score = 2  # split parts
        elif tail == "pages-articles-multistream.xml.bz2":
            score = 1
        else:
            continue
        candidates.append((score, yyyymmdd, md5.lower(), fname))

    if not candidates:
        raise ValueError("No suitable MD5 entry found for pages-articles*.bz2")

    # pick best by score, then latest date
    candidates.sort(key=lambda x: (x[0], x[1]))
    best = candidates[-1]
    _score, yyyymmdd, md5val, fname = best
    return md5val, yyyymmdd, fname

def run_wikiextractor(xml_bz2: Path, out_dir: Path, processes: int = 4):
    exe = "wikiextractor"
    out_dir.mkdir(parents=True, exist_ok=True)
    cmd = [exe, "--processes", str(processes), "--json", "--bytes", "1000M", "--output", str(out_dir), str(xml_bz2)]
    print("Running:", " ".join(cmd), flush=True)
    try:
        subprocess.run(cmd, check=True)
    except FileNotFoundError:
        print("WikiExtractor not found. Skipping extraction.", file=sys.stderr)
    except subprocess.CalledProcessError as e:
        print(f"WikiExtractor failed with code {e.returncode}.", file=sys.stderr)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--langs", nargs="+", default=["zh", "ja"])
    ap.add_argument("--out", type=Path, default=Path("./wiki_dumps"))
    ap.add_argument("--no-resume", action="store_true")
    ap.add_argument("--run-extractor", action="store_true")
    ap.add_argument("--processes", type=int, default=4)
    ap.add_argument("--skip-existing", action="store_true")
    args = ap.parse_args()

    args.out.mkdir(parents=True, exist_ok=True)

    for lang in args.langs:
        dump_url, md5_urls = get_urls(lang)
        lang_root = args.out / lang
        lang_root.mkdir(parents=True, exist_ok=True)

        # fetch md5 index (trying candidates)
        print(f"[{lang}] Fetching MD5 index ...")
        md5_url_used, md5_text = fetch_first_ok(md5_urls)

        # pick MD5 & date from index
        expected_md5, dump_date, dated_fname = pick_md5_and_date(lang, md5_text)
        print(f"[{lang}] Snapshot date = {dump_date}  (from {md5_url_used})")
        dump_dir = lang_root / dump_date
        dump_dir.mkdir(parents=True, exist_ok=True)

        dump_path = dump_dir / latest_dump_file(lang)
        md5_path = dump_dir / (dump_path.name + ".md5index.txt")
        md5_path.write_text(md5_text, encoding="utf-8")

        if args.skip_existing and dump_path.exists():
            actual = md5sum(dump_path)
            if actual == expected_md5:
                print(f"[{lang}] Verified existing {dump_path.name}, skip.")
                # maintain latest pointer
                latest_link = lang_root / "latest"
                try:
                    if latest_link.is_symlink() or latest_link.exists():
                        latest_link.unlink()
                    latest_link.symlink_to(dump_dir.name)
                except Exception:
                    (lang_root / "LATEST.txt").write_text(dump_dir.name, encoding="utf-8")
                continue

        print(f"[{lang}] Downloading dump: {dump_url}")
        http_get(dump_url, dump_path, resume=(not args.no_resume))

        # verify
        print(f"[{lang}] Verifying MD5 for {dump_path.name} (== {dated_fname}) ...")
        actual = md5sum(dump_path)
        if actual != expected_md5:
            print(f"[{lang}] MD5 mismatch! expected {expected_md5} got {actual}", file=sys.stderr)
            sys.exit(2)
        print(f"[{lang}] OK: {dump_path.name} ({human_size(dump_path.stat().st_size)})")

        # maintain latest pointer
        latest_link = lang_root / "latest"
        try:
            if latest_link.is_symlink() or latest_link.exists():
                latest_link.unlink()
            latest_link.symlink_to(dump_dir.name)
        except Exception:
            (lang_root / "LATEST.txt").write_text(dump_dir.name, encoding="utf-8")

        if args.run_extractor:
            out_dir = lang_root / "extracted" / dump_date
            run_wikiextractor(dump_path, out_dir, processes=args.processes)

    print("All done.")

if __name__ == "__main__":
    main()
