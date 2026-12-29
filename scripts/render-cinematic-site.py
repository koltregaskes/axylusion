#!/usr/bin/env python3
"""Render the static Axy Lusion cinematic pages.

The public site is still static HTML. This script is a local authoring helper:
it reads the existing JSON/markdown payloads, adds the cinematic frame metadata
needed by the design, then writes the in-scope public pages.
"""

from __future__ import annotations

from alist_status import holding_outputs, holding_page
from navigation import ensure_navigation
from site_config import contact_link
from gallery_media import (GALLERY_SIZES, gallery_sources, gallery_thumbnail, gallery_thumbnail_key,
                           gallery_widths, homepage_thumbnail, webp_dimensions, R2_GALLERY, UUID)

import argparse
import hashlib
import json
import re
from datetime import datetime, timezone
from html import escape
from pathlib import Path
from urllib.parse import urljoin, urlparse
from seo import enhance_html, gallery_images
from provenance import (provenance_fields, credit_text, PRODUCTION, PROMPT_NOT_LOGGED,
                        RIGHTS_PATH, RIGHTS_STATEMENT, TERMS_URL)


ROOT = Path(__file__).resolve().parent.parent
DOMAIN = "https://axylusion.com"
SCHEMA_NONCE = "axylusion-cinematic-schema"
TONES = [
    ["#1a3540", "#060606", "#c4851a"],
    ["#3a1f10", "#060606", "#d4a03a"],
    ["#2a0d2e", "#060606", "#c4851a"],
    ["#3d2c0a", "#060606", "#f5e6c8"],
    ["#1f1024", "#060606", "#d4a03a"],
    ["#0d2424", "#060606", "#c4851a"],
    ["#2a1810", "#060606", "#8a5d12"],
    ["#3a0d12", "#060606", "#d4a03a"],
    ["#0d1a2a", "#060606", "#c4851a"],
    ["#1c2a1a", "#060606", "#d4a03a"],
]
TOPIC_ALIASES = {
    "image": "Image",
    "image_gen": "Image",
    "video": "Video",
    "video_gen": "Video",
    "audio": "Audio",
    "music_gen": "Audio",
    "voice_synthesis": "Audio",
    "3d": "3D",
    "3d_gen": "3D",
    "creative": "Tools",
    "creative_tool": "Tools",
    "creative_workflow": "Tools",
    "art_ai": "Tools",
    "design": "Tools",
    "product": "Tools",
    "product_launch": "Tools",
    "api_update": "Tools",
    "model_release": "Tools",
    "benchmark": "Benchmarks",
    "evaluation": "Benchmarks",
}


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, payload) -> None:
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")


def clean_page(html: str) -> str:
    return re.sub(r"[ \t]+(?=\r?\n)", "", html).rstrip() + "\n"


def write_page(path: Path, html: str) -> None:
    path.write_text(ensure_navigation(clean_page(html)), encoding="utf-8", newline="\n")


def slugify(value: str) -> str:
    value = value.lower().strip()
    value = re.sub(r"[^a-z0-9]+", "-", value)
    return value.strip("-") or "item"


def tone_for(item_id: str) -> list[str]:
    digest = hashlib.sha1(item_id.encode("utf-8")).hexdigest()
    return TONES[int(digest[:2], 16) % len(TONES)]


def frame_ref(index: int) -> str:
    return f"F{index + 1:04d}"


def parse_date(value: str) -> datetime:
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return datetime(1970, 1, 1, tzinfo=timezone.utc)


def fmt_date(value: str) -> str:
    parsed = parse_date(value)
    return f"{parsed.day} {parsed.strftime('%b')} {parsed.year}"


def fmt_date_long(value: str) -> str:
    parsed = parse_date(value)
    return f"{parsed.day} {parsed.strftime('%B')} {parsed.year}"


def image_source(item: dict) -> str:
    """Prefer migrated media; never emit the known browser-blocked MJ CDN."""
    for key in ("cdn_url", "src"):
        source = str(item.get(key) or "").strip()
        parsed = urlparse(source)
        if parsed.hostname and (parsed.hostname == "midjourney.com" or parsed.hostname.endswith(".midjourney.com")):
            continue
        if parsed.scheme == "https" and parsed.netloc:
            return source
        if source and not parsed.scheme and not parsed.netloc and not source.startswith("//"):
            return source
    return gallery_images().get(str(item.get("id")), "")


def published_thumbnail(item: dict, source: str) -> bool:
    """True when the source is our stored original, so 400/800 px WebP copies exist."""
    return bool(UUID.fullmatch(str(item.get("id") or ""))) and source.startswith(R2_GALLERY + "/")


def frame_style(item: dict, with_image: bool = True) -> str:
    tones = item.get("tones") or TONES[0]
    a, b, accent = [str(value) for value in tones[:3]]
    source = image_source(item) if with_image else ""
    if published_thumbnail(item, source):
        # A background never needs the multi-megabyte original.
        source = gallery_thumbnail(item["id"])["srcset"].split(",")[-1].split()[0]
    image_layer = f"url({json.dumps(source)}) center / cover no-repeat," if source else ""
    return (
        "background:"
        + image_layer
        + f"radial-gradient(ellipse 60% 80% at 30% 110%, {accent}55 0%, transparent 55%),"
        f"radial-gradient(ellipse 90% 60% at 80% 0%, {a}cc 0%, transparent 60%),"
        f"linear-gradient(160deg, {a} 0%, {b} 100%)"
    )


def prompt_for(item: dict) -> str:
    return str(item.get("prompt") or item.get("name") or PROMPT_NOT_LOGGED).strip()


def image_alt(item: dict) -> str:
    """Use existing descriptive copy, retaining frame/date in the caption."""
    name = " ".join(str(item.get("name") or "").split())
    prompt = " ".join(str(item.get("prompt") or "").split())
    if prompt == PROMPT_NOT_LOGGED:
        # Imported names are copied from the archived prompt, so when that prompt
        # was not a real one the name cannot describe the image either.
        return "AI-generated artwork"
    # Some imported names are truncated prefixes of the original prompt.
    description = prompt if prompt.startswith(name) and len(prompt) > len(name) else name
    # "Title | by Kol Tregaskes Tags | #kt..., ...::0 Scene | what it shows::3 ..." is
    # prompt syntax, not a description: read out the title and what the picture shows.
    # "::3" is a Midjourney weight; what follows it is the next part of a multi-prompt.
    parts = re.split(r"\s*::\s*[-+]?\d*\.?\d*\s*", description)
    if re.search(r"\|\s*by\s+Kol Tregaskes\b|\bTags\s*\||#kt\w+", parts[0], re.I):
        title = re.sub(r"^(?:/imagine prompt:|Title\s*\|)\s*", "", parts[0], flags=re.I)
        title = re.split(r"\s*\|\s*by\s+Kol Tregaskes\b|\s*:?\s*\bTags\s*[|:].*", title, maxsplit=1, flags=re.I)[0]
        title = re.sub(r"\s*#\w+,?", "", title).strip(" |,:")
        shown = next((part.strip() for part in parts[1:]
                      if part.strip() and not re.match(r"(?:Tags\b|#)", part.strip(), re.I)), "")
        shown = re.sub(r"^[A-Z][\w &]{0,30}\|\s*", "", shown)  # drop a label such as "Scene | "
        description = ": ".join(part for part in (title, shown) if part)
    else:
        description = parts[0].strip() or description
    description = re.split(r"\s+--|(?<=[.!?])\s", description, maxsplit=1)[0]
    if len(description) > 140:
        description = description[:137].rsplit(" ", 1)[0] + "..."
    return description or "AI-generated artwork"


def page_url(path: str = "") -> str:
    if not path or path == "index.html":
        return f"{DOMAIN}/"
    return f"{DOMAIN}/{path}".rstrip("/") + ("" if path else "/")


def local_link(current: str, target: str) -> str:
    if current.startswith("a-list/") and not target.startswith(("http", "#", "mailto:")):
        return f"../{target}"
    return target


def normalize_item(item: dict, index: int, prompt_lookup: dict[str, str] | None = None) -> dict:
    item_id = str(item.get("id") or "").strip()
    if not item_id:
        item_id = slugify(str(item.get("name") or f"frame-{index + 1}"))
        item["id"] = item_id
    item.setdefault("ref", frame_ref(index))
    item.setdefault("tones", tone_for(item_id))
    if "prompt" not in item:
        lookup = prompt_lookup or {}
        item["prompt"] = lookup.get(item_id, str(item.get("name") or PROMPT_NOT_LOGGED))
    item.setdefault("type", "image")
    item.update(provenance_fields(item))
    return item


def short_model_name(model: str) -> str:
    return model.replace("Midjourney ", "MJ ", 1)


def model_option_label(model: str) -> str:
    short = short_model_name(model)
    if short == model:
        return ""
    return f' aria-label="{escape(short)} ({escape(model)})"'


def load_and_migrate_gallery() -> tuple[list[dict], list[dict]]:
    gallery_path = ROOT / "data" / "gallery.json"
    home_path = ROOT / "data" / "homepage-gallery.json"
    gallery_payload = read_json(gallery_path)
    gallery_items = [item for item in (gallery_payload.get("items", []) or []) if str(item.get("media_status") or "") != "unavailable"]
    for index, item in enumerate(gallery_items):
        normalize_item(item, index)

    prompt_lookup = {str(item.get("id")): prompt_for(item) for item in gallery_items}
    ref_lookup = {str(item.get("id")): item.get("ref") for item in gallery_items}
    tone_lookup = {str(item.get("id")): item.get("tones") for item in gallery_items}

    home_payload = read_json(home_path)
    # Preserve existing curated order but skip any entries flagged unavailable
    home_items = [item for item in (home_payload.get("items", []) or []) if str(item.get("media_status") or "") != "unavailable"]
    for index, item in enumerate(home_items):
        normalize_item(item, index, prompt_lookup)
        item_id = str(item.get("id"))
        if item_id in ref_lookup:
            item["ref"] = ref_lookup[item_id]
        if item_id in tone_lookup:
            item["tones"] = tone_lookup[item_id]

    write_json(gallery_path, gallery_payload)
    write_json(home_path, home_payload)
    return gallery_items, home_items


def load_gallery_for_render() -> list[dict]:
    gallery_payload = read_json(ROOT / "data" / "gallery.json")
    gallery_items = [item for item in (gallery_payload.get("items", []) or []) if str(item.get("media_status") or "") != "unavailable"]
    for index, item in enumerate(gallery_items):
        normalize_item(item, index)
    return gallery_items


def social_links(large: bool = False) -> str:
    socials = [
        ("X", "https://x.com/Axylusion", "X / @Axylusion"),
        ("IG", "https://www.instagram.com/axylusion", "Instagram / @axylusion"),
        ("YT", "https://www.youtube.com/@AxyLusion", "YouTube / @AxyLusion"),
        ("TT", "https://www.tiktok.com/@axylusion", "TikTok / @axylusion"),
        ("MJ", "https://www.midjourney.com/@axylusion", "Midjourney / @axylusion"),
        ("SU", "https://suno.com/@axylusion", "Suno / @axylusion"),
    ]
    cls = "cn-social cn-social--lg" if large else "cn-social"
    return (
        f'<div class="{cls}">'
        + "".join(
            # The spoken name starts with the letters on screen, so "click IG" works by voice (WCAG 2.5.3).
            f'<a href="{url}" target="_blank" rel="noopener noreferrer" aria-label="{escape(label if label.startswith(code) else code + ": " + label)}">{escape(code)}</a>'
            for code, url, label in socials
        )
        + "</div>"
    )


def header(active: str, current_path: str = "") -> str:
    nav = [
        ("Gallery", "gallery.html"),
        ("Videos", "videos.html"),
        ("Music", "music.html"),
        ("Store", "store.html"),
        ("Blog", "blog.html"),
        ("News", "news.html"),
        ("Tools", "tools.html"),

        ("About", "about.html"),
    ]
    links = []
    for label, href in nav:
        cls = ' class="is-active"' if label == active else ""
        links.append(f'<a{cls} href="{escape(local_link(current_path, href))}">{escape(label)}</a>')
    return f"""
    <header class="cn-header">
      <a class="cn-logo" href="{escape(local_link(current_path, 'index.html'))}">Axy Lusion</a>
      <nav class="cn-nav" aria-label="Primary navigation">{''.join(links)}</nav>
      {social_links()}
    </header>"""


def footer(current_path: str = "") -> str:
    prefix = "../" if current_path.startswith("a-list/") else ""
    main_links = [
        ("Gallery", "gallery.html"),
        ("Videos", "videos.html"),
        ("Music", "music.html"),
        ("Store", "store.html"),
        ("Blog", "blog.html"),
        ("News", "news.html"),
        ("Tools", "tools.html"),

        ("About", "about.html"),
    ]
    main_nav = "".join(
        f'<a href="{escape(local_link(current_path, href))}">{escape(label)}</a>'
        for label, href in main_links
    )
    gallery_script = '    <script src="scripts/gallery.js" defer></script>\n' if current_path == "gallery.html" else ""
    if current_path in ("index.html", "gallery.html"):
        gallery_script += '    <script src="scripts/viewer.js" defer></script>\n'
    return f"""
    <footer class="cn-footer">
      <div class="cn-footer__brand">
        <span class="cn-logo">Axy Lusion</span>
        <p>AI art, video, music, tool notes, and visual experiments by Kol Tregaskes.</p>
        <p class="cn-footer__copy">&copy; 2026 <a href="https://koltregaskes.com" target="_blank" rel="noopener noreferrer">Kol Tregaskes</a></p>
      </div>
      <nav class="cn-footer__group" aria-label="Footer main pages">
        <p>Main</p>
        {main_nav}
      </nav>
      <nav class="cn-footer__group" aria-label="Footer projects">
        <p>Projects</p>
        <a href="https://koltregaskes.com/">Kol's Korner</a>
        <a href="https://theairesourcehub.com/">AI Resource Hub</a>
        <a href="https://ghostinthemodels.com/">Ghost in the Models</a>
        <a href="https://koltregaskesphotography.com/">KT Photography</a>
      </nav>
      <div class="cn-footer__group">
        <p>Contact</p>{contact_link()}
        <a href="{escape(local_link(current_path, 'about.html'))}">About</a>
        <a href="https://x.com/Axylusion" target="_blank" rel="noopener noreferrer">X / Twitter</a>
        <a href="https://www.instagram.com/axylusion" target="_blank" rel="noopener noreferrer">Instagram</a>
        <a href="https://github.com/koltregaskes" target="_blank" rel="noopener noreferrer">GitHub</a>
        {social_links(large=True)}
      </div>
      <section class="cn-footer__estate" aria-label="Elusion Works umbrella">
        <div>
          <p>Umbrella home</p>
          <a class="cn-footer__estate-title" href="https://elusionworks.com/" target="_blank" rel="noopener noreferrer">Elusion Works</a>
        </div>
        <span>The showcase for Kol's websites, tools, games, and web experiments.</span>
        <a class="cn-footer__estate-cta" href="https://elusionworks.com/" target="_blank" rel="noopener noreferrer">Visit Elusion Works -&gt;</a>
      </section>
    </footer>
    <script src="{prefix}scripts/cinematic.js" defer></script>
{gallery_script}    <script src="{prefix}cross-site-nav.js" defer></script>"""


def untitled_note(compact: bool = False) -> str:
    cls = "cn-note cn-note--compact" if compact else "cn-note"
    return f"""
      <div class="{cls}">
        <span class="cn-note__dot" aria-hidden="true"></span>
        <p><strong>Untitled works.</strong> Frames are identified by date and queue reference rather than a title. Where the original prompt was logged, it is shown as caption.</p>
      </div>"""


def frame(item: dict, index: int, ratio: str = "3/4", mode: str = "plate", caption: bool = False, extra: str = "", media: tuple[str, ...] | None = None, thumbnail: bool = False, eager: bool = False, art: bool = False, sizes: str = GALLERY_SIZES) -> str:
    ref = escape(str(item.get("ref") or frame_ref(index)))
    date = escape(fmt_date(str(item.get("created") or "")))
    prompt = escape(prompt_for(item))
    sources = media if media is not None else (image_source(item),)
    img = ""
    if thumbnail:
        thumb = homepage_thumbnail(item)
        img = image_tag("cn-frame__img", thumb, escape(image_alt(item)), sizes="(max-width: 640px) calc(100vw - 32px), 42vw")
    elif media:
        img = image_tag("cn-frame__img", gallery_thumbnail(item["id"]),
                        escape(image_alt(item)), sizes=sizes, eager=eager)
    elif sources and sources[0] and published_thumbnail(item, sources[0]):
        # Standalone frames (About, Blog) show the published WebP copies, never the original.
        img = image_tag("cn-frame__img", gallery_thumbnail(item["id"]), escape(image_alt(item)), sizes=sizes)
    elif sources and sources[0]:
        img = f'<img class="cn-frame__img" src="{escape(sources[0])}" alt="{escape(image_alt(item))}" loading="lazy" decoding="async">'
    unavailable = '<span class="cn-frame__unavailable" hidden>Image unavailable</span>' if media else ""
    cap = (
        f'<figcaption class="cn-frame__cap"><span class="cn-frame__cap-label">Prompt</span><span class="cn-frame__cap-text">{prompt}</span></figcaption>'
        if caption
        else f'<figcaption class="cn-frame__cap cn-frame__cap--optional" hidden><span class="cn-frame__cap-label">Prompt</span><span class="cn-frame__cap-text">{prompt}</span></figcaption>'
    )
    if art:
        original = sources[0] if sources else ""
        opener = opener_link("cn-open", item, original) if img else ""
        return f"""
      <figure class="cn-frame cn-frame--{mode} {extra}" style="aspect-ratio:{escape(ratio)}">
        <div class="cn-frame__bg" style="{escape(frame_style(item, with_image=False))}"></div>
        {img}
        {unavailable}
        {opener}
      </figure>"""
    return f"""
      <figure class="cn-frame cn-frame--{mode} {extra}" style="aspect-ratio:{escape(ratio)}">
        <div class="cn-frame__bg" style="{escape(frame_style(item, with_image=False))}"></div>
        {img}
        {unavailable}
        <div class="cn-frame__grain" aria-hidden="true"></div>
        <div class="cn-frame__vignette" aria-hidden="true"></div>
        <div class="cn-frame__corner"><span>{ref}</span><span>/</span><span>{date}</span></div>
        {cap}
      </figure>{provenance_line(item, original=media[0] if media else '') if img else ''}"""


def provenance_line(item: dict, hero: bool = False, original: str = "") -> str:
    live = ' data-hero-credit aria-live="polite"' if hero else ''
    full_size = ""
    if original:
        ref = escape(str(item.get("ref") or ""))
        full_size = (f' <a class="cn-gallery-original" href="{escape(original)}" '
                     f'aria-label="View full size for {ref}">View full size</a>')
    return (f'<p class="cn-provenance"><span{live}>{escape(credit_text(item))}</span> '
            f'<a href="{RIGHTS_PATH}">Image rights</a>{full_size}</p>')


def opener_link(cls: str, item: dict, original: str) -> str:
    """One tap, click or Enter opens the details; without script it opens the picture."""
    ref = str(item.get("ref") or "").lower()
    return (f'<a class="{cls}" href="{escape(original)}" data-facts="facts-{escape(ref)}" '
            f'aria-label="Open details: {escape(image_alt(item))}"></a>')


def title_for(item: dict) -> str:
    """The recorded title, unless it is only the start of the prompt or was never real."""
    name = " ".join(str(item.get("name") or "").split())
    prompt = " ".join(prompt_for(item).split())
    if prompt == PROMPT_NOT_LOGGED or not name or prompt.startswith(name.rstrip(". ")):
        return ""
    return name


def facts_block(item: dict, original: str, total: int = 0) -> str:
    """Everything known about a work, kept out of sight until its details are opened."""
    ref = str(item.get("ref") or "")
    raw_prompt = str(item.get("prompt") or "")
    title_match = re.match(r"^(.{1,80}?)\s*\|\s*by\s+Kol Tregaskes\b", raw_prompt, re.I)
    title = title_for(item) or (title_match[1].strip() if title_match else f"Frame {ref}")
    rows = [
        ("Date", fmt_date_long(str(item.get("created") or ""))),
        ("Model", str(item.get("tool") or item.get("model") or item.get("source") or "Not recorded")),
        ("Reference", f"{ref} of {total:04d}" if total else ref),
    ]
    cells = "".join(
        f'<div class="cn-facts__row"><dt>{label}</dt><dd>{escape(value)}</dd></div>'
        for label, value in rows if value
    )
    prompt = f'<p class="cn-facts__no-prompt">{PROMPT_NOT_LOGGED}</p>'
    if raw_prompt and raw_prompt.strip() != PROMPT_NOT_LOGGED:
        readable = re.sub(r"(::[-+]?\d+(?:\.\d+)?)(?=[^\s\d.])", r"\1\n", raw_prompt)
        readable = re.sub(r"\s*\|\s*", " | ", readable)
        prompt = (f'<details class="cn-facts__prompt"><summary>Show prompt</summary>'
                  f'<p>{escape(readable)}</p><button type="button" data-copy-prompt="{escape(json.dumps(raw_prompt, ensure_ascii=False))}">Copy original prompt</button>'
                  '<span class="cn-copy-status" role="status"></span></details>')
    return (f'<div class="cn-facts" id="facts-{escape(ref.lower())}" hidden>'
            f'<h2>{escape(title)}</h2><dl>{cells}</dl>{provenance_line(item, original=original)}{prompt}</div>')


def webp_ratio(path: Path) -> float:
    """Width over height of a WebP derivative, so the wall never crops it."""
    with path.open("rb") as image:
        width, height = webp_dimensions(image.read(30))
    return round(width / height, 4)


def base_schema() -> list[dict]:
    return [
        {
            "@type": "Organization",
            "@id": f"{DOMAIN}/#organization",
            "name": "Axy Lusion",
            "alternateName": "Axylusion",
            "url": DOMAIN,
            "logo": f"{DOMAIN}/favicon.svg",
            "description": "AI art portfolio and creative tool notes by Kol Tregaskes.",
            "founder": {"@id": "https://koltregaskes.com/#person-kol"},
            "sameAs": ["https://x.com/Axylusion", "https://www.instagram.com/axylusion"],
        },
        {
            "@type": "WebSite",
            "@id": f"{DOMAIN}/#website",
            "name": "Axy Lusion",
            "url": DOMAIN,
            "publisher": {"@id": f"{DOMAIN}/#organization"},
        },
    ]


def page_shell(path: str, title: str, description: str, active: str, body: str, schema: list[dict] | None = None, preload: str = "") -> str:
    prefix = "../" if path.startswith("a-list/") else ""
    graph = {"@context": "https://schema.org", "@graph": base_schema() + (schema or [])}
    canonical = page_url(path)
    stylesheet = f'<link rel="stylesheet" href="{prefix}cinematic.css">'
    # Every page uses the self-hosted fonts: no third-party request and no late font swap.
    font_styles = stylesheet + "\n  " + "\n  ".join(
        f'<link rel="preload" href="{prefix}fonts/{face}.woff2" as="font" type="font/woff2" crossorigin>'
        for face in ("outfit", "plus-jakarta-sans", "jetbrains-mono")
    ) + f'\n  <link rel="stylesheet" href="{prefix}fonts/fonts.css">'
    return enhance_html(ensure_navigation(f"""<!doctype html>
<html lang="en-GB">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{escape(title)}</title>
  <meta name="description" content="{escape(description)}">
  <meta name="theme-color" content="#060606">
  <meta name="color-scheme" content="dark">
  <meta name="referrer" content="strict-origin-when-cross-origin">
  <meta http-equiv="Content-Security-Policy" content="default-src 'self'; img-src 'self' data: https:; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src 'self' https://fonts.gstatic.com data:; script-src 'self' 'nonce-{SCHEMA_NONCE}'; connect-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; upgrade-insecure-requests">
  <meta property="og:title" content="{escape(title)}">
  <meta property="og:description" content="{escape(description)}">
  <meta property="og:type" content="website">
  <meta property="og:url" content="{escape(canonical)}">
  <link rel="canonical" href="{escape(canonical)}">
  <link rel="manifest" href="{prefix}site.webmanifest">
  <link rel="icon" href="{prefix}favicon.svg" type="image/svg+xml">
  {preload}
  {font_styles}
  <script type="application/ld+json" nonce="{SCHEMA_NONCE}">{json.dumps(graph, ensure_ascii=True)}</script>
</head>
<body>
  <a class="skip-link" href="#main-content">Skip to content</a>
  <div class="cn-page">
    {header(active, path)}
    <main id="main-content">
{body}
    </main>
    {footer(path)}
  </div>
</body>
</html>
"""), path)


def image_tag(cls: str, thumb: dict, alt: str, sizes: str, eager: bool = False) -> str:
    priority = 'fetchpriority="high"' if eager else 'loading="lazy" decoding="async"'
    return f'<img class="{cls}" src="{thumb["src"]}" srcset="{thumb["srcset"]}" sizes="{sizes}" alt="{alt}" {priority}>'


HERO_SIZES = "100vw"
# One large picture beside copy on About and Blog; full width once the columns stack.
FEATURE_SIZES = "(max-width: 900px) calc(100vw - 48px), 50vw"
# Every so often one work hangs large; it needs the wider derivative.
LARGE_SIZES = "(max-width: 640px) 100vw, 50vw"


def render_home(gallery_items: list[dict], home_items: list[dict]) -> str:
    items = home_items or gallery_items[:18]
    hero = items[0]
    hero_thumb = homepage_thumbnail(hero, hero=True)
    hero_scene = " cn-hero__bg--orange" if hero.get("ref") == "F0006" else ""
    hero_background = frame_style(hero, with_image=False).removeprefix("background:")
    total = len(gallery_items)

    def original(item: dict) -> str:
        return image_source(item)

    strip_refs = ("F0012", "F0005", "F0013", "F0011", "F1194", "F0014", "F1514", "F0007")
    home_by_ref = {item.get("ref"): item for item in items[1:]}
    strip_items = [home_by_ref[ref] for ref in strip_refs if ref in home_by_ref]
    strip_items = (strip_items + [item for item in items[1:] if item not in strip_items])[:8]
    strip = "".join(
        f'<div class="cn-strip__item">{image_tag("cn-strip__img", homepage_thumbnail(item), escape(image_alt(item)), "(max-width: 640px) 25vw, 13vw")}'
        f'{opener_link("cn-open", item, original(item))}</div>'
        for item in strip_items
    )
    rows = []
    for index, item in enumerate(items):
        thumb = ROOT / homepage_thumbnail(item)["src"]
        ratio = webp_ratio(thumb)
        rows.append(
            f"""
            <div class="cn-wall__work" style="--ratio:{ratio}">{frame(item, index, ratio=str(ratio), mode='full', thumbnail=True, art=True)}
              {facts_block(item, original(item), total)}</div>"""
        )
    body = f"""
      <section class="cn-hero">
        <div class="cn-hero__bg{hero_scene}" style="--hero-fallback:{escape(hero_background)}">
          {image_tag("cn-hero__img", hero_thumb, escape(image_alt(hero)), HERO_SIZES, eager=True)}
        </div>
        {opener_link("cn-open cn-hero__open", hero, original(hero))}
        <div class="cn-hero__inner">
          <h1 class="cn-display">Axy Lusion</h1>
          <p class="cn-display-sub">AI Art / Video / Music</p>
          <div class="cn-cta-row"><a class="cn-cta cn-cta--primary" href="gallery.html">Enter the gallery</a><a class="cn-cta cn-cta--ghost" href="about.html">About the artist</a></div>
        </div>
        <div class="cn-strip">{strip}</div>
      </section>
      <section class="cn-reel">
        <div class="cn-reel__intro"><h2 class="cn-h2">Recent image journey</h2></div>
        <div class="cn-wall">{''.join(rows)}
        </div>
        <div class="cn-reel__foot"><a class="cn-cta cn-cta--primary" href="gallery.html">View full gallery</a></div>
      </section>
      <section class="cn-about">
        <div class="cn-about__inner">
          <div class="cn-avatar-frame" aria-hidden="true">KT</div>
          <div class="cn-about__copy">
            <span class="cn-kicker">About the artist</span>
            <h2 class="cn-h2">Kol Tregaskes</h2>
            <p>A creative explorer at the intersection of art and artificial intelligence. Through Midjourney, Suno, video models, and careful sequencing, Axy Lusion becomes a cinematic archive of images, sound, and moving-image experiments.</p>
            <p>Every frame is a collaboration between human direction and model capability: prompts refined through iteration, then indexed here by date and frame reference.</p>
            <div class="cn-cta-row"><a class="cn-cta cn-cta--ghost" href="https://koltregaskes.com">Kol's Korner</a><a class="cn-cta cn-cta--ghost" href="https://x.com/Axylusion">Follow on X</a></div>
          </div>
        </div>
      </section>"""
    return page_shell(
        "index.html",
        "Axy Lusion | AI Art, Video and Music",
        "Cinematic AI art, video, music, and creative tool coverage by Kol Tregaskes.",
        "",
        body,
        preload=f'<link rel="preload" as="image" imagesrcset="{hero_thumb["srcset"]}" imagesizes="{HERO_SIZES}" fetchpriority="high">',
    )


def render_gallery(gallery_items: list[dict]) -> tuple[str, list[str]]:
    media_items = [(item, gallery_sources(item)) for item in gallery_items]
    media_items = [(item, sources) for item, sources in media_items if sources]
    media_items.sort(key=lambda entry: str(entry[0].get("created") or ""), reverse=True)
    page_size = 24
    types = sorted({str(item.get("type") or "image").title() for item, _ in media_items})
    type_options = (
        '<button type="button" class="is-on" data-gallery-type="All" aria-pressed="true">All types</button>'
        + "".join(f'<button type="button" data-gallery-type="{escape(kind)}" aria-pressed="false">{escape(kind)}</button>' for kind in types)
        if len(types) > 1 else ""
    )
    size_path = ROOT / "data/gallery-thumbnail-dimensions.json"
    sizes = json.loads(size_path.read_text(encoding="utf-8")) if size_path.exists() else {}
    cards = []
    for index, (item, sources) in enumerate(media_items):
        prompt = prompt_for(item)
        model = str(item.get("model") or item.get("source") or "Unknown")
        type_label = str(item.get("type") or "image").title()
        haystack = " ".join([prompt, str(item.get("id")), str(item.get("ref")), fmt_date(str(item.get("created")))]).lower()
        key = gallery_thumbnail_key(item["id"], gallery_widths(item["id"])[0])
        dimensions = sizes.get(key)
        ratio_style = ""
        if dimensions:
            width, height = dimensions
            ratio_style = f' style="--gallery-item-ratio:{width / height:.6f}"'
        cards.append(
            f"""
            <article class="cn-gallery-card" id="frame-{escape(str(item.get('ref')).lower())}" data-index="{index}" data-search="{escape(haystack)}" data-type="{escape(type_label)}" data-model="{escape(model)}" data-date="{escape(str(item.get('created') or ''))}" data-item-id="{escape(str(item.get('id') or ''))}"{ratio_style}>
              {frame(item, index, ratio='var(--gallery-frame-ratio, 1/1)', media=sources, eager=index == 0, art=True, sizes=LARGE_SIZES if index % 24 in (0, 11, 18, 19) else GALLERY_SIZES)}
              {facts_block(item, sources[0])}
            </article>"""
        )
    models = sorted({str(item.get("model") or item.get("source") or "Unknown") for item, _ in media_items})
    model_options = "".join(
        # The phone layout pins this menu to 102px, so the visible text stays short. The spoken name
        # must still contain the letters on screen (WCAG 2.5.3 Label in Name).
        f'<option value="{escape(model)}"{model_option_label(model)}>{escape(short_model_name(model))}</option>'
        for model in models
    )
    artwork = [
        {
            "@type": "VisualArtwork",
            "@id": f"{DOMAIN}/gallery.html#frame-{str(item.get('ref')).lower()}",
            "name": f"{item.get('ref')} / {fmt_date(str(item.get('created') or ''))}",
            "identifier": item.get("ref"),
            "description": prompt_for(item),
            "creator": {"@id": "https://koltregaskes.com/#person-kol"},
            "artMedium": f"AI image generation ({item.get('model') or item.get('source') or 'Midjourney'})",
            "artform": "Digital art",
            "image": {"@id": gallery_thumbnail(item["id"])["src"] + "#image"},
            "dateCreated": item.get("created"),
            "url": f"{DOMAIN}/gallery.html#frame-{str(item.get('ref')).lower()}",
            "isPartOf": {"@id": f"{DOMAIN}/gallery.html#gallery"},
        }
        for item, _ in media_items[:page_size]
    ]
    schema = [
        {
            "@type": "ImageGallery",
            "@id": f"{DOMAIN}/gallery.html#gallery",
            "name": "Axy Lusion Gallery",
            "description": "Untitled AI-generated frames by Kol Tregaskes, indexed by frame reference and date.",
            "image": artwork,
        }
    ]
    body = f"""
      <div class="cn-gallery-toolbar">
      <section class="cn-pagehead cn-gallery-heading">
        <div class="cn-pagehead__inner"><span class="cn-kicker">Archive / {len(media_items):,} frames</span><h1 class="cn-h1">Gallery</h1><p class="cn-lede">AI-generated artwork by Kol Tregaskes, indexed by date and frame reference.</p></div>
      </section>
      <section class="cn-controls" aria-label="Gallery controls">
        <label class="cn-search" for="gallery-search"><span class="cn-search__icon" aria-hidden="true">Search</span><input id="gallery-search" type="search" aria-label="Search gallery" placeholder="Prompt, ref or date" data-gallery-search><span class="cn-search__hint">/</span></label>
        <div class="cn-filters" data-gallery-controls>
          {type_options}
          <button type="button" class="is-on" data-gallery-sort="newest" aria-pressed="true">Newest</button><button type="button" data-gallery-sort="oldest" aria-pressed="false">Oldest</button><button type="button" data-gallery-sort="random" aria-pressed="false">Random</button>
          <label class="sr-only" for="gallery-model">Model</label><select id="gallery-model" data-gallery-model><option value="All">All models</option>{model_options}</select>
          <button type="button" data-gallery-reset>Reset</button>
        </div>
      </section>
      </div>
      <section class="cn-grid" data-gallery-grid>{''.join(cards[:page_size])}</section>
      <p class="cn-gallery-status" data-gallery-status role="status" hidden></p>
      <div class="cn-news-empty cn-hidden" data-gallery-empty><p>No frames match your search and filters.</p><button class="cn-cta cn-cta--ghost cn-cta--sm" type="button" data-gallery-reset>Reset filters</button></div>
      <div class="cn-pager"><button class="cn-cta cn-cta--ghost" type="button" data-gallery-more>Load 24 more</button><span data-gallery-count role="status">Showing {min(page_size, len(media_items)):,} of {len(media_items):,} frames</span></div>"""
    preload = ""
    if media_items:
        first = gallery_thumbnail(media_items[0][0]["id"])
        preload = f'<link rel="preload" as="image" imagesrcset="{first["srcset"]}" imagesizes="{LARGE_SIZES}" fetchpriority="high">'
    html = page_shell("gallery.html", "Gallery | Axy Lusion", "Untitled AI-generated frames by Kol Tregaskes, indexed by frame reference and date.", "Gallery", body, schema, preload)
    return html, cards[page_size:]


def write_gallery(gallery_items: list[dict]) -> None:
    html, archive = render_gallery(gallery_items)
    write_page(ROOT / "gallery.html", html)
    (ROOT / "data" / "gallery-archive.json").write_text(
        "[\n" + ",\n".join(json.dumps(card, ensure_ascii=False) for card in archive) + "\n]\n",
        encoding="utf-8",
    )


def parse_digest(path: Path) -> dict:
    text = path.read_text(encoding="utf-8", errors="ignore")
    date_match = re.search(r"\*\*(\d{4}-\d{2}-\d{2})\*\*", text)
    date = date_match.group(1) if date_match else "1970-01-01"
    stories = []
    for match in re.finditer(r"^## \[(?P<title>[^\]]+)\]\((?P<href>[^)]+)\)\s*\n(?P<meta>[\s\S]*?)(?=\n---|\Z)", text, re.MULTILINE):
        meta = match.group("meta")
        tags_match = re.search(r"Tags:\s*([^\n]+)", meta)
        raw_tags = [tag.strip() for tag in (tags_match.group(1) if tags_match else "creative_tool").split(",")]
        topic = "Tools"
        for tag in raw_tags:
            if tag in TOPIC_ALIASES:
                topic = TOPIC_ALIASES[tag]
                break
        source_match = re.search(r"\*([^*]+)\*", meta)
        stories.append(
            {
                "title": match.group("title").strip(),
                "href": match.group("href").strip(),
                "topic": topic,
                "source": source_match.group(1).strip() if source_match else "Source",
            }
        )
    return {"date": date, "stories": stories, "slug": path.name}


def load_digests(limit: int = 32) -> list[dict]:
    manifest = read_json(ROOT / "news-digests" / "index.json")
    digests = []
    for filename in manifest.get("files", [])[:limit]:
        path = ROOT / "news-digests" / filename
        if path.exists():
            digest = parse_digest(path)
            if digest["stories"]:
                digests.append(digest)
    return digests


def render_news(gallery_items: list[dict]) -> str:
    digests = load_digests()
    latest = digests[0]
    lead = latest["stories"][0]
    digest_rows = []
    for digest in digests:
        date = parse_date(digest["date"])
        items = "".join(
            f'<li data-topic="{escape(story["topic"])}"><a href="{escape(story["href"])}" target="_blank" rel="noopener noreferrer">{escape(story["title"])}</a><span class="cn-digest__topic">{escape(story["topic"])}</span></li>'
            for story in digest["stories"]
        )
        digest_rows.append(
            f"""
            <article class="cn-digest" data-digest-date="{escape(digest['date'])}" data-digest-search="{escape(' '.join(story['title'] for story in digest['stories']).lower())}">
              <div class="cn-digest__date"><span class="cn-digest__day">{date.day}</span><span class="cn-digest__mon">{date.strftime('%b')}</span><span class="cn-digest__yr">{date.year}</span></div>
              <ul class="cn-digest__heads">{items}</ul>
              <a class="cn-cta cn-cta--ghost cn-cta--sm" href="news-digests/{escape(digest['slug'])}">Open</a>
            </article>"""
        )
    art = gallery_items[8] if len(gallery_items) > 8 else gallery_items[0]
    topics = ["All", "Image", "Video", "Audio", "3D", "Tools", "Benchmarks"]
    chips = "".join(f'<button type="button" class="cn-chip{" is-on" if topic == "All" else ""}" data-news-topic="{topic}" aria-pressed="{"true" if topic == "All" else "false"}">{topic}</button>' for topic in topics)
    body = f"""
      <section class="cn-pagehead"><div class="cn-pagehead__inner"><span class="cn-kicker">Dated digest archive / {escape(fmt_date(latest['date']))}</span><h1 class="cn-h1">News</h1><p class="cn-lede">Creative-AI headlines for image, video, audio, tools, 3D, and benchmarks. The lead story is fixed; filters apply to the digest list below.</p></div></section>
      <section class="cn-news-lead"><div class="cn-news-lead__bg" style="{escape(frame_style(art))}"><div class="cn-frame__grain"></div><div class="cn-frame__vignette"></div></div><div class="cn-news-lead__copy"><span class="cn-kicker">Lead / {escape(fmt_date_long(latest['date']))} / {escape(lead['topic'])}</span><h2 class="cn-h2">{escape(lead['title'])}</h2><p>Most recent indexed creative-AI signal from the Axy Lusion digest archive.</p><div class="cn-cta-row"><a class="cn-cta cn-cta--primary" href="{escape(lead['href'])}" target="_blank" rel="noopener noreferrer">Open source</a><a class="cn-cta cn-cta--ghost" href="news-digests/{escape(latest['slug'])}">Read digest</a></div></div></section>
      <section class="cn-news-filters" aria-label="News filters">
        <div class="cn-news-filters__row"><label class="cn-search" for="news-search"><span class="cn-search__icon" aria-hidden="true">Search</span><input id="news-search" type="search" placeholder="Search headlines" data-news-search></label><div class="cn-news-filters__range"><button type="button" data-news-range="day" aria-pressed="false">Issue day</button><button type="button" data-news-range="week" aria-pressed="false">7-day window</button><button type="button" class="is-on" data-news-range="all" aria-pressed="true">All</button></div></div>
        <div class="cn-news-filters__chips"><span class="cn-kicker cn-kicker--sm">Topic</span>{chips}<button class="cn-news-filters__clear cn-hidden" type="button" data-news-clear>Clear all</button></div>
      </section>
      <section class="cn-digests" data-news-list><div class="cn-digests__head"><span class="cn-kicker">Digest list</span><h2 class="cn-h2">By the day</h2>{untitled_note(True)}</div><p class="sr-only" role="status" data-news-status></p>{''.join(digest_rows)}<div class="cn-news-empty cn-hidden" data-news-empty><span class="cn-kicker">No matches</span><p>No stories match the current filters.</p><button class="cn-cta cn-cta--ghost cn-cta--sm" type="button" data-news-empty-reset>Clear filters</button></div></section>"""
    return page_shell("news.html", "News | Axy Lusion", "Dated creative-AI digest archive for image, video, audio, tools, 3D, and benchmarks.", "News", body)


def render_blog(gallery_items: list[dict]) -> str:
    cover = gallery_items[3]
    body = f"""
      <section class="cn-pagehead"><div class="cn-pagehead__inner"><span class="cn-kicker">Journal</span><h1 class="cn-h1">Blog</h1><p class="cn-lede">Notes behind the images, tools, videos, and decisions. Slower posts for process and project context.</p>{untitled_note(True)}</div></section>
      <section class="cn-blog-hero"><div class="cn-blog-hero__cover">{frame(cover, 3, ratio='3/2', mode='full', sizes=FEATURE_SIZES)}</div><div class="cn-blog-hero__copy"><span class="cn-kicker">Featured / 2 April 2026</span><h2 class="cn-h2">Welcome to Axy Lusion</h2><p>A short introduction to the site, what lives on it, and why the project exists.</p><div class="cn-blog-hero__meta"><span>5 min read</span><span class="cn-rule"></span><span>Welcome / Intro</span></div><a class="cn-cta cn-cta--primary" href="blog-welcome.html">Read the post</a></div></section>
      <section class="cn-blog-list"><div class="cn-blog-list__head"><span class="cn-kicker">All posts / 1</span><h2 class="cn-h2">Archive</h2></div><a class="cn-blog-row" href="blog-welcome.html"><span class="cn-blog-row__date">02 / 04 / 26</span><span class="cn-blog-row__body"><strong>Welcome to Axy Lusion</strong><span>Hello, this is me, this is what lives on the site, and this is what you can expect from the project going forward.</span><span class="cn-tags"><span>Welcome</span><span>Intro</span></span></span><span class="cn-blog-row__arrow">-&gt;</span></a></section>"""
    return page_shell("blog.html", "Blog | Axy Lusion", "Process notes and updates from the Axy Lusion archive.", "Blog", body, [{"@type": "Blog", "@id": f"{DOMAIN}/blog.html#blog", "name": "Axy Lusion Blog", "publisher": {"@id": f"{DOMAIN}/#organization"}}])


def render_about(gallery_items: list[dict]) -> str:
    portrait = gallery_items[5]
    body = f"""
      <section class="cn-pagehead cn-pagehead--lg"><div class="cn-pagehead__inner"><span class="cn-kicker">About</span><h1 class="cn-h1">Kol Tregaskes / the work behind the archive</h1><p class="cn-lede">A creative explorer at the intersection of art and artificial intelligence. Axy Lusion is the public creative identity for image, music, and moving-image work.</p></div></section>
      <section class="cn-about-grid"><div class="cn-about-grid__portrait">{frame(portrait, 5, ratio='3/4', mode='full', sizes=FEATURE_SIZES)}<div class="cn-about-grid__name"><span class="cn-kicker cn-kicker--sm">The artist</span><h2>Kol Tregaskes</h2><p>Cornwall, UK</p></div></div><div class="cn-about-grid__body"><p class="cn-lead-para">Every frame is a collaboration between human direction and AI capability: prompts refined through iteration, archived here by date, with the original prompt preserved as caption where available.</p><h2 class="cn-h3">Practice</h2><p>Cinematic portraits, dark fantasy scenes, cyberpunk visions, music sketches, and moving-image studies are the running threads. Tools rotate, but the archive is the constant.</p><h2 class="cn-h3">Why no titles?</h2><p>Titling a 5,000-frame Midjourney archive retroactively is the kind of task that sounds easy and quietly never gets done. Instead the archive uses what is actually reliable: a date, a queue reference, and the prompt where it was logged. Less invented, more honest, faster to build, easier to search.</p><h2 class="cn-h3">Elsewhere</h2><div class="cn-about-grid__links"><a href="https://koltregaskes.com">koltregaskes.com</a><a href="https://x.com/Axylusion">X / @Axylusion</a><a href="https://www.midjourney.com/@axylusion">Midjourney / @axylusion</a><a href="https://suno.com/@axylusion">Suno / @axylusion</a></div></div></section>"""
    body += f"""
      <section class="cn-pagehead" aria-labelledby="image-rights"><div class="cn-pagehead__inner cn-about-grid__body">
        <h2 class="cn-h2" id="image-rights">Image provenance and rights</h2>
        <p>{escape(PRODUCTION)}.</p>
        <p>The gallery and homepage collection retain the recorded model and creation date for each image.</p>
        <p>{escape(RIGHTS_STATEMENT)}</p>
        <p><a href="{TERMS_URL}">Midjourney's terms of service</a> apply. Read the current terms before requesting reuse.</p>
        <p>To request permission, contact Kol through the <a href="https://koltregaskes.com">Kol's Korner website</a> or the profiles linked above.</p>
      </div></section>"""
    schema = [{"@type": "AboutPage", "@id": f"{DOMAIN}/about.html#about", "name": "About Axy Lusion", "mainEntity": {"@id": "https://koltregaskes.com/#person-kol"}}]
    return page_shell("about.html", "About | Axy Lusion", "About Kol Tregaskes and the Axy Lusion creative archive.", "About", body, schema)


def render_contact() -> str:
    email = contact_link()
    email_paragraph = f"<p>Email {email}.</p>" if email else ""
    body = f"""
      <section class="cn-pagehead"><div class="cn-pagehead__inner cn-about-grid__body cn-privacy">
        <h1 class="cn-h1">Contact</h1>
        <p class="cn-lede">Get in touch with Kol Tregaskes about Axy Lusion, collaborations or permission to use an image.</p>
        {email_paragraph}
        <p>For image enquiries, include the frame reference or gallery link and how you plan to use it.</p>
        <p>You can also reach me on <a href="https://x.com/Axylusion">X</a> or <a href="https://www.instagram.com/axylusion">Instagram</a>.</p>
      </div></section>"""
    return page_shell("contact.html", "Contact | Axy Lusion",
                      "Contact Kol Tregaskes about Axy Lusion, collaborations and image licensing.", "", body)


def render_privacy() -> str:
    inventory = read_json(ROOT / "data/privacy-inventory.json")
    providers = "".join(
        '<li><strong>' + escape(provider['name']) + '</strong> ('
        + ', '.join('<code>' + escape(host) + '</code>' for host in provider['hosts'])
        + '). ' + escape(provider['purpose'])
        + ' <a href="' + escape(provider['policy']) + '">Privacy policy</a>.</li>'
        for provider in inventory['providers']
    )
    history = "".join(
        '<li><time datetime="' + escape(entry['date']) + '">'
        + fmt_date_long(entry['date']) + '</time>: ' + escape(entry['change']) + '</li>'
        for entry in inventory['history']
    )
    body = f"""
      <section class="cn-pagehead"><div class="cn-pagehead__inner cn-about-grid__body cn-privacy">
        <span class="cn-kicker">About this site</span><h1 class="cn-h1">Privacy</h1>
        <p>Last updated: <time datetime="{escape(inventory['last_updated'])}">{fmt_date_long(inventory['last_updated'])}</time>.</p>
        <h2 class="cn-h3">Who runs Axy Lusion</h2>
        <p>I am Kol Tregaskes. I run this creative portfolio as an individual and am the controller responsible for personal information I handle through it. For a privacy question or request, use the contact links on the <a href="contact.html">Contact page</a>, including <a href="https://x.com/Axylusion">X</a> or <a href="https://www.instagram.com/axylusion">Instagram</a>. Contacting me on a social platform also involves that platform.</p>
        <h2 class="cn-h3">What happens when you browse</h2>
        <p>The current site has no forms, accounts or newsletter sign-up. Its scripts set no cookies and use neither localStorage nor sessionStorage. Gallery search and news filters stay in page memory and reset when you reload. Your browser may cache files in the usual way.</p>
        <p>Pages are served directly by GitHub Pages. Fonts, some images and optional analytics use the providers below. Each request gives the provider your IP address, user agent (browser details), the requested file and the time of the request. A referrer may also be sent, depending on your browser and referrer policy; cross-site requests from pages using this site's strict-origin-when-cross-origin policy normally send only the site's origin, not the full page address.</p>
        <ul>{providers}</ul>
        <p>I use these services to display and protect the portfolio, relying on my legitimate interests in running a working, secure website. The provider policies below describe how each service retains information. Providers may process information outside the UK; their policies explain their own practices, retention and transfer arrangements. I do not promise a particular retention period or UK-only processing.</p>
        <p>Cloudflare provides DNS and the R2 image service. A Cloudflare proxy for page traffic is only proposed and awaits Kol's approval; it is not the current page-serving setup.</p>
        <h2 class="cn-h3">External links and media</h2>
        <p>Links lead to Kol's other websites, social profiles, creative tools, news sources and ElevenLabs music listings and licence pages. These include X, Instagram, YouTube, TikTok, Midjourney, Suno and GitHub. When you follow a link, the destination's privacy practices apply.</p>
        <p>There are no embedded social feeds, audio players or video players on the current pages. Music and video links take you to the external provider.</p>
        <h2 class="cn-h3">Analytics and newsletter</h2>
        <p>When enabled, GoatCounter measures page use so I can understand which parts of the portfolio people visit. It processes the page path, referral, browser and screen information to produce aggregate counts. GoatCounter says it sets no visitor cookies and does not retain IP addresses or full browser user agents. See <a href="https://www.goatcounter.com/help/privacy">GoatCounter's privacy policy</a> for its processing and retention details.</p>
        <p>There is currently no newsletter subscription or email sending service connected to this site.</p>
        <h2 class="cn-h3">Your rights and complaints</h2>
        <p>Under UK GDPR, you can ask for access to personal information held about you and for inaccurate information to be corrected. Depending on the circumstances, you can ask for deletion or restriction, object to processing (including processing based on legitimate interests), or request portability. Where processing relies on consent, you can withdraw it. These rights have conditions and do not all apply to every type of processing.</p>
        <p>Use the Contact page routes above to make a request. You can also <a href="https://ico.org.uk/make-a-complaint/">complain to the Information Commissioner's Office (ICO)</a>, the UK's data protection regulator.</p>
        <h2 class="cn-h3">Change history</h2>
        <ul>{history}</ul>
      </div></section>"""
    return page_shell("privacy.html", "Privacy | Axy Lusion",
                      "How Axy Lusion uses hosting, image delivery, external links and optional analytics.", "", body)


def render_alist(snapshot: dict | None = None) -> str:
    # Rankings withdrawn pending permission: rooms-os-hub #615 and #1508.
    return holding_page("a-list.html")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--page",
        choices=("all", "home", "news", "gallery", "about", "blog", "privacy", "contact"),
        default="all",
        help="Render every cinematic page or a selected page without migrating data.",
    )
    args = parser.parse_args()

    if args.page in ("privacy", "contact"):
        render = render_privacy if args.page == "privacy" else render_contact
        write_page(ROOT / f"{args.page}.html", render())
        print(f"Rendered the {args.page} page.")
        return

    if args.page in ("about", "blog"):
        render = render_about if args.page == "about" else render_blog
        write_page(ROOT / f"{args.page}.html", render(load_gallery_for_render()))
        print(f"Rendered the {args.page} page.")
        return

    if args.page == "home":
        gallery_items = load_gallery_for_render()
        home_items = read_json(ROOT / "data" / "homepage-gallery.json")["items"]
        write_page(ROOT / "index.html", render_home(gallery_items, home_items))
        print("Rendered the homepage.")
        return

    if args.page == "gallery":
        gallery_items = load_gallery_for_render()
        write_gallery(gallery_items)
        print("Rendered the gallery page.")
        return

    if args.page == "news":
        gallery_items = load_gallery_for_render()
        write_page(ROOT / "news.html", render_news(gallery_items))
        print("Rendered the scheduled news page.")
        return

    gallery_items, home_items = load_and_migrate_gallery()
    write_page(ROOT / "index.html", render_home(gallery_items, home_items))
    write_gallery(gallery_items)
    write_page(ROOT / "news.html", render_news(gallery_items))
    write_page(ROOT / "blog.html", render_blog(gallery_items))
    write_page(ROOT / "about.html", render_about(gallery_items))
    write_page(ROOT / "privacy.html", render_privacy())
    write_page(ROOT / "contact.html", render_contact())
    # No snapshot is read, including on the default full render (#615, #1508).
    for path, html in holding_outputs().items():
        write_page(path, html)
    print("Rendered cinematic pages and migrated gallery metadata.")


if __name__ == "__main__":
    main()
