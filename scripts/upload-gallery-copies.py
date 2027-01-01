#!/usr/bin/env python3
"""Copy gallery images into R2 from Midjourney export ZIPs or folders.

Copies the known gaps (hidden images), plus any gallery image named with --id,
such as a new one the publish check reports as having no original.

Reads one image at a time (nothing is extracted to disk except the file being
converted, in TMPDIR), stores it as lossless WebP, adds both thumbnails, and
un-hides the item. Never overwrites or deletes an object, and stops adding at
--max-bytes so the bucket stays inside the free allowance. Dry run unless
--upload is given.
"""
import argparse
import importlib.util
import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory

from gallery_media import R2_GALLERY, gallery_thumbnail_key, gallery_widths

ROOT = Path(__file__).resolve().parent.parent
GALLERY = ROOT / "data" / "gallery.json"
GAPS = ROOT / "data" / "gallery-media-gaps.json"
PNG_END = b"\x00\x00\x00\x00IEND\xaeB`\x82"
THUMBNAIL_ALLOWANCE = 200_000  # both widths, rounded well up


def thumbnails_module():
    spec = importlib.util.spec_from_file_location("thumbs", Path(__file__).with_name("generate-gallery-thumbnails.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def find_sources(paths, wanted):
    """Map item ID to a reader for its first image (index 0, the one the gallery shows)."""
    found = {}

    def offer(name, reader):
        lower = name.lower()
        if not lower.endswith(".png"):
            return
        for item_id in wanted - found.keys():
            if lower.endswith(f"{item_id}_0.png") or lower.endswith(f"/{item_id}.png") or lower == f"{item_id}.png":
                found[item_id] = reader

    for path in paths:
        files = sorted(path.rglob("*")) if path.is_dir() else [path]
        for file in files:
            if file.suffix.lower() == ".zip":
                with zipfile.ZipFile(file) as archive:
                    for name in archive.namelist():
                        offer(name, lambda file=file, name=name: zipfile.ZipFile(file).read(name))
            else:
                offer(file.as_posix(), file.read_bytes)
    return found


def wanted_ids(by_id, gaps, named):
    unknown = sorted(set(named) - by_id.keys())
    if unknown:
        raise ValueError(f"not in the gallery: {', '.join(unknown)}")
    return {item_id for item_id in gaps if item_id in by_id} | set(named)


def pixels(path):
    return subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-pix_fmt", "rgba", "-f", "md5", "-"],
                          check=True, capture_output=True).stdout


def to_lossless_webp(data, directory):
    if not data.endswith(PNG_END):
        raise ValueError("source PNG is incomplete")
    source, target = Path(directory, "source.png"), Path(directory, "copy.webp")
    source.write_bytes(data)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(source), "-c:v", "libwebp",
                    "-lossless", "1", "-compression_level", "4", str(target)], check=True)
    if pixels(source) != pixels(target):
        raise ValueError("WebP pixels differ from the source")
    return target


def space_needed(objects, key, size, thumbnail_keys):
    """Bytes this image would still add to a bucket holding `objects` (key -> size)."""
    if key in objects and objects[key] != size:
        raise ValueError(f"{key} already exists with a different size")
    original = 0 if key in objects else size
    thumbnails = 0 if all(k in objects for k in thumbnail_keys) else THUMBNAIL_ALLOWANCE
    return original + thumbnails


def restore(item):
    item["r2_url"] = f"{R2_GALLERY}/{item['id']}.webp"
    item.pop("media_status", None)
    item.pop("media_unavailable_reason", None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sources", nargs="+", type=Path, help="Export ZIPs or folders containing them")
    parser.add_argument("--upload", action="store_true")
    parser.add_argument("--id", action="append", default=[], metavar="ID",
                        help="A gallery image with no original in storage; repeat for more")
    parser.add_argument("--max-bytes", type=int, default=9_990_000_000,
                        help="Ceiling for the whole bucket; other buckets on the account also use the allowance")
    args = parser.parse_args()

    payload = json.loads(GALLERY.read_text(encoding="utf-8"))
    gaps = json.loads(GAPS.read_text(encoding="utf-8"))
    by_id = {item["id"]: item for item in payload["items"]}
    try:
        wanted = wanted_ids(by_id, gaps["ids"], args.id)
    except ValueError as error:
        parser.error(str(error))
    found = find_sources(args.sources, wanted)
    print(f"{len(wanted)} images still needed; {len(found)} found in these sources.")
    absent = sorted(set(args.id) - found.keys())
    for item_id in absent:
        print(f"{item_id}: named with --id but not found in these sources", file=sys.stderr)
    if not args.upload:
        for item_id in sorted(found):
            print(item_id)
        return int(bool(absent))

    import boto3
    from botocore.exceptions import ClientError

    client = boto3.client(
        "s3", region_name="auto",
        endpoint_url=f"https://{os.environ['R2_ACCOUNT_ID']}.r2.cloudflarestorage.com",
        aws_access_key_id=os.environ["R2_ACCESS_KEY_ID"],
        aws_secret_access_key=os.environ["R2_SECRET_ACCESS_KEY"],
    )
    bucket = os.environ["R2_BUCKET_NAME"]
    objects = {obj["Key"]: obj["Size"] for page in client.get_paginator("list_objects_v2").paginate(Bucket=bucket)
               for obj in page.get("Contents", [])}
    used = sum(objects.values())
    thumbs = thumbnails_module()
    done, over, failed = [], [], []
    with TemporaryDirectory(prefix="gallery-copies-") as directory:
        for item_id in sorted(found):
            try:
                target = to_lossless_webp(found[item_id](), directory)
                size = target.stat().st_size
                key = f"gallery/{item_id}.webp"
                thumbnail_keys = [gallery_thumbnail_key(item_id, width) for width in gallery_widths(item_id)]
                needed = space_needed(objects, key, size, thumbnail_keys)
                if used + needed > args.max_bytes:
                    over.append((item_id, size))
                    continue
                if key not in objects:
                    with target.open("rb") as body:
                        client.put_object(Bucket=bucket, Key=key, Body=body, IfNoneMatch="*",
                                          ContentType="image/webp", CacheControl="public, max-age=31536000")
                used += needed  # counted before the thumbnails, so a failure can only over-count
                planned = [(item_id, (f"{R2_GALLERY}/{item_id}.webp",),
                            [(width, gallery_thumbnail_key(item_id, width)) for width in gallery_widths(item_id)])]
                if thumbs.upload_missing(client, bucket, planned, ClientError):
                    raise RuntimeError("thumbnail upload failed")
                restore(by_id[item_id])
                done.append(item_id)
            except (OSError, ValueError, RuntimeError, ClientError, subprocess.CalledProcessError) as error:
                failed.append(item_id)
                print(f"{item_id}: {error}", file=sys.stderr)

    if done:
        gaps["ids"] = [item_id for item_id in gaps["ids"] if item_id not in set(done)]
        GALLERY.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        GAPS.write_text(json.dumps(gaps, indent=2) + "\n", encoding="utf-8")
        print("Now run: python scripts/render-cinematic-site.py --page gallery ; python scripts/render-cinematic-site.py --page home ; python scripts/build-seo.py")
    for item_id, size in over:
        print(f"Not uploaded, would pass the ceiling: {item_id} ({size} bytes)")
    print(f"Copied {len(done)}, over ceiling {len(over)}, failed {len(failed)}.")
    return int(bool(over or failed or absent))


if __name__ == "__main__":
    sys.exit(main())
