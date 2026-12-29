"""Offline regressions for collection credits and honest image schema."""
import importlib.util
import json
import re
import unittest
from html.parser import HTMLParser

from gallery_media import read_gallery_markup

from provenance import (CREATOR, COPYRIGHT_NOTICE, PRODUCTION, PROMPT_NOT_LOGGED,
                        RIGHTS_NOTE, credit_text, provenance_fields)
from seo import ROOT, RenderedImages, enhance_html, rendered_image_objects

spec = importlib.util.spec_from_file_location("cinematic", ROOT / "scripts/render-cinematic-site.py")
renderer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(renderer)


class CreditParser(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.credits = []
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if "cn-provenance" in attrs.get("class", "").split():
            self.credits.append(attrs)


class ProvenanceTests(unittest.TestCase):
    def test_one_item_before_batch(self):
        item = {"id": "example", "model": "Midjourney v7", "created": "2025-12-13"}
        fields = provenance_fields(item)
        self.assertEqual(fields["creator"], CREATOR)
        self.assertEqual(credit_text({**item, **fields}),
                         "Kol Tregaskes / Midjourney v7 / 13 Dec 2025 / AI-generated")

    def test_missing_dates_and_tools_are_not_invented(self):
        self.assertIn("Date not recorded", credit_text({"source": "midjourney"}))
        with self.assertRaisesRegex(ValueError, "Missing tool/model evidence"):
            provenance_fields({"id": "no-tool"})

    def test_export_and_homepage_rebuild_keep_provenance(self):
        def load(name):
            spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            return module
        source = {"id": "example", "source": "midjourney", "model": "Midjourney v6",
                  "created": "2024-03-10", "cdn_url": "https://example.invalid/image.png"}
        exported = load("export-published-gallery").merge_item(source, {"media_status": "unavailable"}, [])
        self.assertEqual(exported["media_status"], "unavailable")
        self.assertEqual(exported["tool"], source["model"])
        rebuilt, missing = load("rebuild-homepage-gallery").rebuild_items([{"id": source["id"]}], {source["id"]: source})
        self.assertEqual(missing, [])
        self.assertEqual(rebuilt[0]["production"], PRODUCTION)
        self.assertEqual(rebuilt[0]["tool"], source["model"])

    def test_every_record_has_evidence_backed_provenance(self):
        gallery = json.loads((ROOT / "data/gallery.json").read_text(encoding="utf-8"))["items"]
        lookup = {item["id"]: item for item in gallery}
        home = json.loads((ROOT / "data/homepage-gallery.json").read_text(encoding="utf-8"))["items"]
        for item in gallery + home:
            with self.subTest(item=item["id"]):
                self.assertEqual(item["tool"], lookup[item["id"]].get("model") or lookup[item["id"]]["source"])
                self.assertEqual(item["creator"], CREATOR)
                self.assertEqual(item["production"], PRODUCTION)
                self.assertEqual(item["copyright_notice"], COPYRIGHT_NOTICE)
                self.assertEqual(item["rights_note"], RIGHTS_NOTE)

    def test_schema_matches_rendered_images_and_has_no_reuse_licence(self):
        for relative in ("gallery.html", "index.html"):
            text = (ROOT / relative).read_text(encoding="utf-8")
            objects = rendered_image_objects(text, relative)
            self.assertTrue(objects)
            self.assertEqual({obj["contentUrl"] for obj in objects}, RenderedImages(text).sources)
            for obj in objects:
                self.assertEqual(obj["@type"], "ImageObject")
                self.assertEqual(obj["creator"], {"@type": "Person", "name": CREATOR})
                self.assertIn("AI-generated", obj["creditText"])
                self.assertEqual(obj["copyrightNotice"], COPYRIGHT_NOTICE)
                self.assertNotIn("license", obj)
            # A data record alone must never create image schema.
            without_images = re.sub(r"<img\b[^>]*>", "", text)
            self.assertEqual(rendered_image_objects(without_images, relative), [])
            self.assertEqual(enhance_html(text, relative), text)
            if relative == "gallery.html":
                graph = json.loads(re.search(r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', text, re.S)[1])["@graph"]
                page = next(node for node in graph if node.get("@type") == "ImageGallery")
                self.assertEqual(len(page["hasPart"]), len(objects))

    def test_pictures_carry_no_words_and_details_keep_the_credit(self):
        item = json.loads((ROOT / "data/homepage-gallery.json").read_text(encoding="utf-8"))["items"][0]
        picture = renderer.frame(item, 0, art=True)
        self.assertEqual(re.sub(r"<[^>]+>", "", picture).strip(), "")
        self.assertIn('alt="' + renderer.escape(renderer.image_alt(item)) + '"', picture)
        details = renderer.facts_block(item, renderer.image_source(item), 1)
        self.assertRegex(details, r'^<div class="cn-facts" id="facts-[^"]+" hidden>')
        self.assertEqual(len(CreditParser(details).credits), 1)
        self.assertIn("about.html#image-rights", details)

    def test_viewer_formats_prompt_and_preserves_the_exact_copy(self):
        raw = "  Hero | by Kol Tregaskes | starship::10Minimalist::-0.5 accent\r\n next \"quote\"  "
        item = {"ref": "F0015", "name": raw.strip()[:8], "prompt": raw}
        details = renderer.facts_block(item, "images/work.webp")
        self.assertIn("<h2>Hero</h2>", details)
        self.assertIn("starship::10\nMinimalist::-0.5 accent", details)
        self.assertLess(details.index("Image rights"), details.index("Show prompt"))
        copy = re.search(r'data-copy-prompt="([^"]*)"', details)[1]
        from html import unescape
        self.assertEqual(json.loads(unescape(copy)), raw)

    def test_every_homepage_picture_opens_its_own_credit(self):
        text = (ROOT / "index.html").read_text(encoding="utf-8")
        wanted = re.findall(r'data-facts="([^"]+)"', text)
        self.assertEqual(len(wanted), 27)  # hero, rail of 8, wall of 18
        for name in wanted:
            block = re.search(rf'<div class="cn-facts" id="{name}" hidden>.*?</(?:details|p)></div>', text, re.S)[0]
            self.assertIn(CREATOR, block)
            self.assertIn("AI-generated", block)

    def test_rejected_archive_prompt_is_narrowly_suppressed(self):
        # F1410's archived "prompt" was a news headline. While the archive still
        # holds exactly that text, a refresh keeps "Prompt not logged"; a different
        # (recovered) archive prompt replaces it, and other records are untouched.
        import hashlib
        from unittest import mock
        spec = importlib.util.spec_from_file_location("exporter", ROOT / "scripts/export-published-gallery.py")
        exporter = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(exporter)
        f1410 = "c09520cf-fe59-4d86-9af0-ec7317f766f3"
        self.assertEqual(set(exporter.REJECTED_ARCHIVE_PROMPTS), {f1410})
        for digest in exporter.REJECTED_ARCHIVE_PROMPTS[f1410]:
            self.assertRegex(digest, r"^[0-9a-f]{64}$")
        bad = "'Example Headline' A Reddit user shares a personal story about how"
        rejects = {f1410: frozenset({hashlib.sha256(bad.encode("utf-8")).hexdigest()})}
        archive = {"id": f1410, "source": "midjourney", "model": "Midjourney v7", "name": bad, "prompt": bad}
        curated = {"id": f1410, "name": bad, "prompt": PROMPT_NOT_LOGGED}
        with mock.patch.object(exporter, "REJECTED_ARCHIVE_PROMPTS", rejects):
            # Known-bad value stays suppressed, with or without surrounding whitespace.
            self.assertEqual(exporter.merge_item(archive, curated, [])["prompt"], PROMPT_NOT_LOGGED)
            padded = {**archive, "prompt": "  " + bad + "\n"}
            self.assertEqual(exporter.merge_item(padded, {}, [])["prompt"], PROMPT_NOT_LOGGED)
            # A recovered, different archive prompt is restored.
            recovered = "cinematic portrait, rain-soaked neon street"
            self.assertEqual(exporter.merge_item({**archive, "prompt": recovered}, curated, [])["prompt"], recovered)
            # An empty archive prompt keeps the curated marker.
            self.assertEqual(exporter.merge_item({**archive, "prompt": ""}, curated, [])["prompt"], PROMPT_NOT_LOGGED)
            # The same text on another record is not suppressed; ordinary refresh is unchanged.
            other = {**archive, "id": "another-record"}
            self.assertEqual(exporter.merge_item(other, {"prompt": "old prompt"}, [])["prompt"], bad)
            self.assertEqual(exporter.merge_item({**other, "prompt": ""}, {"prompt": "old prompt"}, [])["prompt"], "old prompt")

    def test_not_logged_prompt_renders_honestly(self):
        gallery = json.loads((ROOT / "data/gallery.json").read_text(encoding="utf-8"))["items"]
        item = next(entry for entry in gallery if entry["ref"] == "F1410")
        self.assertEqual(item["prompt"], PROMPT_NOT_LOGGED)
        self.assertEqual(renderer.prompt_for(item), PROMPT_NOT_LOGGED)
        # The imported name repeats the headline, so it must not become alt text.
        self.assertEqual(renderer.image_alt(item), "AI-generated artwork")
        text = read_gallery_markup(ROOT / "gallery.html")
        card = re.search(r'<article[^>]*id="frame-f1410".*?</article>', text, re.S)[0]
        self.assertIn('data-search="prompt not logged ', card)
        self.assertIn(f'<p class="cn-facts__no-prompt">{PROMPT_NOT_LOGGED}</p>', card)
        self.assertNotIn("Saved My Life", text)

    def test_rights_statement_has_one_target(self):
        text = (ROOT / "about.html").read_text(encoding="utf-8")
        self.assertEqual(text.count('id="image-rights"'), 1)
        self.assertIn("Rights in AI-generated images are uncertain.", text)
        self.assertIn("Terms-of-Service", text)


if __name__ == "__main__":
    unittest.main()
