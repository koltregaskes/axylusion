#!/usr/bin/env python3
"""Download public homepage originals and save WebP derivatives for GitHub Pages."""
import json
import re
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parent.parent
WIDTHS = (320, 640, 960, 1440)
OUTPUT = ROOT / "images" / "homepage"


def main():
    items = json.loads((ROOT / "data" / "homepage-gallery.json").read_text(encoding="utf-8"))["items"]
    OUTPUT.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=OUTPUT) as stage:
        stage = Path(stage)
        for index, item in enumerate(items):
            key = item["id"]
            if not re.fullmatch(r"[a-f0-9-]{36}", key):
                raise ValueError(f"Invalid homepage image ID: {key}")
            original = stage / "original"
            subprocess.run([
                "curl", "--fail", "--silent", "--show-error", "--location",
                "--retry", "2", "--max-time", "40", "--output", str(original), item["cdn_url"],
            ], check=True)
            for width in WIDTHS:
                target = stage / f"{key}-{width}.webp"
                if width > 640 and index >= 8:
                    continue
                subprocess.run([
                    "ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(original),
                    "-vf", f"scale={width}:-2", "-frames:v", "1", "-c:v", "libwebp",
                    "-quality", "74", "-compression_level", "6", str(target),
                ], check=True)
        for target in stage.glob("*.webp"):
            target.replace(OUTPUT / target.name)


if __name__ == "__main__":
    main()
