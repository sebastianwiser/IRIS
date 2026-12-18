// The list can combine matching products, but each physical item keeps its own ID.
// Unidentified objects are never assumed to be duplicates.
function batches(items) {
  const groups = new Map();
  for (const item of items) {
    const key = item.identificationStatus === 'unidentified' && !item.reviewed ? item.draftItemId :
      JSON.stringify([item.name.trim().toLowerCase(), item.reviewed ? null : item.identificationStatus,
        item.containerType, item.capacity, item.unit, item.reviewed ? null : item.capacitySource,
        item.reviewed, item.remainingQuantity, item.percent, item.sizeDefaulted, item.fullnessSource]);
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(item);
  }
  return [...groups.values()];
}

// Older saved drafts and manual additions can lack a proposal. Leave any
// human decisions alone, including a deliberate "Not sure".
function prefill(item) {
  if (item.reviewed || item.capacitySource === 'not_applicable') return item;
  const result = {...item};
  if (item.capacity == null) {
    const eggs = /^(chicken )?eggs$/i.test(item.name);
    const drink = /\b(milk|juice|water)$/i.test(item.name);
    result.containerType ??= eggs || drink ? 'carton' : 'container';
    const sizes = {bottle: [500, 'mL'], carton: [1, 'L'], jar: [350, 'g'],
      can: [355, 'mL'], tray: [500, 'g'], pouch: [100, 'g']};
    [result.capacity, result.unit] = eggs ? [12, 'item'] : drink ? [1, 'L'] : sizes[result.containerType] || [250, 'g'];
    result.capacitySource = 'estimated';
    result.sizeDefaulted = true;
  }
  result.containerType ??= 'container';
  if (item.percent == null && item.remainingQuantity == null) {
    result.percent = 50;
    result.fullnessSource = 'assumed';
  }
  return result;
}

function sizeSourceLabel(item) {
  if (item.sizeDefaulted) return 'Default size';
  return {label: 'From label', estimated: 'Estimated', user: 'Entered'}[item.capacitySource];
}

// A close-up may improve the name while hiding the size or fill level.
function keepBetterEstimates(item, original) {
  if (item.capacitySource === 'not_applicable' || original.capacitySource === 'not_applicable') return;
  if (item.containerType === 'container' && original.containerType) item.containerType = original.containerType;
  const trustedSize = original.reviewed || original.capacitySource === 'label';
  if (original.capacity != null && (item.sizeDefaulted || (trustedSize && item.capacitySource !== 'label'))) {
    item.capacity = original.capacity;
    item.unit = original.unit;
    item.capacitySource = original.capacitySource;
    item.sizeDefaulted = original.sizeDefaulted;
  }
  const sameSize = item.unit === original.unit && item.capacity === original.capacity;
  if (sameSize && original.remainingQuantity != null) {
    item.remainingQuantity = original.remainingQuantity;
    item.percent = null;
    item.fullnessSource = original.fullnessSource;
  } else if (item.fullnessSource === 'assumed' && original.percent != null) {
    item.percent = original.percent;
    item.fullnessSource = original.fullnessSource;
  }
}

function parseAdditions(text) {
  const additions = [];
  for (const part of text.split(/[,\n]/)) {
    const entry = part.trim();
    if (!entry) continue;
    const match = entry.match(/^(\d+)\s+(.*)$/);
    const count = match ? Number(match[1]) : 1;
    if (count < 1 || count + additions.length > 99) throw Error('Add 1 to 99 items at a time.');
    for (let i = 0; i < count; i++) {
      additions.push({name: match ? match[2] : entry, loose: Boolean(match)});
    }
  }
  if (!additions.length) throw Error('Enter at least one item.');
  return additions;
}

function remaining(capacity, percent, unit) {
  if (capacity == null || percent == null) return null;
  const amount = capacity * percent / 100;
  return unit === 'item' ? Math.round(amount) : Number(amount.toPrecision(10));
}

// Never let an absent estimate count as a reviewed amount. Zero is valid.
function canConfirm(item) {
  return !item.reviewed && item.identificationStatus === 'identified' &&
    (item.capacitySource === 'not_applicable' ||
      Boolean(item.containerType && item.capacity && item.unit && item.percent != null));
}

function acceptEstimate(item) {
  const left = item.capacitySource === 'not_applicable' ? 1 : remaining(item.capacity, item.percent, item.unit);
  return {...item, reviewed: true, remainingQuantity: left, percent: null};
}

function amountLabel(amount, unit) {
  const label = unit === 'fl_oz' ? 'fl oz' : unit === 'item' && amount !== 1 ? 'items' : unit;
  return amount + ' ' + label;
}

function hasUnknown(item) {
  return item.nameUnknown || item.capacitySource !== 'not_applicable' &&
    (!item.containerType || item.capacity == null || item.remainingQuantity == null);
}

if (typeof module !== 'undefined') module.exports = {batches, prefill, keepBetterEstimates, parseAdditions, remaining, hasUnknown, canConfirm, acceptEstimate};
