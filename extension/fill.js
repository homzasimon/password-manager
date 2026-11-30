// Chromium serializes this function into the top frame's isolated world.
function fillLogin(expectedOrigin, username, password) {
  if (location.protocol !== "https:" || location.origin !== expectedOrigin || window !== window.top) {
    return "The active website changed. Reopen the extension.";
  }
  function editable(input) {
    const style = getComputedStyle(input);
    return !input.disabled && !input.readOnly && input.getClientRects().length > 0 &&
      style.visibility === "visible" && style.display !== "none" && style.opacity !== "0";
  }
  const passwords = Array.from(document.querySelectorAll('input[type="password" i]'))
    .filter(input => editable(input) && !input.autocomplete.toLowerCase().split(/\s+/).includes("new-password"));
  if (passwords.length !== 1) return "Open a login form with one visible password field.";
  const field = passwords[0];
  const form = field.form;
  if (form) {
    const targets = [form.action, ...Array.from(form.elements)
      .filter(el => el.hasAttribute("formaction")).map(el => el.formAction)];
    if (targets.some(url => new URL(url, document.baseURI).origin !== expectedOrigin)) {
      return "This form submits to a different website.";
    }
  }
  const candidates = Array.from(form ? form.elements : field.parentElement.querySelectorAll("input"))
    .filter(el => el instanceof HTMLInputElement && ["email", "text"].includes(el.type) && editable(el));
  const identity = candidates.find(el => /(?:^|\s)(username|email)(?:\s|$)/i.test(el.autocomplete)) ||
    (candidates.length === 1 ? candidates[0] : null);
  function setValue(input, value) {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(input, value);
    input.dispatchEvent(new Event("input", { bubbles: true }));
    input.dispatchEvent(new Event("change", { bubbles: true }));
  }
  if (identity) setValue(identity, username);
  setValue(field, password);
  return "Login filled.";
}
