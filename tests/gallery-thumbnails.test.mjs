import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { test } from "node:test";
import { chromium } from "playwright";

const site = "https://axylusion.com";
const images = "https://pub-7bea5d72ad544bb685e1335d2e6bdd10.r2.dev";
const gallery = await readFile("gallery.html", "utf8");
const css = await readFile("cinematic.css", "utf8");
const script = await readFile("scripts/gallery.js", "utf8");
const webp = await readFile("images/homepage/83eadd67-309b-4734-a5d5-10dd3fef18d0-640.webp");

test("only a readable thumbnail 404 triggers the full-size fallback", async () => {
  const browser = await chromium.launch({ channel: process.env.PLAYWRIGHT_CHANNEL || "msedge" });
  try {
    for (const [status, cors, fallsBack] of [[200, true, false], [404, true, true], [404, false, false], [503, true, false]]) {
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
        if (url.origin === images) {
          requests.push({ url: request.url(), method: request.method() });
          if (url.pathname.startsWith("/gallery/") || status === 200) {
            return route.fulfill({ contentType: "image/webp", body: webp });
          }
          return route.fulfill({
            status, body: "", headers: { "access-control-allow-origin": cors ? site : "https://unrelated.example" },
          });
        }
        return route.fulfill({ status: 204 });
      });
      await page.goto(site + "/gallery.html");
      const original = await initialCard.getByRole("link", { name: /view full size/i }).getAttribute("href");
      const candidate = original.replace("/gallery/", "/thumbs/").replace(/\.png$/, "-800.webp");
      if (fallsBack) {
        await page.waitForFunction(() => !document.querySelector(".cn-gallery-card img").hasAttribute("srcset"));
        await initialImage.evaluate((image) => image.decode());
        assert.equal(await initialImage.getAttribute("srcset"), null);
      } else if (status === 200) {
        await initialImage.evaluate((image) => image.decode());
      } else {
        await page.waitForFunction(() => document.querySelector(".cn-gallery-card img").hidden, null, { timeout: 5000 });
        await page.waitForLoadState("networkidle");
      }
      assert.equal(requests.some((request) => request.url === candidate && request.method === "GET"), true);
      assert.equal(requests.some((request) => request.url === candidate && request.method === "HEAD"), status !== 200);
      assert.equal(requests.some((request) => request.url === original), fallsBack);
      if (status === 200) {
        await initialCard.getByRole("link", { name: /view full size/i }).click();
        assert.equal(page.url(), original);
      }
      await page.close();
    }
  } finally {
    await browser.close();
  }
});
