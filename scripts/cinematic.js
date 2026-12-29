(function () {
  "use strict";

  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));

  function setPressed(buttons, activeButton) {
    buttons.forEach((button) => {
      const isActive = button === activeButton;
      button.classList.toggle("is-on", isActive);
      button.setAttribute("aria-pressed", String(isActive));
    });
  }

  // Keep the gradient visible if an archive image becomes unavailable.
  document.addEventListener("error", (event) => {
    if (event.target.matches?.(".cn-frame__img") && !event.target.closest(".cn-gallery-card")) {
      event.target.hidden = true;
    }
  }, true);

  function setupHero() {
    const image = $(".cn-hero__img");
    const strip = $("[data-hero-strip]");
    if (!image || !strip) return;

    let items = [];
    try {
      items = JSON.parse(strip.getAttribute("data-hero-items") || "[]");
    } catch (_error) {
      items = [];
    }

    const ref = $("[data-hero-ref]");
    const date = $("[data-hero-date]");
    const caption = $("[data-hero-caption]");
    const credit = $("[data-hero-credit]");
    const buttons = $$("[data-hero-index]", strip);

    buttons.forEach((button) => {
      button.addEventListener("click", () => {
        const item = items[Number(button.dataset.heroIndex)];
        if (!item) return;
        image.srcset = item.image.srcset;
        image.src = item.image.src;
        if (ref) ref.textContent = item.ref || "";
        if (date) date.textContent = item.date || "";
        if (caption) caption.textContent = item.caption || "";
        if (credit) credit.textContent = item.credit || "";
        buttons.forEach((cell) => cell.classList.toggle("is-on", cell === button));
      });
    });
  }

  function setupGalleryKeyboardFocus() {
    document.addEventListener("keydown", (event) => {
      if (event.key !== "/" || event.ctrlKey || event.metaKey || event.altKey) return;
      const target = event.target;
      if (target && ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName)) return;
      const search = $("[data-gallery-search]") || $("[data-news-search]");
      if (search) {
        event.preventDefault();
        search.focus();
      }
    });
  }

  function setupNews() {
    const list = $("[data-news-list]");
    if (!list) return;

    const rows = $$("[data-digest-date]", list);
    const search = $("[data-news-search]");
    const rangeButtons = $$("[data-news-range]");
    const topicButtons = $$("[data-news-topic]");
    const clearButtons = $$("[data-news-clear], [data-news-empty-reset]");
    const empty = $("[data-news-empty]");
    const newestStamp = rows.reduce((newest, row) => {
      const stamp = row.dataset.digestDate || "";
      return stamp > newest ? stamp : newest;
    }, "");
    const latestDate = newestStamp ? new Date(`${newestStamp}T00:00:00`) : null;

    const state = {
      search: "",
      range: "all",
      topic: "All",
    };

    function inRange(row) {
      if (state.range === "all" || !latestDate) return true;
      const rowDate = new Date(`${row.dataset.digestDate}T00:00:00`);
      const diffDays = Math.round((latestDate.getTime() - rowDate.getTime()) / 86400000);
      if (state.range === "day") return diffDays === 0;
      return diffDays >= 0 && diffDays <= 7;
    }

    function render() {
      let visibleRows = 0;
      rows.forEach((row) => {
        let visibleItems = 0;
        $$("li[data-topic]", row).forEach((item) => {
          const topicMatches = state.topic === "All" || item.dataset.topic === state.topic;
          const words = item.dataset.search ?? row.dataset.digestSearch ?? "";
          const show = topicMatches && (!state.search || words.includes(state.search));
          item.classList.toggle("is-hidden", !show);
          item.classList.toggle("cn-story--lead", show && visibleItems === 0);
          if (show) visibleItems += 1;
        });
        // A quiet day has no stories to match, so it shows only while nothing is filtered out.
        const quiet = !$$("li", row).length && !state.search && state.topic === "All";
        const showRow = inRange(row) && (visibleItems > 0 || quiet);
        row.classList.toggle("is-hidden", !showRow);
        if (showRow) visibleRows += 1;
      });

      if (empty) empty.classList.toggle("cn-hidden", visibleRows > 0);
      const hasFilters = state.search || state.range !== "all" || state.topic !== "All";
      clearButtons.forEach((button) => button.classList.toggle("cn-hidden", !hasFilters));
    }

    function reset() {
      state.search = "";
      state.range = "all";
      state.topic = "All";
      if (search) search.value = "";
      setPressed(rangeButtons, rangeButtons.find((button) => button.dataset.newsRange === "all"));
      setPressed(topicButtons, topicButtons.find((button) => button.dataset.newsTopic === "All"));
      render();
    }

    search?.addEventListener("input", () => {
      state.search = search.value.trim().toLowerCase();
      render();
    });

    rangeButtons.forEach((button) => {
      button.addEventListener("click", () => {
        state.range = button.dataset.newsRange || "all";
        setPressed(rangeButtons, button);
        render();
      });
    });

    topicButtons.forEach((button) => {
      button.addEventListener("click", () => {
        if (button.dataset.newsTopic === "All") {
          reset();
          return;
        }
        state.topic = button.dataset.newsTopic;
        setPressed(topicButtons, button);
        render();
      });
    });

    clearButtons.forEach((button) => button.addEventListener("click", reset));

    // ?topic= links, including the topic names used before the four categories.
    const renamed = { image: "visuals", "3d": "visuals", tools: "workflows", benchmarks: "workflows" };
    const href = window.location?.href;
    const asked = href ? (new URL(href).searchParams.get("topic") || "").toLowerCase() : "";
    const linked = topicButtons.find((button) => button.dataset.newsTopic.toLowerCase() === (renamed[asked] || asked));
    if (linked) {
      state.topic = linked.dataset.newsTopic;
      setPressed(topicButtons, linked);
    }
    render();
  }

  document.addEventListener("DOMContentLoaded", () => {
    $$(".cn-frame__img").forEach((img) => {
      if (img.complete && !img.naturalWidth && !img.closest(".cn-gallery-card")) img.hidden = true;
    });
    setupHero();
    setupGalleryKeyboardFocus();
    setupNews();
  });
})();
