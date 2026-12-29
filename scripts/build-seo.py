#!/usr/bin/env python3
"""Generate metadata, the page/image sitemap and RSS from checked-in content."""
import argparse
import difflib
import importlib.util
import news_pages
import json
import re
from html import unescape
import xml.etree.ElementTree as ET
from datetime import date, datetime, timezone
from email.utils import format_datetime
from urllib.parse import urljoin

from meta_csp import apply as apply_csp, pages as csp_pages
from seo import ROOT, DOMAIN, canonical, enhance_html, public_pages, gallery_images

SM = "http://www.sitemaps.org/schemas/sitemap/0.9"
IM = "http://www.google.com/schemas/sitemap-image/1.1"
ATOM = "http://www.w3.org/2005/Atom"
for prefix, namespace in (("", SM), ("image", IM), ("atom", ATOM)):
    ET.register_namespace(prefix, namespace)


def xml(tree):
    ET.indent(tree, space="  ")
    return ET.tostring(tree, encoding="utf-8", xml_declaration=True).decode() + "\n"


def outputs():
    pages = public_pages()
    result = {p: enhance_html(p.read_text(encoding="utf-8"), p.relative_to(ROOT).as_posix()) for p in pages}
    llms_path = ROOT / "llms.txt"
    llms = re.sub(r"\n<!-- pages:start -->.*?<!-- pages:end -->\n?", "", llms_path.read_text(encoding="utf-8"), flags=re.S).rstrip()
    lines = []
    for page in pages:
        title = unescape(re.search(r"<title>(.*?)</title>", page.read_text(encoding="utf-8"), re.S | re.I).group(1)).replace("[", "").replace("]", "")
        lines.append(f"- [{title}]({canonical(page.relative_to(ROOT).as_posix())})")
    result[llms_path] = llms + "\n\n<!-- pages:start -->\n## Indexable routes\n\n" + "\n".join(lines) + "\n<!-- pages:end -->\n"
    sitemap = ET.Element(f"{{{SM}}}urlset")
    images = list(dict.fromkeys(gallery_images().values()))
    if len(images) > 1000:
        raise ValueError("Gallery exceeds 1,000 images: split the gallery into crawlable pages before expanding its image sitemap.")
    spec = importlib.util.spec_from_file_location("cinematic", ROOT / "scripts/render-cinematic-site.py")
    renderer = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(renderer)
    digests = renderer.load_digests(limit=50)
    latest_digest = max((digest["date"] for digest in digests), default="")
    modified = json.loads((ROOT / "data/sitemap-lastmod.json").read_text(encoding="utf-8"))
    for p in pages:
        relative = p.relative_to(ROOT).as_posix()
        entry = ET.SubElement(sitemap, f"{{{SM}}}url")
        ET.SubElement(entry, f"{{{SM}}}loc").text = canonical(relative)
        dated = re.match(r"news/(\d{4}-\d\d-\d\d)", relative)
        content_date = dated[1] if dated else modified[relative]
        if relative == "news.html":
            content_date = max(content_date, latest_digest)
        if relative in ("index.html", "gallery.html"):
            payload = "homepage-gallery.json" if relative == "index.html" else "gallery.json"
            items = json.loads((ROOT / "data" / payload).read_text(encoding="utf-8"))["items"]
            content_date = max([content_date] + [str(item.get("created", ""))[:10] for item in items
                                                 if item.get("media_status") != "unavailable"])
        ET.SubElement(entry, f"{{{SM}}}lastmod").text = date.fromisoformat(content_date).isoformat()
        if relative == "gallery.html":
            for image in images:
                ET.SubElement(ET.SubElement(entry, f"{{{IM}}}image"), f"{{{IM}}}loc").text = image
    result[ROOT / "sitemap.xml"] = xml(sitemap)
    rss = ET.Element("rss", {"version": "2.0"})
    channel = ET.SubElement(rss, "channel")
    for name, value in (("title", "Axy Lusion news and digests"), ("link", DOMAIN + "/news.html"),
                        ("description", "Creative AI news: image, video, music, audio and tools."), ("language", "en-gb")):
        ET.SubElement(channel, name).text = value
    ET.SubElement(channel, f"{{{ATOM}}}link", {"href": DOMAIN + "/feed.xml", "rel": "self", "type": "application/rss+xml"})
    checked = news_pages.load(ROOT)
    digest_dates = {digest["date"] for digest in digests}
    built = [day for day in checked if day.get("digest") and day["date"] in digest_dates]
    if built:
        last_build = format_datetime(datetime.fromisoformat(built[0]["date"]).replace(tzinfo=timezone.utc))
        ET.SubElement(channel, "lastBuildDate").text = last_build
    seen = set()
    for day in built[:50]:
        pub_date = format_datetime(datetime.fromisoformat(day["date"]).replace(tzinfo=timezone.utc))
        entries = [("Creative AI news: " + day["date"], f"{DOMAIN}/news/{day['date']}.html",
                    " / ".join(s["headline"] for s in day["stories"]) or "No checked stories for this day.", "Digest")]
        entries += [(s["headline"],
                     f"{DOMAIN}/news/{day['date']}-{s['slug']}.html" if s.get("context") else s["links"][0]["url"],
                     s["summary"], s["topic"]) for s in day["stories"]]
        for title, link, description, category in entries:
            if link in seen:
                continue
            seen.add(link)
            item = ET.SubElement(channel, "item")
            for name, value in (("title", title), ("link", link), ("pubDate", pub_date), ("description", description), ("category", category)):
                ET.SubElement(item, name).text = value
            ET.SubElement(item, "guid", {"isPermaLink": "true"}).text = link
    result[ROOT / "feed.xml"] = xml(rss)
    for page in csp_pages():
        result[page] = apply_csp(result.get(page, page.read_text(encoding="utf-8")),
                                 page.relative_to(ROOT).as_posix())
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    stale = []
    for path, content in outputs().items():
        if args.check:
            if not path.exists() or path.read_text(encoding="utf-8") != content:
                stale.append(str(path.relative_to(ROOT)))
                if path.exists():
                    print("\n".join(list(difflib.unified_diff(
                        path.read_text(encoding="utf-8").splitlines(), content.splitlines(),
                        fromfile=str(path.relative_to(ROOT)), tofile="generated output"))[:20]))
        else:
            path.write_text(content, encoding="utf-8", newline="\n")
    if stale:
        raise SystemExit("SEO output is stale. Run python scripts/build-seo.py: " + ", ".join(stale))
    print("SEO output is current." if args.check else "Generated SEO metadata, sitemap and RSS.")
