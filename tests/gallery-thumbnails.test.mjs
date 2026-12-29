import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { test } from "node:test";
import { chromium } from "playwright";

const site = "https://axylusion.com";
const images = "https://pub-7bea5d72ad544bb685e1335d2e6bdd10.r2.dev";
const gallery = await readFile("gallery.html", "utf8");
const css = await readFile("cinematic.css", "utf8");
const script = await readFile("scripts/gallery.js", "utf8");
const viewer = await readFile("scripts/viewer.js", "utf8");
const archive = await readFile("data/gallery-archive.json", "utf8");
const webp = await readFile("images/homepage/83eadd67-309b-4734-a5d5-10dd3fef18d0-640.webp");

test("thumbnail failures fall back to the original without a CORS preflight", async () => {
  const browser = await chromium.launch({ channel: process.env.PLAYWRIGHT_CHANNEL || (process.env.CI ? undefined : "msedge") });
  try {
    for (const [status, originalStatus] of [[200, 200], [404, 200], [404, 404], [503, 200]]) {
      const page = await browser.newPage({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 });
      const initialCard = page.locator(".cn-gallery-card").first();
      const initialImage = initialCard.locator("img");
      const requests = [];
      await page.route("**/*", async (route) => {
        const request = route.request();
        const url = new URL(request.url());
        if (url.origin === site && url.pathname === "/gallery.html") {
          return route.fulfill({ contentType: "text/html", body: gallery });
        }
        if (url.origin === site && url.pathname === "/cinematic.css") {
          return route.fulfill({ contentType: "text/css", body: css });
        }
        if (url.origin === site && url.pathname === "/scripts/gallery.js") {
          return route.fulfill({ contentType: "text/javascript", body: script });
        }
        if (url.origin === site && url.pathname === "/scripts/viewer.js") {
          return route.fulfill({ contentType: "text/javascript", body: viewer });
        }
        if (url.origin === images) {
          requests.push({ url: request.url(), method: request.method() });
          const mediaStatus = url.pathname.startsWith("/gallery/") ? originalStatus : status;
          return mediaStatus === 200
            ? route.fulfill({ contentType: "image/webp", body: webp })
            : route.fulfill({ status: mediaStatus, body: "" });
        }
        return route.fulfill({ status: 204 });
      });
      await page.goto(site + "/gallery.html");
      const original = await initialCard.locator("a.cn-open").getAttribute("href");
      const candidate = original.replace("/gallery/", "/thumbs/").replace(/\.png$/, "-800.webp");
      if (originalStatus === 404) {
        await initialCard.getByText("Image unavailable").waitFor();
        assert.equal(await initialImage.isHidden(), true);
      } else {
        if (status !== 200) {
          await page.waitForFunction(() => !document.querySelector(".cn-gallery-card img").hasAttribute("srcset"));
        }
        await initialImage.evaluate((image) => image.decode());
      }
      assert.equal(requests.some((request) => request.url === candidate && request.method === "GET"), true);
      assert.equal(requests.some((request) => request.method !== "GET"), false);
      assert.equal(requests.filter((request) => request.url === original).length, status === 200 ? 0 : 1);
      if (status === 200) {
        await initialCard.locator("a.cn-open").click();
        await page.getByRole("button", { name: "View full size" }).click();
        await page.waitForFunction((url) => document.querySelector(".cn-viewer img").src === url, original);
        // While a picture is open the address names it, so the address bar can be shared.
        const frame = await initialCard.getAttribute("id");
        assert.equal(page.url(), site + "/gallery.html#" + frame);
      }
      await page.close();
    }
  } finally {
    await browser.close();
  }
});

test("archive loads on demand and supports search, more results and direct frame links", async () => {
  const browser = await chromium.launch({ channel: process.env.PLAYWRIGHT_CHANNEL || (process.env.CI ? undefined : "msedge") });
  try {
    const page = await browser.newPage();
    let archiveRequests = 0;
    await page.route("**/*", (route) => {
      const {pathname} = new URL(route.request().url());
      if (pathname === "/gallery.html") return route.fulfill({contentType: "text/html", body: gallery});
      if (pathname === "/cinematic.css") return route.fulfill({contentType: "text/css", body: css});
      if (pathname === "/scripts/gallery.js") return route.fulfill({contentType: "text/javascript", body: script});
      if (pathname === "/data/gallery-archive.json") {
        archiveRequests += 1;
        return route.fulfill({contentType: "application/json", body: archive});
      }
      if (pathname.startsWith("/thumbs/")) return route.fulfill({contentType: "image/webp", body: webp});
      return route.fulfill({status: 204});
    });
    await page.goto(site + "/gallery.html");
    assert.equal(archiveRequests, 0);
    const search = page.getByRole("searchbox");
    assert.equal(await page.locator(".cn-gallery-card").count(), 24);
    await page.getByRole("button", {name: "Load 24 more"}).click();
    await page.waitForFunction(() => document.querySelectorAll(".cn-gallery-card").length === 48);
    await search.fill("no-matching-frame-in-this-archive");
    await page.getByText("No frames match your search and filters.").waitFor();
    assert.equal(await page.locator("[data-gallery-count]").isVisible(), false);
    await page.getByRole("button", {name: "Reset filters", exact: true}).click();
    await page.waitForFunction(() => document.querySelectorAll(".cn-gallery-card").length === 24);
    assert.equal(archiveRequests, 1);
    await page.goto(site + "/gallery.html#frame-f1410");
    await page.locator("#frame-f1410").waitFor();
    assert.equal(await page.locator(".cn-gallery-card").count(), 25);
  } finally {
    await browser.close();
  }
});
