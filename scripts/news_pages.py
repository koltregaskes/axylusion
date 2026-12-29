"""Render news.html, one page per day and one per story from data/news/*.json."""
import json
from datetime import date, datetime, timedelta, timezone
from html import escape
from pathlib import Path
from zoneinfo import ZoneInfo

from news_rules import TOPICS

RECENT_DAYS = 7
CHECK_NOTES = {
    "source-review": "Written and checked against the sources below.",
    "automatic-source-check": "Written automatically from the sources below. A separate model checked the claims against quotes from those sources.",
}


def load(root):
    days = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((root / "data" / "news").glob("*.json"), reverse=True)]
    if not days:
        raise ValueError("No built news: run scripts/build-news.py first")
    # A collected digest may exist before its checked edition does.
    collected = json.loads((root / "news-digests" / "index.json").read_text(encoding="utf-8"))["files"]
    known = {day["date"] for day in days}
    for name in collected[:RECENT_DAYS]:
        day = name.removeprefix("digest-").removesuffix("-digest.md").removesuffix(".md")
        if day not in known:
            days.append({"date": day, "stories": []})
            known.add(day)
    days.sort(key=lambda day: day["date"], reverse=True)
    for day in days:
        day["stories"] = [story for story in day["stories"] if story.get("verification") in CHECK_NOTES]
    return days


def day_name(value, year=False):
    day = date.fromisoformat(value)
    return f"{day:%A} {day.day} {day:%B}" + (f" {day.year}" if year else "")


def when(story):
    if not story["published"]:
        return ""
    moment = datetime.strptime(story["published"], "%Y-%m-%dT%H:%MZ").replace(tzinfo=timezone.utc)
    local = moment.astimezone(ZoneInfo("Europe/London"))
    return f'<time datetime="{story["published"]}">{local.day} {local:%b}, {local:%H:%M}</time>'


def language_note(story):
    if story["language"].lower() in ("english", ""):
        return ""
    return f'<span>Original in {escape(story["language"])}</span>'


def external(link):
    return (f'<a class="cn-story__source" href="{escape(link["url"])}" target="_blank" '
            f'rel="noopener noreferrer">{escape(link["label"])}</a>')


def card(day, story, up, lead=False):
    page = f'{up}news/{day}-{story["slug"]}.html'
    headline = (f'<a href="{page}">{escape(story["headline"])}</a>' if story.get("context")
                else f'<a href="{escape(story["links"][0]["url"])}">{escape(story["headline"])}</a>')
    more = (f'<a class="cn-story__more" href="{page}">Story details</a>' if story.get("context")
            else " ".join(external(link) for link in story["links"][1:]))
    words = " ".join([story["headline"], story["summary"], story["source"], story["topic"]]).lower()
    return f"""
        <li class="cn-story{" cn-story--lead" if lead else ""}" data-topic="{escape(story["topic"])}" data-search="{escape(words)}">
          <p class="cn-story__meta"><span class="cn-story__topic">{escape(story["topic"])}</span><span>{escape(story["source"])}</span>{when(story)}{language_note(story)}</p>
          <h3>{headline}</h3>
          <p>{escape(story["summary"])}</p>
          <p class="cn-story__links">{external(story["links"][0])}{more}</p>
        </li>"""


def day_section(day, up, heading=True):
    cards = "".join(card(day["date"], story, up, lead=i == 0) for i, story in enumerate(day["stories"]))
    title = f'<h2 class="cn-day__title"><a href="{up}news/{day["date"]}.html">{day_name(day["date"])}</a></h2>' if heading else ""
    words = " ".join(s["headline"] + " " + s["summary"] for s in day["stories"]).lower()
    if not cards:
        return f'<div class="cn-day" data-digest-date="{day["date"]}">{title}<p class="cn-day__quiet">No checked stories for this day.</p></div>'
    return (f'<div class="cn-day" data-digest-date="{day["date"]}" data-digest-search="{escape(words)}">'
            f'{title}<ul class="cn-stories">{cards}\n      </ul></div>')


def filters(topics):
    chips = "".join(
        f'<button type="button" class="cn-chip{" is-on" if t == "All" else ""}" data-news-topic="{escape(t)}" '
        f'aria-pressed="{str(t == "All").lower()}">{escape(t)}</button>' for t in ["All", *topics])
    ranges = "".join(
        f'<button type="button" class="{"is-on" if key == "all" else ""}" data-news-range="{key}" '
        f'aria-pressed="{str(key == "all").lower()}">{label}</button>'
        for key, label in (("day", "Latest day"), ("week", "Week"), ("all", "All")))
    return f"""
      <div class="cn-news-filters__chips" role="group" aria-label="Topics">{chips}</div>
      <details class="cn-newsfind"><summary>Search and dates</summary>
        <label class="cn-search" for="news-search"><span class="cn-search__icon" aria-hidden="true">Search</span><input id="news-search" type="search" aria-label="Search stories" placeholder="Search these stories" data-news-search></label>
        <div class="cn-news-filters__range" role="group" aria-label="Dates">{ranges}</div>
        <button class="cn-news-filters__clear cn-hidden" type="button" data-news-clear>Clear filters</button>
      </details>"""


def outputs(root, shell):
    """Every news page as {relative path: html}. `shell` wraps a body in the site frame."""
    days = load(root)
    recent = days[:RECENT_DAYS]
    older = "".join(f'<li><a href="news/{d["date"]}.html">{day_name(d["date"], True)}</a></li>' for d in days)
    head = lambda title, sub: (f'<header class="cn-newshead"><h1>{title}</h1><p>{sub}</p></header>')
    pages = {"news.html": shell(
        "news.html", "News | Axy Lusion", "Creative AI news in plain English: images, video, music and tools.",
        f"""<div class="cn-newsroom">
      {head("News", "What changed for people who make things with AI.")}
      {filters(TOPICS)}
      <section data-news-list>{"".join(day_section(d, "") for d in recent)}</section>
      <div class="cn-news-empty cn-hidden" data-news-empty><p>No stories match.</p><button type="button" class="cn-cta cn-cta--ghost cn-cta--sm" data-news-empty-reset>Clear filters</button></div>
      <nav class="cn-archive" aria-label="News by day"><h2>By day</h2><ul>{older}</ul></nav>
      </div>""")}
    for day in days:
        path = f'news/{day["date"]}.html'
        pages[path] = shell(
            path, f'News, {day_name(day["date"], True)} | Axy Lusion', f'Creative AI news for {day_name(day["date"], True)}.',
            f"""<div class="cn-newsroom">
      {head(day_name(day["date"]), '<a href="../news.html">All news</a>')}
      {day_section(day, "../", heading=False)}
      </div>""")
        for story in day["stories"]:
            if not story.get("context"):
                continue
            context = "".join(f"<p>{escape(fact)}</p>" for fact in story["context"])
            path = f'news/{day["date"]}-{story["slug"]}.html'
            links = "".join(f"<li>{external(link)}</li>" for link in story["links"])
            pages[path] = shell(
                path, f'{story["headline"]} | Axy Lusion', story["summary"],
                f"""<article class="cn-newsroom cn-article">
      <p class="cn-story__meta"><span class="cn-story__topic">{escape(story["topic"])}</span><span>{escape(story["source"])}</span>{when(story)}{language_note(story)}</p>
      <h1>{escape(story["headline"])}</h1>
      <p class="cn-article__summary">{escape(story["summary"])}</p>
      <h2>What to know</h2>
      {context}
      <h2>{"Sources" if len(story["links"]) > 1 else "Source"}</h2>
      <ul>{links}</ul>
      <p class="cn-article__note">{CHECK_NOTES[story["verification"]]}</p>
      <p><a href="{day["date"]}.html">More from {day_name(day["date"])}</a></p>
      </article>""")
    return pages
