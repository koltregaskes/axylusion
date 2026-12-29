export async function checkStore(page) {
  const store = page.getByRole("main");
  const heading = store.getByRole("heading", { level: 1, name: "Store", exact: true });
  if (await heading.count() !== 1 || !(await heading.isVisible())) {
    throw new Error("Expected one visible Store heading");
  }
  const offers = store.locator(".cn-store-card:visible");
  await offers.first().waitFor({ state: "visible", timeout: 5000 });
  for (const [index, offer] of (await offers.all()).entries()) {
    const title = offer.getByRole("heading", { level: 2, name: /\S/ });
    const primary = offer.locator("a.cn-cta--primary:visible");
    const action = primary.and(offer.getByRole("link", { name: /\S/ }));
    if (await title.count() !== 1 || !(await title.isVisible()) ||
        await primary.count() !== 1 || await action.count() !== 1) {
      throw new Error("Store card " + (index + 1) + " needs one named h2 and one named primary link");
    }
    const href = (await action.getAttribute("href"))?.trim() ?? "";
    // Match the raw creator route before URL parsing can normalise invalid separators.
    const creator = /^https:\/\/elevenlabs\.io\/app\/music\/explore\/creator\/[A-Za-z0-9_-]+(?:[?#][^\s\\\x00-\x1f\x7f]*)?$/i;
    if (!creator.test(href) || !new URL(href).pathname.startsWith("/app/music/explore/creator/")) {
      throw new Error("Expected an ElevenLabs creator link on store card " + (index + 1));
    }
  }
}
