/* Display estimates only. Django validates the posted IDs/quantities and prices. */
'use strict';
(() => {
  const root = document.querySelector('#sale-cart');
  if (!root) return;
  const $ = id => document.getElementById(id);
  const catalog = JSON.parse($('sale-catalog').textContent);
  const products = new Map(catalog.map(p => [p.id, p]));
  let cart = JSON.parse($('sale-initial').textContent);
  let reviewed = false;
  let submitting = false;
  const cents = value => BigInt(value.replace('.', ''));
  const money = value => (value / 100n).toString().replace(/\B(?=(\d{3})+(?!\d))/g, ',') + '.' + (value % 100n).toString().padStart(2, '0');
  const validQuantity = value => /^\d+$/.test(String(value)) && Number(value) > 0 && Number(value) <= 2147483647;
  const notify = message => { $('cart-feedback').textContent = message; };
  const invalidate = () => { reviewed = false; $('sale-review').hidden = true; };
  const element = (tag, text, className) => {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    if (className) node.className = className;
    return node;
  };
  function total() {
    return cart.reduce((sum, row) => {
      const p = products.get(row.id);
      return sum + (p && validQuantity(row.quantity) ? cents(p.price) * BigInt(row.quantity) : 0n);
    }, 0n);
  }
  function summary() {
    const p = products.get($('product-choice').value);
    const area = $('product-summary');
    area.replaceChildren();
    if (!p) { area.textContent = 'Select a product to see its price and stock.'; return; }
    const identity = element('div', undefined, 'product-identity');
    identity.append(element('strong', p.name), element('small', p.code));
    area.append(identity, element('span', `Unit price: UGX ${money(cents(p.price))}`, 'product-fact'),
      element('span', `Available stock: ${p.stock}`, 'product-fact'));
  }
  function search() {
    const query = $('product-search').value.trim().toLocaleLowerCase();
    const matches = catalog.filter(p => `${p.name} ${p.code}`.toLocaleLowerCase().includes(query));
    const select = $('product-choice');
    const previous = select.value;
    select.replaceChildren(new Option(matches.length ? `${matches.length} product${matches.length === 1 ? '' : 's'} — choose one` : 'No matching products', ''));
    matches.forEach(p => select.add(new Option(`${p.code} · ${p.name}`, p.id)));
    if (matches.some(p => p.id === previous)) select.value = previous;
    else if (matches.length === 1) select.value = matches[0].id;
    summary();
  }
  function updateTotals() {
    $('cart-total').textContent = money(total());
    $('item-count').textContent = `${cart.length} product${cart.length === 1 ? '' : 's'}`;
    $('review-sale').disabled = cart.length === 0;
  }
  function render() {
    const body = $('cart-rows');
    body.replaceChildren();
    cart.forEach((row, index) => {
      const p = products.get(row.id);
      const tr = element('tr');
      const productCell = element('td');
      productCell.append(element('strong', p ? p.name : 'Unavailable product — remove this item'), element('small', p ? `${p.code} · Stock: ${p.stock}` : row.id));
      tr.append(productCell, element('td', p ? money(cents(p.price)) : '—', 'number'));
      const quantityCell = element('td');
      const input = element('input');
      input.type = 'number'; input.min = '1'; input.max = '2147483647'; input.step = '1'; input.required = true;
      input.value = row.quantity; input.setAttribute('aria-label', `Quantity for ${p ? p.name : 'unavailable product'}`);
      const amount = element('td', p && validQuantity(row.quantity) ? money(cents(p.price) * BigInt(row.quantity)) : '—', 'number');
      input.addEventListener('input', () => {
        row.quantity = input.value; invalidate();
        amount.textContent = p && validQuantity(row.quantity) ? money(cents(p.price) * BigInt(row.quantity)) : '—';
        updateTotals();
      });
      quantityCell.append(input); tr.append(quantityCell, amount);
      const action = element('td');
      const remove = element('button', 'Remove', 'secondary small'); remove.type = 'button';
      remove.setAttribute('aria-label', `Remove ${p ? p.name : 'unavailable product'} from sale`);
      remove.addEventListener('click', () => {
        cart.splice(index, 1); invalidate(); render(); notify('Item removed.');
        const next = $('cart-rows').querySelectorAll('button')[Math.min(index, cart.length - 1)];
        (next || $('product-search')).focus();
      });
      action.append(remove); tr.append(action); body.append(tr);
    });
    if (!cart.length) {
      const row = element('tr'); const cell = element('td', 'No items yet. Search for a product above to start this sale.', 'empty');
      cell.colSpan = 5; row.append(cell); body.append(row);
    }
    updateTotals();
  }
  function validate() {
    if (!cart.length || cart.length > 100) { notify('Add between 1 and 100 products.'); return false; }
    const seen = new Set();
    for (const row of cart) {
      const p = products.get(row.id);
      if (!p) { notify('Remove unavailable products before continuing.'); return false; }
      if (seen.has(row.id)) { notify('Remove duplicate products and combine their quantities.'); return false; }
      seen.add(row.id);
      if (!validQuantity(row.quantity)) { notify('Enter a positive whole quantity for every product.'); return false; }
      if (Number(row.quantity) > p.stock) { notify(`Only ${p.stock} units of ${p.name} were available when this page loaded. Reduce the quantity or reload inventory.`); return false; }
    }
    return $('sale-cart-form').reportValidity();
  }
  $('product-search').addEventListener('input', search);
  $('product-choice').addEventListener('change', summary);
  $('add-product').addEventListener('click', () => {
    const p = products.get($('product-choice').value);
    const qty = $('add-quantity').value;
    if (!p) { notify('Choose a product first.'); $('product-choice').focus(); return; }
    if (!validQuantity(qty)) { notify('Enter a positive whole quantity.'); $('add-quantity').focus(); return; }
    const existing = cart.find(row => row.id === p.id);
    if (existing && !validQuantity(existing.quantity)) { notify('Correct this product’s existing quantity first.'); return; }
    const combined = Number(qty) + (existing ? Number(existing.quantity) : 0);
    if (combined > p.stock || combined > 2147483647) { notify(`Available stock for ${p.name}: ${p.stock}. Check the quantity.`); return; }
    if (!existing && cart.length >= 100) { notify('A sale can contain at most 100 products.'); return; }
    if (existing) existing.quantity = String(combined);
    else cart.push({id: p.id, quantity: String(combined)});
    invalidate(); render(); notify(`${p.name} added${existing ? '; quantities combined' : ''}.`);
    $('add-quantity').value = '1'; $('product-search').focus();
  });
  $('review-sale').addEventListener('click', () => {
    if (!validate()) return;
    reviewed = true; notify('');
    $('review-summary').textContent = `${cart.length} product${cart.length === 1 ? '' : 's'} · Total UGX ${money(total())}`;
    $('sale-review').hidden = false; $('review-heading').focus();
  });
  $('edit-sale').addEventListener('click', () => { invalidate(); $('review-sale').focus(); });
  $('sale-cart-form').addEventListener('submit', event => {
    if (submitting || !reviewed || !validate()) { event.preventDefault(); if (!reviewed) notify('Review the sale before completing it.'); return; }
    const fields = $('cart-fields'); fields.replaceChildren();
    cart.forEach((row, index) => {
      for (const [field, value] of [['product', row.id], ['quantity', row.quantity]]) {
        const input = element('input'); input.type = 'hidden'; input.name = `items-${index}-${field}`; input.value = value; fields.append(input);
      }
    });
    $('id_items-TOTAL_FORMS').value = cart.length;
    $('id_items-INITIAL_FORMS').value = '0';
    submitting = true; $('complete-sale').disabled = true;
  });
  window.addEventListener('pageshow', () => { submitting = false; $('complete-sale').disabled = false; invalidate(); });
  search(); render();
  root.hidden = false; $('cart-unavailable').hidden = true;
})();
