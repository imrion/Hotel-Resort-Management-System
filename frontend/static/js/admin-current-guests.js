/* Admin guest list preview reads only the currently selected account's stay records. */
(() => {
  const page = document.querySelector("[data-admin-checked-in-guests]");
  if (!page) return;
  const list = page.querySelector("[data-current-guest-list]");
  const empty = page.querySelector("[data-current-guest-empty]");
  const count = page.querySelector("[data-current-guest-count]");
  const formatDate = (value) => {
    if (!value) return "Not recorded";
    const date = new Date(value);
    return Number.isNaN(date.getTime())
      ? String(value)
      : new Intl.DateTimeFormat(undefined, {
          dateStyle: "medium",
          ...(String(value).includes("T") ? { timeStyle: "short" } : {}),
        }).format(date);
  };
  const addDetailLink = (url, bookingId, stayId) => {
    const target = new URL(url, location.href);
    target.searchParams.set("booking", bookingId);
    target.searchParams.set("stay", stayId);
    return `${target.pathname}${target.search}`;
  };
  const render = (records) => {
    const stays = Array.isArray(records)
      ? records.filter((record) => record && record.bookingId && record.stayId)
      : [];
    list.replaceChildren();
    stays.forEach((stay) => {
      const card = document.createElement("article");
      card.className = "current-guest card";
      card.dataset.guestStay = "";
      card.dataset.bookingId = stay.bookingId;
      card.dataset.stayId = stay.stayId;
      const identity = document.createElement("div");
      identity.className = "current-guest__identity";
      const avatar = document.createElement("span");
      avatar.className = "current-guest__avatar";
      avatar.setAttribute("aria-hidden", "true");
      avatar.textContent =
        String(stay.guestName || "G")
          .trim()
          .charAt(0)
          .toUpperCase() || "G";
      const nameGroup = document.createElement("div");
      const name = document.createElement("h2");
      name.textContent = stay.guestName || "Guest";
      const ids = document.createElement("p");
      ids.textContent = `Booking #${stay.bookingId} · Stay #${stay.stayId}`;
      nameGroup.append(name, ids);
      const badge = document.createElement("span");
      badge.className = "badge badge--confirmed";
      badge.textContent = "Checked in";
      identity.append(avatar, nameGroup, badge);
      const details = document.createElement("dl");
      details.className = "current-guest__details";
      [
        ["Room", stay.room || "Room not specified"],
        ["Check-in", formatDate(stay.checkInAt)],
        ["Check-out", formatDate(stay.checkOut)],
        ["Guests", stay.guestCount || "—"],
      ].forEach(([label, value]) => {
        const item = document.createElement("div");
        const term = document.createElement("dt");
        term.textContent = label;
        const description = document.createElement("dd");
        description.textContent = value;
        item.append(term, description);
        details.append(item);
      });
      const link = document.createElement("a");
      link.className = "btn btn--ghost btn--sm current-guest__details-link";
      link.href = addDetailLink(
        page.dataset.detailUrl,
        stay.bookingId,
        stay.stayId,
      );
      link.textContent = "Details";
      card.append(identity, details, link);
      list.append(card);
    });
    if (count) count.textContent = `${stays.length} checked in`;
    if (empty) empty.hidden = stays.length > 0;
  };
  const preview = window.RMSAuthPreview;
  if (
    preview?.getState?.().isAuthenticated &&
    typeof preview.getAdminCheckedInStays === "function"
  ) {
    render(preview.getAdminCheckedInStays());
  }
})();
