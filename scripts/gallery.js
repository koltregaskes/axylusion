(function () {
  "use strict";

  const grid = document.querySelector("[data-gallery-grid]");
  if (!grid) return;

  const checked = new WeakSet();
  async function handleImageError(image) {
    if (checked.has(image)) {
      if (!image.hasAttribute("srcset")) image.hidden = true;
      return;
    }
    checked.add(image);
    const failedUrl = image.currentSrc;
    const original = image.closest(".cn-gallery-card")?.querySelector(".cn-gallery-original");
    image.hidden = true;
    if (!failedUrl || !original) return;

    // An image error also covers transport failures and invalid WebP responses.
    // Only a readable 404 for the selected candidate can trigger an original.
    try {
      const response = await fetch(failedUrl, { method: "HEAD", credentials: "omit", redirect: "error" });
      if (response.status !== 404 || image.currentSrc !== failedUrl || image.naturalWidth) return;
      image.removeAttribute("srcset");
      image.removeAttribute("sizes");
      image.src = original.href;
      image.hidden = false;
    } catch {
      // Keep the card and its full-size link if the status cannot be read.
    }
  }

  grid.addEventListener("error", (event) => {
    if (event.target.matches?.(".cn-frame__img")) handleImageError(event.target);
  }, true);
  grid.addEventListener("load", (event) => {
    if (event.target.matches?.(".cn-frame__img") && event.target.hasAttribute("srcset")) {
      event.target.hidden = false;
      checked.delete(event.target);
    }
  }, true);
  grid.querySelectorAll(".cn-frame__img").forEach((image) => {
    if (image.complete && !image.naturalWidth) handleImageError(image);
  });
})();
