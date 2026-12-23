/* Account-scoped payment display fixtures. This module never creates or settles a transaction. */
(() => {
  const $ = (selector, root = document) => root.querySelector(selector);
  const money = (value) => `BDT ${Number(value || 0).toLocaleString("en-BD")}`;
  const fmtDate = (value) => {
    const date = new Date(value);
    return value && !Number.isNaN(date.getTime())
      ? date.toLocaleDateString(undefined, {
          day: "2-digit",
          month: "short",
          year: "numeric",
        })
      : "Date not recorded";
  };
  const state = window.RMSAuthPreview?.getState?.();
  if (
    !document.body.hasAttribute("data-auth-preview") ||
    !state?.isAuthenticated
  )
    return;
  const preview = window.RMSAuthPreview.getPaymentPreview();
  const statusClass = {
    PAID: "payment-status--paid",
    PENDING: "payment-status--pending",
    FAILED: "payment-status--failed",
    REFUNDED: "payment-status--refunded",
  };
  const statusLabel = {
    PAID: "Paid",
    PENDING: "Pending",
    FAILED: "Failed",
    REFUNDED: "Refunded",
  };
  const uniqueTransactions = (rows) => [
    ...new Map(rows.map((tx) => [String(tx.id), tx])).values(),
  ];

  const root = $("[data-payment-records]");
  if (root) {
    $("[data-payment-total-paid]").textContent = money(preview.totalPaid);
    $("[data-payment-outstanding]").textContent = money(preview.outstanding);
    $("[data-payment-count]").textContent = String(preview.transactions.length);
    const empty = $("[data-payment-empty]");
    empty.hidden = preview.transactions.length > 0;
    root.replaceChildren();
    preview.transactions.forEach((tx) => {
      const record = document.createElement("details");
      record.className = "payment-record";
      const summary = document.createElement("summary");
      summary.className = "payment-record__summary";
      const title = document.createElement("span");
      title.className = "payment-record__id";
      title.textContent = tx.id;
      const booking = document.createElement("span");
      booking.textContent = `Booking #${tx.bookingId}`;
      const amount = document.createElement("strong");
      amount.textContent = money(tx.amount);
      const badge = document.createElement("span");
      badge.className = `payment-status ${statusClass[tx.status] || statusClass.PENDING}`;
      badge.textContent = statusLabel[tx.status] || "Pending";
      summary.append(title, booking, amount, badge);
      const info = document.createElement("dl");
      info.className = "summary payment-record__details";
      [
        ["Transaction ID", tx.id],
        ["Booking Reference", `#${tx.bookingId}`],
        ["Stay ID", tx.stayId],
        ["Payment Date", fmtDate(tx.date)],
        ["Payment Method", tx.method],
        ["Amount", money(tx.amount)],
        ["Payment Type", tx.type],
        ["Current Status", statusLabel[tx.status] || "Pending"],
      ].forEach(([label, value]) => {
        const dt = document.createElement("dt"),
          dd = document.createElement("dd");
        dt.textContent = label;
        dd.textContent = value;
        info.append(dt, dd);
      });
      const detailLink = document.createElement("a");
      detailLink.className = "btn btn--ghost btn--sm";
      detailLink.href = `booking-details.html?booking=${encodeURIComponent(tx.bookingId)}&stay=${encodeURIComponent(tx.stayId)}`;
      detailLink.textContent = "Open booking details";
      record.append(summary, info, detailLink);
      root.append(record);
    });
    const payableRoot = $("[data-payable-items]"),
      noPayables = $("[data-payables-empty]");
    if (payableRoot && noPayables) {
      payableRoot.replaceChildren();
      const payableItems = state.stays.flatMap((stay) => {
        const bookingStatus = String(
            stay.bookingRecord.status || "",
          ).toUpperCase(),
          stayStatus = String(stay.stayRecord.status || "").toUpperCase();
        if (["REJECTED", "CANCELLED"].includes(bookingStatus)) return [];
        // A completed checkout must already have a settled folio (Phase 9 gate).
        // Keep post-checkout stays in history, but never offer another payment for them.
        if (stayStatus === "CHECKED_OUT") return [];
        const isStayBill = stayStatus === "CHECKED_IN";
        if (!isStayBill && !["PENDING", "CONFIRMED"].includes(bookingStatus))
          return [];
        const type = isStayBill ? "FINAL_BILL" : "ADVANCE",
          total = Math.max(0, Number(stay.totalAmount ?? stay.total ?? 0));
        const related = uniqueTransactions(
          preview.transactions.filter(
            (tx) =>
              tx.bookingId === String(stay.bookingRecord.id) &&
              tx.stayId === String(stay.stayRecord.id),
          ),
        );
        const paidRows = related.filter(
          (tx) => tx.status === "PAID" && (isStayBill || tx.type === "Advance"),
        );
        const paid = Math.min(
            total,
            paidRows.reduce(
              (sum, tx) => sum + Math.max(0, Number(tx.amount || 0)),
              0,
            ),
          ),
          due = Math.max(0, total - paid);
        return due > 0 ? [{ stay, type, total, paid, due }] : [];
      });
      noPayables.hidden = payableItems.length > 0;
      payableItems.forEach((item) => {
        const { stay, type, total, paid, due } = item,
          card = document.createElement("article");
        card.className = "payment-payable-item";
        const details = document.createElement("div");
        details.className = "payment-payable-item__details";
        const title = document.createElement("h3");
        title.textContent =
          type === "ADVANCE"
            ? `Booking #${stay.bookingRecord.id} · Booking advance`
            : `Booking #${stay.bookingRecord.id} · Stay bill`;
        const dl = document.createElement("dl");
        dl.className = "summary";
        [
          [
            "Reference",
            `Booking #${stay.bookingRecord.id} · Stay #${stay.stayRecord.id}`,
          ],
          ["Payment type", type === "ADVANCE" ? "Advance" : "Final Bill"],
          ["Total amount", money(total)],
          ["Already paid", money(paid)],
          ["Outstanding", money(due)],
        ].forEach(([label, value]) => {
          const dt = document.createElement("dt"),
            dd = document.createElement("dd");
          dt.textContent = label;
          dd.textContent = value;
          dl.append(dt, dd);
        });
        details.append(title, dl);
        const action = document.createElement("a");
        action.className =
          "btn btn--primary btn--sm payment-payable-item__action";
        action.textContent = "Pay Online with SSLCOMMERZ";
        action.href = `payment-checkout.html?booking=${encodeURIComponent(stay.bookingRecord.id)}&stay=${encodeURIComponent(stay.stayRecord.id)}&type=${type}`;
        card.append(details, action);
        payableRoot.append(card);
      });
    }
  }

  const detailsRoot = $("[data-detail-booking]");
  if (detailsRoot) {
    const params = new URLSearchParams(location.search),
      bookingId = params.get("booking"),
      stayId = params.get("stay");
    const stay = state.stays.find(
      (row) =>
        String(row.bookingRecord.id) === String(bookingId) &&
        (!stayId || String(row.stayRecord.id) === String(stayId)),
    );
    const missing = $("[data-booking-missing]");
    if (!stay) {
      missing.hidden = false;
      $(".payment-detail-grid").hidden = true;
      return;
    }
    const total = Math.max(0, Number(stay.totalAmount ?? stay.total ?? 0));
    const payments = preview.transactions.filter(
      (tx) =>
        tx.bookingId === String(stay.bookingRecord.id) &&
        tx.stayId === String(stay.stayRecord.id),
    );
    const paid = payments
        .filter((tx) => tx.status === "PAID")
        .reduce((sum, tx) => sum + tx.amount, 0),
      due = Math.max(0, total - paid);
    detailsRoot.textContent = String(stay.bookingRecord.id);
    $("[data-detail-room]").textContent =
      `${stay.roomType || stay.roomName || "Room"} · ${stay.roomNumber || stay.room || "Room not assigned"}`;
    $("[data-detail-status]").textContent = String(
      stay.bookingRecord.status || stay.bookingStatus || "Pending",
    ).replaceAll("_", " ");
    $("[data-detail-stay]").textContent = String(stay.stayRecord.id);
    $("[data-detail-room-value]").textContent =
      `${stay.roomType || stay.roomName || "Room"} (${stay.roomNumber || stay.room || "—"})`;
    $("[data-detail-dates]").textContent =
      `${fmtDate(stay.checkIn)} – ${fmtDate(stay.checkOut)}`;
    $("[data-detail-guests]").textContent = String(
      stay.guestCount || stay.guests || 1,
    );
    $("[data-booking-amount]").textContent = money(total);
    $("[data-booking-paid]").textContent = money(paid);
    $("[data-booking-due]").textContent = money(due);
    const pay = $("[data-pay-now]");
    if (
      due > 0 &&
      !["REJECTED", "CANCELLED"].includes(
        String(stay.bookingRecord.status).toUpperCase(),
      )
    ) {
      pay.hidden = false;
      pay.href = `payment-checkout.html?booking=${encodeURIComponent(stay.bookingRecord.id)}&stay=${encodeURIComponent(stay.stayRecord.id)}&type=ADVANCE`;
    }
  }

  const checkout = $("[data-sslc-start]");
  if (checkout) {
    const params = new URLSearchParams(location.search),
      bookingId = params.get("booking"),
      stayId = params.get("stay");
    const stay = state.stays.find(
      (row) =>
        String(row.bookingRecord.id) === String(bookingId) &&
        (!stayId || String(row.stayRecord.id) === String(stayId)),
    );
    const type = params.get("type") === "FINAL_BILL" ? "FINAL_BILL" : "ADVANCE";
    const transactions = stay
      ? uniqueTransactions(
          preview.transactions.filter(
            (tx) =>
              tx.bookingId === String(bookingId) &&
              tx.stayId === String(stay.stayRecord.id),
          ),
        )
      : [];
    const total = stay
      ? Math.max(0, Number(stay.totalAmount ?? stay.total ?? 0))
      : 0;
    const paidRows = transactions.filter(
      (tx) =>
        tx.status === "PAID" &&
        (type === "FINAL_BILL" || tx.type === "Advance"),
    );
    const paid = Math.min(
        total,
        paidRows.reduce(
          (sum, tx) => sum + Math.max(0, Number(tx.amount || 0)),
          0,
        ),
      ),
      due = Math.max(0, total - paid);
    const isStayBill =
      type === "FINAL_BILL" &&
      ["CHECKED_IN", "CHECKED_OUT"].includes(
        String(stay?.stayRecord?.status || "").toUpperCase(),
      );
    const isAdvance =
      type === "ADVANCE" &&
      ["PENDING", "CONFIRMED"].includes(
        String(stay?.bookingRecord?.status || "").toUpperCase(),
      );
    const valid = Boolean(
      stay &&
      due > 0 &&
      !["REJECTED", "CANCELLED"].includes(
        String(stay.bookingRecord.status).toUpperCase(),
      ) &&
      (isStayBill || isAdvance),
    );
    $("[data-checkout-booking]").textContent = stay
      ? `#${stay.bookingRecord.id}`
      : "Unavailable";
    $("[data-checkout-stay]").textContent = stay
      ? String(stay.stayRecord.id)
      : "Unavailable";
    $("[data-checkout-type]").textContent =
      type === "FINAL_BILL" ? "Final Bill" : "Advance";
    $("[data-checkout-amount]").textContent = money(due);
    $("[data-checkout-status]").textContent = valid
      ? "Pending"
      : "Not available";
    const detailLink = $("[data-checkout-booking-link]");
    if (stay)
      detailLink.href = `booking-details.html?booking=${encodeURIComponent(stay.bookingRecord.id)}&stay=${encodeURIComponent(stay.stayRecord.id)}`;
    const back = $("[data-checkout-back]");
    if (stay) back.href = detailLink.href;
    checkout.disabled = !valid;
    checkout.addEventListener("click", () => {
      if (!valid) return;
      $("[data-sandbox-pending]").hidden = false;
    });
    const history = $("[data-result-history]");
    history.href = "payments.html";
  }
})();
