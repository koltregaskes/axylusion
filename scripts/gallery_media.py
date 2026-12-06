"""Resolve published gallery media and the homepage's checked-in derivatives."""
import re
from urllib.parse import urlsplit

R2_GALLERY = "https://pub-7bea5d72ad544bb685e1335d2e6bdd10.r2.dev/gallery"
UUID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", re.I)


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


def homepage_thumbnail(item, hero=False):
    key = item["id"]
    if not UUID.fullmatch(key):
        raise ValueError(f"Invalid homepage image ID: {key}")
    base = f"images/homepage/{key}"
    widths = (320, 640, 960, 1440) if hero else (320, 640)
    return {"src": f"{base}-640.webp",
            "srcset": ", ".join(f"{base}-{width}.webp {width}w" for width in widths)}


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
                self.has_image = False
            if self.card is not None and tag == "img" and usable_media(attrs.get("src")):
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
