(function () {
  "use strict";

  if (!window.HTMLDialogElement) return;

  const dialog = document.createElement("dialog");
  dialog.className = "cn-viewer";
  dialog.setAttribute("aria-label", "Picture details");
  dialog.innerHTML =
    '<div class="cn-viewer__bar"><button type="button" data-viewer-close>Close</button>' +
    '<div class="cn-viewer__nav" role="group" aria-label="Browse pictures">' +
    '<button type="button" data-viewer-prev aria-label="Previous picture" aria-keyshortcuts="ArrowLeft">Prev</button>' +
    '<span class="cn-viewer__count" data-viewer-count></span>' +
    '<button type="button" data-viewer-next aria-label="Next picture" aria-keyshortcuts="ArrowRight">Next</button></div>' +
    '<button type="button" data-viewer-link>Copy link</button>' +
    '<button type="button" data-viewer-full aria-pressed="false">View full size</button></div>' +
    '<p class="cn-viewer__notice" role="status" hidden></p>' +
    '<p class="cn-viewer__announce" role="status" data-viewer-announce></p>' +
    '<div class="cn-viewer__body"><figure class="cn-viewer__stage" tabindex="-1"><img alt=""></figure>' +
    '<div class="cn-viewer__facts"></div></div>';
  document.body.appendChild(dialog);

  const image = dialog.querySelector("img");
  const stage = dialog.querySelector(".cn-viewer__stage");
  const slot = dialog.querySelector(".cn-viewer__facts");
  const notice = dialog.querySelector(".cn-viewer__notice");
  const announce = dialog.querySelector("[data-viewer-announce]");
  const fullButton = dialog.querySelector("[data-viewer-full]");
  const prevButton = dialog.querySelector("[data-viewer-prev]");
  const nextButton = dialog.querySelector("[data-viewer-next]");
  const linkButton = dialog.querySelector("[data-viewer-link]");
  const count = dialog.querySelector("[data-viewer-count]");
  const saveData = Boolean(navigator.connection && navigator.connection.saveData);
  let opener = null;
  let current = null;
  let request = 0;
  let originalTimer = 0;
  let sequence = [];
  let sequenceRequest = 0;
  // A picture opened from its own link has no gallery entry behind it to go back to.
  let direct = false;

  function setFull(full) {
    dialog.classList.toggle("is-full", full);
    fullButton.setAttribute("aria-pressed", String(full));
    fullButton.textContent = full ? "Show details" : "View full size";
    if (full) {
      loadOriginal(current, request);
      stage.focus();
    }
    updatePosition();
  }

  function factsFor(link) {
    return document.getElementById(link.dataset.facts) ||
      link.closest("article")?.querySelector(".cn-facts");
  }

  // The frame's address in the gallery, e.g. gallery.html#frame-f0015.
  function frameHash(link) {
    const ref = /^facts-(f\d+)$/i.exec(link.dataset.facts || "");
    return ref ? "#frame-" + ref[1].toLowerCase() : "";
  }

  function frameUrl(link) {
    const hash = frameHash(link);
    return hash ? new URL("gallery.html" + hash, location.href).href : "";
  }

  function onGalleryPage() {
    return Boolean(document.querySelector("[data-gallery-grid]"));
  }

  // The largest thumbnail we already publish; a detached card has no currentSrc yet.
  function bestThumb(thumb) {
    if (!thumb) return "";
    if (thumb.currentSrc && thumb.complete && thumb.naturalWidth) return thumb.currentSrc;
    const candidates = (thumb.getAttribute("srcset") || "").split(",")
      .map((entry) => entry.trim().split(/\s+/)[0]).filter(Boolean);
    return candidates[candidates.length - 1] || thumb.currentSrc || thumb.src || "";
  }

  function loadOriginal(link, token) {
    window.clearTimeout(originalTimer);
    if (!link || token !== request || image.src === link.href) return;
    const original = new Image();
    original.onerror = () => {
      if (token !== request) return;
      const retry = document.createElement("a");
      retry.href = link.href;
      retry.textContent = "Try opening the original";
      notice.replaceChildren("The full-size original couldn’t load. ", retry);
      notice.hidden = false;
    };
    original.onload = () => { if (token === request) image.src = link.href; };
    original.src = link.href;
  }

  function show(link, stepping) {
    const facts = factsFor(link);
    if (!facts) return false;
    current = link;
    const clone = facts.cloneNode(true);
    clone.querySelector(".cn-gallery-original")?.remove();
    slot.replaceChildren(...clone.childNodes);

    // Show the copy already on screen at once, then swap in the original.
    const thumb = link.parentElement.querySelector("img");
    const token = ++request;
    image.alt = thumb?.alt || "";
    image.src = bestThumb(thumb) || link.href;
    notice.hidden = true;
    notice.replaceChildren();
    linkButton.textContent = "Copy link";
    linkButton.hidden = !frameHash(link);
    window.clearTimeout(originalTimer);
    // Full-size originals are several megabytes each. When someone is flicking through,
    // wait until they settle; on a data-saving connection wait until they ask for full size.
    if (dialog.classList.contains("is-full")) loadOriginal(link, token);
    else if (!saveData) originalTimer = window.setTimeout(() => loadOriginal(link, token), stepping ? 700 : 0);
    updatePosition();
    return true;
  }

  function identity(link) {
    return link.dataset.facts || link.href;
  }

  function position() {
    const key = current ? identity(current) : "";
    return sequence.findIndex((link) => identity(link) === key);
  }

  function updatePosition() {
    const index = position();
    const known = index >= 0 && sequence.length > 1;
    // Full size is for looking closely: stepping is off there, so the buttons say so.
    const browsable = known && !dialog.classList.contains("is-full");
    prevButton.disabled = !browsable || index === 0;
    nextButton.disabled = !browsable || index === sequence.length - 1;
    count.textContent = known
      ? `${(index + 1).toLocaleString("en-GB")} / ${sequence.length.toLocaleString("en-GB")}`
      : "";
    if (known) {
      for (const neighbour of [sequence[index + 1], sequence[index - 1]]) {
        const source = neighbour && bestThumb(neighbour.parentElement.querySelector("img"));
        if (source) new Image().src = source;
      }
    }
  }

  // The gallery supplies its whole filtered, sorted archive; other pages use what is on screen.
  async function refreshSequence() {
    const token = ++sequenceRequest;
    const seen = new Set();
    const onPage = Array.from(document.querySelectorAll("a.cn-open")).filter((link) => {
      const key = identity(link);
      if (seen.has(key) || !factsFor(link)) return false;
      seen.add(key);
      return true;
    });
    sequence = onPage;
    updatePosition();
    if (typeof window.AxyViewerSequence !== "function") return;
    try {
      const full = await window.AxyViewerSequence();
      if (token !== sequenceRequest || !dialog.open || !Array.isArray(full) || !full.length) return;
      sequence = full;
      updatePosition();
    } catch {
      // Keep the pictures already on the page.
    }
  }

  function step(delta) {
    if (!dialog.open || dialog.classList.contains("is-full")) return false;
    const target = sequence[position() + delta];
    if (!target || !show(target, true)) return false;
    if (onGalleryPage() && frameHash(target)) history.replaceState(history.state, "", frameHash(target));
    const title = slot.querySelector("h2")?.textContent.trim() || "Picture";
    announce.textContent = `${title}, ${count.textContent.replace("/", "of")}`;
    dialog.scrollTop = 0;
    return true;
  }

  function open(link, options = {}) {
    if (dialog.open) return false;
    // Leave the last picture's full-size mode before drawing this one, or it downloads the original.
    setFull(false);
    if (!show(link, false)) return false;
    opener = link;
    direct = Boolean(options.direct);
    announce.textContent = "";
    dialog.showModal();
    dialog.scrollTop = 0;
    if (!direct) {
      // On the gallery the address names the picture, so the address bar can be shared.
      const address = onGalleryPage() ? frameHash(link) : "";
      history.pushState({ viewer: true }, "", address || undefined);
    }
    refreshSequence();
    return true;
  }

  document.addEventListener("click", (event) => {
    const link = event.target.closest?.("a.cn-open");
    if (!link || event.button || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    if (open(link)) event.preventDefault();
  });

  slot.addEventListener("click", async (event) => {
    const button = event.target.closest("[data-copy-prompt]");
    if (!button) return;
    const status = button.nextElementSibling;
    const prompt = JSON.parse(button.dataset.copyPrompt);
    try {
      await navigator.clipboard.writeText(prompt);
      status.textContent = "Original prompt copied.";
    } catch {
      const input = document.createElement("textarea");
      input.readOnly = true;
      input.value = prompt;
      input.setAttribute("aria-label", "Original prompt");
      status.replaceChildren("Select and copy the original prompt.", input);
      input.select();
    }
  });

  linkButton.addEventListener("click", async () => {
    const url = current && frameUrl(current);
    if (!url) return;
    const token = request;
    try {
      await navigator.clipboard.writeText(url);
      // Say nothing if the viewer has moved on to another picture meanwhile.
      if (token !== request) return;
      linkButton.textContent = "Link copied";
      announce.textContent = "Link to this picture copied.";
    } catch {
      if (token !== request) return;
      const input = document.createElement("input");
      input.readOnly = true;
      input.value = url;
      input.setAttribute("aria-label", "Link to this picture");
      notice.replaceChildren("Select and copy the link to this picture. ", input);
      notice.hidden = false;
      input.select();
    }
  });

  dialog.querySelector("[data-viewer-close]").addEventListener("click", () => dialog.close());
  fullButton.addEventListener("click", () => setFull(!dialog.classList.contains("is-full")));
  image.addEventListener("click", () => setFull(!dialog.classList.contains("is-full")));
  prevButton.addEventListener("click", () => step(-1));
  nextButton.addEventListener("click", () => step(1));

  dialog.addEventListener("keydown", (event) => {
    if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
    if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
    if (event.target.closest?.("input, textarea, select, [contenteditable]")) return;
    if (step(event.key === "ArrowLeft" ? -1 : 1)) event.preventDefault();
  });

  // A sideways swipe on the picture moves on; a vertical drag still scrolls the details.
  let touchStart = null;
  stage.addEventListener("touchstart", (event) => {
    touchStart = event.touches.length === 1
      ? { x: event.touches[0].clientX, y: event.touches[0].clientY }
      : null;
  }, { passive: true });
  stage.addEventListener("touchend", (event) => {
    if (!touchStart || !event.changedTouches.length) return;
    const dx = event.changedTouches[0].clientX - touchStart.x;
    const dy = event.changedTouches[0].clientY - touchStart.y;
    touchStart = null;
    if (Math.abs(dx) < 60 || Math.abs(dx) < Math.abs(dy) * 2) return;
    step(dx < 0 ? 1 : -1);
  }, { passive: true });

  // Escape leaves full size first, then closes.
  dialog.addEventListener("cancel", (event) => {
    if (dialog.classList.contains("is-full")) {
      event.preventDefault();
      setFull(false);
    }
  });

  // Closing and the Back button share one history entry, so each leads to the same place.
  dialog.addEventListener("close", () => {
    request += 1;
    sequenceRequest += 1;
    window.clearTimeout(originalTimer);
    image.removeAttribute("src");
    const shown = current;
    current = null;
    if (history.state?.viewer) history.back();
    else if (direct && onGalleryPage()) history.replaceState(null, "", location.pathname + location.search);
    direct = false;
    // The gallery brings the last picture viewed back into the grid and focuses it.
    const handled = !document.dispatchEvent(new CustomEvent("axy:viewer-close", {
      cancelable: true,
      detail: { link: shown, opener },
    }));
    if (!handled) opener?.focus({ preventScroll: true });
  });
  window.addEventListener("popstate", () => { if (dialog.open) dialog.close(); });
  if (history.state?.viewer) history.replaceState(null, "");

  window.AxyViewer = { open };
})();
