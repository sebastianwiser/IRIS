// A close-up has its own coordinates. Only the user can link it to an
// original box, so nothing changes until they approve the matches.
const closeup = byId('closeup');
const closeFile = byId('close-file');
const closeScan = byId('close-scan');
const applyRetake = byId('apply-retake');
const retakeMessage = byId('retake-message');
const previewClose = byId('close-preview');
let targets = [];
let context = [];
let matches = [];

function openRetake(group, number) {
  targets = group.items;
  context = sectionContext(group);
  matches = [];
  // Numbers in the match menu correspond to these original crops.
  const originals = byId('original-items');
  originals.replaceChildren();
  for (const item of targets) {
    const thumb = element('div', undefined, 'item-number');
    thumb.title = item.name;
    const canvas = element('canvas');
    canvas.width = canvas.height = 144;
    drawThumbnail(canvas, item.box);
    thumb.append(canvas, element('span', item.number));
    originals.append(thumb);
  }
  byId('matches').replaceChildren();
  byId('closeup-title').textContent = 'Rescan section ' + number;
  byId('retake-help').textContent = 'Fill the frame with this section. Try to show labels and items hidden behind others.';
  retakeMessage.textContent = '';
  closeFile.value = '';
  document.querySelector('.choose-close span').textContent = 'Choose a close-up photo';
  previewClose.hidden = true;
  closeScan.disabled = true;
  byId('retake-upload').hidden = false;
  applyRetake.hidden = true;
  closeup.showModal();
  closeup.scrollTop = 0;
}

byId('cancel-retake').onclick = () => closeup.close();
closeup.oncancel = event => { if (closeFile.disabled) event.preventDefault(); };
closeup.onclose = () => {
  URL.revokeObjectURL(previewClose.src);
  previewClose.removeAttribute('src');
  byId('matches').replaceChildren();
  matches = [];
};
closeFile.onchange = () => {
  const file = closeFile.files[0];
  URL.revokeObjectURL(previewClose.src);
  previewClose.hidden = closeScan.disabled = true;
  document.querySelector('.choose-close span').textContent = 'Choose a close-up photo';
  retakeMessage.textContent = '';
  if (!file) return;
  if (!['image/jpeg', 'image/png', 'image/webp'].includes(file.type) || file.size > 10 * 1024 * 1024) {
    retakeMessage.textContent = 'Choose a JPEG, PNG or WebP photo up to 10 MB.';
    return;
  }
  previewClose.src = URL.createObjectURL(file);
  document.querySelector('.choose-close span').textContent = 'Change photo';
  previewClose.hidden = closeScan.disabled = false;
};

closeScan.onclick = async () => {
  if (closeScan.disabled) return;
  closeScan.disabled = closeFile.disabled = byId('cancel-retake').disabled = true;
  closeScan.textContent = 'Scanning close-up…';
  retakeMessage.textContent = '';
  try {
    const result = await requestScan(closeFile.files[0], context);
    const photo = cropImage(result.image.data_url);
    await photo.decode();
    if (!result.detections.length) {
      retakeMessage.textContent = 'No items found. Your original items are unchanged.';
      return;
    }
    byId('retake-upload').hidden = true;
    byId('retake-help').textContent = 'Check the suggested matches. Choose Add as new for missed items. Skipped items stay unchanged.';
    retakeMessage.textContent =
      `${result.api_seconds}s · ${result.usage.input_tokens ?? '—'} input / ${result.usage.output_tokens ?? '—'} output tokens`;
    for (const detection of result.detections) {
      const row = element('label', undefined, 'match');
      const canvas = element('canvas');
      canvas.width = canvas.height = 320;
      drawThumbnail(canvas, detection.box, photo);
      const choice = element('select');
      choice.add(new Option('Skip', ''));
      choice.add(new Option('Add as new', 'new'));
      choice.setAttribute('aria-label', 'Match ' + detection.name);
      for (const item of targets) {
        const label = `#${item.number} · ${item.name}` + (item.reviewed ? ' (reviewed)' : '');
        choice.add(new Option(label, item.draftItemId));
      }
      // Leave confirmed entries and weaker identifications for manual comparison.
      const suggested = targets.find(item => item.number === detection.match_number);
      if (suggested && !suggested.reviewed && detection.identification_status !== 'unidentified' &&
          (suggested.identificationStatus !== 'identified' || detection.identification_status === 'identified')) {
        choice.value = suggested.draftItemId;
      }
      const caption = element('div');
      caption.append(element('strong', detection.name));
      const details = element('p', undefined, 'package-info');
      showPackage(details, packageDetails(detection));
      caption.append(details, element('small', detection.identification_status));
      row.append(canvas, caption, choice);
      byId('matches').append(row);
      matches.push({detection, choice, canvas});
      choice.onchange = updateMatches;
    }
    applyRetake.hidden = false;
    updateMatches();
    closeup.scrollTop = 0;
  } catch (error) {
    retakeMessage.textContent = error.message || 'Scan failed. Your items are unchanged.';
  } finally {
    closeScan.textContent = 'Scan close-up';
    closeScan.disabled = closeFile.disabled = byId('cancel-retake').disabled = false;
  }
};

function updateMatches() {
  const count = matches.filter(match => match.choice.value).length;
  applyRetake.disabled = !count;
  applyRetake.textContent = count ? 'Apply selected (' + count + ')' : 'Apply selected';
}

applyRetake.onclick = () => {
  const selected = matches.filter(m => m.choice.value);
  const ids = selected.map(m => m.choice.value).filter(id => id !== 'new');
  if (new Set(ids).size !== ids.length) {
    retakeMessage.textContent = 'Choose a different original item for each match.';
    return;
  }
  remember();
  const changed = [];
  for (const {detection, choice, canvas} of selected) {
    const [item] = createDraft({detections: [detection]});
    const original = targets.find(t => t.draftItemId === choice.value);
    item.crop = canvas.toDataURL('image/jpeg', .9);
    item.closeupDetectionId = detection.detection_id;
    item.box = original?.box ?? null;
    item.number = original?.number;
    if (original) {
      item.draftItemId = original.draftItemId;
      item.sourceDetectionId = original.sourceDetectionId;
      keepBetterEstimates(item, original);
      draft[draft.indexOf(original)] = item;
    } else draft.push(item);
    changed.push(item);
  }
  closeup.close();
  sections.close();
  refreshDraft();
  startReview(null, changed);
};
