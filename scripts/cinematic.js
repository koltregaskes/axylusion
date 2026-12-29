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
    const status = $("[data-news-status]");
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
    let announceReset = false;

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
        const rowMatchesSearch = !state.search || (row.dataset.digestSearch || "").includes(state.search);
        let visibleItems = 0;
        $$("li[data-topic]", row).forEach((item) => {
          const topicMatches = state.topic === "All" || item.dataset.topic === state.topic;
          const show = topicMatches && rowMatchesSearch;
          item.classList.toggle("is-hidden", !show);
          if (show) visibleItems += 1;
        });
        const showRow = inRange(row) && rowMatchesSearch && visibleItems > 0;
        row.classList.toggle("is-hidden", !showRow);
        if (showRow) visibleRows += 1;
      });

      if (empty) empty.classList.toggle("cn-hidden", visibleRows > 0);
      const hasFilters = state.search || state.range !== "all" || state.topic !== "All";
      clearButtons.forEach((button) => button.classList.toggle("cn-hidden", !hasFilters));
      // Tell screen-reader users what a filter did; stay quiet on first load.
      if (status) {
        const days = visibleRows === 1 ? "1 day" : `${visibleRows} days`;
        status.textContent = hasFilters
          ? (visibleRows ? `Showing ${days} of news that match.` : "No stories match the current filters.")
          : (announceReset ? `Filters cleared. Showing all ${days} of news.` : "");
      }
      announceReset = false;
    }

    function reset() {
      state.search = "";
      state.range = "all";
      state.topic = "All";
      announceReset = true;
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
        state.topic = button.dataset.newsTopic || "All";
        setPressed(topicButtons, button);
        render();
      });
    });

    clearButtons.forEach((button) => button.addEventListener("click", reset));
    render();
  }

  document.addEventListener("DOMContentLoaded", () => {
    $$(".cn-frame__img").forEach((img) => {
      if (img.complete && !img.naturalWidth && !img.closest(".cn-gallery-card")) img.hidden = true;
    });
    setupGalleryKeyboardFocus();
    setupNews();
  });
})();
