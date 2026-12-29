import unittest
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from importlib import import_module
from io import StringIO

freshness = import_module("check-news-rss-freshness")


class NewsFreshnessTests(unittest.TestCase):
    now = datetime(2026, 12, 6, 12, tzinfo=timezone.utc)

    def feed(self, *issues, story=None):
        items = [(day, "Digest") for day in issues]
        if story is not None:
            items.append((story, "Tools"))
        markup = "".join(
            f"<item><pubDate>{format_datetime(day)}</pubDate><category>{category}</category></item>"
            for day, category in items
        )
        return StringIO(f"<rss><channel>{markup}</channel></rss>")

    def test_uses_newest_issue(self):
        newest = self.now - timedelta(hours=12)
        feed = self.feed(self.now - timedelta(days=3), newest)
        self.assertEqual(freshness.check_freshness(feed, self.now), newest)

    def test_accepts_an_issue_just_inside_two_days(self):
        latest = self.now - timedelta(hours=47, minutes=59)
        self.assertEqual(freshness.check_freshness(self.feed(latest), self.now), latest)

    def test_rejects_stale_archive_even_with_recent_story(self):
        feed = self.feed(self.now - timedelta(hours=48), story=self.now)
        with self.assertRaisesRegex(ValueError, "48.0 hours old"):
            freshness.check_freshness(feed, self.now)

    def test_rejects_empty_and_future_issues(self):
        with self.assertRaisesRegex(ValueError, "no central digest"):
            freshness.check_freshness(self.feed(story=self.now), self.now)
        with self.assertRaisesRegex(ValueError, "future digest"):
            freshness.check_freshness(self.feed(self.now + timedelta(days=1)), self.now)


if __name__ == "__main__":
    unittest.main()
