# Axy Lusion

This repository contains the Axy Lusion creative portfolio site: a static website for AI artwork, music, video, news, blog posts, and creative tool coverage.

## What the Site Includes

- A cinematic homepage with a hero feature and latest-image scroll experience
- A full gallery backed by `data/gallery.json`
- Dedicated pages for music, video, blog, news, tools, and about content
- Archived Decap CMS shell files kept offline in a private offline archive (path kept off GitHub) pending any future authenticated editorial workflow

## Stack

- Plain HTML, CSS, and JavaScript
- No framework; a small Python build updates search metadata, sitemap and RSS
- Static hosting friendly
- Gallery/media data stored in `data/gallery.json`

**Preview Path:** [koltregaskes.github.io/axylusion](https://koltregaskes.github.io/axylusion)

**Intended Production Domain:** `https://axylusion.com`

## Local Preview

Before committing content changes, run:

```powershell
python scripts/build-seo.py
python scripts/check-seo.py
python scripts/validate-site.py
```

`build-seo.py` discovers indexable public HTML, adds per-page social cards
and JSON-LD, and generates `sitemap.xml` and `feed.xml`. RSS includes up to 50
non-empty indexed digests and their deduplicated source stories. Item GUIDs are
stable URLs and publication dates come from the digest, never build time.
`--check` fails CI if tracked output has gone stale. The refresh pipeline runs
the generator after rendering, and both HTML renderers use the same metadata.

The Mac publisher copies digests from the central news export at
`~/Repos/websites/_pipeline-output/axylusion/news-digests/`. The news page
and RSS use the same digest index. The scheduled RSS freshness check checks
the latest indexed issue against the site's 36-hour publishing interval.

The gallery image sitemap uses durable image URLs already recorded in the site.
Midjourney URLs excluded by the renderer are excluded from the sitemap too.
The default social card is `images/social-default.png`, a real 1200x630 PNG.

Run a local static server from the repo root, for example:

```bash
python -m http.server 4173
```

Then open [http://127.0.0.1:4173/index.html](http://127.0.0.1:4173/index.html).

## Project Structure

- `index.html` - homepage and latest-image showcase
- `gallery.html` - searchable gallery
- `blog.html` - blog landing page and editorial entry point
- `news.html` - news landing page
- `music.html` / `videos.html` / `tools.html` - supporting sections
- `data/gallery.json` - gallery source data
- `styles.css` - shared site styling
- `content/` - editable markdown content
- `news-digests/` - news source material used by the site
- `scripts/refresh-site-data.ps1` - local refresh pipeline for homepage/news refresh and A-List withdrawal checks
- `scripts/run-scheduled-refresh.ps1` - scheduled entrypoint for morning full refresh and evening news-only refresh
- `scripts/run-smoke-test.ps1` - local browser smoke-test wrapper for the public pages
- `scripts/migrate-images.py` - repoint expired Midjourney CDN media to repo-local hosting or Cloudflare R2
- `scripts/rebuild-homepage-gallery.py` - repoint homepage gallery items from `data/gallery.json`
- `scripts/smoke-test-site.mjs` - browser smoke test for key public pages
- Content flows, runbooks and launch notes are kept in the maintainer's private project notes, not in this repo

## Publishing Notes

- The site is designed to be deployed as a static website.
- If you use GitHub Pages or another static host, make sure the custom domain and DNS are configured there rather than in the source files.
- The old Decap CMS shell has been removed from the public site until a real authenticated editorial workflow exists. The archived shell files are stored offline under a private offline archive (path kept off GitHub).
- Media uploads for the old CMS shell were configured to land in `images/uploads/`.
- The current public site is driven by static HTML, `news-digests`, and JSON payloads rather than automatic markdown-to-page rendering from `content/`.
- Local unattended refresh is now registered through the central website scheduler:
  - `Websites-AxyLusion-Refresh-Morning` at `07:20`
  - `Websites-AxyLusion-Refresh-Evening` at `19:20`

## Links

- Main website: [koltregaskes.com](https://koltregaskes.com)
- X: [@Axylusion](https://x.com/Axylusion)
- Instagram: [@axylusion](https://www.instagram.com/axylusion)
- YouTube: [@AxyLusion](https://www.youtube.com/@AxyLusion)
- TikTok: [@axylusion](https://www.tiktok.com/@axylusion)

## Launch security code (hub #1508)

The supplied origin is GitHub Pages with Cloudflare DNS. Pages ignores
`_headers`; that file is an unused generated mirror. The intended policy lives
in `cloudflare-response-headers.json`, including an enforced CSP aligned with
the HTML meta CSP, DENY framing, and HSTS without includeSubDomains/preload.
Only the meta CSP is supplied by the current HTML; neither header file changes
live responses. The Cloudflare proposal has not been applied.

See [Hosting and security headers](docs/HOSTING-SECURITY.md) for the exact
approval-ready Transform Rule, current limitations and curl acceptance checks.
Kol must approve provider, proxy or hosting changes before they are applied.
Run `python -B scripts/meta_csp.py` to check the proposal, unused mirror,
documentation example and every meta CSP. After a policy edit, regenerate with
`python -B scripts/meta_csp.py --write` and update the documented JSON example.

`npm ci --ignore-scripts` installs the lockfile; `npm audit --audit-level=low`
fails on all reported severities. `scripts/scan-source-secrets.py` scans tracked
text with redacted output, excluding environment files and binaries, not history.
`scripts/check-external-links.py` performs a bounded external crawl and treats
all network errors, non-404/410 HTTP errors and insecure destinations as unverified warnings requiring review. Only confirmed HTTP 404/410 fail the link gate. Unverified results are not successful destination checks.
No form handler, payment or store setup is added by these changes.
### Public security boundary

The generated privacy notice is `privacy.html`; its provider inventory and dated
change history are in `data/privacy-inventory.json`. Render it with
`python -B scripts/render-cinematic-site.py --page privacy`, then run
`python -B scripts/build-seo.py`. Existing shared navigation links the notice
from every static footer. `python -B scripts/privacy_check.py` checks resource
hosts and storage in the allowlisted HTML/CSS/JS and runtime JSON. Its negative
controls are `python -B scripts/test-privacy.py`. This is an offline static guard,
not proof of browser requests, provider settings or current legal acceptance.

`python -B scripts/build-public.py --output <new-directory>` prepares an exact
allowlisted Pages artifact. `data/public-files.json` names the public files;
only dated Markdown files in the digest manifest extend that list. It excludes
`content/` (including `publish: false` drafts), docs, unused legacy scripts and
build sources. Active browser JavaScript under `scripts/` is included explicitly.
CI checks this artifact but does not deploy it. The current branch/root Pages
publishing route does not enforce this allowlist, and `.nojekyll` does not hide
source files. Before using it publicly, the existing owner must obtain approval
for the Pages publishing change, configure deployment of this artifact only,
and verify that old source URLs are unavailable. No hosting settings are changed
by this code. Excluding files from Pages does not make tracked source private in
the public GitHub repository; unapproved source needs a separate private archive
decision. Do not treat a source `publish: false` field as access control.

The current source is a static site: gallery cards are built into HTML and the
news page fetches checked-in news JSON. There is no form submission handler,
Worker/API endpoint, account session, newsletter subscription backend or payment
handler in this repository.
External store and social links are provider destinations, not local handlers.
This bounded code review does not accept future newsletter, analytics or store
backends. Those need their own input validation, consent, abuse and privacy review.
The secret scan covers tracked text only, now including Stripe, Slack and Google
key formats, with synthetic positive and negative admission checks. Environment
files, binaries, symlinks and Git history remain outside its coverage.
The Cloudflare response-header payload remains unapplied. No CSP reporting
collector is configured. Meta CSP enforcement does not establish live headers.
Actual header application depends on the approved hosting/proxy route and requires
provider-side readback; this code does not change DNS or hosting settings.
### Live acceptance readback

Run `python scripts/check-live-parity.py --ref origin/main` after fetching main
and confirming its existing Pages deployment succeeded. It freezes the commit
and compares every HTML route plus SEO files, scripts, styles and gallery data
against unauthenticated HTTPS responses. It prints SHA-256 evidence and a small
public response-header inventory. A mismatch can mean a deployment still in
progress; it never changes DNS, provider settings or source to hide the mismatch.
The dispatch-only Live main parity workflow uses the same checker. Third-party
media, mailbox receipt, analytics delivery and future hosting acceptance remain
separate checks. Default TLS certificate validation stays enabled.

The A-List is withdrawn pending publishing permission (hub #615 and #1508).
Its eight old routes are noindex holding pages. Acquisition and sync entrypoints
explicitly skip all work; their legacy implementations are retained for restoration.
Do not restore the archived snapshots to this public repository without permission.

### Homepage thumbnails, sitemap dates and analytics

After changing the curated images in `data/homepage-gallery.json`, run
`python3 scripts/generate-homepage-thumbnails.py` with curl and FFmpeg installed.
Commit the WebP files for the new selection and rerender with
`python3 scripts/render-cinematic-site.py --page home`. GitHub Pages serves
these derivatives from its allowlisted artifact.

The gallery uses 400 and 800 px WebP thumbnails in the existing R2 bucket.
Before merging a change that introduces gallery IDs, run this from the repository
root with FFmpeg, curl and a current boto3 installed. Use the existing
`R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY` and optional
`R2_BUCKET_NAME` from the [R2 setup](scripts/SETUP-R2.md).

```bash
python3 scripts/generate-gallery-thumbnails.py --upload
```

Use `--dry-run` in place of `--upload` to list planned keys offline. Upload
mode lists existing keys and creates missing derivatives only. Rerunning after a
partial failure skips completed objects. Resolve failed items before merging.

After adding or changing thumbnails, run
`python3 scripts/generate-gallery-thumbnails.py --record-dimensions` and then
`python3 scripts/render-cinematic-site.py --page gallery`. Commit the dimensions
and gallery output. The recorder reads published WebP headers so desktop rows
can use each thumbnail's shape before the image loads.

A new image also needs its full-size original in the bucket, or the deploy holds it
back and names it (`scripts/check-gallery-copies.py --hold`). If the original
is missing, copy it from the Midjourney export ZIPs (set `R2_BUCKET_NAME=axylusion-media`):

```bash
python3 scripts/upload-gallery-copies.py <zips-or-folders> --id <id> --upload
python3 scripts/render-cinematic-site.py --page gallery
python3 scripts/render-cinematic-site.py --page home
python3 scripts/build-seo.py
```

Then commit and push the changed files.

Gallery cards link to the full-size image. An automatic fallback uses the
original only after a readable HTTP 404 for the selected thumbnail. The public R2
thumbnail endpoint must expose CORS on missing-object HEAD responses to
`https://axylusion.com` (and `https://www.axylusion.com` if served there).
Verify that a HEAD with the site’s `Origin` header returns both 404 and
`Access-Control-Allow-Origin`. The current `r2.dev` endpoint omits that
header on missing keys, so those cards show a gradient and keep the full-size link.
See [Cloudflare’s public bucket CORS guide](https://developers.cloudflare.com/r2/buckets/cors/).

For substantive edits to an indexable page, update its date in
`data/sitemap-lastmod.json`, then run `python3 scripts/build-seo.py`. The
sitemap also considers the latest image or digest date on dynamic routes. RSS
`lastBuildDate` records the newest item publication date.

To enable GoatCounter, register the `axylusion` site in GoatCounter and set
the GitHub Actions repository variable `AXYLUSION_GOATCOUNTER_ENABLED` to
`true`. Run the Pages workflow and verify a page view in the GoatCounter
dashboard. The build loads analytics when the variable is enabled. No API key
is needed. [GoatCounter setup](https://www.goatcounter.com/help/start)

## News pages

`scripts/render-cinematic-site.py --page news` writes any new day first (`scripts/build-news.py`, local Ollama),
then renders `news.html`, `news/` day and story pages, and the checked edition records
in `data/news/`. The writer reads the publisher’s page or post. A separate model checks
headline, summary and practical context against exact source quotes. The builder rejects missing or
inexact quotes and records excluded items under `left_out`. Reviewed editions use their
own source-check note. The front page lists only days with checked stories. Its checked-to
date comes from the most recent completed edition, including days with no new stories.

The existing freshness workflow checks the public RSS and assigns an alert to the
repository owner after two days without a fresh checked edition. The date of a digest
that is still awaiting checks does not count as fresh.

On Windows, run `scripts/refresh-site-data.ps1 -SkipAList -PublishDryRun` in an isolated
checkout to list generated publishing candidates. The dry run does not stage, commit or
push. `scripts/test-news.py --live URL` checks a published page.
