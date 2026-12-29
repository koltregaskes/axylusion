#!/usr/bin/env python3
"""News pages read like news. `--live URL` runs the same page check on a published page."""
import importlib.util
import json
import sys
from tempfile import TemporaryDirectory
import unittest
from datetime import date
from html.parser import HTMLParser
from pathlib import Path
from unittest import mock
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import news_pages
from news_rules import ADDRESS, NOT_ENGLISH, fault

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("build_news", ROOT / "scripts/build-news.py")
build_news = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build_news)


class Visible(HTMLParser):
    """Text and links a reader meets inside <main>."""
    def __init__(self, markup):
        super().__init__()
        self.inside, self.text, self.headlines, self.links, self.tag = 0, [], [], [], ""
        self.feed(markup)

    def handle_starttag(self, tag, attrs):
        self.inside += tag == "main"
        if self.inside and tag == "a":
            self.links.append(dict(attrs).get("href", ""))
        if tag not in ("br", "img", "input", "time", "span", "a"):
            self.tag = tag

    def handle_endtag(self, tag):
        self.inside -= tag == "main"

    def handle_data(self, data):
        if self.inside and data.strip():
            self.text.append(data.strip())
            if self.tag in ("h1", "h2", "h3", "li"):
                self.headlines.append(data.strip())


def page_faults(markup):
    page = Visible(markup)
    faults = [f"web address on screen: {t[:70]}" for t in page.text if ADDRESS.search(t)]
    faults += [f"headline not in English: {t[:50]}" for t in page.headlines if NOT_ENGLISH.search(t)]
    faults += [f"cut-off text: {t[-50:]}" for t in page.text if t.endswith(("…", "..."))]
    faults += [f"links to a raw text file: {h}" for h in page.links if h.endswith((".md", ".txt"))]
    return faults


class NewsTests(unittest.TestCase):
    def test_every_news_page_reads_cleanly(self):
        for path in [ROOT / "news.html", *(ROOT / "news").glob("*.html")]:
            self.assertEqual(page_faults(path.read_text(encoding="utf-8")), [], path.name)

    def test_every_card_passes_the_rules_and_has_sources(self):
        for file in (ROOT / "data/news").glob("*.json"):
            for story in json.loads(file.read_text(encoding="utf-8"))["stories"]:
                self.assertEqual(fault(story), "", story["headline"])
                self.assertTrue(story["links"])
                self.assertIn(story.get("verification"), news_pages.CHECK_NOTES)
                self.assertTrue(build_news.valid_context(" ".join(story["context"])))

    def test_empty_items_sales_and_dead_links_are_left_out(self):
        for text in ("https://dev.runway.com/cli", "Get started: https://dev.runway.com/cli",
                     "introducing the Krea Christmas sale. 75% less for Seedance today only"):
            self.assertTrue(build_news.not_news({"text": text}), text)
        with mock.patch.object(build_news, "get", side_effect=HTTPError("u", 404, "gone", {}, None)):
            with self.assertRaisesRegex(ValueError, "404"):
                build_news.read_source({"url": "https://example.com/gone", "title": "Gone"})

    def test_quiet_day_says_so(self):
        self.assertIn("No checked stories for this day.", news_pages.day_section({"date": "2026-12-22", "stories": []}, ""))

    def test_unquoted_claims_never_receive_a_verification_label(self):
        source = {"name": "Studio", "text": "The studio released a new video model for creators."}
        draft = {"headline": "Studio releases a new video model",
                 "summary": "The studio released a new video model for creators.",
                 "topic": "Video", "language": "English", "newsworthy": True,
                 "context": "The model is available from the studio today."}
        claim = {"claim": "A video model is available", "quote": "A quote absent from the source.", "supported": True}
        verdict = {"headline_claims": [claim], "summary_claims": [claim], "context_claims": [claim]}
        with mock.patch.object(build_news, "ask", side_effect=[item for _ in range(3) for item in (draft.copy(), verdict)]):
            story, reason = build_news.write_story([source])
        self.assertIsNone(story)
        self.assertIn("source evidence missing", reason)

    def test_unavailable_source_does_not_advance_the_checked_date(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            digests = root / "digests"
            digests.mkdir()
            (digests / "digest-2026-12-29.md").write_text(
                "## [Source](https://example.com/story)\n", encoding="utf-8")
            out = root / "out"
            with mock.patch.multiple(build_news, DIGESTS=digests, OUT=out), \
                 mock.patch.object(build_news, "read_source", side_effect=ValueError("source link returned 503")):
                with self.assertRaisesRegex(ValueError, "checked date did not advance"):
                    build_news.build("2026-12-29")
            edition = json.loads((out / "2026-12-29.json").read_text(encoding="utf-8"))
            self.assertFalse(edition["checked"])
            self.assertEqual(edition["stories"], [])

    def test_declared_quiet_day_updates_check_without_replacing_a_published_day(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            collector = root / "collector"
            collector.mkdir()
            published = root / "published"
            published.mkdir()
            for day in (28, 29):
                name = f"digest-2026-12-{day}.md"
                (collector / name).write_text(f"**2026-12-{day}** | 0 stories\n", encoding="utf-8")
            (published / "digest-2026-12-28.md").write_text(
                "## [Published](https://example.com/story)\n", encoding="utf-8")
            out = root / "out"
            with mock.patch.multiple(build_news, DIGESTS=published, OUT=out):
                build_news.record_quiet_days(collector, 2, date(2026, 12, 29))
            self.assertFalse((out / "2026-12-28.json").exists())
            edition = json.loads((out / "2026-12-29.json").read_text(encoding="utf-8"))
            self.assertTrue(edition["checked"])
            self.assertEqual(edition["stories"], [])

    def test_landing_page_uses_completed_check_and_latest_story(self):
        days = [
            {"date": "2026-12-29", "checked": False, "stories": []},
            {"date": "2026-12-28", "checked": True, "stories": []},
            {"date": "2026-12-27", "checked": True, "stories": [{
                "slug": "new-video-tool", "headline": "Studio releases a new video tool",
                "summary": "The studio released a new video tool for creators.",
                "topic": "Video", "source": "Studio", "published": "", "language": "English",
                "verification": "source-review", "context": ["The tool is available on the studio website."],
                "links": [{"url": "https://example.com/studio", "label": "Studio"}],
            }]},
        ]
        with mock.patch.object(news_pages, "load", return_value=days):
            pages = news_pages.outputs(ROOT, lambda path, title, desc, body: body)
        page = pages["news.html"]
        self.assertIn("Checked to Monday 28 December", page)
        self.assertIn("Studio releases a new video tool", page)
        self.assertNotIn("No checked stories for this day.", page)
        self.assertNotIn('data-digest-date="2026-12-29"', page)

    def test_rules_reject_bad_cards(self):
        good = {"headline": "Studio releases a new video model", "summary": "The studio released a video model for creators today."}
        self.assertEqual(fault(good), "")
        for change in ({"headline": "今年はありがとうございました皆さん"}, {"headline": "See https://x.com/a for more now"},
                       {"summary": "The studio released a video model and it..."},
                       {"summary": "The studio released a video model for"}):
            self.assertTrue(fault({**good, **change}), change)


if __name__ == "__main__":
    if "--live" in sys.argv:
        url = sys.argv[sys.argv.index("--live") + 1]
        with urlopen(Request(url, headers={"User-Agent": "Mozilla/5.0 AxyNewsCheck"}), timeout=20) as response:
            found = page_faults(response.read().decode("utf-8"))
        print(f"{len(found)} faults on {url}")
        print("\n".join(found[:8]))
        sys.exit(bool(found))
    unittest.main()
