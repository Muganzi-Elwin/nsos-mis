/* Local browser DOM checks against the real sale script; never submits a sale. */
window.addEventListener('load', () => {
  const $ = id => document.getElementById(id);
  const banner = document.createElement('p');
  banner.className = 'alert success'; banner.id = 'browser-check-result';
  document.querySelector('main').prepend(banner);
  let checks = 0;
  const assert = (value, message) => { if (!value) throw new Error(message); checks++; };
  const input = (node, value) => { node.value = value; node.dispatchEvent(new Event('input', {bubbles: true})); };
  const quantity = () => $('cart-rows').querySelector('input');
  try {
    const candidates = JSON.parse($('sale-catalog').textContent).filter(p => p.stock > 10);
    assert(candidates.length >= 2, 'Need two stocked products for this local check');
    const [first, second] = candidates;
    const select = p => {
      input($('product-search'), p.code);
      assert([...$('product-choice').options].some(o => o.value === p.id), 'Code search');
      $('product-choice').value = p.id;
      $('product-choice').dispatchEvent(new Event('change'));
    };
    input($('product-search'), 'NO-SUCH-PRODUCT-NSOS');
    assert($('product-choice').options.length === 1, 'Empty search result');
    $('add-product').click(); assert($('item-count').textContent === '0 products', 'No invalid add');
    select(first);
    input($('product-search'), first.name.toLowerCase());
    assert([...$('product-choice').options].some(o => o.value === first.id), 'Name search');
    assert($('product-summary').textContent.includes('Available stock:'), 'Selection details');
    input($('add-quantity'), '0'); $('add-product').click();
    assert($('item-count').textContent === '0 products', 'Reject zero add');
    input($('add-quantity'), String(first.stock + 1)); $('add-product').click();
    assert($('item-count').textContent === '0 products', 'Reject excess stock');
    input($('add-quantity'), '2'); $('add-product').click();
    input($('add-quantity'), '1'); $('add-product').click();
    assert($('cart-rows').children.length === 1 && quantity().value === '3', 'Combine duplicate');
    select(second); input($('add-quantity'), '2'); $('add-product').click();
    assert($('cart-rows').children.length === 2, 'Multiple products');
    input(quantity(), '0'); $('review-sale').click();
    assert($('sale-review').hidden, 'Reject invalid quantity edit');
    input(quantity(), '4'); $('review-sale').click();
    assert(!$('sale-review').hidden, 'Review opens');
    input(quantity(), '5'); assert($('sale-review').hidden, 'Editing invalidates review');
    $('cart-rows').querySelectorAll('button')[1].click();
    assert($('cart-rows').children.length === 1, 'Remove unsubmitted item');
    $('review-sale').click();
    assert($('review-summary').textContent.startsWith('1 product ·'), 'Singular review wording');
    assert($('item-count').textContent === '1 product', 'Singular count wording');
    select(second); input($('add-quantity'), '2'); $('add-product').click();
    $('review-sale').click();
    assert($('review-summary').textContent.startsWith('2 products ·'), 'Plural review wording');
    const totalBox = $('cart-total').closest('section').getBoundingClientRect();
    const reviewBox = $('sale-review').getBoundingClientRect();
    assert(reviewBox.top >= totalBox.bottom + 16, 'Review separated from total');
    const explanation = $('cart-total').nextElementSibling.getBoundingClientRect();
    assert(explanation.top >= $('cart-total').getBoundingClientRect().bottom + 12, 'Total explanation spacing');
    const expected = BigInt(first.price.replace('.', '')) * 5n + BigInt(second.price.replace('.', '')) * 2n;
    assert($('cart-total').textContent.replace(/[,.]/g, '') === expected.toString(), 'Exact total');
    // Listener runs after the application's serializer and cancels navigation.
    $('sale-cart-form').addEventListener('submit', event => event.preventDefault());
    $('complete-sale').click();
    assert($('id_items-TOTAL_FORMS').value === '2', 'Correct management count');
    assert($('cart-fields').querySelector('[name="items-0-quantity"]').value === '5', 'Edited quantity serialized');
    assert($('cart-fields').querySelector('[name="items-1-product"]').value === second.id, 'Contiguous product fields');
    banner.textContent = `PASS: ${checks} browser cart checks. Submission cancelled; no records changed.`;
    window.addEventListener('pageshow', () => {
      $('review-sale').click();
      $('cart-rows').closest('.table-wrap').scrollLeft = 0;
      window.scrollTo(0, 0);
    }, {once: true});
    window.scrollTo(0, 0);
  } catch (error) {
    banner.className = 'alert error'; banner.textContent = `FAIL after ${checks} checks: ${error.message}`;
    window.scrollTo(0, 0);
  }
});
