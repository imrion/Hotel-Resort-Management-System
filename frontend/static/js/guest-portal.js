/* Frontend preview only. Replace browser storage handlers with authenticated Django views. */
(() => {
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const STORE_KEY = "saltwind.guest.portal.preview.v1";
  const accountId = (() => {
    const user = window.RMSAuthPreview?.getState?.().user;
    return String(user?.username || user?.email || "demo-guest")
      .trim()
      .toLowerCase();
  })();
  const readStore = () => {
    try {
      return JSON.parse(localStorage.getItem(STORE_KEY) || "{}");
    } catch {
      return {};
    }
  };
  const requestedStayId = new URLSearchParams(location.search).get("stay");
  const read = (collection) => {
    const store = readStore();
    const rows = Array.isArray(store[accountId]?.[collection])
      ? store[accountId][collection]
      : [];
    const stayId = String(activeStay?.stayRecord?.id || "");
    const eligibleCount =
      window.RMSAuthPreview?.getState?.().activeStays?.length || 0;
    return rows.filter((row) =>
      row.stayId
        ? String(row.stayId) === stayId
        : eligibleCount === 1 && Boolean(stayId),
    );
  };
  const write = (collection, value) => {
    const current = window.RMSAuthPreview?.getActiveStay?.(requestedStayId);
    if (
      !current ||
      !activeStay ||
      String(current.stayRecord.id) !== String(activeStay.stayRecord.id)
    )
      return false;
    try {
      const store = readStore();
      const account = store[accountId] || {};
      const stayId = String(activeStay.stayRecord.id);
      const existing = Array.isArray(account[collection])
        ? account[collection]
        : [];
      store[accountId] = {
        ...account,
        [collection]: [
          ...value,
          ...existing.filter((row) => String(row.stayId || "") !== stayId),
        ],
      };
      localStorage.setItem(STORE_KEY, JSON.stringify(store));
      return true;
    } catch {
      return false;
    }
  };
  const money = (n) => `BDT ${Number(n || 0).toLocaleString("en-BD")}`;
  const dateText = (value) => {
    if (!value) return "Date not recorded";
    const parsed = new Date(value);
    return Number.isNaN(parsed.getTime())
      ? "Date not recorded"
      : parsed.toLocaleString(undefined, {
          dateStyle: "medium",
          timeStyle: "short",
        });
  };
  const today = $("[data-current-date]");
  if (today)
    today.textContent = new Intl.DateTimeFormat(undefined, {
      dateStyle: "full",
    }).format(new Date());

  // Django pages receive server context later; browser-only preview behavior stays isolated here.
  if (!document.body.hasAttribute("data-auth-preview")) return;
  const previewState = window.RMSAuthPreview?.getState?.() || {};
  window.addEventListener("storage", (event) => {
    if (event.key !== "saltwind.auth-preview.stays.v1") return;
    try {
      const oldAccount = JSON.parse(event.oldValue || "{}")[accountId] || [],
        nextAccount = JSON.parse(event.newValue || "{}")[accountId] || [];
      if (JSON.stringify(oldAccount) !== JSON.stringify(nextAccount))
        location.reload();
    } catch {}
  });
  const statusNames = {
    PENDING: "Pending",
    CONFIRMED: "Confirmed",
    REJECTED: "Rejected",
    CANCELLED: "Cancelled",
    COMPLETED: "Completed",
  };
  const statusClasses = {
    PENDING: "badge--pending",
    CONFIRMED: "badge--confirmed",
    REJECTED: "badge--rejected",
    CANCELLED: "badge--cancelled",
    COMPLETED: "badge--completed",
  };
  const dateLabel = (value) => {
    if (!value) return "Date not recorded";
    const date = new Date(`${value}T00:00:00`);
    return Number.isNaN(date.getTime())
      ? "Date not recorded"
      : date.toLocaleDateString(undefined, {
          day: "2-digit",
          month: "short",
          year: "numeric",
        });
  };
  const activeStay = window.RMSAuthPreview?.getActiveStay?.(requestedStayId);
  const canSubmitGuestRequest = () =>
    Boolean(
      activeStay &&
      window.RMSAuthPreview?.canUseGuestPortal?.(activeStay.stayRecord.id),
    );
  if (activeStay)
    document.querySelectorAll("a[href]").forEach((link) => {
      try {
        const target = new URL(link.href, location.href);
        if (
          target.origin === location.origin &&
          [
            "guest-dashboard.html",
            "guest-food-order.html",
            "guest-services.html",
            "guest-orders.html",
            "bill.html",
          ].includes(target.pathname.split("/").pop().toLowerCase())
        ) {
          target.searchParams.set("stay", String(activeStay.stayRecord.id));
          link.href = target.href;
        }
      } catch {}
    });
  const stayPicker = $("[data-active-stays]");
  const serverDashboard = Boolean($("[data-server-dashboard]"));
  if (!serverDashboard && stayPicker && (previewState.activeStays || []).length > 1) {
    stayPicker.hidden = false;
    stayPicker.replaceChildren();
    const label = document.createElement("strong");
    label.textContent = "Your active stays";
    stayPicker.append(label);
    previewState.activeStays.forEach((stay) => {
      const link = document.createElement("a");
      link.className = "btn btn--ghost btn--sm";
      link.href = `guest-dashboard.html?stay=${encodeURIComponent(stay.stayRecord.id)}`;
      link.textContent = `Booking #${stay.bookingId || stay.id} · Stay #${stay.stayRecord.id}${String(stay.stayRecord.id) === String(activeStay?.stayRecord.id) ? " · Current" : ""}`;
      stayPicker.append(link);
    });
  }
  const BOOKING = activeStay
    ? {
        id: String(activeStay.bookingId || activeStay.id || "—"),
        room: activeStay.roomType || activeStay.roomName || "Room",
        roomNumber: String(activeStay.roomNumber || activeStay.room || "—"),
        checkIn: dateLabel(activeStay.checkIn),
        checkOut: dateLabel(activeStay.checkOut),
        status:
          statusNames[String(activeStay.bookingStatus || "").toUpperCase()] ||
          "Confirmed",
        guests: Number(activeStay.guestCount || activeStay.guests || 1),
        total: Number(activeStay.totalAmount ?? activeStay.total ?? 0),
      }
    : null;
  const baseCharge = BOOKING?.total || 0;
  const ordersNow = () => read("orders");
  const servicesNow = () => read("services");
  const activeCharges = () => [...ordersNow(), ...servicesNow()];
  const billableCharges = () =>
    activeCharges().filter((row) =>
      ["APPROVED", "CONFIRMED", "COMPLETED", "DELIVERED", "PROCESSED"].includes(
        String(row.status || "").toUpperCase(),
      ),
    );
  const folioTotal = () =>
    baseCharge +
    billableCharges().reduce((sum, row) => sum + Number(row.total || 0), 0);

  // Booking history uses the same account-scoped stay records as the access preview.
  const bookingList = $("[data-booking-list]");
  if (bookingList) {
    const stays = [...(previewState.stays || [])].sort((a, b) =>
      String(b.checkIn || "").localeCompare(String(a.checkIn || "")),
    );
    bookingList.replaceChildren();
    const empty = $('[data-empty-for="my-table"]');
    const tableWrap = $("#my-table")?.closest(".table-wrap");
    if (tableWrap) tableWrap.hidden = stays.length === 0;
    if (empty) empty.hidden = stays.length > 0;
    stays.forEach((stay) => {
      const statusKey = String(
        stay.bookingStatus || stay.status || "PENDING",
      ).toUpperCase();
      const statusText = statusNames[statusKey] || "Pending";
      const row = document.createElement("tr");
      row.dataset.bookingPreview = String(stay.bookingId || stay.id || "");
      const values = [
        `#${stay.bookingId || stay.id || "—"}`,
        `${stay.roomType || stay.roomName || "Room details pending"}${stay.roomNumber || stay.room ? ` (${stay.roomNumber || stay.room})` : ""}`,
        `${dateLabel(stay.checkIn)} – ${dateLabel(stay.checkOut)}`,
        `${previewState.user?.fullName || stay.guestName || "Guest"} · ${Number(stay.guestCount || stay.guests || 1)} guest${Number(stay.guestCount || stay.guests || 1) === 1 ? "" : "s"}`,
      ];
      values.forEach((value) => {
        const cell = document.createElement("td");
        cell.textContent = value;
        row.append(cell);
      });
      const statusCell = document.createElement("td");
      const badge = document.createElement("span");
      badge.className = `badge ${statusClasses[statusKey] || "badge--pending"}`;
      badge.textContent = statusText;
      statusCell.append(badge);
      row.append(statusCell);
      const amountCell = document.createElement("td");
      amountCell.className = "num";
      amountCell.textContent = money(stay.totalAmount ?? stay.total);
      row.append(amountCell);
      const actionCell = document.createElement("td");
      const actions = document.createElement("div");
      actions.className = "actions";
      const bookingId = String(stay.bookingId || stay.id || "");
      const details = document.createElement("a");
      details.className = "btn btn--ghost btn--sm";
      details.href = `booking-details.html?booking=${encodeURIComponent(bookingId)}&stay=${encodeURIComponent(stay.stayRecord.id)}`;
      details.textContent = "Details";
      actions.append(details);
      if (stay.stayStatus === "CHECKED_IN" && previewState.hasActiveStay) {
        const bill = document.createElement("a");
        bill.className = "btn btn--ghost btn--sm";
        bill.href = `bill.html?booking=${encodeURIComponent(bookingId)}&stay=${encodeURIComponent(stay.stayRecord.id)}`;
        bill.textContent = "View bill";
        actions.append(bill);
      }
      if (["PENDING", "CONFIRMED"].includes(statusKey)) {
        const cancel = document.createElement("button");
        cancel.type = "button";
        cancel.className = "btn btn--ghost btn--sm";
        cancel.dataset.modalOpen = "cancel-modal";
        cancel.dataset.recordId = bookingId;
        cancel.dataset.action = "request-cancellation";
        cancel.dataset.confirmText = `Request cancellation of booking #${bookingId}?`;
        cancel.textContent = "Request cancellation";
        actions.append(cancel);
      }
      if (!actions.children.length) {
        const note = document.createElement("span");
        note.className = "muted";
        note.textContent = "—";
        actions.append(note);
      }
      actionCell.append(actions);
      row.append(actionCell);
      bookingList.append(row);
    });
  }
  const billId = BOOKING && $("[data-bill-booking-id]");
  if (billId) {
    const total = folioTotal();
    $$("[data-bill-booking-id]").forEach((node) => {
      node.textContent = BOOKING.id;
    });
    $$("[data-bill-stay-id]").forEach((node) => {
      node.textContent = String(activeStay.stayRecord.id);
    });
    $("[data-folio-room]") &&
      ($("[data-folio-room]").textContent =
        `${BOOKING.room} (${BOOKING.roomNumber})`);
    $("[data-folio-checkin]") &&
      ($("[data-folio-checkin]").textContent = BOOKING.checkIn);
    $("[data-folio-checkout]") &&
      ($("[data-folio-checkout]").textContent = BOOKING.checkOut);
    $("[data-folio-guests]") &&
      ($("[data-folio-guests]").textContent = String(BOOKING.guests));
    $("[data-folio-total]") &&
      ($("[data-folio-total]").textContent =
        Number(total).toLocaleString("en-BD"));
    $("[data-folio-total-summary]") &&
      ($("[data-folio-total-summary]").textContent = money(total));
    $("[data-folio-paid]") && ($("[data-folio-paid]").textContent = money(0));
    $("[data-folio-balance]") &&
      ($("[data-folio-balance]").textContent = money(total));
    const folioBody = $("[data-folio-items]");
    if (folioBody) {
      folioBody.replaceChildren();
      const lines = [
        {
          name: `${BOOKING.room} (room charge)`,
          quantity: 1,
          amount: baseCharge,
        },
        ...billableCharges().map((row) => ({
          name:
            row.type === "Food"
              ? row.items
                  .map((item) => `${item.name} × ${item.quantity}`)
                  .join(", ")
              : row.name,
          quantity:
            row.type === "Food"
              ? row.items.reduce((sum, item) => sum + item.quantity, 0)
              : row.quantity,
          amount: Number(row.total || 0),
        })),
      ];
      lines.forEach((line) => {
        const row = document.createElement("tr");
        [
          line.name,
          line.quantity,
          Number(line.amount / Math.max(1, line.quantity)).toLocaleString(
            "en-BD",
          ),
          Number(line.amount).toLocaleString("en-BD"),
        ].forEach((value, index) => {
          const cell = document.createElement(index ? "td" : "td");
          cell.className = index ? "num" : "";
          cell.textContent = String(value);
          row.append(cell);
        });
        folioBody.append(row);
      });
    }
    const requests = activeCharges();
    const list = $("[data-pending-requests-list]"),
      empty = $("[data-pending-requests-empty]");
    if (list && empty) {
      list.replaceChildren();
      empty.hidden = requests.length > 0;
      requests.forEach((request) => {
        const card = document.createElement("article");
        card.className = "request-card";
        const heading = document.createElement("h3");
        heading.textContent = `${request.type} · ${request.name || request.items?.map((item) => item.name).join(", ") || request.id}`;
        const details = document.createElement("p");
        details.textContent =
          request.type === "Food"
            ? request.items
                .map((item) => `${item.name} × ${item.quantity}`)
                .join(", ")
            : `${request.quantity} × ${request.name}`;
        const estimate = document.createElement("strong");
        estimate.textContent = `Estimate ${money(request.total)}`;
        const status = document.createElement("span");
        status.className = "badge badge--pending";
        status.textContent = "Preview · Pending";
        card.append(heading, details, estimate, status);
        list.append(card);
      });
    }
  }

  const dashboardStats = $$(".guest-stats .guest-stat");
  if (!serverDashboard && BOOKING && dashboardStats.length >= 4) {
    $("[data-guest-name]") &&
      ($("[data-guest-name]").textContent =
        `${previewState.user?.fullName || "Guest"}.`);
    $("[data-guest-booking-id]") &&
      ($("[data-guest-booking-id]").textContent = BOOKING.id);
    $("[data-guest-stay-id]") &&
      ($("[data-guest-stay-id]").textContent = String(
        activeStay.stayRecord.id,
      ));
    const latestOrder = ordersNow()[0],
      services = servicesNow();
    const total = folioTotal();
    const values = [
      ["Checked in", `Room ${BOOKING.roomNumber}`],
      [money(total), "View current folio"],
      [
        latestOrder?.items?.map((item) => item.name).join(", ") ||
          "No recent orders",
        latestOrder ? money(latestOrder.total) : "Place your first order",
      ],
      [
        `${services.filter((request) => String(request.status).toUpperCase() === "PENDING").length} Pending`,
        services.length ? "View service requests" : "No pending requests",
      ],
    ];
    dashboardStats.forEach((card, index) => {
      const value = $(".stat__value", card),
        note = $(".stat__note", card);
      if (value) value.textContent = values[index][0];
      if (note) note.textContent = values[index][1];
    });
    const stayValues = $$(".guest-stay__body .summary dd");
    [
      `${BOOKING.room} (${BOOKING.roomNumber})`,
      BOOKING.checkIn,
      BOOKING.checkOut,
      "Checked in",
    ].forEach((value, index) => {
      if (stayValues[index]) stayValues[index].textContent = value;
    });
    const activity = $(".guest-activity .empty-state");
    if (activity) {
      const events = [
        {
          date: new Date(`${BOOKING.checkIn} 12:00:00`),
          title: "Current stay checked in",
          detail: `Booking #${BOOKING.id} · Room ${BOOKING.roomNumber}`,
        },
        ...ordersNow().map((order) => ({
          date: new Date(order.date),
          title: "Food order placed",
          detail: `${order.items.map((item) => `${item.name} × ${item.quantity}`).join(", ")} · ${money(order.total)}`,
        })),
        ...servicesNow().map((service) => ({
          date: new Date(service.date),
          title: "Service request submitted",
          detail: `${service.name} · Estimate ${money(service.total)}`,
        })),
      ].sort((a, b) => b.date - a.date);
      activity.replaceChildren();
      if (!events.length) {
        activity.className = "empty-state";
        activity.innerHTML =
          "<h3>No recent activity</h3><p>New booking and request updates will appear here.</p>";
      } else {
        activity.className = "portal-grid";
        events.slice(0, 5).forEach((event) => {
          const row = document.createElement("article");
          row.className = "request-card";
          const title = document.createElement("strong");
          title.textContent = event.title;
          const detail = document.createElement("p");
          detail.textContent = event.detail;
          const when = document.createElement("time");
          when.textContent = Number.isNaN(event.date.getTime())
            ? "Date not recorded"
            : event.date.toLocaleString();
          row.append(title, detail, when);
          activity.append(row);
        });
      }
    }
  }

  const checkoutPanel = $("[data-checkout-panel]");
  if (checkoutPanel && activeStay) {
    const checkoutButton = $("[data-checkout-request]", checkoutPanel);
    const statusRoot = $("[data-checkout-request-status]", checkoutPanel);
    const checkoutRequest = window.RMSAuthPreview?.getCheckoutRequest?.(
      activeStay.bookingId || activeStay.id,
      activeStay.stayRecord.id,
    );
    if (checkoutButton)
      checkoutButton.hidden =
        Boolean(checkoutRequest) || !canSubmitGuestRequest();
    if (statusRoot && checkoutRequest) {
      const status = document.createElement("p");
      status.className = "portal-note";
      status.textContent =
        checkoutRequest.status === "COMPLETED"
          ? `Check-out completed ${dateText(checkoutRequest.completedAt)}.`
          : `Check-out requested ${dateText(checkoutRequest.requestedAt)} · Status: ${checkoutRequest.status}. Staff will review your final bill, payment, and room inspection.`;
      statusRoot.replaceChildren(status);
    }
    checkoutButton?.addEventListener("click", () => {
      if (
        !canSubmitGuestRequest() ||
        window.RMSAuthPreview?.getCheckoutRequest?.(
          activeStay.bookingId || activeStay.id,
          activeStay.stayRecord.id,
        )
      )
        return;
      if (
        !window.confirm(
          "Submit a check-out request for this stay? Your stay will remain checked in until staff review the bill, verify payment, complete the room inspection, and confirm check-out.",
        )
      )
        return;
      const saved = window.RMSAuthPreview?.requestCheckout?.(
        activeStay.bookingId || activeStay.id,
        activeStay.stayRecord.id,
      );
      if (!saved) {
        window.RMS?.toast?.(
          "Could not create the check-out request. Refresh and verify the stay status.",
          "error",
        );
        return;
      }
      window.RMS?.toast?.(
        "Check-out request submitted. Your stay remains active until staff confirms it.",
        "success",
      );
      location.reload();
    });
  }

  // Guest ordering uses the existing menu cards and keeps all browser-only behavior labeled as a preview.
  const foodPortal = $("[data-food-portal]");
  const dishes = [...document.querySelectorAll(".dish-card")];
  if (foodPortal && dishes.length) {
    const cart = $("[data-food-cart]");
    const grid = $(".dish-grid");
    const basket = new Map();
    let visibleLimit = 6;
    let matchingDishes = [];
    const categories = {
      "Hilsa Curry Set": "dinner",
      "Grilled Prawn Platter": "dinner",
      "Chicken Biryani": "lunch",
      "Fresh Fruit Bowl": "breakfast",
      "Club Sandwich": "snacks",
      "Crispy Fish Fritters": "snacks",
      "Coconut Prawn Curry": "dinner",
      "Mango Lassi": "drinks",
      "Coastal Green Salad": "lunch",
      "Spiced Grilled Fish": "dinner",
      "Chocolate Lava Cake": "desserts",
      "Coastal Lentil Soup": "lunch",
    };
    dishes.forEach((card) => {
      const name = $("h2", card)?.textContent.trim();
      const price = Number(
        $(".dish-card__footer .price", card)?.textContent.replace(
          /[^\d]/g,
          "",
        ) || 0,
      );
      card.dataset.foodCategory = categories[name] || "lunch";
      card.dataset.foodPrice = String(price);
      const footer = $(".dish-card__footer", card);
      if (!name || !price || !footer) return;
      const controls = document.createElement("div");
      controls.className = "food-card-controls";
      controls.innerHTML =
        '<div class="food-quantity"><button type="button" data-qty-step="-1" aria-label="Decrease quantity">−</button><input type="number" min="1" max="20" value="1" aria-label="Quantity"><button type="button" data-qty-step="1" aria-label="Increase quantity">+</button></div><button type="button" class="btn btn--primary btn--sm" data-add-food><span aria-hidden="true">🛒</span> Add to Cart</button>';
      const quantity = $("input", controls);
      $$("[data-qty-step]", controls).forEach((button) =>
        button.addEventListener("click", () => {
          quantity.value = String(
            Math.max(
              1,
              Math.min(
                20,
                Number(quantity.value || 1) + Number(button.dataset.qtyStep),
              ),
            ),
          );
        }),
      );
      const add = $("[data-add-food]", controls);
      if (card.classList.contains("dish-card--unavailable")) {
        add.disabled = true;
        add.textContent = "Sold out";
      } else
        add.addEventListener("click", (event) => {
          event.preventDefault();
          event.stopPropagation();
          if (!canSubmitGuestRequest()) {
            window.RMS?.toast?.(
              "An active checked-in stay is required.",
              "info",
            );
            return;
          }
          const image = $("img", card);
          const item = basket.get(name) || {
            name,
            price,
            quantity: 0,
            image: image?.src || "",
            alt: image?.alt || name,
          };
          item.quantity = Math.min(
            99,
            item.quantity +
              Math.max(1, Math.min(20, Number(quantity.value || 1))),
          );
          basket.set(name, item);
          renderCart();
        });
      footer.after(controls);
    });
    const applyFilters = (resetLimit = false) => {
      if (resetLimit) visibleLimit = 6;
      const active =
        $("[data-food-category].is-active")?.dataset.foodCategory || "all";
      const query = String($("[data-food-search]")?.value || "")
        .trim()
        .toLowerCase();
      matchingDishes = dishes.filter((card) => {
        const text = card.textContent.toLowerCase();
        return (
          (active === "all" || card.dataset.foodCategory === active) &&
          (!query || text.includes(query))
        );
      });
      const visibleSet = new Set(matchingDishes.slice(0, visibleLimit));
      dishes.forEach((card) => {
        card.hidden = !visibleSet.has(card);
      });
      $("[data-food-empty]")?.toggleAttribute(
        "hidden",
        matchingDishes.length > 0,
      );
      const more = $("[data-dish-load-more]", foodPortal);
      if (more) {
        more.hidden = matchingDishes.length <= 6;
        more.textContent =
          visibleLimit >= matchingDishes.length
            ? "Show fewer"
            : `See more (${matchingDishes.length - visibleLimit})`;
        more.setAttribute(
          "aria-expanded",
          String(visibleLimit >= matchingDishes.length),
        );
      }
    };
    document.querySelectorAll("[data-food-category]").forEach((button) =>
      button.addEventListener("click", () => {
        document
          .querySelectorAll("[data-food-category]")
          .forEach((x) => x.classList.toggle("is-active", x === button));
        applyFilters(true);
      }),
    );
    $("[data-food-search]")?.addEventListener("input", () =>
      applyFilters(true),
    );
    $("[data-food-sort]")?.addEventListener("change", (event) => {
      const cards = [...dishes];
      if (event.target.value === "name")
        cards.sort((a, b) =>
          $("h2", a).textContent.localeCompare($("h2", b).textContent),
        );
      if (event.target.value === "price-low")
        cards.sort(
          (a, b) => Number(a.dataset.foodPrice) - Number(b.dataset.foodPrice),
        );
      if (event.target.value === "price-high")
        cards.sort(
          (a, b) => Number(b.dataset.foodPrice) - Number(a.dataset.foodPrice),
        );
      cards.forEach((card) => grid.append(card));
      applyFilters(true);
    });
    $("[data-dish-load-more]", foodPortal)?.addEventListener("click", () => {
      visibleLimit =
        visibleLimit >= matchingDishes.length ? 6 : matchingDishes.length;
      applyFilters();
      if (visibleLimit === 6)
        grid.scrollIntoView({ behavior: "smooth", block: "start" });
    });
    $("[data-checkout-review]", cart)?.addEventListener("click", () => {
      $("[data-policy-agree]")?.scrollIntoView({
        behavior: "smooth",
        block: "center",
      });
      $("[data-policy-agree]")?.focus({ preventScroll: true });
    });
    const renderCart = () => {
      const items = [...basket.values()];
      const subtotal = items.reduce(
        (sum, item) => sum + item.price * item.quantity,
        0,
      );
      $("[data-cart-subtotal]", cart).textContent = money(subtotal);
      $("[data-cart-total]", foodPortal).textContent = money(subtotal);
      $("[data-cart-count]", cart).textContent = String(
        items.reduce((sum, item) => sum + item.quantity, 0),
      );
      const root = $("[data-cart-items]", cart);
      root.replaceChildren();
      if (!items.length) {
        const empty = document.createElement("div");
        empty.className = "food-cart__empty";
        empty.innerHTML =
          '<span aria-hidden="true">♨</span><h3>Your cart is empty</h3><p>Add a dish from the menu to get started.</p>';
        root.append(empty);
      }
      items.forEach((item) => {
        const row = document.createElement("article");
        row.className = "food-cart-item";
        const image = document.createElement("img");
        image.src = item.image;
        image.alt = item.alt;
        image.loading = "lazy";
        const details = document.createElement("div");
        details.className = "food-cart-item__details";
        const name = document.createElement("strong");
        name.textContent = item.name;
        const price = document.createElement("span");
        price.textContent = money(item.price);
        const controls = document.createElement("div");
        controls.className = "food-cart-item__controls";
        const decrease = document.createElement("button");
        decrease.type = "button";
        decrease.textContent = "−";
        decrease.setAttribute("aria-label", `Remove one ${item.name}`);
        const qty = document.createElement("span");
        qty.textContent = String(item.quantity);
        const increase = document.createElement("button");
        increase.type = "button";
        increase.textContent = "+";
        increase.setAttribute("aria-label", `Add one ${item.name}`);
        decrease.addEventListener("click", () => {
          item.quantity--;
          if (item.quantity <= 0) basket.delete(item.name);
          renderCart();
        });
        increase.addEventListener("click", () => {
          item.quantity = Math.min(99, item.quantity + 1);
          renderCart();
        });
        controls.append(decrease, qty, increase);
        details.append(name, price, controls);
        const remove = document.createElement("button");
        remove.type = "button";
        remove.className = "food-cart-item__remove";
        remove.textContent = "×";
        remove.setAttribute("aria-label", `Remove ${item.name} from cart`);
        remove.addEventListener("click", () => {
          basket.delete(item.name);
          renderCart();
        });
        row.append(image, details, remove);
        root.append(row);
      });
      $("[data-place-order]", foodPortal).disabled =
        !items.length || !$("[data-policy-agree]", foodPortal).checked;
    };
    $("[data-policy-agree]", foodPortal).addEventListener("change", renderCart);
    $("[data-place-order]", foodPortal).addEventListener("click", () => {
      const items = [...basket.values()].map((x) => ({ ...x }));
      if (!canSubmitGuestRequest()) {
        $("[data-cart-feedback]", foodPortal).textContent =
          "An active checked-in stay is required. The order was not saved.";
        return;
      }
      if (!items.length || !$("[data-policy-agree]", foodPortal).checked)
        return;
      const total = items.reduce(
        (sum, item) => sum + item.price * item.quantity,
        0,
      );
      const order = {
        id: `PREVIEW-${Date.now()}`,
        date: new Date().toISOString(),
        stayId: String(activeStay.stayRecord.id),
        bookingId: String(activeStay.bookingId || activeStay.id),
        items,
        total,
        status: "Pending",
        type: "Food",
      };
      if (!write("orders", [order, ...ordersNow()])) {
        $("[data-cart-feedback]", foodPortal).textContent =
          "Could not save the browser preview. The order was not sent.";
        return;
      }
      basket.clear();
      $("[data-policy-agree]", foodPortal).checked = false;
      renderCart();
      $("[data-cart-feedback]", foodPortal).textContent =
        "Preview only: this order is saved in this browser and has not been sent to resort staff.";
      window.RMS?.toast?.(
        "Preview order saved. It is not sent to resort staff.",
        "info",
      );
    });
    applyFilters();
    renderCart();
  }

  // Service requests are also a local preview, with a review step before saving.
  const serviceForm = $("[data-service-form]"),
    servicePanel = $("#service-request-form");
  let selectedService = null;
  document.querySelectorAll("[data-request-service]").forEach((button) =>
    button.addEventListener("click", () => {
      if (!canSubmitGuestRequest()) {
        window.RMS?.toast?.("An active checked-in stay is required.", "info");
        return;
      }
      const card = button.closest("[data-service]");
      selectedService = {
        name: card.dataset.service,
        price: Number(card.dataset.price),
        unit: card.dataset.unit,
      };
      servicePanel.hidden = false;
      serviceForm.elements.service.value = selectedService.name;
      $("[data-service-total]").textContent = money(
        selectedService.price *
          Number(serviceForm.elements.quantity.value || 1),
      );
      servicePanel.scrollIntoView({ behavior: "smooth", block: "center" });
    }),
  );
  if (serviceForm) {
    serviceForm.elements.quantity.addEventListener("input", () => {
      if (selectedService)
        $("[data-service-total]").textContent = money(
          selectedService.price *
            Number(serviceForm.elements.quantity.value || 1),
        );
    });
    $("[data-close-service]").addEventListener("click", () => {
      servicePanel.hidden = true;
      selectedService = null;
    });
    serviceForm.addEventListener("submit", (event) => {
      event.preventDefault();
      if (
        !canSubmitGuestRequest() ||
        !selectedService ||
        !serviceForm.reportValidity()
      )
        return;
      const values = new FormData(serviceForm);
      const request = {
        id: `SERVICE-${Date.now()}`,
        date: new Date().toISOString(),
        stayId: String(activeStay.stayRecord.id),
        bookingId: String(activeStay.bookingId || activeStay.id),
        type: "Service",
        name: selectedService.name,
        quantity: Number(values.get("quantity")),
        total: selectedService.price * Number(values.get("quantity")),
        preferredDate: values.get("date"),
        preferredTime: values.get("time"),
        instructions: values.get("instructions"),
        status: "Pending",
      };
      if (!write("services", [request, ...servicesNow()])) {
        window.RMS?.toast?.(
          "This browser could not save the preview. No request was sent.",
          "info",
        );
        return;
      }
      serviceForm.reset();
      servicePanel.hidden = true;
      selectedService = null;
      renderServiceHistory();
      window.RMS?.toast?.(
        "Preview saved in this browser only. It was not sent to resort staff.",
        "info",
      );
    });
  }
  function renderServiceHistory() {
    const root = $("[data-service-history]");
    if (!root) return;
    const rows = servicesNow();
    root.replaceChildren();
    if (!rows.length) {
      root.className = "empty-state";
      root.innerHTML =
        "<h3>No service requests recorded</h3><p>Submitted demo requests appear here for this browser session only.</p>";
      return;
    }
    root.className = "portal-grid";
    rows.forEach((x) => {
      const card = document.createElement("article");
      card.className = "request-card";
      const meta = document.createElement("div");
      meta.className = "request-card__meta";
      const title = document.createElement("strong");
      title.textContent = x.name;
      const badge = document.createElement("span");
      badge.className = `badge ${String(x.status).toUpperCase() === "COMPLETED" ? "badge--completed" : String(x.status).toUpperCase() === "REJECTED" ? "badge--rejected" : "badge--pending"}`;
      badge.textContent = x.status || "Pending";
      meta.append(title, badge);
      const quantity = document.createElement("p");
      quantity.textContent = `${x.quantity} × ${money(x.total / x.quantity)}`;
      const date = document.createElement("p");
      date.className = "muted";
      date.textContent = `Requested ${dateText(x.date)} · Estimate ${money(x.total)}`;
      card.append(meta, quantity, date);
      if (x.preferredDate || x.preferredTime) {
        const schedule = document.createElement("p");
        schedule.textContent = `Preferred: ${x.preferredDate || "date flexible"}${x.preferredTime ? ` at ${x.preferredTime}` : ""}`;
        card.append(schedule);
      }
      if (x.instructions) {
        const note = document.createElement("p");
        note.textContent = `Instructions: ${x.instructions}`;
        card.append(note);
      }
      root.append(card);
    });
  }
  renderServiceHistory();

  // Orders page shows only the local preview and clearly labels its source.
  function renderOrders() {
    const ordersRoot = $("[data-orders-list]");
    if (!ordersRoot) return;
    const orders = ordersNow();
    const current = orders.filter(
      (order) => !["Delivered", "Rejected"].includes(order.status),
    );
    const history = orders.filter((order) =>
      ["Delivered", "Rejected"].includes(order.status),
    );
    const currentEmpty = $("[data-orders-empty]"),
      historyRoot = $("[data-orders-history]");
    currentEmpty && (currentEmpty.hidden = current.length > 0);
    ordersRoot.replaceChildren();
    if (current.length) {
      const note = document.createElement("p");
      note.className = "portal-note";
      note.textContent =
        "Browser preview orders only; they are not on the resort system.";
      ordersRoot.append(note);
      current.forEach((order) => {
        const card = document.createElement("article");
        card.className = "request-card";
        const title = document.createElement("h3");
        title.textContent = `${order.type} · ${order.id}`;
        const badge = document.createElement("span");
        badge.className = `badge ${String(order.status).toUpperCase() === "REJECTED" ? "badge--rejected" : String(order.status).toUpperCase() === "DELIVERED" ? "badge--paid" : "badge--pending"}`;
        badge.textContent = order.status || "Pending";
        const date = document.createElement("p");
        date.textContent = dateText(order.date);
        const details = document.createElement("p");
        details.textContent = order.items
          .map((x) => `${x.name} × ${x.quantity}`)
          .join(", ");
        const total = document.createElement("strong");
        total.textContent = money(order.total);
        const note = document.createElement("p");
        note.className = "muted";
        note.textContent = "Status is not connected to resort processing.";
        card.append(title, badge, date, details, total, note);
        ordersRoot.append(card);
      });
    }
    if (historyRoot) {
      historyRoot.replaceChildren();
      if (!history.length) {
        historyRoot.className = "empty-state";
        historyRoot.innerHTML =
          "<h3>No order history available</h3><p>Completed or rejected orders will appear here when the resort system provides them.</p>";
      } else {
        historyRoot.className = "portal-grid";
        history.forEach((order) => {
          const card = document.createElement("article");
          card.className = "request-card";
          const title = document.createElement("h3");
          title.textContent = `Food · ${order.id}`;
          const status = document.createElement("span");
          status.className = `badge ${String(order.status).toUpperCase() === "REJECTED" ? "badge--rejected" : "badge--paid"}`;
          status.textContent = order.status;
          const detail = document.createElement("p");
          detail.textContent = order.items
            .map((item) => `${item.name} × ${item.quantity}`)
            .join(", ");
          const amount = document.createElement("strong");
          amount.textContent = money(order.total);
          card.append(title, status, detail, amount);
          historyRoot.append(card);
        });
      }
    }
  }
  renderOrders();
})();
