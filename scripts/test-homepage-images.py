"""Regression checks for migrated homepage media and generated output."""
import importlib.util
import json
import unittest
from html.parser import HTMLParser
from pathlib import Path

from gallery_media import (check_gallery_markup, gallery_sources, gallery_thumbnail_key,
                           gallery_widths, homepage_thumbnail, read_gallery_markup)

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("renderer", ROOT / "scripts/render-cinematic-site.py")
renderer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(renderer)


class Images(HTMLParser):
    def __init__(self):
        super().__init__()
        self.sources = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "img" and attrs.get("class") == "cn-frame__img":
            self.sources.append(attrs["src"])


class HomepageMediaTests(unittest.TestCase):
    def test_migrated_url_precedes_legacy_src(self):
        item = {"cdn_url": "https://assets.example/image.png", "src": "old.png"}
        self.assertEqual(renderer.image_source(item), item["cdn_url"])
        self.assertIn(item["cdn_url"], renderer.frame_style(item))
        self.assertIn(item["cdn_url"], renderer.frame(item, 0))

    def test_unavailable_media_keeps_gradient(self):
        for source in ("", "https://cdn.midjourney.com/id/0_0.png", "javascript:alert(1)"):
            item = {"cdn_url": source}
            self.assertEqual(renderer.image_source(item), "")
            self.assertNotIn("<img", renderer.frame(item, 0))
            self.assertIn("gradient", renderer.frame_style(item))
        self.assertEqual(renderer.image_source({"cdn_url": "https://cdn.midjourney.com/id/0_0.png", "src": "images/local.png"}), "images/local.png")

    def test_all_curated_images_are_rendered_and_output_is_current(self):
        home = json.loads((ROOT / "data/homepage-gallery.json").read_text(encoding="utf-8"))["items"]
        rendered = renderer.clean_page(renderer.render_home(renderer.load_gallery_for_render(), home))
        parser = Images()
        parser.feed(rendered)
        self.assertEqual(len(home), 18)
        self.assertEqual(parser.sources, [homepage_thumbnail(item)["src"] for item in home])
        self.assertIn('style="--hero-fallback:radial-gradient(', rendered)
        self.assertNotRegex(rendered, r'<img[^>]*\.r2\.dev/gallery/')  # originals load only when asked for
        for index, item in enumerate(home):
            for part in homepage_thumbnail(item, hero=index < 8)["srcset"].split(","):
                name = part.split()[0]
                data = (ROOT / name).read_bytes()
                self.assertEqual(data[8:12], b"WEBP")
                self.assertLess(len(data), 300_000)
        self.assertEqual(len(set(parser.sources)), 18)
        self.assertEqual(rendered, (ROOT / "index.html").read_text(encoding="utf-8"))


    def test_every_gallery_card_uses_thumbnail_urls(self):
        gallery_path = ROOT / "gallery.html"
        gallery = read_gallery_markup(gallery_path)
        items = renderer.load_gallery_for_render()
        self.assertEqual(check_gallery_markup(gallery), sum(bool(gallery_sources(item)) for item in items))
        html, archive = renderer.render_gallery(items)
        self.assertEqual(gallery, renderer.clean_page(html) + "".join(archive))
        with self.assertRaisesRegex(ValueError, "both thumbnail widths"):
            check_gallery_markup(gallery.replace('class="cn-frame__img" src="https://pub-', 'class="cn-frame__img" src="https://other-', 1))

    def test_stored_thumbnail_geometry_is_emitted_for_desktop_rows(self):
        sizes = json.loads((ROOT / "data/gallery-thumbnail-dimensions.json").read_text(encoding="utf-8"))
        items = {item["id"]: item for item in renderer.load_gallery_for_render()}
        gallery = (ROOT / "gallery.html").read_text(encoding="utf-8")
        for ref, bound, portrait in (("F0021", 0.6, True), ("F0016", 1.7, False)):
            item = next(item for item in items.values() if item["ref"] == ref)
            key = gallery_thumbnail_key(item["id"], gallery_widths(item["id"])[0])
            width, height = sizes[key]
            ratio = width / height
            if portrait:
                self.assertLess(ratio, bound)
            else:
                self.assertGreater(ratio, bound)
            card = gallery.split(f'id="frame-{ref.lower()}"', 1)[1].split(">", 1)[0]
            self.assertIn(f'--gallery-item-ratio:{ratio:.6f}', card)

    def test_gallery_cards_require_media(self):
        with self.assertRaisesRegex(ValueError, "no usable image"):
            check_gallery_markup('<article class="cn-gallery-card" id="broken"></article>')
        self.assertEqual(gallery_sources({"cdn_url": "javascript:alert(1)"}), ())
        self.assertEqual(gallery_sources({"cdn_url": "https://example.com/image.png"}),
                         ("https://example.com/image.png",))


if __name__ == "__main__":
    unittest.main()
