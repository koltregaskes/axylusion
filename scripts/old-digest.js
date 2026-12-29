(function () {
  "use strict";
  const old = location.pathname.match(/^(.*\/)news-digests\/(?:digest-)?(\d{4}-\d\d-\d\d)(?:-digest)?\.md$/);
  if (!old) return;
  const page = old[1] + "news/" + old[2] + ".html";
  fetch(page, { method: "HEAD" }).then((r) => location.replace(r.ok ? page : old[1] + "news.html"));
})();
