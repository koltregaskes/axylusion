#!/usr/bin/env python3
"""Report, and on deploy hold back, any gallery image with no complete copy in our own storage.

Run plain, it names each one and exits 1. With --hold (the deploy), it hides
those images in this checkout, re-renders the gallery, warns, and exits 0, so
the rest of the site still publishes. A storage outage (no answer, 429, 5xx)
hides nothing. If most of the gallery would be hidden, it stops instead.

Every image in data/gallery.json needs a whole original and both thumbnails in
R2. The only exceptions are the IDs in data/gallery-media-gaps.json (images we
do not yet hold), and those must stay hidden. Flagging a new image as
unavailable does not exempt it. No credentials: this reads the public URLs a
visitor uses.
"""
import argparse
import json
import os
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from http.client import HTTPException, HTTPSConnection
from urllib.parse import urlsplit

from gallery_media import R2_GALLERY, R2_ORIGIN, gallery_thumbnail_key, gallery_widths

ROOT = Path(__file__).resolve().parent.parent
PYTHON = "python" if os.name == "nt" else "python3"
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
    for width in gallery_widths(item["id"]):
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


def definitely_missing(problems):
    """True when storage answered that the copy is absent or bad, not merely unreachable."""
    return any(marker in problem for problem in problems
               for marker in ("HTTP 404", "incomplete", "not in our storage", "not hidden"))


def fix_instructions(failures):
    originals, thumbs, gap_mismatches, transient = [], [], [], []
    for item_id, problems in failures.items():
        if any("original" in problem and definitely_missing([problem]) for problem in problems):
            originals.append(item_id)
        elif any("thumbnail" in problem and definitely_missing([problem]) for problem in problems):
            thumbs.append(item_id)
        elif any("known gap" in problem for problem in problems):
            gap_mismatches.append(item_id)
        else:
            transient.append(item_id)
    steps = []
    if originals:
        ids = " ".join(f"--id {item_id}" for item_id in originals)
        steps.append("Missing original: set R2_ACCOUNT_ID, R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY and "
                     "R2_BUCKET_NAME=axylusion-media (needs boto3 and ffmpeg), then run "
                     f"{PYTHON} scripts/upload-gallery-copies.py ZIPS_OR_FOLDERS {ids} --upload ; "
                     f"then {PYTHON} scripts/render-cinematic-site.py --page gallery ; "
                     f"then {PYTHON} scripts/render-cinematic-site.py --page home ; "
                     f"then {PYTHON} scripts/build-seo.py ; then commit and push.")
    if thumbs:
        steps.append(f"Missing thumbnail only: run {PYTHON} scripts/generate-gallery-thumbnails.py --upload, "
                     "then run the deploy workflow again.")
    if gap_mismatches:
        steps.append("Known-gap mismatch: align media_status in data/gallery.json with "
                     f"data/gallery-media-gaps.json ({', '.join(gap_mismatches)}), "
                     "then re-render and run build-seo.py.")
    if transient:
        steps.append(f"Storage unreachable or returned an unexpected error for {len(transient)} image(s); "
                     "nothing was hidden for them. Check R2 and rerun the check or deploy once storage responds.")
    return "\n".join(steps)


def hold(gallery_path, failures):
    """Hide the images that are definitely missing. Return their IDs."""
    payload = json.loads(gallery_path.read_text(encoding="utf-8"))
    images = [item for item in payload["items"]
              if item.get("type", "image") == "image" and item.get("media_status") != "unavailable"]
    held = [item for item in images
            if item["id"] in failures and definitely_missing(failures[item["id"]])]
    if len(held) * 2 > len(images):
        raise ValueError(f"{len(held)} of {len(images)} images look missing: storage is probably broken")
    for item in held:
        item["media_status"] = "unavailable"
        item["media_unavailable_reason"] = "no complete copy in our storage"
    if held:
        gallery_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return [item["id"] for item in held]


def render(held=()):
    pages = ["gallery", "home"]
    for page in ("blog", "about", "news"):
        path = ROOT / f"{page}.html"
        if held and path.is_file():
            text = path.read_text(encoding="utf-8", errors="ignore")
            if any(item_id in text for item_id in held):
                pages.append(page)
    commands = [["render-cinematic-site.py", "--page", page] for page in pages] + [["build-seo.py"]]
    for command in commands:
        subprocess.run([sys.executable, "-B", str(ROOT / "scripts" / command[0]), *command[1:]],
                       cwd=ROOT, check=True)


def report_held(failures, held):
    for item_id, problems in failures.items():
        state = "held back from this deploy" if item_id in held else "check it"
        print(f"::warning title=Gallery copy::{item_id} {state}: {'; '.join(problems)}")
    instructions = fix_instructions(failures)
    print(instructions)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as handle:
            lines = [f"- `{item_id}`{' (held back)' if item_id in held else ''}: {'; '.join(problems)}"
                     for item_id, problems in failures.items()]
            handle.write("### Gallery images without a complete copy\n\n" + "\n".join(lines)
                         + "\n\n" + instructions + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gallery", type=Path, default=ROOT / "data" / "gallery.json")
    parser.add_argument("--gaps", type=Path, default=ROOT / "data" / "gallery-media-gaps.json")
    parser.add_argument("--hold", action="store_true",
                        help="Deploy mode: hide what is missing in this checkout and carry on")
    args = parser.parse_args()
    items = json.loads(args.gallery.read_text(encoding="utf-8"))["items"]
    gaps = set(json.loads(args.gaps.read_text(encoding="utf-8"))["ids"])
    failures = check(items, gaps)
    for item_id, problems in failures.items():
        print(f"{item_id}: {'; '.join(problems)}", file=sys.stderr)
    if failures and args.hold:
        try:
            held = hold(args.gallery, failures)
        except ValueError as error:
            print(f"STOP: {error}.", file=sys.stderr)
            return 1
        if held and args.gallery.resolve() == (ROOT / "data" / "gallery.json").resolve():
            render(held)
        report_held(failures, set(held))
        return 0
    if failures:
        print(f"{len(failures)} gallery image(s) lack a complete copy in our storage.\n"
              + fix_instructions(failures), file=sys.stderr)
        return 1
    print(f"Gallery copies complete: {len(items) - len(gaps & {i['id'] for i in items})} images checked, "
          f"{len(gaps)} known gaps still hidden.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
