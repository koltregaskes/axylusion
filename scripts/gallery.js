(function () {
  "use strict";

  const grid = document.querySelector("[data-gallery-grid]");
  if (!grid) return;

  function handleImageError(image) {
    if (image.hasAttribute("srcset")) {
      const original = image.closest(".cn-gallery-card").querySelector(".cn-gallery-original");
      // An image element can load the original even when the CDN's error has no CORS headers.
      image.removeAttribute("sizes");
      image.removeAttribute("srcset");
      image.src = original.href;
      return;
    }

    image.hidden = true;
    image.closest(".cn-frame").querySelector(".cn-frame__unavailable").hidden = false;
  }

  function bindImage(card) {
    const image = card.querySelector(".cn-frame__img");
    image.addEventListener("error", () => handleImageError(image));
    if (image.isConnected && image.currentSrc && image.complete && !image.naturalWidth) {
      handleImageError(image);
    }
  }

  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));

  function setPressed(buttons, activeButton) {
    for (const button of buttons) {
      const active = button === activeButton;
      button.classList.toggle("is-on", active);
      button.setAttribute("aria-pressed", String(active));
    }
  }

  // Some works hang larger, so tell the browser the width each one really has.
  function fitSizes(list) {
    for (const card of list) {
      const image = card.querySelector(".cn-frame__img[srcset]");
      if (image && card.offsetWidth) image.sizes = `${card.offsetWidth}px`;
    }
  }

  function setupGallery() {
    const cards = $$("[data-search]", grid);
    cards.forEach(bindImage);
    fitSizes(cards);
    let fittedWidth = grid.clientWidth;
    if (window.ResizeObserver) {
      new ResizeObserver(() => {
        if (grid.clientWidth === fittedWidth) return;
        fittedWidth = grid.clientWidth;
        fitSizes(grid.children);
      }).observe(grid);
    }
    const archiveStatus = $("[data-gallery-status]");
    let archiveRequest;

    function loadArchive() {
      if (!archiveRequest) {
        archiveStatus.hidden = false;
        archiveStatus.textContent = "Loading gallery archive…";
        archiveRequest = fetch("data/gallery-archive.json")
          .then((response) => {
            if (!response.ok) throw new Error("Gallery archive request failed");
            return response.json();
          })
          .then((markup) => {
            const template = document.createElement("template");
            template.innerHTML = markup.join("");
            const extraCards = $$("[data-search]", template.content);
            extraCards.forEach(bindImage);
            cards.push(...extraCards);
            archiveStatus.hidden = true;
            return true;
          })
          .catch(() => {
            archiveRequest = undefined;
            archiveStatus.textContent = "The gallery archive could not load. Try the control again.";
            return false;
          });
      }
      return archiveRequest;
    }

    const search = $("[data-gallery-search]");
    const typeButtons = $$("[data-gallery-type]");
    const sortButtons = $$("[data-gallery-sort]");
    const modelSelect = $("[data-gallery-model]");
    const moreButton = $("[data-gallery-more]");
    const resetButtons = $$("[data-gallery-reset]");
    const empty = $("[data-gallery-empty]");
    const count = $("[data-gallery-count]");

    const state = {
      search: "",
      type: "All",
      sort: "newest",
      model: "All",
      visibleLimit: 24,
      randomOrder: null,
    };

    function sortedCards(list) {
      const copy = [...list];
      if (state.sort === "oldest") {
        copy.sort((a, b) => (a.dataset.date || "").localeCompare(b.dataset.date || ""));
      } else if (state.sort === "random") {
        copy.sort((a, b) => state.randomOrder.get(a) - state.randomOrder.get(b));
      } else {
        copy.sort((a, b) => (b.dataset.date || "").localeCompare(a.dataset.date || ""));
      }
      return copy;
    }

    function matches(card) {
      const haystack = card.dataset.search || "";
      const matchesSearch = !state.search || haystack.includes(state.search);
      const matchesType = state.type === "All" || card.dataset.type === state.type;
      const matchesModel = state.model === "All" || card.dataset.model === state.model;
      return matchesSearch && matchesType && matchesModel;
    }

    let renderRevision = 0;
    async function render() {
      const revision = ++renderRevision;
      if (!(await loadArchive()) || revision !== renderRevision) return;
      const matching = currentMatches();
      const visibleCards = matching.slice(0, state.visibleLimit);
      grid.replaceChildren(...visibleCards);
      fitSizes(visibleCards);
      updateGalleryStatus(matching.length, visibleCards.length);
    }

    function updateGalleryStatus(total, visible) {
      if (moreButton) moreButton.hidden = total <= visible;
      if (empty) empty.classList.toggle("cn-hidden", total > 0);
      if (count) {
        count.textContent = total
          ? `Showing ${visible.toLocaleString("en-GB")} of ${total.toLocaleString("en-GB")} frames`
          : "";
        count.closest(".cn-pager").hidden = total === 0;
      }
    }

    function reset() {
      state.search = "";
      state.type = "All";
      state.sort = "newest";
      state.model = "All";
      state.visibleLimit = 24;
      state.randomOrder = null;
      if (search) search.value = "";
      if (modelSelect) modelSelect.value = "All";
      setPressed(typeButtons, typeButtons.find((button) => button.dataset.galleryType === "All"));
      setPressed(sortButtons, sortButtons.find((button) => button.dataset.gallerySort === "newest"));
      render();
    }

    search?.addEventListener("input", () => {
      state.search = search.value.trim().toLowerCase();
      state.visibleLimit = 24;
      render();
    });

    typeButtons.forEach((button) => {
      button.addEventListener("click", () => {
        state.type = button.dataset.galleryType || "All";
        state.visibleLimit = 24;
        setPressed(typeButtons, button);
        render();
      });
    });

    sortButtons.forEach((button) => {
      button.addEventListener("click", () => {
        state.sort = button.dataset.gallerySort || "newest";
        state.visibleLimit = 24;
        if (state.sort === "random") state.randomOrder = null;
        setPressed(sortButtons, button);
        render();
      });
    });

    modelSelect?.addEventListener("change", () => {
      state.model = modelSelect.value;
      state.visibleLimit = 24;
      render();
    });

    moreButton?.addEventListener("click", () => {
      state.visibleLimit += 24;
      render();
    });

    resetButtons.forEach((button) => button.addEventListener("click", reset));

    function currentMatches() {
      if (state.sort === "random" && !state.randomOrder) {
        state.randomOrder = new Map(cards.map((card) => [card, Math.random()]));
      }
      return sortedCards(cards.filter((card) => !card.hidden && matches(card)));
    }

    // The viewer steps through every picture that matches, not only the ones drawn so far.
    window.AxyViewerSequence = async () => {
      if (!(await loadArchive())) return null;
      return currentMatches().map((card) => card.querySelector("a.cn-open")).filter(Boolean);
    };

    // After browsing in the viewer, put the last picture seen in the grid and return focus to it.
    document.addEventListener("axy:viewer-close", (event) => {
      const { link, opener } = event.detail;
      const card = link?.closest(".cn-gallery-card");
      if (!card || link === opener) return;
      event.preventDefault();
      (async () => {
        if (!card.isConnected) {
          const index = currentMatches().indexOf(card);
          if (index >= 0) {
            state.visibleLimit = Math.max(state.visibleLimit, Math.ceil((index + 1) / 24) * 24);
            await render();
          }
        }
        if (card.isConnected) {
          card.scrollIntoView({ block: "center" });
          link.focus({ preventScroll: true });
        } else {
          opener?.focus({ preventScroll: true });
        }
      })();
    });

    // A link to one picture opens that picture, not just the place it hangs in the grid.
    function openLinkedFrame(card) {
      const link = card.querySelector("a.cn-open");
      if (!link) return;
      const run = () => window.AxyViewer?.open(link, { direct: true });
      if (window.AxyViewer) run();
      else document.addEventListener("DOMContentLoaded", run, { once: true });
    }

    async function showLinkedFrame() {
      const hash = location.hash;
      if (!/^#frame-f\d+$/i.test(hash)) return;
      const existing = document.getElementById(hash.slice(1));
      if (existing) {
        existing.scrollIntoView();
        openLinkedFrame(existing);
        return;
      }
      if (!(await loadArchive()) || hash !== location.hash) return;
      const target = cards.find((card) => "#" + card.id === hash);
      if (target) {
        grid.prepend(target);
        fitSizes(grid.children);
        updateGalleryStatus(cards.length, grid.children.length);
        target.scrollIntoView();
        openLinkedFrame(target);
      }
    }

    window.addEventListener("hashchange", showLinkedFrame);
    showLinkedFrame();
  }

  setupGallery();
})();
