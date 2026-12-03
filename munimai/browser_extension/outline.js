// Runs inside the page, only reads. Returns headings, field labels and button names; never what is typed.
// Must stay self-contained: Chrome copies this function into the page.
function saralOutline() {
  const clean = s => (s || '').replace(/\s+/g, ' ').trim().slice(0, 120);
  const visible = el => el.getClientRects().length > 0 && getComputedStyle(el).visibility !== 'hidden';
  const textWithoutControls = node => {
    const copy = node.cloneNode(true);
    copy.querySelectorAll('input,select,textarea,option,script,style').forEach(e => e.remove());
    return clean(copy.textContent);
  };
  const labelOf = el => {
    if (el.labels && el.labels[0]) return textWithoutControls(el.labels[0]);
    const by = el.getAttribute('aria-labelledby');
    const ref = by && document.getElementById(by.split(' ')[0]);
    if (ref) return textWithoutControls(ref);
    const own = clean(el.getAttribute('aria-label') || el.getAttribute('placeholder') || el.getAttribute('title'));
    if (own) return own;
    // many government forms put the label in the table cell before the box
    const cell = el.closest('td');
    const before = cell && cell.previousElementSibling;
    return before && !before.querySelector('input,select,textarea') ? clean(before.textContent) : '';
  };
  const collect = (selector, read, limit) => {
    const out = [];
    for (const el of document.querySelectorAll(selector)) {
      if (!visible(el)) continue;
      const text = read(el);
      if (text && !out.includes(text)) out.push(text);
      if (out.length >= limit) break;
    }
    return out;
  };
  return {
    url: location.href,
    title: clean(document.title),
    headings: collect('h1,h2,h3,legend', el => clean(el.textContent), 20),
    fields: collect('input:not([type=hidden]):not([type=submit]):not([type=button]):not([type=reset]):not([type=image]),select,textarea', labelOf, 80),
    // for a button, "value" is its printed name, not something the owner typed
    buttons: collect('button,input[type=submit],input[type=button],[role=button]',
      el => clean(el.tagName === 'INPUT' ? el.value : el.textContent), 20),
  };
}
