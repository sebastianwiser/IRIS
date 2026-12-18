// One editor handles a single item or a batch with the same package and amount.
const byId = id => document.getElementById(id);
const editor = byId('editor');
const foodName = byId('food-name');
const packaging = byId('container');
const copies = byId('copies');
const capacity = byId('capacity');
const unit = byId('unit');
const amount = byId('amount');
const product = byId('product');
const noSize = byId('no-size');
const noAmount = byId('no-amount');
let exact = false;
let editing = [];
let queue = [];
let percent = null;

function cropImage(src) {
  const img = element('img');
  img.src = src;
  img.alt = '';
  return img;
}

function startReview(items, scope = draft) {
  // Scope can be just one photo section. Don't accidentally edit another section.
  queue = batches(scope.filter(i => !i.reviewed && !items?.includes(i))
    .sort((a, b) => priority(a) - priority(b)));
  if (items?.[0].reviewed) queue = [];
  openBatch(items || queue.shift());
}

function openBatch(items) {
  if (!items) return editor.close();
  editing = items;
  const item = items[0];
  selectItem(item.draftItemId);
  byId('editor-title').textContent = item.reviewed ? 'Edit details' : `Review · ${queue.length + 1} left`;
  byId('confidence').textContent = ['Needs identification', 'Possible match', 'Check details', 'Unknown details', 'Confirmed'][priority(item)];
  byId('confidence').dataset.flag = item.identificationStatus;
  byId('reason').textContent = !item.reviewed ? item.uncertaintyReason || '' : '';
  byId('detail-error').textContent = '';
  byId('overview').hidden = true;
  byId('crops').hidden = false;
  byId('locate').textContent = 'View photo';
  byId('crops').replaceChildren();
  for (const entry of items) {
    if (entry.crop) byId('crops').append(cropImage(entry.crop));
    else if (entry.box) {
      const canvas = element('canvas');
      canvas.width = canvas.height = 420;
      drawThumbnail(canvas, entry.box);
      byId('crops').append(canvas);
    }
  }
  byId('locate').hidden = !items.some(i => i.box);
  byId('discard-item').hidden = items.length > 1;
  byId('save-item').textContent = queue.length ? 'Confirm & next' : 'Save details';
  foodName.value = item.name;
  byId('no-name').checked = Boolean(item.nameUnknown);
  updateName();
  copies.value = items.length;
  packaging.value = item.capacitySource === 'not_applicable' ? 'loose' : item.containerType || (item.reviewed ? 'unknown' : '');
  capacity.value = item.capacity ?? '';
  const loose = packaging.value === 'loose';
  unit.value = loose ? '' : item.unit || '';
  noSize.checked = !loose && item.reviewed && item.capacity == null;
  noAmount.checked = !loose && item.reviewed && item.remainingQuantity == null && item.percent == null;
  amount.value = loose ? '' : item.remainingQuantity ?? '';
  percent = loose ? null : item.percent ?? null;
  // Reopen saved amounts on the matching button only if it is an exact fit.
  if (!loose && item.capacity && item.remainingQuantity != null) {
    percent = [0, 25, 50, 75, 100].find(p => item.capacity * p / 100 === item.remainingQuantity) ?? null;
  }
  exact = !loose && item.remainingQuantity != null && percent == null;
  // A missing name doesn't mean the packaging needs a correction too.
  const needsName = priority(item) === 0 || Boolean(item.nameUnknown);
  if (needsName) product.before(byId('name-fields'));
  else product.querySelector('summary').after(byId('name-fields'));
  byId('product-name').hidden = needsName;
  product.open = !packaging.value || (!loose && !item.reviewed && item.capacity == null);
  updateFields();
  if (!editor.open) editor.showModal();
  byId('save-item').focus({preventScroll: true});
  editor.scrollTop = 0;
}

function updateName() {
  const item = editing[0];
  const unchanged = foodName.value.trim().toLowerCase() === item.name.toLowerCase();
  const needsName = priority(item) === 0 || item.nameUnknown;
  byId('keep-description').hidden = !needsName || !unchanged;
  byId('no-name').required = !byId('keep-description').hidden;
}
// Show one fullness control at a time. A suggested percentage stays separate
// from the amount in the inventory until the person confirms it.
function updateFields() {
  const loose = packaging.value === 'loose';
  const count = copies.valueAsNumber;
  const original = editing[0];
  byId('package-fields').hidden = byId('fill-fields').hidden = loose;
  byId('count-label').textContent = loose ? 'Item count' : 'Packages';
  byId('batch-note').textContent = count < editing.length
    ? 'Reducing the count removes the last entries in this group.' : '';
  byId('fill-question').textContent = count > 1 ? 'How full is each one?' : 'How full is it?';
  capacity.disabled = loose || noSize.checked;
  amount.disabled = loose || noAmount.checked || !exact;
  unit.disabled = loose || (noSize.checked && amount.disabled);
  capacity.required = !capacity.disabled;
  unit.required = !unit.disabled;
  amount.required = !amount.disabled;
  capacity.step = amount.step = unit.value === 'item' ? '1' : 'any';
  capacity.min = unit.value === 'item' ? '1' : '0.000001';

  const size = capacity.disabled ? null : capacity.valueAsNumber || null;
  const unchanged = size === original.capacity && unit.value === original.unit;
  const source = size && unchanged ? sizeSourceLabel(original) : '';
  const type = packaging.value === 'unknown' ? 'Packaging unknown' : packaging.selectedOptions[0].text;
  const sizeText = size && unit.value ? amountLabel(size, unit.value) : 'Size unknown';
  byId('product-name').textContent = (foodName.value.trim() || 'Name this item') + (count > 1 ? ' × ' + count : '');
  byId('product-size').textContent = loose ? 'Loose item' : [type, sizeText, source].filter(Boolean).join(' · ');
  byId('size-source').textContent = source || '';
  byId('amount-unit').textContent = unit.value ? unit.selectedOptions[0].text : '';
  byId('presets').hidden = exact;
  byId('exact-fields').hidden = !exact;
  byId('exact-toggle').textContent = exact ? 'Use fractions' : 'Enter exact amount';
  for (const button of byId('presets').children) {
    button.setAttribute('aria-pressed', String(!noAmount.checked && !exact && percent === Number(button.dataset.pct)));
  }

  let preview = '';
  if (noAmount.checked) preview = 'Amount unknown';
  else if (!exact && percent != null) {
    const left = remaining(size, percent, unit.value);
    const estimate = !original.reviewed && original.percent === percent;
    const label = left == null || !unit.value || percent % 25 !== 0
      ? percent + '% full' : amountLabel(left, unit.value) + ' left';
    const source = original.fullnessSource === 'assumed' ? 'Assumed' : 'Estimated';
    preview = estimate ? source + ' · ' + label : label;
  }
  byId('amount-preview').textContent = preview;
  byId('detail-error').textContent = '';
}

for (const control of [packaging, copies, capacity, unit, noSize, noAmount]) {
  control.oninput = updateFields;
}
foodName.oninput = () => { updateName(); updateFields(); };
foodName.onfocus = () => { if (priority(editing[0]) === 0) foodName.select(); };
product.ontoggle = () => { product.querySelector('.edit-link').textContent = product.open ? 'Done' : 'Edit'; };
product.addEventListener('invalid', () => { product.open = true; }, true);
byId('minus').onclick = () => { copies.stepDown(); updateFields(); };
byId('plus').onclick = () => { copies.stepUp(); updateFields(); };
byId('exact-toggle').onclick = () => {
  exact = !exact;
  noAmount.checked = false;
  if (exact && !unit.value) product.open = true;
  updateFields();
  if (exact) amount.focus();
};
for (const button of byId('presets').children) {
  button.onclick = () => {
    percent = Number(button.dataset.pct);
    noAmount.checked = false;
    updateFields();
  };
}
byId('to-list').onclick = () => editor.close();
byId('locate').onclick = () => {
  // Keep the form open so looking at the full photo never loses a correction.
  const canvas = byId('overview');
  canvas.hidden = !canvas.hidden;
  byId('crops').hidden = !canvas.hidden;
  byId('locate').textContent = canvas.hidden ? 'View photo' : 'Back to close-up';
  if (canvas.hidden || !image.naturalWidth) return;
  canvas.width = 900;
  canvas.height = Math.round(900 * image.naturalHeight / image.naturalWidth);
  const context = canvas.getContext('2d');
  context.drawImage(image, 0, 0, canvas.width, canvas.height);
  context.strokeStyle = '#55ffb6';
  context.lineWidth = 6;
  for (const item of editing) {
    if (!item.box) continue;
    const [l, t, r, b] = item.box;
    context.strokeRect(l * canvas.width, t * canvas.height, (r - l) * canvas.width, (b - t) * canvas.height);
  }
};
byId('discard-item').onclick = () => {
  removeItems(editing);
  openBatch(queue.shift());
};

byId('details-form').onsubmit = event => {
  event.preventDefault();
  const error = text => {
    byId('detail-error').textContent = text;
    editor.scrollTop = editor.scrollHeight;
  };
  const name = foodName.value.trim();
  if (!name) return error('Enter a food name or a description.');
  const loose = packaging.value === 'loose';
  const size = capacity.disabled ? null : capacity.valueAsNumber;
  const left = loose ? 1 : noAmount.checked ? null
    : exact ? amount.valueAsNumber : remaining(size, percent, unit.value);
  if (!loose && !noAmount.checked && !exact && percent == null) {
    return error('Choose a fullness level or select Not sure.');
  }
  if (size != null && left > size) return error('The amount left exceeds the full size.');
  const values = {
    name, nameUnknown: byId('no-name').required && byId('no-name').checked,
    reviewed: true, capacity: size, remainingQuantity: left,
    percent: loose || noAmount.checked || exact || size != null ? null : percent,
    containerType: loose || packaging.value === 'unknown' ? null : packaging.value,
    unit: loose ? 'item' : unit.disabled ? null : unit.value,
  };
  function confirmed(item) {
    const unchanged = size === item.capacity && item.unit === values.unit;
    const source = loose ? 'not_applicable' : size == null ? 'unknown' : unchanged ? item.capacitySource : 'user';
    return {...item, ...values, capacitySource: source, sizeDefaulted: unchanged && item.sizeDefaulted,
      fullnessSource: !loose && !noAmount.checked && !exact && percent === item.percent ? item.fullnessSource : null};
  }
  remember();
  const count = copies.valueAsNumber;
  const removed = editing.slice(count);
  draft = draft.filter(item => !removed.includes(item)).map(item => editing.includes(item) ? confirmed(item) : item);
  for (let i = editing.length; i < count; i++) {
    draft.push(confirmed({draftItemId: `draft-${nextDraftId++}`, identificationStatus: 'manual', box: null}));
  }
  refreshDraft();
  openBatch(queue.shift());
};
