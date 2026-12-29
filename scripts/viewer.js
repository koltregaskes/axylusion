(function () {
  "use strict";

  if (!window.HTMLDialogElement) return;

  const dialog = document.createElement("dialog");
  dialog.className = "cn-viewer";
  dialog.setAttribute("aria-label", "Picture details");
  dialog.innerHTML =
    '<div class="cn-viewer__bar"><button type="button" data-viewer-close>Close</button>' +
    '<button type="button" data-viewer-full aria-pressed="false">View full size</button></div>' +
    '<p class="cn-viewer__notice" role="status" hidden></p>' +
    '<div class="cn-viewer__body"><figure class="cn-viewer__stage" tabindex="-1"><img alt=""></figure>' +
    '<div class="cn-viewer__facts"></div></div>';
  document.body.appendChild(dialog);

  const image = dialog.querySelector("img");
  const stage = dialog.querySelector(".cn-viewer__stage");
  const slot = dialog.querySelector(".cn-viewer__facts");
  const notice = dialog.querySelector(".cn-viewer__notice");
  const fullButton = dialog.querySelector("[data-viewer-full]");
  let opener = null;
  let request = 0;

  function setFull(full) {
    dialog.classList.toggle("is-full", full);
    fullButton.setAttribute("aria-pressed", String(full));
    fullButton.textContent = full ? "Show details" : "View full size";
    if (full) stage.focus();
  }

  function open(link) {
    const facts = document.getElementById(link.dataset.facts) ||
      link.closest("article")?.querySelector(".cn-facts");
    if (!facts) return false;
    opener = link;
    const clone = facts.cloneNode(true);
    clone.querySelector(".cn-gallery-original")?.remove();
    slot.replaceChildren(...clone.childNodes);

    // Show the copy already on screen at once, then swap in the original.
    const thumb = link.parentElement.querySelector("img");
    const current = ++request;
    image.alt = thumb?.alt || "";
    image.src = thumb?.currentSrc || thumb?.src || link.href;
    notice.hidden = true;
    notice.replaceChildren();
    const original = new Image();
    original.onerror = () => {
      if (current !== request) return;
      const retry = document.createElement("a");
      retry.href = link.href;
      retry.textContent = "Try opening the original";
      notice.replaceChildren("The full-size original couldn’t load. ", retry);
      notice.hidden = false;
    };
    original.onload = () => { if (current === request) image.src = link.href; };
    original.src = link.href;

    setFull(false);
    dialog.showModal();
    dialog.scrollTop = 0;
    history.pushState({ viewer: true }, "");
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

  dialog.querySelector("[data-viewer-close]").addEventListener("click", () => dialog.close());
  fullButton.addEventListener("click", () => setFull(!dialog.classList.contains("is-full")));
  image.addEventListener("click", () => setFull(!dialog.classList.contains("is-full")));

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
    image.removeAttribute("src");
    if (history.state?.viewer) history.back();
    opener?.focus({ preventScroll: true });
  });
  window.addEventListener("popstate", () => { if (dialog.open) dialog.close(); });
  if (history.state?.viewer) history.replaceState(null, "");
})();
