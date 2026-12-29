import assert from "node:assert/strict";
import { test } from "node:test";
import { chromium } from "playwright";
import { checkStore } from "../scripts/lib/store-smoke.mjs";

test("only one visible, named creator action per store card", async (t) => {
  const browser = await chromium.launch({ channel: process.env.PLAYWRIGHT_CHANNEL });
  t.after(() => browser.close());
  const page = await browser.newPage();
  const origin = "https://elevenlabs.io";
  const route = "/app/music/explore/creator/alice";
  const url = origin + route;
  await page.setContent('<main><h1>Store</h1><article class="cn-store-card" hidden></article>' +
    '<article class="cn-store-card"><h2>Track</h2><a href="#">Details</a>' +
    '<a class="cn-cta--primary">Listen</a></article></main>');
  const link = page.locator(".cn-cta--primary").first();
  const setHref = (href) => link.evaluate((a, value) => a.setAttribute("href", value), href);
  await setHref(url + "?selectedSongId=abc");
  await checkStore(page);
  for (const href of [
    origin + ":8443" + route, origin + route.replace("/app", "\\app"),
    url.replace("eleven", "ele\tven"), url + " b", url.replace("//", "//@"),
    url + "/extra", url.replace("alice", "%20"), url + "%2Fbar",
  ]) {
    await setHref(href);
    await assert.rejects(checkStore(page), /creator link/, href);
  }
  await setHref(url);
  for (const markup of [
    '<a href="#" style="display:block;width:20px;height:20px"></a>',
    '<a>Missing href</a>', '<a href="#" role="button">Other</a>',
  ]) {
    await link.evaluate((a, html) => {
      a.insertAdjacentHTML("afterend", html);
      a.nextElementSibling.className = a.className;
    }, markup);
    await assert.rejects(checkStore(page), /one named primary link/);
    await link.evaluate((a) => a.nextElementSibling.remove());
  }
  await checkStore(page);
});
