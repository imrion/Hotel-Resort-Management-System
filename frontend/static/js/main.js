/* Shared helpers + query-string prefill. Loaded first on every page. */
window.RMS = {
  fmt: (n) =>
    "BDT " +
    Number(n || 0).toLocaleString("en-US", {
      minimumFractionDigits: 0,
      maximumFractionDigits: 2,
    }),
  toast(msg, type = "success") {
    let root = document.querySelector(".toasts");
    if (!root) {
      root = document.createElement("div");
      root.className = "toasts";
      root.setAttribute("role", "status");
      root.setAttribute("aria-live", "polite");
      document.body.appendChild(root);
    }
    const t = document.createElement("div");
    t.className = "toast toast--" + type;
    t.textContent = msg;
    root.appendChild(t);
    setTimeout(() => t.remove(), 3500);
  },
};
document
  .querySelectorAll("[data-year]")
  .forEach((el) => (el.textContent = new Date().getFullYear()));
new URLSearchParams(location.search).forEach((v, k) => {
  const el = document.getElementById(k);
  if (!el) return;
  if (el.type === "checkbox") {
    el.checked = ["1", "true", "yes", "on"].includes(v.toLowerCase());
    return;
  }
  if (el.tagName !== "SELECT" || [...el.options].some((o) => o.value === v))
    el.value = v;
  else
    RMS.toast(
      "That selection is no longer available. Choose an option from the list.",
      "error",
    );
});
const editKey = ["room_number", "food_name", "service_name"].find((key) =>
  new URLSearchParams(location.search).has(key),
);
if (editKey) {
  const heading = document.querySelector(".page-head h1");
  const submit = document.querySelector('form[data-validate] [type="submit"]');
  const labels = {
    room_number: `Edit room ${document.getElementById(editKey)?.value || ""}`,
    food_name: "Edit food item",
    service_name: "Edit service",
  };
  if (heading) heading.textContent = labels[editKey];
  if (submit) submit.textContent = "Save changes";
}

// Keep a small branded veil on screen while same-site pages are changing.
(() => {
  const loader = document.querySelector(".page-loader");
  if (!loader) return;
  const root = document.documentElement;
  let transitionStarted = performance.now();
  let navigating = false;
  const showLoader = () => {
    if (navigating) return;
    navigating = true;
    root.classList.add("page-leaving");
    loader.setAttribute("aria-hidden", "false");
  };
  const hideLoader = () => {
    const remaining = Math.max(
      0,
      360 - (performance.now() - transitionStarted),
    );
    window.setTimeout(() => {
      root.classList.remove("page-entering", "page-leaving");
      loader.setAttribute("aria-hidden", "true");
      navigating = false;
    }, remaining);
  };

  document.addEventListener("DOMContentLoaded", hideLoader, { once: true });
  window.addEventListener("pageshow", (event) => {
    if (!event.persisted) return;
    root.classList.remove("page-entering", "page-leaving");
    loader.setAttribute("aria-hidden", "true");
    navigating = false;
  });

  document.addEventListener("click", (event) => {
    if (
      event.defaultPrevented ||
      event.button !== 0 ||
      event.metaKey ||
      event.ctrlKey ||
      event.shiftKey ||
      event.altKey
    )
      return;
    const link = event.target.closest("a[href]");
    if (
      !link ||
      link.hasAttribute("download") ||
      (link.target && link.target !== "_self") ||
      link.relList.contains("external")
    )
      return;
    let destination;
    try {
      destination = new URL(link.href, location.href);
    } catch {
      return;
    }
    if (
      !["http:", "https:"].includes(destination.protocol) ||
      destination.origin !== location.origin
    )
      return;
    if (
      destination.pathname === location.pathname &&
      destination.search === location.search
    )
      return;
    event.preventDefault();
    showLoader();
    window.setTimeout(() => location.assign(destination.href), 170);
  });

  document.addEventListener("submit", (event) => {
    if (event.defaultPrevented || event.target.matches("[data-demo]")) return;
    showLoader();
  });
})();
