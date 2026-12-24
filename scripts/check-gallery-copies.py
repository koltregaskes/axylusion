#!/usr/bin/env python3
"""Stop a publish when a gallery image has no complete copy in our own storage.

Every image in data/gallery.json needs a whole original and both thumbnails in
R2. The only exceptions are the IDs in data/gallery-media-gaps.json (images we
do not yet hold), and those must stay hidden. Flagging a new image as
unavailable does not exempt it. No credentials: this reads the public URLs a
visitor uses.
"""
import argparse
import json
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from http.client import HTTPException, HTTPSConnection
from urllib.parse import urlsplit

from gallery_media import GALLERY_WIDTHS, R2_GALLERY, R2_ORIGIN, gallery_thumbnail_key

ROOT = Path(__file__).resolve().parent.parent
PNG_END = b"\x00\x00\x00\x00IEND\xaeB`\x82"
_local = threading.local()


def fetch(url, byte_range=None, attempts=5):
    """Return (status, headers, body). Status 0 means the request never got an answer."""
    parts = urlsplit(url)
    headers = {"User-Agent": "axylusion-publish-check"}
    if byte_range:
        headers["Range"] = f"bytes={byte_range}"
    status = 0
    for attempt in range(attempts):
        # One kept-alive connection per thread: thousands of fresh TLS handshakes are slow.
        connections = _local.__dict__.setdefault("connections", {})
        connection = connections.get(parts.netloc) or HTTPSConnection(parts.netloc, timeout=30)
        connections[parts.netloc] = connection
        try:
            connection.request("GET" if byte_range else "HEAD", parts.path, headers=headers)
            response = connection.getresponse()
            body = response.read()
            status = response.status
            if status != 429 and status < 500:
                return status, response.headers, body
        except (HTTPException, OSError):
            connections.pop(parts.netloc).close()
            status = 0
        if attempt + 1 < attempts:
            time.sleep(2 ** attempt)
    return status, {}, b""


def original_url(item):
    return item.get("r2_url") or f"{R2_GALLERY}/{str(item['id']).lower()}.png"


def original_problem(item, get=fetch):
    url = original_url(item)
    if not url.startswith(R2_ORIGIN + "/"):
        return f"original is not in our storage: {url}"
    if url.lower().endswith(".webp"):
        status, headers, body = get(url, "0-11")
        if status != 206:
            return f"original: HTTP {status}"
        total = int(headers.get("Content-Range", "/0").rsplit("/", 1)[1])
        if body[:4] != b"RIFF" or body[8:12] != b"WEBP" or int.from_bytes(body[4:8], "little") + 8 != total:
            return "original is incomplete or not a WebP"
    else:
        status, _, body = get(url, "-12")
        if status != 206:
            return f"original: HTTP {status}"
        if body != PNG_END:
            return "original is incomplete or not a PNG"
    return None


def item_problems(item, get=fetch):
    problems = [original_problem(item, get)]
    for width in GALLERY_WIDTHS:
        status, headers, _ = get(f"{R2_ORIGIN}/{gallery_thumbnail_key(item['id'], width)}")
        if status != 200 or not int(headers.get("Content-Length") or 0):
            problems.append(f"{width}px thumbnail: HTTP {status}")
    return [problem for problem in problems if problem]


def check(items, gaps, get=fetch, workers=6):
    """Return {item_id: [problem, ...]} for everything that should block a publish."""
    failures, wanted = {}, []
    for item in items:
        if item.get("type", "image") != "image":
            continue
        if item["id"] in gaps:
            if item.get("media_status") != "unavailable":
                failures[item["id"]] = ["listed as a known gap but not hidden"]
        elif item.get("media_status") == "unavailable":
            failures[item["id"]] = ["hidden as unavailable but not a listed known gap"]
        else:
            wanted.append(item)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for item, problems in zip(wanted, pool.map(lambda item: item_problems(item, get), wanted)):
            if problems:
                failures[item["id"]] = problems
    return failures


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gallery", type=Path, default=ROOT / "data" / "gallery.json")
    parser.add_argument("--gaps", type=Path, default=ROOT / "data" / "gallery-media-gaps.json")
    args = parser.parse_args()
    items = json.loads(args.gallery.read_text(encoding="utf-8"))["items"]
    gaps = set(json.loads(args.gaps.read_text(encoding="utf-8"))["ids"])
    failures = check(items, gaps)
    for item_id, problems in failures.items():
        print(f"{item_id}: {'; '.join(problems)}", file=sys.stderr)
    if failures:
        print(f"STOP: {len(failures)} gallery image(s) lack a complete copy in our storage. "
              "Missing original: python scripts/upload-gallery-copies.py ZIPS --id ID --upload. "
              "Missing thumbnail only: python scripts/generate-gallery-thumbnails.py --upload. "
              "Then publish again.", file=sys.stderr)
        return 1
    print(f"Gallery copies complete: {len(items) - len(gaps & {i['id'] for i in items})} images checked, "
          f"{len(gaps)} known gaps still hidden.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
