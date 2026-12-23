/* Frontend validation and booking estimate. Server views must repeat every rule. */
(() => {
  const $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const localISO = (date) => {
    const y = date.getFullYear();
    const m = String(date.getMonth() + 1).padStart(2, "0");
    const d = String(date.getDate()).padStart(2, "0");
    return `${y}-${m}-${d}`;
  };
  const dayNumber = (value) => Date.parse(`${value}T00:00:00Z`);
  const today = localISO(new Date());
  const ci = document.getElementById("check_in"),
    co = document.getElementById("check_out");
  const room = document.getElementById("room");
  const guests = document.getElementById("guests");

  if (ci) ci.min = today;
  if (ci && co) {
    const syncDates = () => {
      if (!ci.value) {
        co.min = today;
        return;
      }
      co.min = localISO(new Date(dayNumber(ci.value) + 86400000));
      if (co.value && co.value <= ci.value) co.value = "";
    };
    ci.addEventListener("change", syncDates);
    syncDates();
  }

  const syncCapacity = () => {
    if (!room || !guests) return;
    const capacity = Number(room.selectedOptions[0]?.dataset.capacity || 4);
    guests.max = String(capacity);
    guests.setAttribute("aria-describedby", "guest-capacity-hint");
    const hint = document.getElementById("guest-capacity-hint");
    if (hint)
      hint.textContent = `This room accommodates up to ${capacity} guest${capacity === 1 ? "" : "s"}.`;
    if (Number(guests.value) > capacity) guests.value = String(capacity);
  };
  if (room && guests) {
    room.addEventListener("change", syncCapacity);
    syncCapacity();
  }

  const setError = (field, message) => {
    field.setAttribute("aria-invalid", String(Boolean(message)));
    const out = field.form?.querySelector(
      `[data-error-for="${field.id || field.name}"]`,
    );
    if (out) {
      out.textContent = message || "";
      if (message) {
        out.id ||= `${field.id || field.name}-error`;
        field.setAttribute(
          "aria-describedby",
          [field.getAttribute("aria-describedby"), out.id]
            .filter(Boolean)
            .join(" "),
        );
      } else {
        const ids = (field.getAttribute("aria-describedby") || "")
          .split(/\s+/)
          .filter((id) => id && id !== out.id);
        if (ids.length) field.setAttribute("aria-describedby", ids.join(" "));
        else field.removeAttribute("aria-describedby");
      }
    }
  };
  const check = (field) => {
    const value = String(field.value || "").trim();
    let message = "";
    if (field.required && !value) message = "This field is required.";
    else if (field.type === "email" && value && !/^\S+@\S+\.\S+$/.test(value))
      message = "Enter a valid email address.";
    else if (field.dataset.username && !/^[A-Za-z0-9._-]{3,30}$/.test(value))
      message = "Use 3–30 letters, numbers, dots, underscores or hyphens.";
    else if (
      field.dataset.minlength &&
      value.length < Number(field.dataset.minlength)
    )
      message = `Use at least ${field.dataset.minlength} characters.`;
    else if (
      field.dataset.strength &&
      value &&
      (!/[A-Za-z]/.test(value) || !/\d/.test(value))
    )
      message = "Use at least one letter and one number.";
    else if (
      field.type === "tel" &&
      value &&
      !/^(?:\+?8801[3-9]\d{8}|01[3-9]\d{8})$/.test(value.replace(/[\s-]/g, ""))
    )
      message =
        "Enter a valid Bangladesh mobile number, for example 01XXXXXXXXX.";
    else if (
      field.dataset.match &&
      value !== field.form.elements[field.dataset.match]?.value
    )
      message = "Passwords do not match.";
    else if (field.id === "room" && field.selectedOptions[0]?.disabled)
      message = "This room is unavailable in the demo. Choose another room.";
    else if (
      field.id === "room" &&
      field.selectedOptions[0]?.dataset.status === "maintenance"
    )
      message = "This room is under maintenance and cannot be booked.";
    else if (
      field.id === "room" &&
      ci?.value &&
      co?.value &&
      field.selectedOptions[0]?.dataset.booked
    ) {
      const [bookedIn, bookedOut] =
        field.selectedOptions[0].dataset.booked.split("/");
      if (ci.value < bookedOut && co.value > bookedIn)
        message =
          "This room is already reserved for some or all of these dates in the demo.";
    } else if (field.type === "date" && value && field.min && value < field.min)
      message = `Choose ${field.min} or a later date.`;
    else if (
      field.id === "check_out" &&
      value &&
      ci?.value &&
      value <= ci.value
    )
      message = "Check-out must be at least one day after check-in.";
    else if (
      field.type === "number" &&
      value !== "" &&
      field.min !== "" &&
      Number(value) < Number(field.min)
    )
      message = `Minimum is ${field.min}.`;
    else if (
      field.type === "number" &&
      value !== "" &&
      field.max !== "" &&
      Number(value) > Number(field.max)
    )
      message = `Maximum is ${field.max}.`;
    else if (
      field.type === "number" &&
      value !== "" &&
      field.step &&
      field.step !== "any"
    ) {
      const step = Number(field.step),
        base = Number(field.min || 0);
      if (
        step > 0 &&
        Math.abs(
          (Number(value) - base) / step -
            Math.round((Number(value) - base) / step),
        ) > 1e-8
      )
        message = `Use increments of ${field.step}.`;
    }
    setError(field, message);
    return !message;
  };

  $$("form[data-validate]").forEach((form) => {
    const fields = () =>
      $$("input, select, textarea", form).filter(
        (field) =>
          !field.disabled &&
          !["checkbox", "hidden", "submit", "button"].includes(field.type),
      );
    form.noValidate = true;
    form.addEventListener("submit", (event) => {
      const invalid = fields().filter((field) => !check(field));
      if (
        ci &&
        co &&
        form.matches("[data-room-filter]") &&
        Boolean(ci.value) !== Boolean(co.value)
      ) {
        const missing = ci.value ? co : ci;
        setError(
          missing,
          "Choose both check-in and check-out to filter dates.",
        );
        invalid.push(missing);
      }
      if (invalid.length) {
        event.preventDefault();
        invalid[0].focus();
      }
    });
    fields().forEach((field) => {
      field.addEventListener("blur", () => check(field));
      field.addEventListener("input", () => {
        if (field.getAttribute("aria-invalid") === "true") check(field);
      });
    });
  });

  // Static preview pages do not have a backend. Never report a save that did not happen.
  $$("form[data-demo]").forEach((form) =>
    form.addEventListener("submit", (event) => {
      if (event.defaultPrevented) return;
      event.preventDefault();
      RMS.toast(
        "Demo only: your changes were not saved. Connect this form to Django to submit it.",
        "info",
      );
    }),
  );

  const bill = document.querySelector("[data-bill]");
  if (bill && room && ci && co) {
    const out = (key) => bill.querySelector(`[data-out="${key}"]`);
    const format = (amount) => RMS.fmt(amount);
    const calc = () => {
      const option = room.selectedOptions[0];
      const rate = Number(option?.dataset.price || 0);
      const nights =
        ci.value && co.value && co.value > ci.value
          ? (dayNumber(co.value) - dayNumber(ci.value)) / 86400000
          : 0;
      let food = 0,
        services = 0;
      $$("[data-extra]", bill.closest("form")).forEach((item) => {
        const quantity = document.getElementById(item.dataset.qtyId);
        if (!quantity) return;
        quantity.disabled = !item.checked;
        if (!item.checked) return;
        const count = Number(quantity.value || 0);
        const amount = Number(item.dataset.price || 0) * count;
        if (item.dataset.kind === "food") food += amount;
        else services += amount;
      });
      const roomTotal = nights * rate;
      out("nights").textContent = nights;
      out("rate").textContent = format(rate);
      out("room").textContent = format(roomTotal);
      out("food").textContent = format(food);
      out("service").textContent = format(services);
      out("total").textContent = format(roomTotal + food + services);
      out("meal").textContent = option?.dataset.meal
        ? `Included with this room: ${option.dataset.meal}`
        : "This room has no meals included.";
    };
    const form = bill.closest("form");
    form.addEventListener("input", calc);
    form.addEventListener("change", calc);
    calc();
  }
})();
