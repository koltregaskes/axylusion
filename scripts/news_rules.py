"""What a published news card must satisfy; used when building and again by the test."""
import re

# Kol's four Axy Lusion categories (approved 12 November). Each story has one.
TOPICS = ["Visuals", "Video", "Audio", "Workflows"]
# Kana, CJK, Hangul, Cyrillic, Arabic: a headline or summary with these is not in English.
NOT_ENGLISH = re.compile("[\u0400-\u04ff\u0600-\u06ff\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]")
ADDRESS = re.compile(r"https?:|www\.|\b[\w-]+\.(?:com|ai|io|dev|net|org)/", re.I)


def fault(story, source_text=None):
    """The first thing wrong with a card, or an empty string."""
    headline, summary = story["headline"], story["summary"]
    if story.get("topic", TOPICS[0]) not in TOPICS:
        return f"topic must be one of {', '.join(TOPICS)}"
    for name, value in (("headline", headline), ("summary", summary)):
        if ADDRESS.search(value):
            return f"{name} shows a web address"
        if NOT_ENGLISH.search(value):
            return f"{name} is not in English"
        if "…" in value or "..." in value:
            return f"{name} is cut off"
    if not 3 <= len(headline.split()) <= 14 or len(headline) > 95:
        return "headline must be 4 to 12 words"
    if not summary.endswith((".", "!", "?")) or not 30 <= len(summary) <= 320:
        return "summary must be one or two complete short sentences"
    if source_text is not None:
        have = set(re.findall(r"\d+(?:\.\d+)?", source_text.replace(",", "")))
        extra = set(re.findall(r"\d+(?:\.\d+)?", f"{headline} {summary}".replace(",", ""))) - have
        if extra:
            return f"numbers not in the source: {', '.join(sorted(extra))}"
    return ""
