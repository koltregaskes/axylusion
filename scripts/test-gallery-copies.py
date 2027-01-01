#!/usr/bin/env python3
"""Offline regressions for the publish check and the copy tool."""
import importlib.util
import json
import unittest
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

SCRIPTS = Path(__file__).resolve().parent


def load(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), SCRIPTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


check = load("check-gallery-copies")
upload = load("upload-gallery-copies")
HELD = "11111111-1111-4111-8111-111111111111"
NEW = "22222222-2222-4222-8222-222222222222"


def storage(url, byte_range=None):
    if HELD not in url:
        return 404, {}, b""
    if byte_range:
        return 206, {}, check.PNG_END
    return 200, {"Content-Length": "10"}, b""


class PublishCheck(unittest.TestCase):
    def test_complete_copy_passes(self):
        self.assertEqual(check.check([{"id": HELD}], set(), storage), {})

    def test_missing_image_is_named(self):
        failures = check.check([{"id": HELD}, {"id": NEW}], set(), storage)
        self.assertEqual(list(failures), [NEW])
        self.assertEqual(len(failures[NEW]), 3)

    def test_flagging_a_new_image_does_not_exempt_it(self):
        self.assertIn(NEW, check.check([{"id": NEW, "media_status": "unavailable"}], set(), storage))

    def test_known_gap_must_stay_hidden(self):
        hidden = {"id": NEW, "media_status": "unavailable"}
        self.assertEqual(check.check([hidden], {NEW}, storage), {})
        self.assertIn(NEW, check.check([{"id": NEW}], {NEW}, storage))

    def test_truncated_original_is_caught(self):
        def truncated(url, byte_range=None):
            return (206, {}, b"x" * 12) if byte_range else storage(url)
        self.assertIn(HELD, check.check([{"id": HELD}], set(), truncated))

    def test_third_party_original_is_caught(self):
        item = {"id": HELD, "r2_url": f"https://cdn.midjourney.com/{HELD}/0_0.png"}
        self.assertIn(HELD, check.check([item], set(), storage))

    def test_listed_gaps_are_hidden_in_the_published_data(self):
        root = SCRIPTS.parent / "data"
        items = {i["id"]: i for i in json.loads((root / "gallery.json").read_text(encoding="utf-8"))["items"]}
        for item_id in json.loads((root / "gallery-media-gaps.json").read_text(encoding="utf-8"))["ids"]:
            self.assertEqual(items[item_id].get("media_status"), "unavailable", item_id)


class DeployHold(unittest.TestCase):
    def hold(self, ids, failures):
        with TemporaryDirectory() as directory:
            path = Path(directory, "gallery.json")
            path.write_text(json.dumps({"items": [{"id": i} for i in ids]}), encoding="utf-8")
            held = check.hold(path, failures)
            return held, json.loads(path.read_text(encoding="utf-8"))["items"]

    def test_new_image_without_original_is_held_and_the_rest_stay(self):
        failures = check.check([{"id": HELD}, {"id": NEW}], set(), storage)
        held, items = self.hold([HELD, "other", NEW], failures)
        self.assertEqual(held, [NEW])
        self.assertEqual([i.get("media_status") for i in items], [None, None, "unavailable"])

    def test_outage_hides_nothing(self):
        held, _ = self.hold([HELD, NEW], {NEW: ["original: HTTP 503"], HELD: ["original: HTTP 0"]})
        self.assertEqual(held, [])

    def test_mostly_missing_gallery_stops_the_deploy(self):
        with self.assertRaises(ValueError):
            self.hold([HELD, NEW], {HELD: ["original: HTTP 404"], NEW: ["original: HTTP 404"]})

    def test_instructions_name_the_image(self):
        text = check.fix_instructions({NEW: ["original: HTTP 404"]})
        self.assertIn(f"--id {NEW} --upload", text)
        self.assertIn("R2_BUCKET_NAME=axylusion-media", text)

    def test_instructions_do_not_advise_upload_on_storage_outage(self):
        text = check.fix_instructions({NEW: ["original: HTTP 503"], HELD: ["400px thumbnail: HTTP 0"]})
        self.assertNotIn("upload-gallery-copies.py", text)
        self.assertNotIn("generate-gallery-thumbnails.py", text)
        self.assertIn("unreachable", text.lower())

    def test_instructions_distinguish_gap_list_mismatches_from_missing_thumbnails(self):
        text = check.fix_instructions({
            NEW: ["listed as a known gap but not hidden"],
            HELD: ["hidden as unavailable but not a listed known gap"],
        })
        self.assertNotIn("generate-gallery-thumbnails.py", text)
        self.assertNotIn("upload-gallery-copies.py", text)
        self.assertIn("gallery-media-gaps.json", text)

    def test_instructions_cover_definite_thumbnail_only_and_mixed_outage(self):
        thumb_only = check.fix_instructions({NEW: ["400px thumbnail: HTTP 404"]})
        self.assertIn("generate-gallery-thumbnails.py --upload", thumb_only)
        self.assertNotIn("upload-gallery-copies.py", thumb_only)

        mixed = check.fix_instructions({NEW: ["original: HTTP 404"], HELD: ["original: HTTP 503"]})
        self.assertIn(f"--id {NEW} --upload", mixed)
        self.assertNotIn(f"--id {HELD}", mixed)
        self.assertIn("unreachable", mixed.lower())

    def test_render_refreshes_home_and_pages_embedding_held_ids(self):
        calls = []
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "about.html").write_text(f'<img src="{NEW}.png">', encoding="utf-8")
            (root / "blog.html").write_text('<img src="other.png">', encoding="utf-8")
            (root / "news.html").write_text(f'<div style="{HELD}.png"></div>', encoding="utf-8")
            with mock.patch.object(check, "ROOT", root), \
                 mock.patch.object(check.subprocess, "run", side_effect=lambda cmd, **kw: calls.append(cmd[2:])):
                check.render([NEW, HELD])
        rendered = [(Path(c[0]).name, *c[1:]) for c in calls]
        self.assertIn(("render-cinematic-site.py", "--page", "gallery"), rendered)
        self.assertIn(("render-cinematic-site.py", "--page", "home"), rendered)
        self.assertIn(("render-cinematic-site.py", "--page", "about"), rendered)
        self.assertIn(("render-cinematic-site.py", "--page", "news"), rendered)
        self.assertNotIn(("render-cinematic-site.py", "--page", "blog"), rendered)
        self.assertEqual(rendered[-1], ("build-seo.py",))

    def test_hold_with_custom_gallery_path_does_not_render_repo(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            custom = root / "custom-gallery.json"
            gaps = root / "gaps.json"
            custom.write_text(json.dumps({"items": [{"id": HELD}, {"id": "other"}, {"id": NEW}]}), encoding="utf-8")
            gaps.write_text(json.dumps({"ids": []}), encoding="utf-8")
            with mock.patch.object(check, "check", return_value={NEW: ["original: HTTP 404"]}), \
                 mock.patch.object(check, "render") as mock_render, \
                 mock.patch("sys.argv", ["check-gallery-copies.py", "--gallery", str(custom), "--gaps", str(gaps), "--hold"]):
                rc = check.main()
            self.assertEqual(rc, 0)
            mock_render.assert_not_called()
            saved = json.loads(custom.read_text(encoding="utf-8"))["items"]
            self.assertEqual(saved[2].get("media_status"), "unavailable")


class Crops(unittest.TestCase):
    def test_cropped_cards_use_new_names_and_their_real_widths(self):
        import gallery_media as media

        item_id, crop = next(iter(media.CROPS.items()))
        widths = tuple(crop["widths"])
        self.assertEqual(media.gallery_widths(item_id), widths)
        self.assertIn(f"/thumbs/{item_id}-c1-{widths[-1]}.webp {widths[-1]}w", media.gallery_thumbnail(item_id)["srcset"])
        plain = "0" * 8 + "-0000-0000-0000-" + "0" * 12
        self.assertEqual(media.gallery_thumbnail_key(plain, 800), f"thumbs/{plain}-800.webp")

    def test_crops_are_three_by_four_and_never_upscale(self):
        import gallery_media as media

        for item_id, crop in media.CROPS.items():
            width, height = crop["crop"][:2]
            self.assertEqual(width * 4, height * 3, item_id)
            self.assertLessEqual(max(crop["widths"]), width, item_id)


class CopyTool(unittest.TestCase):
    def test_finds_first_image_only(self):
        with TemporaryDirectory() as directory:
            path = Path(directory, "export.zip")
            with zipfile.ZipFile(path, "w") as archive:
                archive.writestr(f"prompt_{HELD}_0.png", b"first")
                archive.writestr(f"prompt_{NEW}_1.png", b"second")
            found = upload.find_sources([Path(directory)], {HELD, NEW})
            self.assertEqual(list(found), [HELD])
            self.assertEqual(found[HELD](), b"first")

    def test_named_image_missing_from_the_sources_fails(self):
        real = json.loads(upload.GALLERY.read_text(encoding="utf-8"))["items"][0]["id"]
        with TemporaryDirectory() as directory, mock.patch("sys.argv", ["upload", directory, "--id", real]):
            self.assertEqual(upload.main(), 1)

    def test_named_new_image_is_copied_as_well_as_the_gaps(self):
        by_id = {HELD: {}, NEW: {}}
        self.assertEqual(upload.wanted_ids(by_id, [HELD], []), {HELD})
        self.assertEqual(upload.wanted_ids(by_id, [HELD], [NEW]), {HELD, NEW})
        with self.assertRaises(ValueError):
            upload.wanted_ids(by_id, [], ["not-in-the-gallery"])

    def test_stored_original_still_counts_new_thumbnails(self):
        thumbnails = ["t400", "t800"]
        allowance = upload.THUMBNAIL_ALLOWANCE
        self.assertEqual(upload.space_needed({}, "k", 100, thumbnails), 100 + allowance)
        self.assertEqual(upload.space_needed({"k": 100}, "k", 100, thumbnails), allowance)
        self.assertEqual(upload.space_needed({"k": 100, "t400": 1, "t800": 1}, "k", 100, thumbnails), 0)
        with self.assertRaises(ValueError):
            upload.space_needed({"k": 99}, "k", 100, thumbnails)

    def test_refuses_truncated_source(self):
        with TemporaryDirectory() as directory, self.assertRaises(ValueError):
            upload.to_lossless_webp(b"\x89PNG truncated", directory)


if __name__ == "__main__":
    unittest.main()
