"use strict";
// Only the login template opts in. Without JavaScript the password stays masked.
document.querySelectorAll('[data-login-password]').forEach((field) => {
  const input = field.querySelector('input');
  const button = field.querySelector('.password-toggle');
  const showIcon = button.querySelector('[data-password-show]');
  const hideIcon = button.querySelector('[data-password-hide]');
  const setVisible = (visible) => {
    input.type = visible ? 'text' : 'password';
    button.setAttribute('aria-label', visible ? 'Hide password' : 'Show password');
    showIcon.hidden = visible;
    hideIcon.hidden = !visible;
  };
  setVisible(false);
  button.addEventListener('click', () => setVisible(input.type === 'password'));
  window.addEventListener('pageshow', () => setVisible(false));
  button.hidden = false;
});

document.querySelectorAll("[data-print]").forEach((button) => {
  button.hidden = false;
  button.addEventListener("click", () => window.print());
});
const lineForm = document.querySelector("[data-line-form]");
if (lineForm) {
  const addButton = lineForm.querySelector("[data-add-line]");
  const total = lineForm.querySelector("#id_items-TOTAL_FORMS");
  const maximum = Number(lineForm.querySelector("#id_items-MAX_NUM_FORMS").value);
  addButton.hidden = false;
  addButton.addEventListener("click", () => {
    const count = Number(total.value);
    if (count >= maximum) return;
    const template = document.querySelector("#empty-line");
    const row = template.innerHTML.replaceAll("__prefix__", String(count));
    lineForm.querySelector("[data-line-body]").insertAdjacentHTML("beforeend", row);
    total.value = count + 1;
    addButton.disabled = count + 1 >= maximum;
    lineForm.querySelector("[data-line-body] tr:last-child select").focus();
  });
  lineForm.addEventListener("submit", () => {
    lineForm.querySelector('button[type="submit"]').disabled = true;
  });
}

// The navigation remains available without JavaScript. On small screens it
// becomes a disclosure, without trapping keyboard focus or covering content.
const menuButton = document.querySelector('.menu-toggle');
const navigation = document.querySelector('#main-navigation');
if (menuButton && navigation) {
  const compact = window.matchMedia('(max-width: 900px)');
  menuButton.hidden = false;
  const setOpen = (open) => {
    navigation.classList.toggle('nav-collapsed', !open && compact.matches);
    menuButton.setAttribute('aria-expanded', String(open || !compact.matches));
  };
  setOpen(!compact.matches);
  compact.addEventListener('change', () => setOpen(!compact.matches));
  menuButton.addEventListener('click', () => setOpen(menuButton.getAttribute('aria-expanded') !== 'true'));
  navigation.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && compact.matches) {
      setOpen(false);
      menuButton.focus();
    }
  });
}
// Back/forward navigation may restore the page after a previous submission.
window.addEventListener('pageshow', () => {
  document.querySelectorAll('[data-line-form] button[type="submit"]').forEach(button => { button.disabled = false; });
});
