// Visitor-facing regressions found in the December 2026 review.
// Every test here fails on the tree before the fix and passes after it.
// Browser tests are offline: the site is served from this checkout and all
// third-party requests are answered locally, as in gallery-thumbnails.test.mjs.
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { existsSync } from "node:fs";
import { createRequire } from "node:module";
import { extname, resolve, sep } from "node:path";
import { test } from "node:test";
import { chromium } from "playwright";

const root = resolve(".");
const site = "https://axylusion.com";
const images = "https://pub-7bea5d72ad544bb685e1335d2e6bdd10.r2.dev";
const read = (name) => readFile(resolve(root, name), "utf8");
const webp = await readFile("images/homepage/83eadd67-309b-4734-a5d5-10dd3fef18d0-640.webp");
const mime = { ".html": "text/html", ".css": "text/css", ".js": "text/javascript", ".json": "application/json",
  ".svg": "image/svg+xml", ".webp": "image/webp", ".woff2": "font/woff2", ".png": "image/png" };

const launch = () => chromium.launch({ channel: process.env.PLAYWRIGHT_CHANNEL || (process.env.CI ? undefined : "msedge") });

// Serve this checkout as https://axylusion.com and record every image request made to storage.
async function openSite(browser, path, options = {}) {
  const context = await browser.newContext({ viewport: { width: 1280, height: 900 }, ...options });
  const media = [];
  await context.route("**/*", async (route) => {
    const url = new URL(route.request().url());
    if (url.origin === images) {
      media.push(url.pathname);
      return route.fulfill({ contentType: "image/webp", body: webp });
    }
    if (url.origin !== site) return route.fulfill({ status: 204, body: "" });
    const file = resolve(root, "." + (url.pathname === "/" ? "/index.html" : decodeURIComponent(url.pathname)));
    if (!file.startsWith(root + sep) || !existsSync(file)) return route.fulfill({ status: 404, body: "" });
    return route.fulfill({ contentType: mime[extname(file)] || "application/octet-stream", body: await readFile(file) });
  });
  const page = await context.newPage();
  page.setDefaultTimeout(Number(process.env.VISITOR_TEST_TIMEOUT) || 15000);
  await page.goto(site + path);
  return { context, page, media };
}

const viewerCount = (page) => page.locator("[data-viewer-count]").textContent();
const viewerRef = (page) => page.locator(".cn-viewer__facts dd").nth(2).textContent();
const waitForCount = (page, pattern) => page.waitForFunction(
  (source) => new RegExp(source).test(document.querySelector("[data-viewer-count]").textContent), pattern.source);

test("the viewer steps through the whole archive with buttons and arrow keys", async () => {
  const browser = await launch();
  try {
    const { page } = await openSite(browser, "/gallery.html");
    const total = (await page.locator("[data-gallery-count]").textContent()).match(/of ([\d,]+) frames/)[1];
    const firstCard = page.locator(".cn-gallery-card").first();
    const firstId = await firstCard.getAttribute("id");
    await firstCard.locator("a.cn-open").click();

    // The count covers every frame in the archive, not only the 24 drawn on the page.
    await waitForCount(page, new RegExp(`^1 / ${total}$`));
    assert.ok(Number(total.replace(/,/g, "")) > 1000, "the archive should hold more than a page of frames");
    assert.equal(await page.getByRole("button", { name: "Previous picture" }).isDisabled(), true);
    assert.equal(page.url(), `${site}/gallery.html#${firstId}`);

    const firstRef = await viewerRef(page);
    await page.keyboard.press("ArrowRight");
    const secondRef = await viewerRef(page);
    assert.notEqual(secondRef, firstRef);
    assert.equal(await viewerCount(page), `2 / ${total}`);
    // The address names the picture on screen, so it can be copied or shared from the address bar.
    assert.equal(page.url(), `${site}/gallery.html#frame-${secondRef.toLowerCase()}`);

    await page.getByRole("button", { name: "Previous picture" }).click();
    assert.equal(await viewerRef(page), firstRef);
    await page.keyboard.press("ArrowLeft");
    assert.equal(await viewerRef(page), firstRef, "the first picture has nothing before it");

    // Walk past the 24 frames on the page into the archive, then close.
    for (let index = 0; index < 30; index += 1) await page.getByRole("button", { name: "Next picture" }).click();
    assert.equal(await viewerCount(page), `31 / ${total}`);
    const lastRef = (await viewerRef(page)).toLowerCase();
    assert.match(await page.locator("[data-viewer-announce]").textContent(), new RegExp(`31 of ${total}`));
    await page.keyboard.press("Escape");

    // Closing puts the picture last seen into the grid and returns focus to it.
    await page.waitForFunction((id) => document.activeElement.closest(".cn-gallery-card")?.id === id, "frame-" + lastRef);
    assert.equal(await page.locator(".cn-gallery-card").count(), 48);
    assert.equal(page.url(), site + "/gallery.html");
  } finally {
    await browser.close();
  }
});

test("the viewer follows the current search and the Back button closes it", async () => {
  const browser = await launch();
  try {
    const { page } = await openSite(browser, "/gallery.html");
    await page.getByRole("searchbox").fill("neon");
    await page.waitForFunction(() => /of \d+ frames/.test(document.querySelector("[data-gallery-count]").textContent));
    const matches = (await page.locator("[data-gallery-count]").textContent()).match(/of ([\d,]+) frames/)[1];
    assert.ok(Number(matches) > 24 && Number(matches) < 1000);
    await page.locator(".cn-gallery-card a.cn-open").first().click();
    await waitForCount(page, new RegExp(`^1 / ${matches}$`));
    await page.goBack();
    await page.waitForFunction(() => !document.querySelector("dialog.cn-viewer").open);
    assert.equal(page.url(), site + "/gallery.html");
  } finally {
    await browser.close();
  }
});

test("a link to one frame opens that picture, and its link can be copied", async () => {
  const browser = await launch();
  try {
    const { context, page } = await openSite(browser, "/gallery.html#frame-f1410");
    await context.grantPermissions(["clipboard-read", "clipboard-write"], { origin: site });
    await page.waitForFunction(() => document.querySelector("dialog.cn-viewer")?.open);
    assert.equal(await viewerRef(page), "F1410");
    await waitForCount(page, /^[\d,]+ \/ [\d,]+$/);

    await page.getByRole("button", { name: "Copy link" }).click();
    await page.getByRole("button", { name: "Link copied" }).waitFor();
    assert.equal(await page.evaluate(() => navigator.clipboard.readText()), site + "/gallery.html#frame-f1410");

    // A picture opened from its own link has no gallery entry behind it: closing stays on the site.
    await page.getByRole("button", { name: "Close" }).click();
    await page.waitForFunction((address) => location.href === address, site + "/gallery.html");
    assert.equal(await page.evaluate(() => document.activeElement.closest(".cn-gallery-card")?.id), "frame-f1410");
  } finally {
    await browser.close();
  }
});

test("a sideways swipe moves on, and flicking through does not download every original", async () => {
  const browser = await launch();
  try {
    const { page, media } = await openSite(browser, "/gallery.html", { viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true });
    await page.locator(".cn-gallery-card a.cn-open").first().click();
    await waitForCount(page, /^1 \/ [\d,]+$/);
    const swipe = (from, to) => page.evaluate(([startX, endX]) => {
      const stage = document.querySelector(".cn-viewer__stage");
      const touch = (x) => new Touch({ identifier: 1, target: stage, clientX: x, clientY: 300 });
      stage.dispatchEvent(new TouchEvent("touchstart", { touches: [touch(startX)], changedTouches: [touch(startX)], bubbles: true }));
      stage.dispatchEvent(new TouchEvent("touchend", { touches: [], changedTouches: [touch(endX)], bubbles: true }));
    }, [from, to]);
    await page.waitForFunction(() => /\/gallery\/.+\.png$/.test(document.querySelector(".cn-viewer img").src));
    const originalsSeen = () => new Set(media.filter((path) => path.startsWith("/gallery/"))).size;
    const before = originalsSeen();
    for (let index = 0; index < 6; index += 1) await swipe(320, 60);
    assert.match(await viewerCount(page), /^7 \/ /);
    await swipe(60, 320);
    assert.match(await viewerCount(page), /^6 \/ /);
    // Only the picture the visitor settles on fetches its multi-megabyte original.
    await page.waitForFunction(() => /\/gallery\/.+\.png$/.test(document.querySelector(".cn-viewer img").src));
    const originals = originalsSeen() - before;
    assert.equal(originals, 1, `seven steps fetched ${originals} originals`);
  } finally {
    await browser.close();
  }
});

test("Escape closes the phone menu after focus has left the header", async () => {
  const browser = await launch();
  try {
    for (const path of ["/index.html", "/music.html"]) {
      const { context, page } = await openSite(browser, path, { viewport: { width: 390, height: 844 } });
      const button = page.locator("[data-site-menu-button]");
      await button.click();
      assert.equal(await button.getAttribute("aria-expanded"), "true");
      await page.locator("main a[href]").first().focus();
      await page.keyboard.press("Escape");
      assert.equal(await button.getAttribute("aria-expanded"), "false", path);
      assert.equal(await page.evaluate(() => document.activeElement.hasAttribute("data-site-menu-button")), true, path);
      await context.close();
    }
  } finally {
    await browser.close();
  }
});

test("news and tool filters tell screen-reader users what changed", async () => {
  const browser = await launch();
  try {
    const news = await openSite(browser, "/news.html");
    const newsStatus = news.page.locator("[data-news-status]");
    assert.equal(await newsStatus.getAttribute("role"), "status");
    assert.equal(await newsStatus.textContent(), "", "nothing is announced before a filter is used");
    await news.page.getByRole("searchbox").fill("no-such-headline-in-any-digest");
    assert.equal(await newsStatus.textContent(), "No stories match the current filters.");
    await news.page.getByRole("button", { name: "Clear filters" }).click();
    assert.match(await newsStatus.textContent(), /^Filters cleared\. Showing all \d+ days of news\.$/);

    const tools = await openSite(browser, "/tools.html");
    const video = tools.page.locator('.tool-filter-link[data-filter="video"]');
    assert.equal(await tools.page.locator('.tool-filter-link[aria-current="true"]').getAttribute("data-filter"), "all");
    await video.click();
    assert.equal(await video.getAttribute("aria-current"), "true");
    assert.equal(await tools.page.locator('.tool-filter-link[aria-current="true"]').count(), 1);
    assert.equal(await tools.page.locator("[data-tools-status]").textContent(), "Showing Video tools only.");
  } finally {
    await browser.close();
  }
});

test("older pages keep their heading inside main and name each navigation landmark", async (t) => {
  const pages = ["music.html", "videos.html", "tools.html", "blog-welcome.html"];
  for (const name of pages) {
    const html = await read(name);
    const main = html.indexOf("<main");
    const heading = html.indexOf("<h1");
    assert.ok(main !== -1 && main < heading && heading < html.indexOf("</main>"), `${name}: the h1 sits outside <main>`);
    for (const nav of html.match(/<nav\b[^>]*>/g)) assert.match(nav, /aria-label="[^"]+"/, `${name}: unnamed ${nav}`);
    const primary = html.slice(html.indexOf('id="site-menu"'), html.indexOf("</nav>", html.indexOf('id="site-menu"')));
    assert.match(primary, /href="store\.html"/, `${name}: Store is missing from the primary navigation`);
  }
  // With axe-core installed (as in the Launch contract workflow), prove it in a browser too.
  let axe;
  try { axe = await readFile(createRequire(import.meta.url).resolve("axe-core/axe.min.js"), "utf8"); } catch { return t.diagnostic("axe-core not installed; structural checks only"); }
  const browser = await launch();
  try {
    for (const name of pages) {
      const { context, page } = await openSite(browser, "/" + name);
      await page.waitForLoadState("networkidle");
      await page.evaluate(axe);
      const found = await page.evaluate(async () => (await axe.run(document, { runOnly: ["region", "landmark-unique", "landmark-one-main"] })).violations.map((v) => v.id));
      assert.deepEqual(found, [], name);
      await context.close();
    }
  } finally {
    await browser.close();
  }
});

test("pages show published thumbnails and self-hosted fonts, never multi-megabyte originals", async () => {
  for (const name of ["about.html", "blog.html", "news.html", "contact.html", "privacy.html", "store.html", "index.html", "gallery.html"]) {
    const html = await read(name);
    assert.doesNotMatch(html, /fonts\.googleapis\.com\/css/, `${name} loads fonts from Google`);
    assert.match(html, /href="fonts\/fonts\.css"/, `${name} should use the self-hosted fonts`);
    // Originals may be linked (href) for the full-size view, but never drawn as an image or background.
    const drawn = html.match(/(?:\ssrc="|url\((?:&quot;|["'])?)https:\/\/pub-[a-z0-9]+\.r2\.dev\/gallery\/[^"')&]+\.png/g) || [];
    assert.deepEqual(drawn, [], `${name} draws a full-size original`);
  }
});

test("short social links are named by the letters on screen (WCAG 2.5.3 Label in Name)", async () => {
  for (const name of ["index.html", "gallery.html", "about.html", "blog.html", "news.html", "contact.html", "privacy.html", "store.html"]) {
    const links = [...(await read(name)).matchAll(/<a\b[^>]*aria-label="([^"]+)"[^>]*>([^<]+)<\/a>/g)];
    assert.ok(links.length >= 12, `${name}: expected the header and footer social links`);
    for (const [, label, text] of links) {
      assert.ok(label.toLowerCase().startsWith(text.trim().toLowerCase()), `${name}: "${text}" is announced as "${label}"`);
    }
  }
});

test("the gallery model filter is announced by the words it shows (WCAG 2.5.3 Label in Name)", async () => {
  const html = await read("gallery.html");
  const select = html.match(/<select id="gallery-model"[^>]*>(.*?)<\/select>/s);
  assert.ok(select, "gallery.html should have the model filter");
  const options = [...select[1].matchAll(/<option\b([^>]*)>([^<]+)<\/option>/g)];
  assert.ok(options.length >= 4, "expected All models plus the three Midjourney versions");
  for (const [, attributes, text] of options) {
    const label = attributes.match(/aria-label="([^"]+)"/)?.[1];
    if (label) assert.ok(label.toLowerCase().includes(text.trim().toLowerCase()), `"${text}" is announced as "${label}"`);
    if (/^MJ\b/.test(text)) assert.match(label || "", /Midjourney/, `"${text}" is never spelled out for a screen reader`);
  }
});

test("gallery pictures are described by title and scene, not prompt syntax", async () => {
  const markup = (await read("gallery.html")) + JSON.parse(await read("data/gallery-archive.json")).join("");
  const labels = [...markup.matchAll(/\s(?:alt|aria-label)="([^"]*)"/g)].map((match) => match[1]);
  assert.ok(labels.length > 3000);
  const noisy = labels.filter((label) => /\|\s*by Kol Tregaskes|#kt\w+|::\d/i.test(label));
  assert.deepEqual(noisy.slice(0, 3), [], `${noisy.length} labels read out prompt syntax`);
  assert.ok(labels.some((label) => label.startsWith("Galactic Gateway: Minimalist movie still, a pilot in a streamlined futuristic suit")));
});

test("the tools directory does not send visitors to dead, discontinued or unrelated sites", async () => {
  const html = await read("tools.html");
  const hosts = [...html.matchAll(/<a href="https?:\/\/([^/"]+)[^"]*"[^>]*class="tool-card/g)].map((match) => match[1]);
  assert.ok(hosts.length > 30);
  // Each was checked at source on 29 December 2026; see REPORT.md for the evidence.
  const retired = {
    "www.reveimage.com": "an unrelated Hong Kong photo studio, not Reve",
    "openai.com": "Sora is discontinued and ChatGPT lives at chatgpt.com",
    "chat.openai.com": "redirects to chatgpt.com",
    "grok.x.ai": "lands on a corporate site, not Grok",
    "www.remove.bg": "shut down; redirects to Canva",
    "notebooklm.google": "renamed Gemini Notebook at notebook.google",
    "www.freepik.com": "renamed Magnific",
    "magnific.ai": "redirects to www.magnific.com",
    "koltregaskes.github.io": "the hub moved to theairesourcehub.com",
  };
  for (const [host, why] of Object.entries(retired)) assert.ok(!hosts.includes(host), `${host}: ${why}`);
  assert.doesNotMatch(html, /<strong>(?:Sora|Reve Image|Remove\.bg|Topaz Photo AI|NotebookLM)<\/strong>/);
});

test("security.txt, llms.txt and the live parity list describe what is really published", async () => {
  const expires = (await read(".well-known/security.txt")).match(/^Expires: (.+)$/m);
  assert.ok(expires, "RFC 9116 requires an Expires field");
  const days = (Date.parse(expires[1]) - Date.now()) / 86400000;
  assert.ok(days > 0, "security.txt has expired; renew it");
  assert.ok(days < 366, "RFC 9116 recommends an expiry less than a year ahead");

  const llms = await read("llms.txt");
  const related = llms.slice(llms.indexOf("## Related sites"), llms.indexOf("## Contact"));
  assert.equal((related.match(/^- \[[^\]]+\]\(https:\/\/[^)]+\)/gm) || []).length, 3, "related sites need links");
  assert.doesNotMatch(llms, /Licensable/, "the Store page makes no licensing promise");

  const published = new Set(JSON.parse(await read("data/public-files.json")).files);
  const extra = (await read("scripts/check-live-parity.py")).match(/^EXTRA = \{([^}]+)\}/m)[1].match(/"[^"]+"/g).map((name) => name.slice(1, -1));
  assert.deepEqual(extra.filter((name) => !published.has(name)), [], "the parity check requests files the site never publishes");
});

test("full size, data saving and a slow clipboard do not leak into the next picture", async () => {
  const browser = await launch();
  try {
    const { context, page, media } = await openSite(browser, "/index.html");
    await context.addInitScript(() => {
      Object.defineProperty(navigator, "connection", { configurable: true, value: { saveData: true } });
      const pending = [];
      window.finishCopy = () => pending.splice(0).forEach((done) => done());
      Object.defineProperty(navigator, "clipboard", { configurable: true,
        value: { writeText: () => new Promise((done) => pending.push(done)) } });
    });
    await page.goto(site + "/gallery.html");
    const originals = () => media.filter((path) => path.startsWith("/gallery/")).length;
    const next = page.getByRole("button", { name: "Next picture" });
    await page.locator(".cn-gallery-card a.cn-open").first().click();
    await waitForCount(page, /^1 \/ [\d,]+$/);
    await next.click();

    await page.getByRole("button", { name: "View full size" }).click();
    assert.equal(await next.isDisabled(), true, "Next is enabled in full size but does nothing there");
    assert.equal(await page.getByRole("button", { name: "Previous picture" }).isDisabled(), true);
    await page.getByRole("button", { name: "Show details" }).click();
    assert.equal(await next.isDisabled(), false);

    // Close while still in full size, then open another picture on a data-saving connection.
    await page.getByRole("button", { name: "View full size" }).click();
    await page.getByRole("button", { name: "Close" }).click();
    await page.waitForFunction(() => !document.querySelector("dialog.cn-viewer").open);
    const before = originals();
    await page.locator(".cn-gallery-card a.cn-open").nth(3).click();
    await page.waitForTimeout(800);
    assert.equal(originals(), before, "data saving was ignored after closing in full size");

    await page.getByRole("button", { name: "Copy link" }).click();
    await next.click();
    await page.evaluate(() => window.finishCopy());
    await page.waitForTimeout(200);
    assert.equal(await page.locator("[data-viewer-link]").textContent(), "Copy link", "another picture claims to be copied");
  } finally {
    await browser.close();
  }
});
