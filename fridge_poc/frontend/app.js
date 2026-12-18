// The original result and the editable draft are deliberately separate.
let originalScan = null;
let draft = [];
let selectedId = null;
let boxView = 'all';
let finished = false;
let lastChange = null;
let inventoryRevision = null;
// Draft IDs only need to be unique on this page, even on phones using local HTTP.
let nextDraftId = 1;

const form = document.querySelector('#scan-form');
const photo = document.querySelector('#photo');
const scanButton = document.querySelector('#scan-button');
const message = document.querySelector('#message');
const workspace = document.querySelector('#workspace');
const image = document.querySelector('#scan-image');
const imageWrap = document.querySelector('#image-wrap');
const list = document.querySelector('#draft-list');
const newItem = document.querySelector('#new-item');
const upload = document.querySelector('#upload');
const back = document.querySelector('#back');
const next = document.querySelector('#next');
const undo = document.querySelector('#undo');
const finish = document.querySelector('#finish');
const chatLink = document.querySelector('#chat-link');

const newScan = document.querySelector('#new-scan');
const addForm = document.querySelector('#add-form');
const toggleAdd = document.querySelector('#toggle-add');
const sections = setupSections(() => draft);

function showAddForm(open) {
  addForm.hidden = !open;
  toggleAdd.setAttribute('aria-expanded', String(open));
  toggleAdd.textContent = open ? 'Cancel' : '+ Add items';
  if (open) newItem.focus();
}
toggleAdd.addEventListener('click', () => showAddForm(addForm.hidden));

// Start with uncertain names, then cover the rest of the inventory.
function priority(item) {
  if (item.reviewed) return hasUnknown(item) ? 3 : 4;
  if (item.identificationStatus === 'unidentified') return 0;
  if (item.identificationStatus === 'possible') return 1;
  return 2;
}

function nextCheck() {
  return draft.filter(item => !item.reviewed).sort((a, b) => priority(a) - priority(b))[0];
}

function updateSummary() {
  sections.summarize();
  const done = draft.filter(item => item.reviewed).length;
  const missing = draft.length - done;
  const unknown = draft.filter(item => item.reviewed && hasUnknown(item)).length;
  document.querySelector('#item-count').textContent = draft.length;
  document.querySelector('#review-title').textContent = finished ? 'Inventory' : 'Your items';
  document.querySelector('#completion').value = draft.length ? done / draft.length : 0;
  document.querySelector('#instructions').textContent = !draft.length ? 'No items yet'
    : missing ? `${done} of ${draft.length} confirmed`
    : unknown ? `${unknown} with unknown details` : `${done} confirmed`;
  undo.hidden = finished || !lastChange;
  toggleAdd.hidden = finished;
  next.hidden = finished || !missing;
  finish.hidden = !!missing;
  finish.disabled = !draft.length || !!missing;
  chatLink.hidden = !finished;
  finish.textContent = finished ? 'Edit inventory' : 'Finish setup';
}

finish.addEventListener('click', async () => {
  if (!draft.length || nextCheck()) return;
  if (!finished) {
    finish.disabled = true;
    byId('database-status').textContent = 'Saving inventory…';
    try {
      const items = draft.map(item => ({
        id: item.draftItemId, name: item.name.trim(), container_type: item.containerType ?? null,
        capacity: item.capacity ?? null, unit: item.unit ?? null,
        remaining_quantity: item.remainingQuantity ?? null, percent: item.percent ?? null,
        name_unknown: Boolean(item.nameUnknown),
      }));
      const response = await fetch('/api/inventory', {
        method: 'PUT', headers: {'Content-Type': 'application/json', 'If-Match': inventoryRevision || ''}, body: JSON.stringify({items}),
      });
      if (response.status === 409 || response.status === 428) {
        byId('reload-inventory').hidden = false;
        throw Error('Inventory changed elsewhere. Reload saved inventory to continue. Your current draft is still on this device.');
      }
      if (!response.ok) throw Error('Could not save inventory. Your review is still on this device. Please try again.');
      inventoryRevision = (await response.json()).revision;
      byId('reload-inventory').hidden = true;
      byId('database-status').textContent = 'Inventory saved to database';
    } catch (error) {
      byId('database-status').textContent = error.message || 'Could not reach the server. Please try again.';
      finish.disabled = false;
      return;
    }
  } else {
    byId('database-status').textContent = 'Changes save to the database when you finish setup.';
  }
  finished = !finished;
  showAddForm(false);
  selectedId = null;
  setBoxView('all');
  render();
  list.scrollTop = 0;
  // Let IndexedDB finish saving the editable photo before leaving this page.
  saveSetup(finished ? () => location.assign('/chat') : null);
});

next.onclick = () => startReview();

// Keep one snapshot for Undo. Edits replace item objects, never their boxes.
function remember() {
  lastChange = {draft: draft.slice()};
}

function refreshDraft() {
  const item = nextCheck();
  selectedId = item?.draftItemId;
  setBoxView(item && priority(item) < 2 ? 'flagged' : 'all');
  render();
  list.scrollTop = 0;
  saveSetup();
}

undo.onclick = () => {
  draft = lastChange.draft;
  lastChange = null;
  refreshDraft();
};

function removeItems(items) {
  remember();
  draft = draft.filter(item => !items.includes(item));
  refreshDraft();
}

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function packageDetails(detection) {
  return prefill({
    name: detection.name, containerType: detection.container_type,
    capacity: detection.capacity, unit: detection.unit, capacitySource: detection.capacity_source,
    sizeDefaulted: detection.size_defaulted, percent: detection.fullness_percent,
    fullnessSource: detection.fullness_source,
  });
}

// A draft item points back to a detection, or has no source if added by hand.
function createDraft(scan) {
  return scan.detections.map((detection, index) => ({
    draftItemId: `draft-${nextDraftId++}`,
    sourceDetectionId: detection.detection_id,
    ...packageDetails(detection),
    box: [...detection.box],
    identificationStatus: detection.identification_status,
    uncertaintyReason: detection.uncertainty_reason,
    number: index + 1,
    reviewed: false, remainingQuantity: null,
  }));
}

function setBoxView(view) {
  boxView = view;
  document.querySelector(`[name="box-view"][value="${view}"]`).checked = true;
}

function updateBoxView() {
  const selected = draft.find(item => item.draftItemId === selectedId);
  for (const box of imageWrap.querySelectorAll('.box')) {
    const matches = box.dataset.draftId === selectedId;
    box.hidden = boxView === 'hidden' || (boxView === 'selected' && !matches)
      || (boxView === 'flagged' && !box.dataset.flag);
  }
  imageWrap.classList.toggle('has-selection', Boolean(imageWrap.querySelector('.box[aria-pressed=true]:not([hidden])')));
  let hint = '';
  if (boxView === 'selected' && !selected) hint = 'Choose an item to see its box.';
  if (boxView === 'selected' && selected && !selected.box) hint = selected.crop ? 'From close-up · no original box' : 'Added manually · no box';
  if (boxView === 'flagged' && !imageWrap.querySelector('.box[data-flag]')) hint = 'No flagged boxes left.';
  document.querySelector('#view-hint').textContent = hint;
}

function selectItem(id, scrollToItem = false) {
  selectedId = id;
  // Selecting a quiet row in the filtered view should still locate its box.
  const item = draft.find(entry => entry.draftItemId === id);
  if (boxView === 'flagged' && item?.box && (item.reviewed || item.identificationStatus === 'identified')) {
    setBoxView('selected');
  }
  document.querySelectorAll('[data-draft-id]').forEach(node => {
    const selected = node.dataset.draftId === id;
    if (node.classList.contains('box')) node.setAttribute('aria-pressed', String(selected));
    else node.classList.toggle('selected', selected);
  });
  updateBoxView();
  if (scrollToItem) {
    const row = [...list.querySelectorAll('.draft-item')].find(node => node.dataset.draftId === id);
    for (let parent = row?.parentElement; parent && parent !== list; parent = parent.parentElement) {
      if (parent.tagName === 'DETAILS') parent.open = true;
    }
    row?.scrollIntoView({block: 'nearest'});
  }
}

document.querySelectorAll('input[name="box-view"]').forEach(input => input.addEventListener('change', () => {
  boxView = input.value;
  updateBoxView();
}));

// Crop the existing photo locally so small items can be checked at a glance.
function drawThumbnail(canvas, bounds, imageSource = image) {
  const image = imageSource;
  if (!image.naturalWidth || !image.complete) return;
  const [left, top, right, bottom] = bounds;
  const w = image.naturalWidth, h = image.naturalHeight;
  const side = Math.max((right - left) * w, (bottom - top) * h) * 1.08;
  const x = (left + right) * w / 2 - side / 2;
  const y = (top + bottom) * h / 2 - side / 2;
  canvas.getContext('2d').drawImage(image, x, y, side, side, 0, 0, canvas.width, canvas.height);
}

image.addEventListener('load', () => {
  for (const row of list.querySelectorAll('.draft-item')) {
    const item = draft.find(entry => entry.draftItemId === row.dataset.draftId);
    if (item?.box && !item.crop) drawThumbnail(row.querySelector('canvas'), item.box);
  }
});

// Render the original boxes even for items inside a collapsed list.
function render() {
  imageWrap.querySelectorAll('.box').forEach(box => box.remove());
  list.replaceChildren();
  updateSummary();
  if (!draft.length) list.append(element('li', 'Missed something? Use + Add items.', 'empty'));
  const groups = ['Needs identification', 'Check the name', 'Identified', 'Reviewed · unknown details', 'Confirmed'];
  const current = nextCheck();
  groups.forEach((title, index) => {
    const items = draft.filter(item => priority(item) === index);
    if (!items.length) return;
    const section = element('details', undefined, 'review-group');
    section.open = !current || index < 2 || (index === 2 && priority(current) === 2);
    const heading = element('summary', title, 'group-title');
    heading.append(element('span', items.length));
    const rows = element('ul');
    section.append(heading, rows);
    const group = element('li');
    group.append(section);
    list.append(group);
    for (const batch of batches(items)) {
      if (batch.length === 1) {
        rows.append(renderItem(batch[0]));
        continue;
      }
      const wrapper = element('li', undefined, 'batch');
      const details = element('details');
      const summary = element('summary', batch[0].name + ' × ' + batch.length);
      const size = element('p', undefined, 'package-info');
      showPackage(size, batch[0]);
      summary.append(size);
      const members = element('ul');
      for (const item of batch) members.append(renderItem(item));
      details.append(summary, members);
      wrapper.append(details);
      if (!finished) {
        const review = element('button', batch[0].reviewed ? 'Edit all' : 'Review all', 'secondary');
        review.onclick = () => startReview(batch);
        wrapper.append(review);
      }
      rows.append(wrapper);
    }
  });
  updateBoxView();
}

function renderItem(item) {
  let box;
  if (item.box) {
    const [left, top, right, bottom] = item.box;
    box = element('button', undefined, 'box');
    box.append(element('span', String(item.number), 'box-number'));
    box.type = 'button';
    box.dataset.draftId = item.draftItemId;
    box.setAttribute('aria-label', `Select item ${item.number}: ${item.name}`);
    box.setAttribute('aria-pressed', String(selectedId === item.draftItemId));
    Object.assign(box.style, {left: `${left * 100}%`, top: `${top * 100}%`, width: `${(right-left)*100}%`, height: `${(bottom-top)*100}%`});
    box.addEventListener('click', () => selectItem(item.draftItemId, true));
    imageWrap.append(box);
  }

  return createRow(item, box);
}

// Before review, show where the size came from. After review, show the amount left.
function showPackage(line, item) {
  if (!item.capacitySource) return;
  line.hidden = false;
  if (item.capacitySource === 'not_applicable') {
    line.textContent = 'Loose item';
    return;
  }

  const type = item.containerType === 'other' ? 'package' : item.containerType || 'Packaging unknown';
  let size = 'Size unknown';
  if (item.capacity != null) {
    size = amountLabel(item.capacity, item.unit);
  }
  line.append(element('span', [type, size].filter(Boolean).join(' · ')));
  if (item.reviewed) {
    const left = item.remainingQuantity != null ? amountLabel(item.remainingQuantity, item.unit)
      : item.percent != null ? item.percent + '%' : 'Unknown';
    line.append(element('span', left + ' left', 'size-source'));
  } else {
    if (item.capacity != null) {
      line.append(element('span', sizeSourceLabel(item), 'size-source'));
    }
    if (item.percent != null) {
      const prefix = item.fullnessSource === 'assumed' ? 'Assumed ' : '≈ ';
      line.append(element('span', prefix + item.percent + '% full', 'fill-estimate'));
    } else if (item.remainingQuantity != null) {
      line.append(element('span', amountLabel(item.remainingQuantity, item.unit) + ' left', 'fill-estimate'));
    }
  }
}

function createRow(item, box) {
  const row = document.querySelector('#item-template').content.firstElementChild.cloneNode(true);
  const number = row.querySelector('.item-number');
  const name = row.querySelector('.item-name');
  const detail = row.querySelector('.item-detail');
  const check = row.querySelector('.check');
  const remove = row.querySelector('.remove');

  row.dataset.draftId = item.draftItemId;
  row.classList.toggle('selected', selectedId === item.draftItemId);
  number.querySelector('span').textContent = item.number ?? '+';
  if (item.crop) number.querySelector('canvas').replaceWith(cropImage(item.crop));
  else if (item.box) drawThumbnail(number.querySelector('canvas'), item.box);
  else number.classList.add('manual');
  showPackage(row.querySelector('.package-info'), item);
  row.addEventListener('click', event => {
    if (!event.target.closest('.check, .remove')) selectItem(item.draftItemId);
  });

  const status = item.identificationStatus;
  if (!item.reviewed && priority(item) < 2) {
    row.dataset.flag = status;
    if (box) box.dataset.flag = status;
    detail.textContent = item.uncertaintyReason || '';
  }
  if (!item.box) detail.textContent = item.crop ? 'From close-up' : 'Added manually';
  if (item.nameUnknown) detail.textContent = 'Name unknown · description kept';
  name.querySelector('span').textContent = item.name;
  name.title = finished ? item.name : 'Review details';
  name.setAttribute('aria-label', finished ? item.name : `Review ${item.name}`);
  number.setAttribute('aria-label', `Locate ${item.name}`);
  remove.setAttribute('aria-label', `Remove ${item.name}`);
  remove.hidden = check.hidden = finished;
  const quick = canConfirm(item);
  check.textContent = item.reviewed ? 'Edit' : quick ? 'Confirm' : 'Review';
  if (finished) name.querySelector('svg').remove();
  else {
    name.onclick = () => startReview([item]);
    check.onclick = () => {
      if (!quick) return startReview([item]);
      remember();
      draft = draft.map(entry => entry === item ? acceptEstimate(item) : entry);
      refreshDraft();
    };
    remove.onclick = () => removeItems([item]);
  }
  return row;
}

async function requestScan(file, section = null) {
  const body = new FormData();
  body.append('file', file);
  if (section !== null) body.append('section', JSON.stringify(section));
  const response = await fetch('/api/scans', {method: 'POST', body});
  const result = await response.json();
  if (!response.ok) throw Error(result.error?.message || 'Could not scan the photo.');
  return result;
}

function displayScan() {
  selectedId = nextCheck()?.draftItemId;
  setBoxView(draft.some(item => priority(item) < 2) ? 'flagged' : 'all');
  image.src = originalScan.image.data_url;
  document.querySelector('#scan-info').textContent =
    `${originalScan.model} · ${originalScan.api_seconds}s API time · ${originalScan.usage.input_tokens ?? '—'} input / ${originalScan.usage.output_tokens ?? '—'} output tokens`;
  showWorkspace();
  render();
  list.scrollTop = 0;
}

const preview = document.querySelector('#preview');
const dropzone = document.querySelector('#dropzone');
document.querySelector('#guide-button').addEventListener('click', () => {
  document.querySelector('#guide').showModal();
});

function showFile() {
  const file = photo.files[0];
  if (preview.src) URL.revokeObjectURL(preview.src);
  preview.hidden = true;
  message.textContent = '';
  scanButton.disabled = false;
  scanButton.querySelector('span').textContent = file ? 'Scan photo' : 'Choose photo';
  if (!file) {
    document.querySelector('#filename').textContent = 'Drop a fridge photo here';
    document.querySelector('#file-help').textContent = 'JPEG, PNG or WebP · Up to 10 MB';
    return;
  }
  document.querySelector('#filename').textContent = file.name;
  document.querySelector('#file-help').textContent = 'Choose a different photo';
  if (!['image/jpeg', 'image/png', 'image/webp'].includes(file.type) || file.size > 10 * 1024 * 1024) {
    message.textContent = 'Choose a JPEG, PNG or WebP photo up to 10 MB.';
    scanButton.disabled = true;
    return;
  }
  preview.src = URL.createObjectURL(file);
  preview.hidden = false;
}

// Picking a file is local. Only the explicit scan action sends the photo.
scanButton.addEventListener('click', event => {
  if (!photo.files.length) {
    event.preventDefault();
    photo.click();
  }
});
photo.addEventListener('change', showFile);
dropzone.addEventListener('dragover', event => {
  event.preventDefault();
  dropzone.classList.add('dragging');
});
dropzone.addEventListener('dragleave', () => dropzone.classList.remove('dragging'));
dropzone.addEventListener('drop', event => {
  event.preventDefault();
  dropzone.classList.remove('dragging');
  if (photo.disabled || !event.dataTransfer.files.length) return;
  photo.files = event.dataTransfer.files;
  showFile();
});

newScan.addEventListener('click', () => {
  newScan.hidden = true;
  form.reset();
  showFile();
  workspace.hidden = true;
  upload.hidden = false;
  back.hidden = false;
  photo.focus();
});

function showWorkspace() {
  upload.hidden = true;
  workspace.hidden = false;
  message.textContent = '';
  newScan.hidden = false;
  window.scrollTo(0, 0);
}
back.addEventListener('click', showWorkspace);

form.addEventListener('submit', async event => {
  event.preventDefault();
  if (!photo.files[0] || scanButton.disabled) return;
  if (originalScan && !confirm('Replace the current inventory if this scan succeeds?')) return;
  scanButton.disabled = photo.disabled = back.disabled = true;
  message.textContent = '';
  scanButton.querySelector('span').textContent = 'Scanning photo…';
  form.setAttribute('aria-busy', 'true');
  try {
    // Anchor this new review to the database state at scan start.
    const snapshot = await fetch('/api/inventory');
    if (!snapshot.ok) throw Error('Could not check saved inventory. Please try again.');
    const scanRevision = (await snapshot.json()).revision;
    originalScan = await requestScan(photo.files[0]);
    inventoryRevision = scanRevision;
    draft = createDraft(originalScan);
    finished = false;
    sections.close();
    sections.reset();
    newItem.value = '';
    showAddForm(false);
    lastChange = null;
    displayScan();
    sections.suggest();
    saveSetup();
  } catch (error) {
    message.textContent = error.message || 'Could not reach the server. Please try again.';
  } finally {
    scanButton.disabled = photo.disabled = back.disabled = false;
    scanButton.querySelector('span').textContent = 'Scan photo';
    form.removeAttribute('aria-busy');
  }
});

addForm.addEventListener('submit', event => {
  event.preventDefault();
  if (finished) return;
  let additions;
  try {
    additions = parseAdditions(newItem.value);
  } catch (error) {
    newItem.setCustomValidity(error.message);
    newItem.reportValidity();
    return;
  }
  remember();
  for (const {name, loose} of additions) {
    draft.push(prefill({draftItemId: `draft-${nextDraftId++}`, name, box: null, identificationStatus: 'manual',
      capacitySource: loose ? 'not_applicable' : null, unit: loose ? 'item' : null, reviewed: false}));
  }
  showAddForm(false);
  newItem.value = '';
  refreshDraft();
  selectItem(draft.at(-1).draftItemId, true);
});
newItem.oninput = () => newItem.setCustomValidity('');

// Map saved records back to the original photo boxes when IDs match.
function useSavedInventory(items, revision) {
  const previous = new Map(draft.map(item => [item.draftItemId, item]));
  draft = items.map(row => {
    const old = previous.get(row.id) || {};
    return {...old, draftItemId: row.id, name: row.name, nameUnknown: row.name_unknown,
      containerType: row.container_type, capacity: row.capacity, unit: row.unit,
      remainingQuantity: row.remaining_quantity, percent: row.percent,
      capacitySource: row.container_type == null && row.capacity == null && row.unit === 'item'
        ? 'not_applicable' : row.capacity == null ? 'unknown' : 'user',
      reviewed: true, identificationStatus: old.identificationStatus || 'manual',
      box: old.box || null};
  });
  nextDraftId = Math.max(nextDraftId, ...draft.map(item => {
    const match = /^draft-(\d+)$/.exec(item.draftItemId);
    return match ? Number(match[1]) + 1 : 1;
  }));
  inventoryRevision = revision;
  finished = true;
  lastChange = null;
  selectedId = null;
  setBoxView('all');
  render();
  saveSetup();
}

byId('reload-inventory').onclick = async () => {
  if (!confirm('Replace this browser draft with the saved inventory? Unsaved draft edits will be lost.')) return;
  try {
    const response = await fetch('/api/inventory');
    if (!response.ok) throw Error();
    const data = await response.json();
    if (!data.items.length) throw Error();
    useSavedInventory(data.items, data.revision);
    byId('reload-inventory').hidden = true;
    byId('database-status').textContent = 'Showing the latest saved inventory.';
  } catch {
    byId('database-status').textContent = 'Could not reload saved inventory. Your draft is unchanged.';
  }
};

// Refresh only completed drafts automatically. Never discard in-progress edits.
async function checkSavedInventory() {
  try {
    const response = await fetch('/api/inventory');
    if (!response.ok) return;
    const data = await response.json();
    chatLink.hidden = !data.items.length || Boolean(originalScan && !finished);
    if (finished && originalScan && data.items.length && data.revision !== inventoryRevision) {
      useSavedInventory(data.items, data.revision);
      byId('database-status').textContent = 'Updated from the saved inventory.';
    } else if (finished && !data.items.length) {
      byId('database-status').textContent = 'Choose Edit inventory, then Finish setup to enable chat.';
      inventoryRevision = data.revision;
    } else if (!finished && originalScan && !inventoryRevision) {
      byId('reload-inventory').hidden = !data.items.length;
      byId('database-status').textContent = 'This older draft needs a fresh inventory before saving.';
    } else if (!originalScan) {
      inventoryRevision = data.revision;
    }
  } catch {
    // Local review can continue. Saving requires a current revision.
  }
}

restoreSetup();

// Returning to a finished review should reflect changes made from another tab.
document.addEventListener('visibilitychange', () => {
  if (!document.hidden && finished && originalScan) checkSavedInventory();
});
window.addEventListener('pageshow', event => {
  if (event.persisted && finished && originalScan) checkSavedInventory();
});
