/* Modals, dismissible alerts, print, table filters, room-card filters. */
(() => {
  const $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const reducedMotion = window.matchMedia(
    "(prefers-reduced-motion: reduce)",
  ).matches;
  const observedCards = new WeakSet();
  const cardRevealObserver =
    !reducedMotion && "IntersectionObserver" in window
      ? new IntersectionObserver(
          (entries) =>
            entries.forEach((entry) => {
              if (!entry.isIntersecting) return;
              const card = entry.target;
              card.animate(
                [
                  { opacity: 0, transform: "translateY(22px) scale(.985)" },
                  { opacity: 1, transform: "translateY(0) scale(1)" },
                ],
                {
                  duration: 700,
                  delay: Number(card.dataset.revealDelay || 0),
                  easing: "cubic-bezier(.2,.7,.2,1)",
                },
              );
              cardRevealObserver.unobserve(card);
            }),
          { threshold: 0.12 },
        )
      : null;
  const watchCards = (cards) => {
    if (!cardRevealObserver) return;
    cards.forEach((card, index) => {
      if (observedCards.has(card)) return;
      observedCards.add(card);
      card.dataset.revealDelay = String(index * 120);
      cardRevealObserver.observe(card);
    });
  };
  let opener = null;
  RMS.openModal = (m, trigger) => {
    opener = trigger || document.activeElement;
    m.hidden = false;
    document.body.classList.add("is-locked");
    (m.querySelector("button, [href], input") || m).focus();
  };
  RMS.closeModal = (m) => {
    m.hidden = true;
    document.body.classList.remove("is-locked");
    opener && opener.focus();
  };
  document.addEventListener("click", (e) => {
    const o = e.target.closest("[data-modal-open]");
    if (o) {
      const m = document.getElementById(o.dataset.modalOpen);
      if (!m) return;
      const p = m.querySelector("[data-modal-text]");
      if (p && o.dataset.confirmText) p.textContent = o.dataset.confirmText;
      const record = m.querySelector('[name="record_id"]');
      const action = m.querySelector('[name="action"]');
      if (record) record.value = o.dataset.recordId || "";
      if (action) action.value = o.dataset.action || "";
      return RMS.openModal(m, o);
    }
    if (
      e.target.closest("[data-modal-close]") ||
      e.target.classList.contains("modal")
    ) {
      const modal = e.target.closest(".modal");
      if (modal) RMS.closeModal(modal);
    }
    const d = e.target.closest("[data-dismiss]");
    if (d) d.closest(".alert").remove();
    if (e.target.closest("[data-print]")) window.print();
  });
  document.addEventListener("keydown", (e) => {
    const m = $$(".modal").find((x) => !x.hidden);
    if (!m) return;
    if (e.key === "Escape") return RMS.closeModal(m);
    if (e.key !== "Tab") return;
    const f = $$("button, [href], input, select, textarea", m).filter(
      (x) => !x.disabled,
    );
    const first = f[0],
      last = f[f.length - 1];
    if (e.shiftKey && document.activeElement === first) {
      e.preventDefault();
      last.focus();
    } else if (!e.shiftKey && document.activeElement === last) {
      e.preventDefault();
      first.focus();
    }
  });

  // Table search + column filters: controls carry data-filter-table="<table id>"
  new Set($$("[data-filter-table]").map((c) => c.dataset.filterTable)).forEach(
    (id) => {
      const table = document.getElementById(id);
      if (!table) return;
      const ctl = $$(`[data-filter-table="${id}"]`);
      const empty = document.querySelector(`[data-empty-for="${id}"]`);
      const run = () => {
        let shown = 0;
        $$("tbody tr", table).forEach((row) => {
          const text = row.textContent.toLowerCase();
          const ok = ctl.every((c) => {
            const v = c.value.trim().toLowerCase();
            if (!v) return true;
            if (c.dataset.filterCol !== undefined) {
              const cell = row.cells[+c.dataset.filterCol];
              return cell && cell.textContent.trim().toLowerCase() === v;
            }
            return text.includes(v);
          });
          row.hidden = !ok;
          if (ok) shown++;
        });
        table.closest(".table-wrap").hidden = shown === 0;
        if (empty) empty.hidden = shown > 0;
      };
      ctl.forEach((c) => {
        c.addEventListener("input", run);
        c.addEventListener("change", run);
      });
    },
  );

  // Admin-only static preview workflow. Django views must enforce staff permissions and transitions.
  const bookingAdmin = document.querySelector(
    "[data-admin-bookings], [data-booking-detail]",
  );
  if (bookingAdmin) {
    const label = (value) =>
      ({
        PENDING: "Pending",
        CONFIRMED: "Confirmed",
        REJECTED: "Rejected",
        CANCELLED: "Cancelled",
        NOT_ARRIVED: "Not Arrived",
        CHECKED_IN: "Checked In",
        CHECKED_OUT: "Checked Out",
      })[value] || value;
    const badgeClass = (value) =>
      ({
        PENDING: "badge--pending",
        CONFIRMED: "badge--confirmed",
        REJECTED: "badge--rejected",
        CANCELLED: "badge--cancelled",
        CHECKED_IN: "badge--confirmed",
        CHECKED_OUT: "badge--completed",
      })[value] || "";
    const transition = (id, action, currentBooking, currentStay) => {
      if (action === "approve" && currentBooking === "PENDING")
        return ["CONFIRMED", currentStay];
      if (action === "reject" && currentBooking === "PENDING")
        return ["REJECTED", currentStay];
      if (
        action === "check-in" &&
        currentBooking === "CONFIRMED" &&
        currentStay === "NOT_ARRIVED"
      )
        return [currentBooking, "CHECKED_IN"];
      return null;
    };
    const persist = (id, action, stayId) =>
      window.RMSAuthPreview?.applyAdminBookingTransition?.(
        id,
        action === "approve" ? "confirm" : action,
        stayId,
      );
    const panel = bookingAdmin.querySelector("[data-checkin-panel]");
    let pendingCheckIn = null;
    const normalizePhone = (value) =>
      String(value || "")
        .replace(/\D/g, "")
        .replace(/^880/, "0");
    const syncRow = (row) => {
      const bookingStatus = row.dataset.bookingStatus,
        stayStatus = row.dataset.stayStatus;
      row.cells[4].innerHTML = `<span class="badge ${badgeClass(bookingStatus)}">${label(bookingStatus)}</span>`;
      row.cells[5].innerHTML = `<span class="badge ${badgeClass(stayStatus)}">${label(stayStatus)}</span>`;
      row.querySelectorAll("[data-booking-action]").forEach((button) => {
        const action = button.dataset.bookingAction;
        button.hidden =
          action === "approve" || action === "reject"
            ? bookingStatus !== "PENDING"
            : action === "check-in"
              ? !(bookingStatus === "CONFIRMED" && stayStatus === "NOT_ARRIVED")
              : action === "check-out"
                ? true
                : false;
      });
    };
    const detail = bookingAdmin.matches("[data-booking-detail]");
    if (detail) {
      const params = new URLSearchParams(location.search);
      const id =
        params.get("booking") ||
        bookingAdmin.querySelector("[data-booking-id]")?.textContent.trim();
      const stayId = params.get("stay") || id;
      const stored = window.RMSAuthPreview?.getBooking?.(id, stayId);
      if (stored) {
        bookingAdmin.dataset.bookingStatus = stored.bookingStatus;
        bookingAdmin.dataset.stayStatus = stored.stayStatus;
        const setText = (selector, value) => {
          const node = bookingAdmin.querySelector(selector);
          if (node && value) node.textContent = value;
        };
        setText("[data-booking-id]", stored.bookingId);
        setText("[data-booking-guest]", stored.guestName);
        setText("[data-booking-phone]", stored.guestPhone);
        setText("[data-stay-id]", stored.stayRecord.id);
        setText(
          "[data-booking-room]",
          [stored.roomType, stored.room || stored.roomNumber]
            .filter(Boolean)
            .join(" (") + (stored.roomType && stored.room ? ")" : "") ||
            "Room not specified",
        );
        setText(
          "[data-booking-dates]",
          `${stored.checkIn || "—"} – ${stored.checkOut || "—"}`,
        );
        setText("[data-booking-guests]", stored.guestCount);
        setText(
          "[data-check-in-at]",
          stored.checkInAt
            ? new Intl.DateTimeFormat(undefined, {
                dateStyle: "medium",
                timeStyle: "short",
              }).format(new Date(stored.checkInAt))
            : "Not checked in",
        );
        setText(
          "[data-check-out-at]",
          stored.checkOutAt
            ? new Intl.DateTimeFormat(undefined, {
                dateStyle: "medium",
                timeStyle: "short",
              }).format(new Date(stored.checkOutAt))
            : "Not checked out",
        );
        const b = bookingAdmin.querySelector("[data-booking-status]"),
          st = bookingAdmin.querySelector("[data-stay-status]");
        if (b) {
          b.textContent = label(stored.bookingStatus);
          b.className = `badge ${badgeClass(stored.bookingStatus)}`;
        }
        if (st) {
          st.textContent = label(stored.stayStatus);
          st.className = `badge ${badgeClass(stored.stayStatus)}`;
        }
      }
      bookingAdmin
        .querySelectorAll("[data-booking-action]")
        .forEach((control) => {
          const action = control.dataset.bookingAction,
            bookingStatus = bookingAdmin.dataset.bookingStatus,
            stayStatus = bookingAdmin.dataset.stayStatus;
          control.hidden =
            action === "approve" || action === "reject"
              ? bookingStatus !== "PENDING"
              : action === "check-in"
                ? !(
                    bookingStatus === "CONFIRMED" &&
                    stayStatus === "NOT_ARRIVED"
                  )
                : action === "check-out"
                  ? true
                  : false;
        });
    }
    const rows = bookingAdmin.querySelectorAll("[data-booking-row]");
    rows.forEach((row) => {
      const stored = window.RMSAuthPreview?.getBooking?.(
        row.dataset.bookingId,
        row.dataset.stayId,
      );
      if (stored) {
        row.dataset.bookingStatus =
          stored.bookingStatus || row.dataset.bookingStatus;
        row.dataset.stayStatus = stored.stayStatus || row.dataset.stayStatus;
        if (stored.guestName) row.cells[1].textContent = stored.guestName;
        if (stored.guestPhone && row.cells[7]) {
          row.dataset.guestPhone = stored.guestPhone;
          row.cells[7].textContent = stored.guestPhone;
        }
      }
      syncRow(row);
    });
    const refreshDetail = (next, action) => {
      bookingAdmin.dataset.bookingStatus = next[0];
      bookingAdmin.dataset.stayStatus = next[1];
      const b = bookingAdmin.querySelector("[data-booking-status]"),
        s = bookingAdmin.querySelector("[data-stay-status]");
      if (b) {
        b.textContent = label(next[0]);
        b.className = `badge ${badgeClass(next[0])}`;
      }
      if (s) {
        s.textContent = label(next[1]);
        s.className = `badge ${badgeClass(next[1])}`;
      }
      bookingAdmin
        .querySelectorAll("[data-booking-action]")
        .forEach((control) => {
          const a = control.dataset.bookingAction;
          control.hidden =
            a === "approve" || a === "reject"
              ? next[0] !== "PENDING"
              : a === "check-in"
                ? !(next[0] === "CONFIRMED" && next[1] === "NOT_ARRIVED")
                : a === "check-out"
                  ? true
                  : false;
        });
      const timestamp =
        action === "check-in"
          ? bookingAdmin.querySelector("[data-check-in-at]")
          : action === "check-out"
            ? bookingAdmin.querySelector("[data-check-out-at]")
            : null;
      if (timestamp)
        timestamp.textContent = new Intl.DateTimeFormat(undefined, {
          dateStyle: "medium",
          timeStyle: "short",
        }).format(new Date());
    };
    const completeTransition = (target, id, stayId, action, next) => {
      const saved = persist(id, action, stayId);
      if (window.RMSAuthPreview?.getState?.().isAuthenticated && !saved)
        return false;
      if (target.row) {
        target.row.dataset.bookingStatus = next[0];
        target.row.dataset.stayStatus = next[1];
        syncRow(target.row);
      }
      if (target.detail) refreshDetail(next, action);
      const feedback = saved
        ? `Preview updated: booking #${id} is ${label(next[0])}; stay is ${label(next[1])}.`
        : `UI preview updated only. No matching signed-in guest account was available to sync #${id}.`;
      window.RMS?.toast(feedback, saved ? "success" : "info");
      return true;
    };
    bookingAdmin.addEventListener("click", (event) => {
      const cancel = event.target.closest("[data-checkin-cancel]");
      if (cancel && panel) {
        panel.hidden = true;
        panel.querySelector("form")?.reset();
        pendingCheckIn = null;
        return;
      }
      const button = event.target.closest("[data-booking-action]");
      if (!button) return;
      const row = button.closest("[data-booking-row]");
      const detail = bookingAdmin.matches("[data-booking-detail]");
      const id =
        row?.dataset.bookingId ||
        bookingAdmin.querySelector("[data-booking-id]")?.textContent.trim();
      const stayId =
        row?.dataset.stayId ||
        new URLSearchParams(location.search).get("stay") ||
        id;
      const currentBooking =
        row?.dataset.bookingStatus || bookingAdmin.dataset.bookingStatus;
      const currentStay =
        row?.dataset.stayStatus || bookingAdmin.dataset.stayStatus;
      const action = button.dataset.bookingAction;
      const next = transition(id, action, currentBooking, currentStay);
      if (!next) {
        window.RMS?.toast(
          "This booking or stay transition is not available.",
          "error",
        );
        return;
      }
      if (action === "check-in") {
        if (!panel) {
          window.RMS?.toast(
            "Guest verification is unavailable for this record.",
            "error",
          );
          return;
        }
        pendingCheckIn = {
          row,
          detail,
          id,
          stayId,
          name:
            row?.cells[1]?.textContent.trim() ||
            window.RMSAuthPreview?.getBooking?.(id, stayId)?.guestName ||
            bookingAdmin
              .querySelector("[data-booking-guest]")
              ?.textContent.trim(),
          phone:
            row?.dataset.guestPhone ||
            window.RMSAuthPreview?.getBooking?.(id, stayId)?.guestPhone ||
            "",
        };
        const message = panel.querySelector("[data-checkin-booking]");
        if (message)
          message.textContent = `Booking #${id} · ${pendingCheckIn.name || "Guest"} · ${row?.cells[2]?.textContent || bookingAdmin.querySelector("[data-booking-room]")?.textContent || ""} · ${row?.cells[3]?.textContent || bookingAdmin.querySelector("[data-booking-dates]")?.textContent || ""}`;
        panel.hidden = false;
        panel.querySelector("[data-checkin-error]").hidden = true;
        panel.scrollIntoView({ behavior: "smooth", block: "center" });
        panel.querySelector('input[name="guest_name"]')?.focus();
        return;
      }
      const words = {
        approve: "approve this booking",
        reject: "reject this booking",
        "check-out": "check out this guest",
      };
      if (!window.confirm(`Confirm: ${words[action]} #${id}?`)) return;
      completeTransition({ row, detail }, id, stayId, action, next);
    });
    if (panel)
      panel
        .querySelector("[data-checkin-form]")
        ?.addEventListener("submit", (event) => {
          event.preventDefault();
          const form = event.currentTarget,
            error = panel.querySelector("[data-checkin-error]");
          const fail = (message) => {
            error.textContent = message;
            error.hidden = false;
          };
          if (!pendingCheckIn)
            return fail("Select a confirmed, not-arrived booking first.");
          const { row, detail, id, stayId, name, phone } = pendingCheckIn;
          const bookingStatus =
            row?.dataset.bookingStatus || bookingAdmin.dataset.bookingStatus;
          const stayStatus =
            row?.dataset.stayStatus || bookingAdmin.dataset.stayStatus;
          if (bookingStatus !== "CONFIRMED" || stayStatus !== "NOT_ARRIVED")
            return fail(
              "This booking or stay is no longer eligible for check-in.",
            );
          const submittedName = form.elements.guest_name.value.trim();
          if (
            !name ||
            submittedName.toLocaleLowerCase() !== name.toLocaleLowerCase() ||
            !phone ||
            normalizePhone(form.elements.guest_phone.value) !==
              normalizePhone(phone)
          )
            return fail(
              "The arriving guest name and phone must match the reservation.",
            );
          if (
            !form.elements.identity_verified.checked ||
            !form.elements.booking_verified.checked
          )
            return fail(
              "Confirm both identity and booking verification before check-in.",
            );
          const next = transition(id, "check-in", bookingStatus, stayStatus);
          if (
            !next ||
            !completeTransition({ row, detail }, id, stayId, "check-in", next)
          )
            return fail(
              "Check-in could not be saved. Refresh and verify the stay status.",
            );
          if (detail) {
            const timestamp = bookingAdmin.querySelector("[data-check-in-at]");
            if (timestamp)
              timestamp.textContent = new Intl.DateTimeFormat(undefined, {
                dateStyle: "medium",
                timeStyle: "short",
              }).format(new Date());
          }
          panel.hidden = true;
          form.reset();
          error.hidden = true;
          pendingCheckIn = null;
        });
  }

  // Checkout requests use the same account-scoped Stay records as check-in and the guest folio.
  const checkoutInbox = document.querySelector("[data-checkout-inbox]");
  if (checkoutInbox) {
    const pendingRoot = checkoutInbox.querySelector("[data-checkout-pending]");
    const completedRoot = checkoutInbox.querySelector(
      "[data-checkout-completed]",
    );
    const empty = checkoutInbox.querySelector("[data-checkout-empty]");
    const completedTitle = checkoutInbox.querySelector(
      "[data-checkout-completed-title]",
    );
    const money = (value) =>
      `BDT ${Number(value || 0).toLocaleString("en-BD")}`;
    const addText = (parent, tag, className, value) => {
      const node = document.createElement(tag);
      if (className) node.className = className;
      node.textContent = value;
      parent.append(node);
      return node;
    };
    const render = () => {
      const requests = window.RMSAuthPreview?.getCheckoutRequests?.() || [];
      const pending = requests.filter(
        (request) =>
          request.status === "PENDING" && request.stayStatus === "CHECKED_IN",
      );
      const completed = requests.filter(
        (request) => request.status === "COMPLETED",
      );
      pendingRoot.replaceChildren();
      completedRoot.replaceChildren();
      empty.hidden = pending.length > 0 || completed.length > 0;
      completedTitle.hidden = completed.length === 0;
      const buildCard = (request, isPending) => {
        const card = document.createElement("article");
        card.className = "request-card checkout-review-card";
        addText(
          card,
          "h3",
          "",
          `Check-out · Booking #${request.bookingId} · Stay #${request.stayId}`,
        );
        addText(card, "p", "", `${request.guestName} · ${request.room}`);
        addText(
          card,
          "p",
          "muted",
          `Requested ${request.requestedAt ? new Date(request.requestedAt).toLocaleString() : "Date not recorded"}`,
        );
        const status = document.createElement("span");
        status.className = `badge ${isPending ? "badge--pending" : "badge--completed"}`;
        status.textContent = isPending ? "Pending" : "Completed";
        card.append(status);
        const folio = document.createElement("dl");
        folio.className = "summary checkout-review-card__folio";
        [
          ["Room charges", request.folio.roomCharge],
          ["Processed food", request.folio.foodCharges],
          ["Processed services", request.folio.serviceCharges],
          ["Final payable", request.folio.total],
        ].forEach(([label, value]) => {
          addText(folio, "dt", "", label);
          addText(folio, "dd", "", money(value));
        });
        addText(folio, "dt", "", "Pending estimates");
        addText(folio, "dd", "", money(request.folio.pendingEstimates));
        addText(folio, "dt", "", "Payment status");
        addText(
          folio,
          "dd",
          "",
          request.paymentStatus === "PAID"
            ? request.billReviewedCurrent
              ? `Paid · verified ${request.paymentVerifiedAt ? new Date(request.paymentVerifiedAt).toLocaleString() : ""}`
              : "Previously verified · final bill changed; review and verify again"
            : "Unpaid",
        );
        card.append(folio);
        if (request.folio.pendingItems?.length) {
          const estimates = document.createElement("ul");
          estimates.className = "checkout-review-card__estimates";
          request.folio.pendingItems.forEach((item) =>
            addText(
              estimates,
              "li",
              "",
              `${item.type}: ${item.name} · ${money(item.total)} (estimate)`,
            ),
          );
          card.append(estimates);
        }
        if (isPending) {
          const checks = document.createElement("ul");
          checks.className = "checkout-review-card__checks";
          [
            ["Bill reviewed", request.billReviewedCurrent],
            ["Payment verified", request.paymentStatus === "PAID"],
            [
              "Room inspection complete",
              request.roomInspectionComplete === true,
            ],
          ].forEach(([label, done]) =>
            addText(checks, "li", "", `${done ? "✓" : "○"} ${label}`),
          );
          card.append(checks);
          const actions = document.createElement("div");
          actions.className = "form-actions";
          const review = document.createElement("button");
          review.type = "button";
          review.className = "btn btn--ghost btn--sm";
          review.dataset.checkoutAction = "review-bill";
          review.textContent = request.billReviewedCurrent
            ? "Final bill reviewed ✓"
            : "Review final bill";
          actions.append(review);
          const payment = document.createElement("button");
          payment.type = "button";
          payment.className = "btn btn--ghost btn--sm";
          payment.dataset.checkoutAction = "verify-payment";
          payment.disabled =
            !request.billReviewedCurrent || request.paymentStatus === "PAID";
          payment.textContent =
            request.paymentStatus === "PAID"
              ? "Payment verified ✓"
              : "Verify payment as paid";
          actions.append(payment);
          const inspection = document.createElement("button");
          inspection.type = "button";
          inspection.className = "btn btn--ghost btn--sm";
          inspection.dataset.checkoutAction = "inspect-room";
          inspection.disabled = request.roomInspectionComplete === true;
          inspection.textContent = request.roomInspectionComplete
            ? "Room inspection complete ✓"
            : "Mark room inspection complete";
          actions.append(inspection);
          const confirm = document.createElement("button");
          confirm.type = "button";
          confirm.className = "btn btn--primary btn--sm";
          confirm.dataset.checkoutAction = "confirm-checkout";
          confirm.disabled = !(
            request.billReviewedCurrent &&
            request.paymentStatus === "PAID" &&
            request.roomInspectionComplete === true
          );
          confirm.textContent = "Confirm check-out";
          actions.append(confirm);
          card.append(actions);
        } else
          addText(
            card,
            "p",
            "muted",
            `Checked out ${request.checkOutAt ? new Date(request.checkOutAt).toLocaleString() : ""}`,
          );
        return card;
      };
      pending.forEach((request) =>
        pendingRoot.append(buildCard(request, true)),
      );
      completed.forEach((request) =>
        completedRoot.append(buildCard(request, false)),
      );
    };
    checkoutInbox.addEventListener("click", (event) => {
      const button = event.target.closest("[data-checkout-action]");
      if (!button) return;
      const card = button.closest(".checkout-review-card");
      const ids = card
        .querySelector("h3")
        ?.textContent.match(/Booking #(.*?) · Stay #(.*)$/);
      const request = (
        window.RMSAuthPreview?.getCheckoutRequests?.() || []
      ).find((item) => item.bookingId === ids?.[1] && item.stayId === ids?.[2]);
      if (!request) return;
      const action = button.dataset.checkoutAction;
      if (action === "review-bill") {
        if (
          window.RMSAuthPreview.updateCheckoutRequest(
            request.bookingId,
            request.stayId,
            "review-bill",
          )
        ) {
          window.RMS?.toast("Final bill reviewed for this stay.", "success");
          render();
        }
      } else if (action === "verify-payment") {
        if (!request.billReviewedCurrent)
          return window.RMS?.toast(
            "Review the current final bill before verifying payment.",
            "error",
          );
        if (
          !window.confirm(
            `Confirm payment of ${money(request.folio.total)} has been received and verified for Stay #${request.stayId}?`,
          )
        )
          return;
        if (
          window.RMSAuthPreview.updateCheckoutRequest(
            request.bookingId,
            request.stayId,
            "verify-payment",
          )
        ) {
          window.RMS?.toast("Payment explicitly verified as paid.", "success");
          render();
        }
      } else if (action === "inspect-room") {
        if (
          window.RMSAuthPreview.updateCheckoutRequest(
            request.bookingId,
            request.stayId,
            "inspect-room",
          )
        ) {
          window.RMS?.toast("Room inspection marked complete.", "success");
          render();
        }
      } else if (action === "confirm-checkout") {
        if (
          !(
            request.billReviewedCurrent &&
            request.paymentStatus === "PAID" &&
            request.roomInspectionComplete
          )
        )
          return;
        if (
          !window.confirm(
            `Confirm check-out for ${request.guestName}, Booking #${request.bookingId}, Stay #${request.stayId}?`,
          )
        )
          return;
        if (
          window.RMSAuthPreview.applyAdminBookingTransition(
            request.bookingId,
            "check-out",
            request.stayId,
          )
        ) {
          window.RMS?.toast(
            "Check-out confirmed. The selected stay is now checked out.",
            "success",
          );
          render();
        } else
          window.RMS?.toast(
            "Check-out could not be completed. Recheck stay status, final bill, payment, and room inspection.",
            "error",
          );
      }
    });
    const checkoutAccount = String(
      window.RMSAuthPreview?.getState?.().user?.username ||
        window.RMSAuthPreview?.getState?.().user?.email ||
        "",
    )
      .trim()
      .toLowerCase();
    window.addEventListener("storage", (event) => {
      if (event.key !== "saltwind.auth-preview.stays.v1") return;
      try {
        const before =
            JSON.parse(event.oldValue || "{}")[checkoutAccount] || [],
          after = JSON.parse(event.newValue || "{}")[checkoutAccount] || [];
        if (JSON.stringify(before) !== JSON.stringify(after)) render();
      } catch {}
    });
    render();
  }

  // Demo availability windows use [check-in, check-out) hotel-date ranges.
  const rf = document.querySelector("[data-room-filter]");
  const roomLoadMore = document.querySelector("[data-room-load-more]");
  const roomPageSize = 6;
  let roomVisibleLimit = roomPageSize;
  let matchingRooms = [];
  $$('[data-room][data-status="maintenance"]').forEach((card) => {
    card.hidden = true;
  });
  if (rf) {
    const cards = $$("[data-room]"),
      empty = document.querySelector("[data-empty-rooms]");
    const showRoomPage = (cardsToReveal = null) => {
      matchingRooms.forEach((card, index) => {
        card.hidden = index >= roomVisibleLimit;
      });
      if (roomLoadMore)
        roomLoadMore.hidden = matchingRooms.length <= roomVisibleLimit;
      watchCards(cardsToReveal || matchingRooms.slice(0, roomVisibleLimit));
    };
    const run = () => {
      const type = rf.elements.room_type?.value || "";
      const guests = Number(rf.elements.guests?.value || 0);
      const checkIn = rf.elements.check_in?.value || "";
      const checkOut = rf.elements.check_out?.value || "";
      const sort = rf.elements.room_sort?.value || "recommended";
      matchingRooms = [];
      const sorted = [...cards].sort((a, b) => {
        if (sort === "price-low")
          return Number(a.dataset.rate) - Number(b.dataset.rate);
        if (sort === "price-high")
          return Number(b.dataset.rate) - Number(a.dataset.rate);
        if (sort === "capacity")
          return Number(b.dataset.capacity) - Number(a.dataset.capacity);
        return Number(a.dataset.roomId) - Number(b.dataset.roomId);
      });
      const list = cards[0]?.parentElement;
      if (list) sorted.forEach((card) => list.appendChild(card));
      sorted.forEach((c) => {
        const overlaps = (c.dataset.booked || "").split(";").some((range) => {
          const [bookedIn, bookedOut] = range.split("/");
          return Boolean(checkIn && checkOut && bookedIn && bookedOut &&
            checkIn < bookedOut && checkOut > bookedIn);
        });
        const unavailable = c.dataset.status === "maintenance" || overlaps;
        const ok =
          !unavailable &&
          (!type || c.dataset.type === type) &&
          (!guests || Number(c.dataset.capacity) >= guests);
        c.hidden = !ok;
        const book = c.querySelector("[data-book-room]");
        if (book) book.hidden = unavailable;
        if (ok) matchingRooms.push(c);
      });
      if (empty) empty.hidden = matchingRooms.length > 0;
      showRoomPage();
    };
    rf.addEventListener("input", () => {
      roomVisibleLimit = roomPageSize;
      run();
    });
    rf.addEventListener("submit", (e) => {
      e.preventDefault();
      roomVisibleLimit = roomPageSize;
      run();
    });
    roomLoadMore?.addEventListener("click", () => {
      const previousLimit = roomVisibleLimit;
      roomVisibleLimit += roomPageSize;
      showRoomPage(matchingRooms.slice(previousLimit, roomVisibleLimit));
    });
    run();
  }

  // Dining menu reveals six more dishes per request, based on rendered cards.
  const dishCards = $$(".dish-card");
  const dishLoadMore = document.querySelector("[data-dish-load-more]");
  if (dishCards.length && dishLoadMore) {
    let visibleDishCount = 6;
    const showDishes = (cardsToReveal = null) => {
      dishCards.forEach((card, index) => {
        card.hidden = index >= visibleDishCount;
      });
      dishLoadMore.hidden = dishCards.length <= visibleDishCount;
      watchCards(cardsToReveal || dishCards.slice(0, visibleDishCount));
    };
    dishLoadMore.addEventListener("click", () => {
      const previousCount = visibleDishCount;
      visibleDishCount += 6;
      showDishes(dishCards.slice(previousCount, visibleDishCount));
    });
    showDishes();
  }

  // Room detail is selected by its room query parameter, matching cards and booking links.
  const detail = document.querySelector("[data-room-detail]");
  if (detail) {
    const rooms = {
      101: {
        name: "Garden Single",
        type: "Single",
        capacity: 1,
        price: 2500,
        meal: "No meals included",
        image: "../static/img/room-1.svg",
        description:
          "A comfortable garden-facing room for one guest, with a restful bed and practical workspace.",
      },
      112: {
        name: "Garden Double",
        type: "Double",
        capacity: 2,
        price: 3200,
        meal: "No meals included",
        image: "../static/img/room-3.svg",
        description:
          "A relaxed garden room for two guests, with room to unwind after a day by the coast.",
      },
      204: {
        name: "Deluxe Sea View",
        type: "Deluxe",
        capacity: 2,
        price: 4000,
        meal: "Breakfast included",
        image: "../static/img/room-2.svg",
        description:
          "A bright corner room facing the water, with a king bed, a writing desk and a private balcony.",
      },
      308: {
        name: "Corner Deluxe",
        type: "Deluxe",
        capacity: 4,
        price: 6500,
        meal: "Breakfast and dinner included",
        image: "../static/img/room-4.svg",
        description:
          "A spacious corner suite for up to four guests, with breakfast and dinner included.",
      },
      115: {
        name: "Garden Twin",
        type: "Double",
        capacity: 2,
        price: 3500,
        meal: "No meals included",
        image: "../static/img/room-3.svg",
        description: "A calm twin room opening onto the resort garden.",
      },
      118: {
        name: "Courtyard Family",
        type: "Deluxe",
        capacity: 4,
        price: 5800,
        meal: "Breakfast included",
        image: "../static/img/room-4.svg",
        description: "A roomy family stay with a quiet courtyard outlook.",
      },
      207: {
        name: "Ocean Balcony",
        type: "Deluxe",
        capacity: 2,
        price: 5200,
        meal: "Breakfast included",
        image: "../static/img/room-2.svg",
        description: "Wake to sea views from your private balcony.",
      },
      212: {
        name: "Coast King",
        type: "Double",
        capacity: 2,
        price: 4300,
        meal: "No meals included",
        image: "../static/img/room-2.svg",
        description: "A king room with a little extra space to unwind.",
      },
      305: {
        name: "Family Suite",
        type: "Deluxe",
        capacity: 4,
        price: 7200,
        meal: "Breakfast and dinner included",
        image: "../static/img/room-4.svg",
        description: "A generous suite designed for an easy family stay.",
      },
      312: {
        name: "Sunset Deluxe",
        type: "Deluxe",
        capacity: 3,
        price: 6900,
        meal: "Breakfast included",
        image: "../static/img/room-2.svg",
        description: "A serene deluxe room with warm sunset views.",
      },
      410: {
        name: "Garden Twin Plus",
        type: "Double",
        capacity: 2,
        price: 3800,
        meal: "No meals included",
        image: "../static/img/room-3.svg",
        description: "A bright garden room with two comfortable beds.",
      },
    };
    const requestedId =
      new URLSearchParams(location.search).get("room") || "204";
    if (!(requestedId in rooms)) {
      const content = detail.querySelector(".container");
      if (content) content.hidden = true;
      const missing = document.createElement("section");
      missing.className = "container section empty-state";
      const heading = document.createElement("h1");
      heading.textContent = "Room not found";
      const copy = document.createElement("p");
      copy.textContent = "Choose a room from the list to see its details.";
      const link = document.createElement("a");
      link.className = "btn btn--primary";
      link.href = detail.dataset.roomListUrl || "rooms.html";
      link.textContent = "Browse rooms";
      missing.append(heading, copy, link);
      detail.append(missing);
      return;
    }
    const id = requestedId;
    const data = rooms[id];
    const put = (selector, value) => {
      const el = detail.querySelector(selector);
      if (el) el.textContent = value;
    };
    put("[data-room-name]", data.name);
    put("[data-room-number]", id in rooms ? id : "204");
    put("[data-room-type]", data.type);
    put(
      "[data-room-capacity]",
      `${data.capacity} guest${data.capacity === 1 ? "" : "s"}`,
    );
    put("[data-room-meals]", data.meal);
    put("[data-room-price]", RMS.fmt(data.price));
    put("[data-room-description]", data.description);
    document.title = `${data.name} | Saltwind Resort`;
    const image = detail.querySelector("[data-room-image]");
    if (image) {
      image.src = detail.dataset[`image${id}`] || data.image;
      image.alt = `${data.name}, room ${id}`;
    }
    const book = detail.querySelector("[data-room-book]");
    if (book) {
      book.href = `${book.dataset.bookUrl || "booking.html"}?room=${encodeURIComponent(id)}`;
    }
  }

  const bookingDetail = document.querySelector("[data-booking-detail]");
  if (bookingDetail) {
    const records = {
      1042: {
        guest: "Rahim Uddin",
        room: "Deluxe Sea View (204)",
        dates: "10 Jan – 12 Jan 2027 (2 nights)",
        guests: "2",
        sent: "07 Dec 2026",
        status: "CONFIRMED",
        stay: "NOT_ARRIVED",
        roomCharge: "BDT 8,000",
        food: "BDT 500",
        services: "BDT 300",
        total: "BDT 8,800",
      },
      1051: {
        guest: "Nadia Karim",
        room: "Garden Double (112)",
        dates: "20 Dec – 22 Dec 2026 (2 nights)",
        guests: "2",
        sent: "07 Dec 2026",
        status: "PENDING",
        stay: "NOT_ARRIVED",
        roomCharge: "BDT 6,900",
        food: "BDT 0",
        services: "BDT 0",
        total: "BDT 6,900",
      },
      1018: {
        guest: "Sohel Rana",
        room: "Garden Double (112)",
        dates: "02 Nov – 04 Nov 2026 (2 nights)",
        guests: "2",
        sent: "30 Oct 2026",
        status: "CONFIRMED",
        stay: "CHECKED_OUT",
        checkInAt: "2026-11-02T14:00:00+06:00",
        checkOutAt: "2026-11-04T11:00:00+06:00",
        roomCharge: "BDT 6,900",
        food: "BDT 0",
        services: "BDT 0",
        total: "BDT 6,900",
      },
      "0987": {
        guest: "Farhana Islam",
        room: "Garden Single (101)",
        dates: "15 Nov – 16 Nov 2026 (1 night)",
        guests: "1",
        sent: "10 Nov 2026",
        status: "REJECTED",
        stay: "NOT_ARRIVED",
        roomCharge: "BDT 2,500",
        food: "BDT 0",
        services: "BDT 0",
        total: "BDT 2,500",
      },
      "0972": {
        guest: "Imran Hossain",
        room: "Garden Double (114)",
        dates: "10 Oct – 12 Oct 2026 (2 nights)",
        guests: "2",
        sent: "02 Oct 2026",
        status: "CANCELLED",
        stay: "NOT_ARRIVED",
        roomCharge: "BDT 6,900",
        food: "BDT 0",
        services: "BDT 0",
        total: "BDT 6,900",
      },
    };
    const requested =
      new URLSearchParams(location.search).get("booking") || "1042";
    const id = requested in records ? requested : "1042";
    const requestedStay =
      new URLSearchParams(location.search).get("stay") || "";
    const previewRecord = window.RMSAuthPreview?.getBooking?.(
      id,
      requestedStay || undefined,
    );
    if (
      requestedStay &&
      window.RMSAuthPreview?.getState?.().isAuthenticated &&
      !previewRecord
    ) {
      window.RMS?.toast(
        "The requested stay does not match this booking.",
        "error",
      );
      return;
    }
    const stayId = previewRecord?.stayRecord?.id || requestedStay || id;
    const fallback = records[id] || records["1042"];
    const previewRoom = previewRecord
      ? `${previewRecord.roomType || "Room"} (${previewRecord.room || previewRecord.roomNumber || "—"})`
      : "";
    const record = {
      ...fallback,
      ...(previewRecord
        ? {
            guest: previewRecord.guestName || fallback.guest,
            room: previewRoom,
            guests: String(previewRecord.guestCount || fallback.guests),
            status: previewRecord.bookingStatus,
            stay: previewRecord.stayStatus,
            checkInAt: previewRecord.checkInAt,
            checkOutAt: previewRecord.checkOutAt,
          }
        : {}),
    };
    bookingDetail.dataset.bookingStatus = record.status;
    bookingDetail.dataset.stayStatus = record.stay;
    const put = (selector, value) =>
      bookingDetail.querySelectorAll(selector).forEach((el) => {
        el.textContent = value;
      });
    put("[data-booking-id]", id);
    put("[data-stay-id]", stayId);
    put("[data-booking-guest]", record.guest);
    put("[data-booking-room]", record.room);
    put("[data-booking-dates]", record.dates);
    put("[data-booking-guests]", record.guests);
    put("[data-booking-sent]", record.sent);
    put("[data-booking-room-charge]", record.roomCharge);
    put("[data-booking-food]", record.food);
    put("[data-booking-services]", record.services);
    put("[data-booking-total]", record.total);
    document.title = `Booking #${id} | Saltwind Resort`;
    const status = bookingDetail.querySelector("[data-booking-status]");
    if (status) {
      status.textContent =
        {
          PENDING: "Pending",
          CONFIRMED: "Confirmed",
          REJECTED: "Rejected",
          CANCELLED: "Cancelled",
        }[record.status] || record.status;
      status.className = `badge badge--${record.status.toLowerCase()}`;
    }
    const stayStatus = bookingDetail.querySelector("[data-stay-status]");
    if (stayStatus) {
      stayStatus.textContent =
        {
          NOT_ARRIVED: "Not Arrived",
          CHECKED_IN: "Checked In",
          CHECKED_OUT: "Checked Out",
        }[record.stay] || record.stay;
      stayStatus.className = `badge ${record.stay === "CHECKED_IN" ? "badge--confirmed" : record.stay === "CHECKED_OUT" ? "badge--completed" : ""}`;
    }
    const formatTimestamp = (value) =>
      value
        ? new Intl.DateTimeFormat(undefined, {
            dateStyle: "medium",
            timeStyle: "short",
          }).format(new Date(value))
        : "Not recorded";
    const checkInAt = bookingDetail.querySelector("[data-check-in-at]"),
      checkOutAt = bookingDetail.querySelector("[data-check-out-at]");
    if (checkInAt) checkInAt.textContent = formatTimestamp(record.checkInAt);
    if (checkOutAt) checkOutAt.textContent = formatTimestamp(record.checkOutAt);
    bookingDetail
      .querySelectorAll("[data-booking-action]")
      .forEach((button) => {
        const action = button.dataset.bookingAction;
        button.hidden =
          action === "approve" || action === "reject"
            ? record.status !== "PENDING"
            : action === "check-in"
              ? !(
                  record.status === "CONFIRMED" && record.stay === "NOT_ARRIVED"
                )
              : action === "check-out"
                ? true
                : false;
      });
  }

  const header = document.querySelector(".site-header");
  if (header) {
    let ticking = false;
    window.addEventListener(
      "scroll",
      () => {
        if (ticking) return;
        ticking = true;
        requestAnimationFrame(() => {
          header.classList.toggle("is-scrolled", window.scrollY > 12);
          ticking = false;
        });
      },
      { passive: true },
    );
  }
})();

/* Public dining filters enhance the existing GET form. */
(() => {
  const form = document.querySelector(".dining-page .dining-filter");
  const grid = document.querySelector(".dining-page .dish-grid");
  const select = form?.querySelector('[name="category"]');
  if (!form || !grid || !select || !window.fetch || !window.AbortController) return;

  let pending;
  const loadCategory = async (url, updateHistory) => {
    pending?.abort();
    const controller = new AbortController();
    pending = controller;
    try {
      const response = await fetch(url, {
        signal: controller.signal,
        headers: { Accept: "text/html" },
      });
      if (!response.ok) throw new Error("Menu request failed");
      const page = new DOMParser().parseFromString(await response.text(), "text/html");
      const result = page.querySelector(".dining-page .dish-grid");
      if (!result) throw new Error("Menu results unavailable");
      grid.innerHTML = result.innerHTML;
      if (updateHistory && url.href !== location.href) history.pushState({}, "", url);
    } catch (error) {
      if (error.name !== "AbortError") location.assign(url.href);
    }
  };

  const submitFilter = (event) => {
    event?.preventDefault();
    const url = new URL(location.href);
    if (select.value) url.searchParams.set("category", select.value);
    else url.searchParams.delete("category");
    loadCategory(url, true);
  };
  select.addEventListener("change", () => submitFilter());
  form.addEventListener("submit", submitFilter);
  window.addEventListener("popstate", () => {
    const url = new URL(location.href);
    select.value = url.searchParams.get("category") || "";
    loadCategory(url, false);
  });
})();
