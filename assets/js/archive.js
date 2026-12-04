// Lightweight client-side search & filter for TehPUG Archive
(function () {
  const searchInput = document.getElementById("archive-search");
  const filterButtons = document.querySelectorAll("[data-filter]");
  const cards = document.querySelectorAll("[data-session-card]");
  const countEl = document.getElementById("archive-count");
  const emptyEl = document.getElementById("archive-empty");

  if (!cards.length) return;

  let activeFilter = "all";

  function applyFilters() {
    const query = (searchInput ? searchInput.value : "").trim().toLowerCase();
    let visible = 0;

    cards.forEach((card) => {
      const text = (card.dataset.search || "").toLowerCase();
      const isTrack = (card.dataset.track || "main") !== "main";

      const matchesQuery = !query || text.includes(query);
      const matchesFilter =
        activeFilter === "all" ||
        (activeFilter === "tracks" && isTrack);

      if (matchesQuery && matchesFilter) {
        card.classList.remove("hidden");
        visible += 1;
      } else {
        card.classList.add("hidden");
      }
    });

    if (countEl) countEl.textContent = String(visible);
    if (emptyEl) {
      emptyEl.classList.toggle("hidden", visible > 0);
    }
  }

  if (searchInput) {
    searchInput.addEventListener("input", applyFilters);
  }

  filterButtons.forEach((btn) => {
    btn.addEventListener("click", () => {
      activeFilter = btn.dataset.filter || "all";
      filterButtons.forEach((b) => {
        const isActive = b === btn;
        b.classList.toggle("bg-slate-900", isActive);
        b.classList.toggle("text-white", isActive);
        b.classList.toggle("bg-white", !isActive);
        b.classList.toggle("text-slate-700", !isActive);
      });
      applyFilters();
    });
  });
})();
