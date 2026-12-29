"""Resolve published gallery media and the homepage's checked-in derivatives."""
import json
import re
from pathlib import Path
from urllib.parse import urlsplit

R2_ORIGIN = "https://pub-7bea5d72ad544bb685e1335d2e6bdd10.r2.dev"
R2_GALLERY = f"{R2_ORIGIN}/gallery"
R2_THUMBS = f"{R2_ORIGIN}/thumbs/"
GALLERY_WIDTHS = (400, 800)
GALLERY_SIZES = "(max-width: 640px) calc(100vw - 28px), (max-width: 1180px) 31vw, 23vw"
UUID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", re.I)
CROPS = json.loads((Path(__file__).resolve().parent.parent / "data" / "gallery-crops.json")
                   .read_text(encoding="utf-8"))["items"]


def webp_dimensions(data):
    """Read the canvas size from the first 30 bytes of a WebP."""
    if len(data) < 30 or data[:4] != b"RIFF" or data[8:12] != b"WEBP":
        raise ValueError("Not a WebP header")
    chunk = data[12:16]
    if chunk == b"VP8 " and data[23:26] == b"\x9d\x01\x2a":
        return tuple(int.from_bytes(data[at:at + 2], "little") & 0x3FFF for at in (26, 28))
    if chunk == b"VP8L" and data[20] == 0x2F:
        bits = int.from_bytes(data[21:25], "little")
        return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
    if chunk == b"VP8X":
        return tuple(int.from_bytes(data[at:at + 3], "little") + 1 for at in (24, 27))
    raise ValueError("Unsupported WebP header")


def gallery_widths(item_id):
    crop = CROPS.get(item_id.lower())
    return tuple(crop["widths"]) if crop else GALLERY_WIDTHS


def usable_media(value):
    if not isinstance(value, str) or not value.strip():
        return False
    try:
        parsed = urlsplit(value)
    except ValueError:
        return False
    return (parsed.scheme == "https" and bool(parsed.hostname)) or (
        not parsed.scheme and not parsed.netloc and value.startswith(("images/", "/images/"))
    )


def gallery_sources(item):
    if item.get("media_status") == "unavailable" or item.get("type", "image") != "image":
        return ()
    key = str(item.get("id", ""))
    r2 = item.get("r2_url")
    if not usable_media(r2) and UUID.fullmatch(key):
        r2 = f"{R2_GALLERY}/{key.lower()}.png"
    return tuple(dict.fromkeys(value for value in (r2, item.get("cdn_url"), item.get("src"))
                               if usable_media(value)))[:2]


def gallery_thumbnail_key(item_id, width):
    if not UUID.fullmatch(item_id) or width not in gallery_widths(item_id):
        raise ValueError(f"Invalid gallery thumbnail ID or width: {item_id}, {width}")
    # New name for a cropped thumbnail: the old object stays, so undo is a code change.
    # Uploads never replace an object, so a changed crop needs a higher "version" in the list.
    crop = CROPS.get(item_id.lower())
    version = f"-c{crop.get('version', 1)}" if crop else ""
    return f"thumbs/{item_id.lower()}{version}-{width}.webp"


def gallery_thumbnail(item_id):
    widths = gallery_widths(item_id)
    candidates = [f"{R2_ORIGIN}/{gallery_thumbnail_key(item_id, width)}" for width in widths]
    return {"src": candidates[0],
            "srcset": ", ".join(f"{url} {width}w" for url, width in zip(candidates, widths))}


def homepage_thumbnail(item, hero=False):
    key = item["id"]
    if not UUID.fullmatch(key):
        raise ValueError(f"Invalid homepage image ID: {key}")
    base = f"images/homepage/{key}"
    widths = (320, 640, 960, 1440) if hero else (320, 640)
    return {"src": f"{base}-640.webp",
            "srcset": ", ".join(f"{base}-{width}.webp {width}w" for width in widths)}


def read_gallery_markup(path):
    archive = path.parent / "data" / "gallery-archive.json"
    return path.read_text(encoding="utf-8") + "".join(json.loads(archive.read_text(encoding="utf-8")))


def check_gallery_markup(html):
    """Fail the artifact build if a gallery card was emitted without a media source."""
    from html.parser import HTMLParser

    class GalleryCards(HTMLParser):
        card = None
        has_image = False
        count = 0

        def handle_starttag(self, tag, attrs):
            attrs = dict(attrs)
            if tag == "article" and "cn-gallery-card" in attrs.get("class", "").split():
                self.card = attrs.get("id", "(missing id)")
                self.item_id = attrs.get("data-item-id", "")
                self.has_image = False
            if self.card is not None and tag == "img":
                expected = gallery_thumbnail(self.item_id)
                if (attrs.get("src") != expected["src"] or
                        attrs.get("srcset") != expected["srcset"]):
                    raise ValueError("Gallery image must use both thumbnail widths: " + self.card)
                self.has_image = True

        def handle_endtag(self, tag):
            if tag == "article" and self.card is not None:
                if not self.has_image:
                    raise ValueError("Gallery card has no usable image: " + self.card)
                self.count += 1
                self.card = None

    parser = GalleryCards()
    parser.feed(html)
    if parser.card is not None or parser.count == 0:
        raise ValueError("Gallery has no cards or an unclosed card")
    return parser.count
