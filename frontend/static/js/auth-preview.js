/* Isolated, tab-scoped authentication preview. It is not an authorization layer. */
(() => {
  // Django renders its own navigation from the current session.
  if (document.querySelector("[data-django-navbar]")) return;
  const SESSION_KEY = "saltwind.auth-preview.session.v1";
  const STAYS_KEY = "saltwind.auth-preview.stays.v1";
  const GUEST_PORTAL_KEY = "saltwind.guest.portal.preview.v1";
  const INTENT_KEY = "saltwind.auth-preview.intent.v1";
  const read = (storage, key, fallback) => {
    try {
      return JSON.parse(storage.getItem(key)) ?? fallback;
    } catch {
      return fallback;
    }
  };
  const write = (storage, key, value) => {
    try {
      storage.setItem(key, JSON.stringify(value));
      return true;
    } catch {
      return false;
    }
  };
  const normalized = (value) =>
    String(value || "")
      .trim()
      .toLowerCase();
  const accountKey = (user) =>
    normalized(user?.username || user?.email || "demo-guest");
  const onCheckoutAdminPreview = () =>
    location.pathname.split("/").pop().toLowerCase() ===
    "admin-guest-requests.html";
  const normalizeBooking = (record) => {
    const rawBooking =
      record.bookingRecord?.status ||
      record.bookingStatus ||
      record.status ||
      "PENDING";
    const bookingStatus =
      String(rawBooking).toUpperCase() === "COMPLETED"
        ? "CONFIRMED"
        : String(rawBooking).toUpperCase();
    const rawStay = String(
      record.stayRecord?.status || record.stayStatus || "NOT_ARRIVED",
    )
      .trim()
      .toUpperCase()
      .replace(/[\s-]+/g, "_");
    const stayStatus = ["UPCOMING", "NOT_STARTED", "NOT_ARRIVED"].includes(
      rawStay,
    )
      ? "NOT_ARRIVED"
      : rawStay;
    const bookingRecord = {
      ...(record.bookingRecord || {}),
      id: String(record.bookingRecord?.id || record.bookingId || record.id),
      status: bookingStatus,
    };
    const stayRecord = {
      ...(record.stayRecord || {}),
      id: String(record.stayRecord?.id || record.stayId || bookingRecord.id),
      status: stayStatus,
      checkInAt: record.stayRecord?.checkInAt || record.checkInAt || null,
      checkOutAt: record.stayRecord?.checkOutAt || record.checkOutAt || null,
      eligible: record.stayRecord?.eligible ?? record.eligible,
    };
    return {
      ...record,
      bookingRecord,
      stayRecord,
      bookingId: bookingRecord.id,
      bookingStatus: bookingRecord.status,
      stayStatus: stayRecord.status,
      checkInAt: stayRecord.checkInAt || null,
      checkOutAt: stayRecord.checkOutAt || null,
      eligible: stayRecord.eligible,
    };
  };
  const previewBookings = (user, activeGuest = false) => {
    const guestName = user?.fullName || user?.username || "Demo Guest";
    const booking = (data) => ({ guestName, guestCount: 2, ...data });
    const confirmed = booking({
      id: "1042",
      bookingId: "1042",
      bookingStatus: "CONFIRMED",
      stayStatus: activeGuest ? "CHECKED_IN" : "NOT_ARRIVED",
      checkInAt: activeGuest ? "2026-12-10T09:00:00+06:00" : null,
      room: "204",
      roomType: "Deluxe Sea View",
      checkIn: activeGuest ? "2026-12-10" : "2027-01-10",
      checkOut: activeGuest ? "2026-12-12" : "2027-01-12",
      totalAmount: 8800,
      guestPhone: "01700001042",
    });
    const pending = booking({
      id: "1051",
      bookingId: "1051",
      bookingStatus: "PENDING",
      stayStatus: "NOT_ARRIVED",
      room: "112",
      roomType: "Garden Double",
      checkIn: "2026-12-20",
      checkOut: "2026-12-22",
      totalAmount: 6900,
      guestPhone: "01700001051",
    });
    const rejected = booking({
      id: "0987",
      bookingId: "0987",
      bookingStatus: "REJECTED",
      stayStatus: "NOT_ARRIVED",
      room: "101",
      roomType: "Garden Single",
      checkIn: "2026-11-15",
      checkOut: "2026-11-16",
      guestCount: 1,
      totalAmount: 2500,
      guestPhone: "01700000987",
    });
    const cancelled = booking({
      id: "0972",
      bookingId: "0972",
      bookingStatus: "CANCELLED",
      stayStatus: "NOT_ARRIVED",
      room: "114",
      roomType: "Garden Double",
      checkIn: "2026-10-10",
      checkOut: "2026-10-12",
      totalAmount: 6900,
      guestPhone: "01700000972",
    });
    if (activeGuest) return [confirmed];
    return [confirmed, pending, rejected, cancelled];
  };
  const readSession = () => read(sessionStorage, SESSION_KEY, null);
  const readStays = (user) => {
    const all = read(localStorage, STAYS_KEY, {});
    if (Array.isArray(all[accountKey(user)]))
      return all[accountKey(user)].map(normalizeBooking);
    return previewBookings(user).map(normalizeBooking);
  };
  const saveStays = (user, stays) => {
    const all = read(localStorage, STAYS_KEY, {});
    all[accountKey(user)] = stays.map(normalizeBooking);
    write(localStorage, STAYS_KEY, all);
  };
  const state = () => {
    const session = readSession();
    if (!session?.isAuthenticated || !session.user)
      return {
        isAuthenticated: false,
        user: null,
        stays: [],
        activeStays: [],
        hasActiveStay: false,
      };
    const stays = readStays(session.user);
    const activeStays = stays.filter(
      (stay) =>
        stay.stayRecord.status === "CHECKED_IN" &&
        stay.stayRecord.eligible !== false,
    );
    return {
      ...session,
      stays,
      activeStays,
      hasActiveStay: activeStays.length > 0,
    };
  };
  const previewFolioForStay = (current, stay) => {
    const portal = read(localStorage, GUEST_PORTAL_KEY, {}),
      account = portal[accountKey(current.user)] || {};
    const rows = [
      ...(Array.isArray(account.orders) ? account.orders : []),
      ...(Array.isArray(account.services) ? account.services : []),
    ].filter((row) =>
      row.stayId
        ? String(row.stayId) === String(stay.stayRecord.id)
        : current.activeStays.length === 1 &&
          stay.stayRecord.status === "CHECKED_IN",
    );
    const billable = rows.filter((row) =>
      ["APPROVED", "CONFIRMED", "COMPLETED", "DELIVERED", "PROCESSED"].includes(
        String(row.status || "").toUpperCase(),
      ),
    );
    const pending = rows.filter(
      (row) => String(row.status || "").toUpperCase() === "PENDING",
    );
    const amountFor = (list, type) =>
      list
        .filter((row) => row.type === type)
        .reduce((sum, row) => sum + Number(row.total || 0), 0);
    const roomCharge = Number(stay.totalAmount ?? stay.total ?? 0),
      foodCharges = amountFor(billable, "Food"),
      serviceCharges = amountFor(billable, "Service");
    return {
      roomCharge,
      foodCharges,
      serviceCharges,
      pendingEstimates: pending.reduce(
        (sum, row) => sum + Number(row.total || 0),
        0,
      ),
      pendingItems: pending.map((row) => ({
        type: row.type,
        name:
          row.name || row.items?.map((item) => item.name).join(", ") || row.id,
        total: Number(row.total || 0),
      })),
      total: roomCharge + foodCharges + serviceCharges,
    };
  };
  const safeNext = (value) => {
    if (!value) return "";
    try {
      const target = new URL(value, location.href);
      if (
        target.origin !== location.origin ||
        !target.pathname.startsWith(
          location.pathname.slice(0, location.pathname.lastIndexOf("/") + 1),
        ) ||
        !target.pathname.endsWith(".html")
      )
        return "";
      return `${target.pathname.split("/").pop()}${target.search}${target.hash}`;
    } catch {
      return "";
    }
  };
  const nav = document.querySelector("[data-nav]");
  const toast = (message, type = "info") => window.RMS?.toast(message, type);
  const go = (path, message = "") => {
    if (message) {
      try {
        sessionStorage.setItem("saltwind.auth-preview.notice.v1", message);
      } catch {}
    }
    location.assign(path);
  };
  const initials = (name) =>
    String(name || "G")
      .trim()
      .split(/\s+/)
      .slice(0, 2)
      .map((part) => part.charAt(0))
      .join("")
      .toUpperCase() || "G";

  function renderNavbar(current) {
    if (!nav) return;
    nav.querySelectorAll("a").forEach((link) => {
      if (link.textContent.trim().toLowerCase() === "my bookings")
        link.remove();
      if (link.textContent.trim().toLowerCase() === "guest dashboard")
        link.remove();
      if (link.textContent.trim().toLowerCase() === "payments") link.remove();
    });
    nav.querySelector("[data-auth-profile]")?.remove();
    let authArea = nav.querySelector(".site-nav__auth");
    if (!current.isAuthenticated) {
      if (!authArea) {
        authArea = document.createElement("span");
        authArea.className = "site-nav__auth";
        const book = nav.querySelector(".nav-book");
        nav.insertBefore(authArea, book || null);
      }
      authArea.hidden = false;
      authArea.replaceChildren();
      [
        ["Log in", "login.html", "btn btn--ghost btn--sm"],
        ["Create account", "register.html", "btn btn--primary btn--sm"],
      ].forEach(([label, href, klass]) => {
        const a = document.createElement("a");
        a.className = klass;
        a.href = href;
        a.textContent = label;
        authArea.append(a);
      });
      return;
    }
    authArea?.remove();
    if (current.hasActiveStay) {
      const guest = document.createElement("a");
      guest.href = "guest-dashboard.html";
      guest.textContent = "Guest Dashboard";
      guest.dataset.authGuestLink = "";
      const book = nav.querySelector(".nav-book");
      nav.insertBefore(guest, book || null);
    }
    const wrapper = document.createElement("div");
    wrapper.className = "dropdown profile-menu";
    wrapper.dataset.authProfile = "";
    const button = document.createElement("button");
    button.type = "button";
    button.className = "dropdown__btn profile-menu__button";
    button.setAttribute("aria-expanded", "false");
    button.setAttribute("aria-haspopup", "true");
    const avatar = document.createElement("span");
    avatar.className = "profile-menu__avatar";
    avatar.setAttribute("aria-hidden", "true");
    avatar.textContent = initials(current.user.fullName);
    const label = document.createElement("span");
    label.textContent = "Account";
    button.append(avatar, label);
    const menu = document.createElement("div");
    menu.className = "dropdown__menu";
    menu.setAttribute("aria-label", "Account menu");
    const preview = document.createElement("p");
    preview.className = "profile-menu__preview";
    preview.textContent = "Mock preview session";
    menu.append(preview);
    [
      ["My Profile", "profile.html"],
      ["My Bookings", "my-bookings.html"],
    ].forEach(([text, href]) => {
      const a = document.createElement("a");
      a.href = href;
      a.textContent = text;
      menu.append(a);
    });
    {
      const a = document.createElement("a");
      a.href = "payments.html";
      a.textContent = "Payments";
      menu.append(a);
    }
    const logout = document.createElement("button");
    logout.type = "button";
    logout.className = "dropdown__link";
    logout.dataset.mockLogout = "";
    logout.textContent = "Log out";
    menu.append(logout);
    wrapper.append(button, menu);
    const book = nav.querySelector(".nav-book");
    nav.insertBefore(wrapper, book || null);
    button.addEventListener("click", (event) => {
      event.stopPropagation();
      const open = wrapper.classList.toggle("is-open");
      button.setAttribute("aria-expanded", String(open));
    });
    document.addEventListener("click", (event) => {
      if (!wrapper.contains(event.target)) {
        wrapper.classList.remove("is-open");
        button.setAttribute("aria-expanded", "false");
      }
    });
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape") {
        wrapper.classList.remove("is-open");
        button.setAttribute("aria-expanded", "false");
      }
    });
  }

  function setLogin(user, mode) {
    const allStays = read(localStorage, STAYS_KEY, {});
    const existing = allStays[accountKey(user)];
    const stays = Array.isArray(existing)
      ? existing
      : previewBookings(user, mode === "active-guest");
    if (!Array.isArray(existing) && mode === "active-guest")
      stays[0].eligible = true;
    saveStays(user, stays);
    write(sessionStorage, SESSION_KEY, {
      isAuthenticated: true,
      user,
      startedAt: new Date().toISOString(),
    });
  }
  function logout() {
    sessionStorage.removeItem(SESSION_KEY);
    sessionStorage.removeItem(INTENT_KEY);
    go("index.html", "You are signed out of the mock preview.");
  }
  window.RMSAuthPreview = {
    getState: state,
    hasActiveStay: () => state().hasActiveStay,
    getActiveStay(stayId) {
      const current = state();
      if (!current.isAuthenticated) return null;
      const eligible = current.activeStays || [];
      return stayId
        ? eligible.find(
            (stay) => String(stay.stayRecord.id) === String(stayId),
          ) || null
        : eligible[0] || null;
    },
    canUseGuestPortal(stayId) {
      return Boolean(this.getActiveStay(stayId));
    },
    getBooking(bookingId, stayId) {
      const current = state();
      return (
        current.stays.find(
          (stay) =>
            String(stay.bookingId || stay.id) === String(bookingId) &&
            (!stayId || String(stay.stayRecord.id) === String(stayId)),
        ) || null
      );
    },
    requestCheckout(bookingId, stayId) {
      const current = state();
      if (!current.isAuthenticated || !current.user || !stayId) return false;
      const eligible = current.activeStays.find(
        (stay) =>
          String(stay.bookingRecord.id) === String(bookingId) &&
          String(stay.stayRecord.id) === String(stayId),
      );
      if (!eligible) return false;
      const all = read(localStorage, STAYS_KEY, {}),
        key = accountKey(current.user);
      if (!Array.isArray(all[key])) return false;
      let created = false;
      all[key] = all[key].map((raw) => {
        const stay = normalizeBooking(raw);
        if (
          String(stay.bookingRecord.id) !== String(bookingId) ||
          String(stay.stayRecord.id) !== String(stayId) ||
          stay.stayRecord.status !== "CHECKED_IN" ||
          stay.checkoutRequest
        )
          return stay;
        created = true;
        return {
          ...stay,
          checkoutRequest: {
            id: `CHECKOUT-${Date.now()}`,
            bookingId: String(bookingId),
            stayId: String(stayId),
            guestName:
              current.user.fullName || current.user.username || "Guest",
            room:
              [stay.roomType, stay.room || stay.roomNumber]
                .filter(Boolean)
                .join(" · ") || "Room not specified",
            status: "PENDING",
            requestedAt: new Date().toISOString(),
            billReviewed: false,
            paymentStatus: "UNPAID",
            roomInspectionComplete: false,
          },
        };
      });
      return created ? write(localStorage, STAYS_KEY, all) : false;
    },
    getCheckoutRequests() {
      const current = state();
      if (!current.isAuthenticated || !current.user) return [];
      return current.stays
        .filter((stay) => stay.checkoutRequest)
        .map((stay) => {
          const request = stay.checkoutRequest;
          const folio = previewFolioForStay(current, stay);
          return {
            ...request,
            bookingId: String(stay.bookingRecord.id),
            stayId: String(stay.stayRecord.id),
            guestName:
              request.guestName ||
              stay.guestName ||
              current.user.fullName ||
              current.user.username,
            room:
              request.room ||
              [stay.roomType, stay.room || stay.roomNumber]
                .filter(Boolean)
                .join(" · ") ||
              "Room not specified",
            stayStatus: stay.stayRecord.status,
            checkOutAt: stay.stayRecord.checkOutAt,
            billReviewedCurrent:
              request.billReviewed === true &&
              Number(request.reviewedTotal) === folio.total,
            folio,
          };
        });
    },
    getCheckoutRequest(bookingId, stayId) {
      return (
        this.getCheckoutRequests().find(
          (request) =>
            String(request.bookingId) === String(bookingId) &&
            String(request.stayId) === String(stayId),
        ) || null
      );
    },
    updateCheckoutRequest(bookingId, stayId, action) {
      const current = state();
      if (!onCheckoutAdminPreview()) return false;
      if (
        !current.isAuthenticated ||
        !current.user ||
        !current.activeStays.some(
          (stay) =>
            String(stay.bookingRecord.id) === String(bookingId) &&
            String(stay.stayRecord.id) === String(stayId),
        )
      )
        return false;
      const all = read(localStorage, STAYS_KEY, {}),
        key = accountKey(current.user);
      if (!Array.isArray(all[key])) return false;
      let changed = false;
      all[key] = all[key].map((raw) => {
        const stay = normalizeBooking(raw),
          request = stay.checkoutRequest;
        if (
          String(stay.bookingRecord.id) !== String(bookingId) ||
          String(stay.stayRecord.id) !== String(stayId) ||
          !request ||
          request.status !== "PENDING"
        )
          return stay;
        const nextRequest = { ...request },
          folio = previewFolioForStay(current, stay);
        if (action === "review-bill") {
          nextRequest.billReviewed = true;
          nextRequest.reviewedTotal = folio.total;
          nextRequest.billReviewedAt = new Date().toISOString();
          nextRequest.paymentStatus = "UNPAID";
          nextRequest.paymentVerifiedAt = null;
        } else if (
          action === "verify-payment" &&
          request.billReviewed &&
          Number(request.reviewedTotal) === folio.total
        ) {
          nextRequest.paymentStatus = "PAID";
          nextRequest.paymentVerifiedAt = new Date().toISOString();
        } else if (action === "inspect-room") {
          nextRequest.roomInspectionComplete = true;
          nextRequest.roomInspectionCompletedAt = new Date().toISOString();
        } else return stay;
        changed = true;
        return { ...stay, checkoutRequest: nextRequest };
      });
      return changed ? write(localStorage, STAYS_KEY, all) : false;
    },
    getAdminCheckedInStays() {
      const current = state();
      if (!current.isAuthenticated || !current.user) return [];
      return current.stays
        .filter(
          (stay) =>
            stay.stayRecord.status === "CHECKED_IN" &&
            stay.stayRecord.eligible !== false,
        )
        .map((stay) => ({
          guestName: current.user.fullName || current.user.username || "Guest",
          bookingId: String(stay.bookingRecord.id),
          stayId: String(stay.stayRecord.id),
          room:
            [stay.roomType, stay.room || stay.roomNumber]
              .filter(Boolean)
              .join(" · ") || "Room not specified",
          checkInAt: stay.stayRecord.checkInAt,
          checkOut: stay.checkOut || "",
          guestCount: stay.guestCount || "",
        }));
    },
    updateProfile(changes) {
      const current = state();
      if (!current.isAuthenticated) return false;
      const user = { ...current.user, ...changes };
      return write(sessionStorage, SESSION_KEY, { ...readSession(), user });
    },
    getPaymentPreview() {
      const current = state();
      if (!current.isAuthenticated || !current.user)
        return { transactions: [], totalPaid: 0, outstanding: 0 };
      const statuses = ["PAID", "PENDING", "FAILED", "REFUNDED"];
      const transactions = current.stays.map((stay, index) => {
        const bookingId = String(stay.bookingRecord.id),
          stayId = String(stay.stayRecord.id),
          total = Math.max(0, Number(stay.totalAmount ?? stay.total ?? 0));
        const status = statuses[index % statuses.length],
          amount = Math.round(total * 0.25);
        return {
          id: `TXN-${bookingId}-${stayId}`,
          bookingId,
          stayId,
          date: stay.stayRecord.checkInAt || stay.checkIn || "",
          method: [
            "Card preview",
            "Mobile banking preview",
            "Bank transfer preview",
            "Card preview",
          ][index % 4],
          amount,
          type:
            stay.stayRecord.status === "CHECKED_OUT" ? "Final Bill" : "Advance",
          status,
        };
      });
      const totalPaid = transactions
        .filter((row) => row.status === "PAID")
        .reduce((sum, row) => sum + row.amount, 0);
      const eligible = current.stays.filter(
        (stay) =>
          !["REJECTED", "CANCELLED"].includes(
            String(stay.bookingRecord.status).toUpperCase(),
          ),
      );
      const bookingTotals = eligible.reduce(
        (sum, stay) =>
          sum + Math.max(0, Number(stay.totalAmount ?? stay.total ?? 0)),
        0,
      );
      return {
        transactions,
        totalPaid,
        outstanding: Math.max(0, bookingTotals - totalPaid),
      };
    },
    applyAdminBookingTransition(bookingId, transition, stayId) {
      const current = state();
      if (!current.isAuthenticated || !current.user) return false;
      if (transition === "check-out" && !onCheckoutAdminPreview()) return false;
      if (transition === "check-out" && !stayId) return false;
      const all = read(localStorage, STAYS_KEY, {});
      const key = accountKey(current.user);
      if (!Array.isArray(all[key])) return false;
      let changed = false;
      all[key] = all[key].map((raw) => {
        const stay = normalizeBooking(raw);
        if (
          String(stay.bookingRecord.id) !== String(bookingId) ||
          (stayId && String(stay.stayRecord.id) !== String(stayId))
        )
          return stay;
        const next = {
          ...stay,
          bookingRecord: { ...stay.bookingRecord },
          stayRecord: { ...stay.stayRecord },
        };
        if (transition === "confirm" && next.bookingRecord.status === "PENDING")
          next.bookingRecord.status = "CONFIRMED";
        else if (
          transition === "reject" &&
          next.bookingRecord.status === "PENDING"
        )
          next.bookingRecord.status = "REJECTED";
        else if (
          transition === "check-in" &&
          next.bookingRecord.status === "CONFIRMED" &&
          ["NOT_ARRIVED", "UPCOMING"].includes(next.stayRecord.status)
        ) {
          next.stayRecord.status = "CHECKED_IN";
          next.stayRecord.checkInAt = new Date().toISOString();
          next.stayRecord.eligible = true;
        } else if (
          transition === "check-out" &&
          String(next.stayRecord.id) === String(stayId) &&
          next.stayRecord.status === "CHECKED_IN" &&
          next.checkoutRequest?.status === "PENDING" &&
          next.checkoutRequest.billReviewed === true &&
          Number(next.checkoutRequest.reviewedTotal) ===
            previewFolioForStay(current, next).total &&
          next.checkoutRequest.paymentStatus === "PAID" &&
          next.checkoutRequest.roomInspectionComplete === true
        ) {
          next.stayRecord.status = "CHECKED_OUT";
          next.stayRecord.checkOutAt = new Date().toISOString();
          next.checkoutRequest = {
            ...next.checkoutRequest,
            status: "COMPLETED",
            completedAt: next.stayRecord.checkOutAt,
          };
        } else return stay;
        changed = true;
        return normalizeBooking(next);
      });
      return changed ? write(localStorage, STAYS_KEY, all) : false;
    },
    logout,
  };

  // The read/write API is shared with admin static previews; mock login/navigation stays isolated.
  if (!document.body.hasAttribute("data-auth-preview")) return;

  const current = state();
  renderNavbar(current);
  const notice = read(sessionStorage, "saltwind.auth-preview.notice.v1", "");
  if (notice) {
    sessionStorage.removeItem("saltwind.auth-preview.notice.v1");
    setTimeout(() => toast(notice), 80);
  }
  const path = location.pathname.split("/").pop().toLowerCase();
  const guestOnly = new Set([
    "guest-dashboard.html",
    "guest-food-order.html",
    "guest-services.html",
    "guest-orders.html",
    "bill.html",
  ]);
  const authOnly = new Set([
    "payments.html",
    "booking-details.html",
    "payment-checkout.html",
  ]);
  if (
    path === "my-bookings.html" ||
    guestOnly.has(path) ||
    authOnly.has(path)
  ) {
    if (!current.isAuthenticated) {
      const requested = `${path}${location.search}${location.hash}`;
      write(sessionStorage, INTENT_KEY, requested);
      if (guestOnly.has(path) || authOnly.has(path))
        document.body.hidden = true;
      go(`login.html?next=${encodeURIComponent(requested)}`);
    } else if (
      guestOnly.has(path) &&
      !window.RMSAuthPreview.canUseGuestPortal(
        new URLSearchParams(location.search).get("stay"),
      )
    ) {
      document.body.hidden = true;
      if (current.hasActiveStay) {
        const params = new URLSearchParams(location.search);
        params.delete("stay");
        go(`${path}${params.size ? `?${params}` : ""}${location.hash}`);
      } else
        go(
          "index.html",
          "Guest Portal access requires an active checked-in stay. A confirmed booking does not count as check-in.",
        );
    }
  }
  if (nav && current.isAuthenticated) {
    nav.querySelectorAll("a").forEach((a) => {
      if (a.textContent.trim().toLowerCase() === "my bookings") a.remove();
    });
  }
  const profileLink = "profile.html";
  document.querySelectorAll(".guest-profile").forEach((box) => {
    const avatar = box.querySelector(".guest-avatar"),
      name = box.querySelector("strong");
    if (current.isAuthenticated) {
      if (avatar) avatar.textContent = initials(current.user.fullName);
      if (name) name.textContent = current.user.fullName;
    }
  });
  document.querySelectorAll(".guest-sidebar a").forEach((a) => {
    if (a.textContent.trim().toLowerCase() === "my profile")
      a.href = profileLink;
    if (a.classList.contains("guest-logout")) {
      a.href = "#logout";
      a.dataset.mockLogout = "";
    }
  });
  document.querySelectorAll(".guest-sidebar").forEach((sidebar) => {
    let payments = sidebar.querySelector('a[href="payments.html"]');
    if (!payments) {
      payments = document.createElement("a");
      payments.href = "payments.html";
      payments.innerHTML =
        '<span class="nav-icon" aria-hidden="true">＄</span>Payments';
    }
    if (path === "payments.html") payments.setAttribute("aria-current", "page");
    const label = (link) => {
      const copy = link.cloneNode(true);
      copy
        .querySelectorAll(".nav-icon,.nav-new")
        .forEach((icon) => icon.remove());
      return copy.textContent.trim().replace(/\s+/g, " ").toLowerCase();
    };
    const orders = [...sidebar.querySelectorAll("a")].find(
      (link) => label(link) === "my orders",
    );
    const bill = [...sidebar.querySelectorAll("a")].find(
      (link) => label(link) === "my bill",
    );
    if (orders) orders.after(payments);
    else if (bill) bill.before(payments);
    else sidebar.append(payments);
  });
  document.addEventListener(
    "click",
    (event) => {
      const logoutButton = event.target.closest("[data-mock-logout]");
      if (logoutButton) {
        event.preventDefault();
        logout();
        return;
      }
      const bookLink = event.target.closest(
        "a.nav-book, a[data-book-room], a[data-room-book]",
      );
      if (!bookLink || current.isAuthenticated) return;
      event.preventDefault();
      let destination = safeNext(bookLink.href);
      if (
        bookLink.classList.contains("nav-book") &&
        bookLink.href.includes("rooms.html")
      ) {
        const selected = new URL(location.href).searchParams.get("room");
        destination = selected
          ? `booking.html?room=${encodeURIComponent(selected)}`
          : "rooms.html";
      }
      if (!destination) destination = "rooms.html";
      write(sessionStorage, INTENT_KEY, destination);
      go(`login.html?next=${encodeURIComponent(destination)}`);
    },
    true,
  );
  document.querySelectorAll("[data-mock-login]").forEach((form) =>
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      if (!form.reportValidity()) return;
      const input = form.querySelector('[name="username"]');
      const username = (input?.value || "demo-guest").trim();
      const fullName = username.includes("@")
        ? username
            .split("@")[0]
            .replace(/[._-]+/g, " ")
            .replace(/\b\w/g, (c) => c.toUpperCase())
        : username
            .replace(/[._-]+/g, " ")
            .replace(/\b\w/g, (c) => c.toUpperCase());
      const email = username.includes("@")
        ? username
        : `${username.toLowerCase().replace(/\s+/g, ".")}@example.test`;
      const user = {
        username,
        email,
        fullName: fullName || "Demo Guest",
        phone: "01700000000",
        mock: true,
      };
      const mode =
        form.querySelector('[name="mock_account_state"]')?.value ||
        "registered";
      setLogin(user, mode);
      const params = new URLSearchParams(location.search);
      const next =
        safeNext(params.get("next")) ||
        safeNext(read(sessionStorage, INTENT_KEY, ""));
      sessionStorage.removeItem(INTENT_KEY);
      go(
        next || "index.html",
        mode === "active-guest"
          ? "Signed in to the active guest mock preview."
          : "Signed in to the registered user mock preview.",
      );
    }),
  );
})();
