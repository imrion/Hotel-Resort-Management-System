/* Profile editor for the isolated local preview; no account data is posted. */
(() => {
  const page = document.querySelector("[data-profile-page]");
  const form = document.querySelector("[data-profile-editor]");
  if (!page || !form) return;
  const fields = ["name", "email", "phone"];
  const input = (name) => form.elements.namedItem(name);
  const display = (name) =>
    page.querySelector(`[data-profile-value="${name}"]`);
  const feedback = page.querySelector("[data-profile-feedback]");
  const snapshot = () =>
    Object.fromEntries(fields.map((name) => [name, input(name)?.value || ""]));
  const restore = (values) =>
    fields.forEach((name) => {
      if (input(name)) input(name).value = values[name] || "";
    });
  let original = snapshot();
  const preview = window.RMSAuthPreview;
  const current = preview?.getState();
  const isPreview = document.body.hasAttribute("data-auth-preview");
  if (current?.isAuthenticated || isPreview) {
    const profile = current?.isAuthenticated
      ? current.user
      : {
          username: "guest.preview",
          fullName: "Guest Preview",
          email: "guest@example.test",
          phone: "01700000000",
        };
    const values = {
      name: profile.fullName || "",
      email: profile.email || "",
      phone: profile.phone || "",
    };
    restore(values);
    original = values;
    fields.forEach((name) => {
      const node = display(name);
      if (node) node.textContent = values[name] || "Not provided";
    });
    const heading = page.querySelector("[data-profile-display-name]");
    if (heading) heading.textContent = values.name || "Guest Preview";
    const summary = page.querySelector("[data-profile-email-summary]");
    if (summary) summary.textContent = values.email || "Email not provided";
    const avatar = page.querySelector("[data-profile-avatar]");
    if (avatar)
      avatar.textContent = String(values.name || "G")
        .trim()
        .split(/\s+/)
        .slice(0, 2)
        .map((part) => part.charAt(0))
        .join("")
        .toUpperCase();
    const username = display("username");
    if (username) username.textContent = profile.username || "guest.preview";
    const active = Boolean(current?.isAuthenticated && current.hasActiveStay);
    const accountLabel = current?.isAuthenticated
      ? active
        ? "Active guest preview"
        : "Registered customer preview"
      : "Guest profile preview";
    const account = display("account");
    if (account) account.textContent = accountLabel;
    const stateBadge = page.querySelector("[data-profile-state]");
    if (stateBadge) {
      stateBadge.textContent = current?.isAuthenticated
        ? active
          ? "Active guest"
          : "Registered customer"
        : "Guest preview";
      stateBadge.classList.toggle("badge--confirmed", active);
      stateBadge.classList.toggle("badge--pending", !active);
    }
  }
  page.querySelector("[data-profile-edit]")?.addEventListener("click", () => {
    original = snapshot();
    form.hidden = false;
    input("name")?.focus();
  });
  page.querySelector("[data-profile-cancel]")?.addEventListener("click", () => {
    restore(original);
    form.hidden = true;
    if (feedback)
      feedback.textContent = "Editing cancelled. No changes were saved.";
  });
  page.querySelector("[data-profile-save]")?.addEventListener("click", () => {
    const values = snapshot();
    const name = values.name.trim(),
      email = values.email.trim(),
      phone = values.phone.trim();
    const emailValid = !email || /^\S+@\S+\.\S+$/.test(email);
    const phoneValid =
      !phone ||
      /^(?:\+?8801[3-9]\d{8}|01[3-9]\d{8})$/.test(phone.replace(/[\s-]/g, ""));
    const nameError = form.querySelector('[data-profile-error="name"]');
    const emailError = form.querySelector('[data-profile-error="email"]');
    const phoneError = form.querySelector('[data-profile-error="phone"]');
    if (nameError) nameError.textContent = name ? "" : "Enter your full name.";
    if (emailError)
      emailError.textContent = emailValid ? "" : "Enter a valid email address.";
    if (phoneError)
      phoneError.textContent = phoneValid
        ? ""
        : "Enter a valid Bangladesh mobile number.";
    if (!name || !emailValid || !phoneValid) {
      (nameError?.textContent
        ? input("name")
        : emailError?.textContent
          ? input("email")
          : input("phone")
      )?.focus();
      return;
    }
    if (current?.isAuthenticated)
      preview?.updateProfile({ fullName: name, email, phone });
    else if (!isPreview) {
      if (feedback)
        feedback.textContent =
          "Profile changes need a Django profile update view; this page is a preview only.";
      return;
    }
    fields.forEach((key) => {
      const node = display(key);
      if (node) node.textContent = values[key] || "Not provided";
    });
    const heading = page.querySelector("[data-profile-display-name]");
    if (heading) heading.textContent = name;
    original = values;
    form.hidden = true;
    if (feedback)
      feedback.textContent = current?.isAuthenticated
        ? "Profile preview updated in this browser tab only."
        : "Profile preview updated on this page only.";
    window.RMS?.toast(
      "Preview only: profile changes are not saved to a resort account.",
      "info",
    );
  });
  page
    .querySelector("[data-profile-logout]")
    ?.addEventListener("click", () => preview?.logout());
})();
