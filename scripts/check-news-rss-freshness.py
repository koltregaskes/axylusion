"""Check the newest centrally published digest in the same RSS readers receive."""
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from xml.etree import ElementTree

FEED_PATH = Path(__file__).resolve().parent.parent / "feed.xml"
MAX_AGE = timedelta(hours=36)


def check_freshness(feed, now):
    channel = ElementTree.parse(feed).getroot().find("channel")
    if channel is None:
        raise ValueError("Axy Lusion RSS is missing its channel.")
    issues = []
    for item in channel.findall("item"):
        if item.findtext("category") != "Digest":
            continue
        published = parsedate_to_datetime(item.findtext("pubDate") or "")
        if published.tzinfo is None or published > now:
            raise ValueError("Axy Lusion RSS has an invalid or future digest date.")
        issues.append(published)
    if not issues:
        raise ValueError("Axy Lusion RSS has no central digest items.")
    latest = max(issues)
    age = now - latest
    if age >= MAX_AGE:
        raise ValueError(
            f"The newest Axy Lusion digest is {age.total_seconds() / 3600:.1f} hours old "
            f"({latest.isoformat()}). Check the central Axy Lusion export and both Mac publisher jobs."
        )
    return latest


if __name__ == "__main__":
    try:
        latest = check_freshness(FEED_PATH, datetime.now(timezone.utc))
    except (OSError, ValueError, ElementTree.ParseError) as error:
        raise SystemExit(f"::error title=Axy Lusion news freshness::{error}") from None
    print(f"Newest Axy Lusion digest: {latest.isoformat()}")
