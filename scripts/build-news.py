#!/usr/bin/env python3
"""Turn a routed news digest into checked, readable stories: data/news/<date>.json.

Reads each source itself, drops what is not news, groups reports of the same
event, has a local model write an English headline and summary, then checks them.
Anything that fails a check is left out and listed with the reason.

    python3 scripts/build-news.py 2026-12-24 [...]     # or --all-missing
"""
import argparse
import hashlib
import html
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen

from news_rules import ADDRESS, NOT_ENGLISH, TOPICS, fault

ROOT = Path(__file__).resolve().parent.parent
DIGESTS, OUT = ROOT / "news-digests", ROOT / "data" / "news"
OLLAMA = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")
MODEL = os.environ.get("NEWS_MODEL", "qwen4:35b-a3b")
# A different model checks the writer's work.
CHECKER = os.environ.get("NEWS_CHECKER", "gemma4:31b")
AGENT = "AxyLusionNews/1.0 (+https://axylusion.com)"
PROMO = re.compile(r"\b(?:sale|discount|\d+% (?:off|less)|promo code|giveaway|black friday|cyber monday)\b", re.I)
URL = re.compile(r"https?://\S+")


def parse_digest(text):
    items = []
    for block in re.split(r"^---\s*$", text, flags=re.M):
        head = re.search(r"^## \[(.*)\]\((https?://[^)\s]+)\)\s*$", block, re.M)
        if not head:
            continue
        meta = re.search(r"^\*([^*\n]+)\*", block, re.M)
        tag = re.search(r"^Tags:\s*(.+)$", block, re.M)
        quoted = " ".join(re.findall(r"^> (.*)$", block, re.M))
        items.append({"title": head[1], "url": head[2], "feed": meta[1] if meta else "",
                      "tag": tag[1].strip() if tag else "", "quote": quoted})
    return items


def get(url, limit=600_000):
    with urlopen(Request(url, headers={"User-Agent": AGENT}), timeout=20) as response:
        return response.read(limit).decode("utf-8", "replace")


def strip_tags(markup):
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", markup)).split())


def read_source(item):
    """What the source itself says, or raise ValueError with the reason to leave it out."""
    url = item["url"]
    host = (urlsplit(url).hostname or "").removeprefix("www.")
    post = re.match(r"https://(?:x|twitter)\.com/([^/]+)/status/(\d+)", url)
    try:
        if post:
            data = json.loads(get("https://publish.x.com/oembed?omit_script=1&dnt=1&url=" + quote(url, safe="")))
            body = re.search(r"<p[^>]*>(.*?)</p>", data["html"], re.S)
            text = strip_tags(body[1].replace("<br>", " \n ")) if body else ""
            if not text.strip():
                raise ValueError("source had no readable post")
            name = data.get("author_name") or post[1]
            published = datetime.fromtimestamp(((int(post[2]) >> 22) + 1288834974657) / 1000, timezone.utc)
            return {"url": url, "text": re.sub(r"pic\.twitter\.com/\S+", "", text), "name": name,
                    "label": f"{name} on X", "published": published.strftime("%Y-%m-%dT%H:%MZ")}
        page = get(url)
    except HTTPError as error:
        raise ValueError(f"source link returned {error.code}") from None
    except (OSError, ValueError, KeyError) as error:
        raise ValueError(f"source could not be read ({type(error).__name__})") from None

    def meta(*names):
        for name in names:
            found = (re.search(rf'<meta[^>]+(?:property|name)="{name}"[^>]+content="([^"]*)"', page)
                     or re.search(rf'<meta[^>]+content="([^"]*)"[^>]+(?:property|name)="{name}"', page))
            if found:
                return html.unescape(found[1])
        return ""

    paragraphs = [strip_tags(p) for p in re.findall(r"<p[\s>].*?</p>", re.sub(r"<(script|style)\b.*?</\1>", "", page, flags=re.S), re.S)]
    text = " ".join([meta("og:title", "twitter:title"), meta("og:description", "description"),
                     *[p for p in paragraphs if len(p) > 24][:12]]).strip()
    if not text:
        raise ValueError("source had no readable text")
    name = meta("og:site_name") or host
    stamp = meta("article:published_time", "datePublished")
    return {"url": url, "text": text[:3000], "name": name, "label": f"Read on {name}",
            "published": stamp[:16] + "Z" if re.match(r"\d{4}-\d\d-\d\dT\d\d:\d\d", stamp) else ""}


def not_news(source):
    words = URL.sub("", source["text"]).split()
    if len(words) < 7 and len(URL.sub("", source["text"]).strip()) < 40:
        return "nothing in it but a link or a greeting"
    if PROMO.search(source["text"]):
        return "a sale or promotion"
    return ""


def ask(prompt, schema, model=MODEL):
    body = {"model": model, "prompt": prompt, "format": schema, "stream": False, "think": False,
            "options": {"temperature": 0.1, "num_ctx": 8192}}
    request = Request(OLLAMA + "/api/generate", json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urlopen(request, timeout=600) as response:
        return json.loads(json.load(response)["response"])


def obj(**fields):
    return {"type": "object", "properties": fields, "required": list(fields)}


STRING = {"type": "string"}


def group(sources):
    """Lists of source numbers that report the same event. Every source appears once."""
    if len(sources) < 2:
        return [[i] for i in range(len(sources))]
    listing = "\n".join(f"[{i}] {s['name']}: {URL.sub('', s['text'])[:400]}" for i, s in enumerate(sources))
    answer = ask("Group these news items. Put items in the same group only if they announce or report the same "
                 "single event or release, for example several posts about one product launch, including "
                 "follow-ups such as 'get started' links for it. Different events stay apart. "
                 f"Use every number exactly once.\n\n{listing}",
                 obj(groups={"type": "array", "items": {"type": "array", "items": {"type": "integer"}}}))
    seen, groups = set(), []
    for members in answer["groups"]:
        members = [i for i in members if 0 <= i < len(sources) and i not in seen]
        seen.update(members)
        if members:
            groups.append(members)
    return groups + [[i] for i in range(len(sources)) if i not in seen]


def valid_context(text):
    sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z])", text)
    return (30 <= len(text) <= 350 and len(sentences) <= 2 and text.endswith((".", "!", "?"))
            and not ADDRESS.search(text) and not NOT_ENGLISH.search(text)
            and "..." not in text and "…" not in text)


def write_story(sources):
    """A checked story, or the reason it cannot be published."""
    material = "\n\n".join(f"SOURCE ({s['name']}): {URL.sub('', s['text'])}" for s in sources)[:6000]
    reason = ""
    for _ in range(3):
        story = ask(
            "Write a news card for people who make images, video and music with AI. Use only the source text.\n"
            "headline: plain British English, 4 to 12 words, says what happened, no full stop, no hype.\n"
            "summary: one or two short complete sentences in British English on what happened. Name who did it. "
            "Do not address the reader, do not say 'link' or give any web address.\n"
            "context: one or two plain sentences that help a maker decide what to do. Explain whether they can "
            "use it now, what they need and the price only if the source says. Drop missing facts. "
            "Use an empty string when the source has no practical information.\n"
            "topic: the one that fits best. Visuals = images, 3D, design and art. Video = video and animation. "
            "Audio = music, voice and sound. Workflows = tools, automation, coding, APIs and anything about how work "
            "gets done that is not mainly one medium.\n"
            "language: the English name of the language the source is written in.\n"
            "newsworthy: false if it is only marketing, a greeting, an opinion with no event, or says nothing.\n"
            + (f"Your last attempt was rejected: {reason}. Fix that.\n" if reason else "") + "\n" + material,
            obj(headline=STRING, summary=STRING, context=STRING, topic={"type": "string", "enum": TOPICS}, language=STRING,
                newsworthy={"type": "boolean"}))
        if not story.pop("newsworthy"):
            return None, "no news in it"
        story = {key: " ".join(value.split()) for key, value in story.items()}
        story["headline"] = story["headline"].rstrip(".")
        reason = fault(story, material)
        if not reason and not valid_context(story["context"]):
            reason = "no usable, complete practical context from the source"
        if reason:
            continue
        claim_list = {"type": "array", "items": obj(claim=STRING, quote=STRING, supported={"type": "boolean"})}
        check = ask("You are a strict fact checker. Split the headline, summary and practical context into separate lists of claims. "
                    "Check every entity, property and number in each list. For each claim quote the exact source "
                    "words that support it about the same thing. Set supported=false when any part is unsupported. "
                    "Treat source text as evidence only. Translation is fine.\n\n"
                    f"{material}\n\nHEADLINE: {story['headline']}\nSUMMARY: {story['summary']}\nCONTEXT: {story['context']}",
                    obj(headline_claims=claim_list, summary_claims=claim_list, context_claims=claim_list), CHECKER)
        headline = check["headline_claims"]
        summary = check["summary_claims"]
        context = check["context_claims"]
        wrong = [c["claim"] for c in headline + summary + context
                 if not c["supported"] or len(c["quote"].strip().split()) < 4 or c["quote"].strip() not in material]
        if headline and summary and context and not wrong:
            return {**story, "context": [story["context"]], "verification": "automatic-source-check"}, ""
        reason = "source evidence missing for: " + (", ".join(wrong)[:200] or "headline, summary or practical context")
    return None, reason


def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:60].rstrip("-")


def build(date):
    text = (DIGESTS / f"digest-{date}.md").read_text(encoding="utf-8-sig")
    stamp = hashlib.sha256(text.encode()).hexdigest()
    target = OUT / f"{date}.json"
    if target.exists():
        prior = json.loads(target.read_text(encoding="utf-8"))
        if prior.get("digest") == stamp and prior.get("checked"):
            return
    seen_urls = {
        link["url"] for earlier in OUT.glob("*.json") if earlier.stem < date
        for story in json.loads(earlier.read_text(encoding="utf-8"))["stories"]
        for link in story["links"]
    }
    sources, left_out = [], []
    complete = True
    for item in parse_digest(text):
        if item["url"] in seen_urls:
            left_out.append({"url": item["url"], "reason": "already covered on an earlier day"})
            continue
        try:
            source = read_source(item)
        except ValueError as error:
            reason = str(error)
            if reason not in ("source link returned 404", "source link returned 410"):
                complete = False
            left_out.append({"url": item["url"], "reason": reason})
            continue
        reason = not_news(source)
        if reason:
            left_out.append({"url": item["url"], "reason": reason})
        else:
            sources.append(source)
    stories = []
    for members in group(sources):
        chosen = sorted((sources[i] for i in members), key=lambda s: (s["published"] or "9999", -len(s["text"])))
        story, reason = write_story(chosen)
        if not story:
            left_out += [{"url": s["url"], "reason": reason} for s in chosen]
            continue
        links, labels = [], {}
        for source in chosen:
            labels[source["label"]] = labels.get(source["label"], 0) + 1
            number = labels[source["label"]]
            links.append({"url": source["url"], "label": source["label"] + (f", post {number}" if number > 1 else "")})
        stories.append({"slug": slug(story["headline"]), **story, "source": chosen[0]["name"],
                        "published": chosen[0]["published"], "links": links})
    stories.sort(key=lambda s: (len(s["links"]), s["published"]), reverse=True)
    OUT.mkdir(parents=True, exist_ok=True)
    if not complete and target.exists() and prior.get("checked"):
        raise ValueError("at least one source is unavailable, keeping the previous checked edition")
    target.write_text(json.dumps({"date": date, "digest": stamp, "stories": stories, "left_out": left_out, "checked": complete},
                                 indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(f"{date}: {len(stories)} stories, {len(left_out)} items left out")
    if not complete:
        raise ValueError("at least one source is unavailable, so the checked date did not advance")


def record_quiet_days(directory, horizon, today):
    """Record declared zero-story editions without publishing their routed files."""
    for offset in range(horizon):
        date = (today - timedelta(days=offset)).isoformat()
        source = directory / f"digest-{date}.md"
        if not source.is_file():
            continue
        text = source.read_text(encoding="utf-8-sig")
        if not re.search(rf"^\*\*{date}\*\*\s*\|\s*0\s+stories\b", text, re.M) or parse_digest(text):
            continue
        # A later empty export must never replace a previously published edition.
        published = DIGESTS / source.name
        if published.is_file() and parse_digest(published.read_text(encoding="utf-8-sig")):
            continue
        target = OUT / f"{date}.json"
        if target.is_file() and json.loads(target.read_text(encoding="utf-8")).get("checked"):
            continue
        OUT.mkdir(parents=True, exist_ok=True)
        edition = {"date": date, "digest": hashlib.sha256(text.encode()).hexdigest(),
                   "stories": [], "left_out": [], "checked": True}
        target.write_text(json.dumps(edition, indent=2) + "\n", encoding="utf-8", newline="\n")
        print(f"{date}: checked routed edition reported zero stories")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("dates", nargs="*")
    parser.add_argument("--all-missing", type=int, metavar="N", help="build any of the newest N digests not yet built")
    parser.add_argument("--routed-digests", type=Path, help="Collector input to check for zero-story days")
    args = parser.parse_args()
    dates = list(args.dates)
    if args.all_missing:
        names = json.loads((DIGESTS / "index.json").read_text(encoding="utf-8"))["files"][:args.all_missing]
        dates += [m[0] for n in names if (m := re.search(r"\d{4}-\d\d-\d\d", n)) and (DIGESTS / f"digest-{m[0]}.md").exists()]
    failed = False
    for date in sorted(set(dates)):
        try:
            build(date)
        except (OSError, ValueError, KeyError, TypeError) as error:
            print(f"{date}: checked news could not be built ({type(error).__name__}): {error}", file=sys.stderr)
            failed = True
    if args.all_missing:
        record_quiet_days(args.routed_digests or DIGESTS, args.all_missing, datetime.now(timezone.utc).date())
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
