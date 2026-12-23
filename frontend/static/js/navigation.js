/* Mobile menu, admin sidebar, dropdowns, active-link highlight. */
(() => {
  const $ = (s, r = document) => r.querySelector(s);
  const toggle = $("[data-nav-toggle]"),
    nav = $("[data-nav]");
  if (toggle && nav)
    toggle.addEventListener("click", () => {
      toggle.setAttribute("aria-expanded", nav.classList.toggle("is-open"));
    });
  const sb = $("[data-sidebar]"),
    sbt = $("[data-sidebar-toggle]"),
    ov = $("[data-overlay]");
  const setSb = (open) => {
    if (!sb) return;
    sb.classList.toggle("is-open", open);
    ov && ov.classList.toggle("is-open", open);
    sbt && sbt.setAttribute("aria-expanded", open);
  };
  sbt &&
    sbt.addEventListener("click", () =>
      setSb(!sb.classList.contains("is-open")),
    );
  ov && ov.addEventListener("click", () => setSb(false));
  document.querySelectorAll("[data-dropdown]").forEach((dd) => {
    const btn = $("[data-dropdown-btn]", dd);
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      document
        .querySelectorAll("[data-dropdown].is-open")
        .forEach((o) => o !== dd && o.classList.remove("is-open"));
      btn.setAttribute("aria-expanded", dd.classList.toggle("is-open"));
    });
  });
  document.addEventListener("click", () =>
    document.querySelectorAll("[data-dropdown].is-open").forEach((d) => {
      d.classList.remove("is-open");
      $("[data-dropdown-btn]", d).setAttribute("aria-expanded", "false");
    }),
  );
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    document.querySelectorAll("[data-dropdown].is-open").forEach((d) => {
      d.classList.remove("is-open");
      $("[data-dropdown-btn]", d)?.setAttribute("aria-expanded", "false");
    });
    setSb(false);
  });
  const here = new URL(location.href).pathname.replace(/\/$/, "");
  document.querySelectorAll("[data-nav] a, [data-sidebar] a").forEach((a) => {
    const href = a.getAttribute("href");
    if (!href || href.startsWith("#")) {
      a.removeAttribute("aria-current");
      return;
    }
    const target = new URL(a.href, location.href).pathname.replace(/\/$/, "");
    if (target === here || (!target && here.endsWith("/index.html")))
      a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  });
})();
