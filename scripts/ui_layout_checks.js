/* Geometry checks for local snapshots; no network or database operations. */
window.addEventListener('load', () => {
  const banner = document.createElement('p');
  banner.className = 'alert success';
  let count = 0;
  const assert = (pass, reason) => { if (!pass) throw new Error(reason); count++; };
  try {
    assert(document.documentElement.scrollWidth <= window.innerWidth + 1, 'Page overflow');
    const card = document.querySelector('.login-card');
    let detail = '';
    if (card) {
      const width = card.getBoundingClientRect().width;
      assert(width <= 501, 'Login card exceeds maximum');
      assert(width >= (innerWidth >= 900 ? 440 : Math.min(innerWidth - 60, 440)), 'Login card too narrow');
      detail = ` Card width: ${Math.round(width)}px.`;
      document.querySelectorAll('.login-card input:not([type=hidden])').forEach(input => {
        assert(input.getBoundingClientRect().height >= 54, 'Login input height');
        assert(input.labels.length > 0, 'Login input label');
      });
    }
    const controls = [...document.querySelectorAll('.picker-grid input, .picker-grid select, .picker-grid button')];
    controls.forEach((control, index) => {
      const a = control.getBoundingClientRect();
      assert(a.height >= 44, 'Touch target height');
      if (control.labels && control.labels.length) {
        assert(a.top - control.labels[0].getBoundingClientRect().bottom >= 8, 'Label too close');
      }
      controls.slice(index + 1).forEach(other => {
        const b = other.getBoundingClientRect();
        assert(a.right <= b.left || b.right <= a.left || a.bottom <= b.top || b.bottom <= a.top, 'Overlapping controls');
      });
    });
    banner.textContent = `PASS: ${count} layout checks at ${innerWidth}px.${detail}`;
  } catch (error) {
    banner.className = 'alert error'; banner.textContent = `FAIL: ${error.message}`;
  }
  document.querySelector('main').prepend(banner);
});
