#!/usr/bin/env python3
"""Generate and upload WebP thumbnails for the published gallery."""
import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import unquote, urlsplit

from gallery_media import CROPS, R2_ORIGIN, gallery_sources, gallery_thumbnail_key, gallery_widths

ROOT = Path(__file__).resolve().parent.parent
CREDENTIAL_NAMES = ("R2_ACCOUNT_ID", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY")


def published_images():
    items = json.loads((ROOT / "data" / "gallery.json").read_text(encoding="utf-8"))["items"]
    return [(item["id"], sources) for item in items if (sources := gallery_sources(item))]


def read_original(client, bucket, sources, destination, client_error):
    for source in sources:
        if source.startswith(R2_ORIGIN + "/"):
            key = unquote(urlsplit(source).path.lstrip("/"))
            try:
                client.download_file(bucket, key, str(destination))
                return
            except client_error as error:
                if error.response["ResponseMetadata"]["HTTPStatusCode"] != 404:
                    raise
        elif source.startswith("https://"):
            result = subprocess.run([
                "curl", "--fail", "--silent", "--show-error", "--location",
                "--retry", "2", "--max-time", "40", "--output", str(destination), source,
            ])
            if result.returncode == 0:
                return
        else:
            local = (ROOT / source.lstrip("/")).resolve()
            if local.is_relative_to(ROOT / "images") and local.is_file():
                destination.write_bytes(local.read_bytes())
                return
    raise RuntimeError("No original source could be read")


def encode_thumbnail(original, width, target, crop=None):
    filters, quality = f"scale={width}:-2", "75"
    if crop:
        filters, quality = "crop={}:{}:{}:{}:exact=1,".format(*crop["crop"]) + filters + ":flags=lanczos", "82"
    subprocess.run([
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(original),
        "-vf", filters, "-frames:v", "1", "-c:v", "libwebp",
        "-quality", quality, "-compression_level", "6", str(target),
    ], check=True)


def upload_missing(client, bucket, planned, client_error):
    pages = client.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix="thumbs/")
    existing = {obj["Key"] for page in pages for obj in page.get("Contents", [])}
    uploaded = skipped = failed = 0
    with TemporaryDirectory(prefix="gallery-thumbs-") as directory:
        stage = Path(directory)
        original = stage / "original"
        derivative = stage / "thumbnail.webp"
        for item_id, sources, targets in planned:
            missing = [(width, key) for width, key in targets if key not in existing]
            skipped += len(targets) - len(missing)
            if not missing:
                continue
            try:
                read_original(client, bucket, sources, original, client_error)
            except (OSError, RuntimeError, client_error) as error:
                failed += len(missing)
                print(f"{item_id}: {error}", file=sys.stderr)
                continue
            for width, key in missing:
                try:
                    encode_thumbnail(original, width, derivative, CROPS.get(item_id.lower()))
                    with derivative.open("rb") as body:
                        client.put_object(
                            Bucket=bucket, Key=key, Body=body, IfNoneMatch="*",
                            ContentType="image/webp", CacheControl="public, max-age=31536000",
                        )
                    uploaded += 1
                except client_error as error:
                    if error.response["ResponseMetadata"]["HTTPStatusCode"] == 412:
                        skipped += 1
                    else:
                        failed += 1
                        print(f"{key}: {error}", file=sys.stderr)
                except (OSError, subprocess.CalledProcessError) as error:
                    failed += 1
                    print(f"{key}: {error}", file=sys.stderr)
    print(f"Uploaded {uploaded}, skipped {skipped} existing, failed {failed}.")
    return int(failed > 0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--dry-run", action="store_true", help="List planned keys locally, without credentials or network access")
    action.add_argument("--upload", action="store_true", help="Generate and upload only missing keys to the configured R2 bucket")
    args = parser.parse_args()

    planned = [(item_id, sources, [(width, gallery_thumbnail_key(item_id, width)) for width in gallery_widths(item_id)])
               for item_id, sources in published_images()]
    if args.dry_run:
        for _, _, targets in planned:
            for _, key in targets:
                print(key)
        print(f"{len(planned)} published images, {sum(len(targets) for _, _, targets in planned)} thumbnail keys.")
        return 0

    missing = [name for name in CREDENTIAL_NAMES if not os.environ.get(name)]
    if missing:
        parser.error("Missing environment variables: " + ", ".join(missing))
    import boto3
    from botocore.exceptions import ClientError

    client = boto3.client(
        "s3", region_name="auto",
        endpoint_url=f"https://{os.environ['R2_ACCOUNT_ID']}.r2.cloudflarestorage.com",
        aws_access_key_id=os.environ["R2_ACCESS_KEY_ID"],
        aws_secret_access_key=os.environ["R2_SECRET_ACCESS_KEY"],
    )
    return upload_missing(client, os.environ.get("R2_BUCKET_NAME", "axylusion-images"), planned, ClientError)


if __name__ == "__main__":
    sys.exit(main())
