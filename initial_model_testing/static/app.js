const form = document.querySelector('#scan-form');
const select = document.querySelector('#photo');
const button = document.querySelector('#run');
const message = document.querySelector('#message');
const results = document.querySelector('#results');
const reopen = document.querySelector('#reopen');
const names = ['OpenAI', 'Anthropic', 'Google'];
let timer;
let activeRun;
let reviews = {};
let saveQueues = {};

function reviewFor(name) {
  return reviews[name] ??= {detections: {}, missed: [], elapsed_seconds: 0, started: null, finished: false, drawing: false};
}
function elapsed(review) {
  return review.elapsed_seconds + (review.started === null ? 0 : (Date.now() - review.started) / 1000);
}
function formatTime(seconds) {
  const s = Math.floor(seconds);
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
}
async function saveReview(name) {
  const review = reviewFor(name);
  const run = activeRun;
  const body = JSON.stringify({detections: review.detections, missed: review.missed, elapsed_seconds: elapsed(review), finished: review.finished});
  const previous = saveQueues[name] || Promise.resolve();
  const task = previous.catch(() => {}).then(async () => {
    const response = await fetch(`/api/scans/${run}/reviews/${encodeURIComponent(name)}`, {
      method: 'PUT', headers: {'Content-Type': 'application/json'}, body
    });
    if (!response.ok) throw new Error('Could not save review.');
  });
  saveQueues[name] = task;
  return task;
}
function saveOrReport(name) {
  saveReview(name).catch(() => { message.textContent = `Could not save the ${name} review. Check the server.`; });
}
function rating(label, options, current, onChange) {
  const row = el('label', undefined, 'rating');
  row.append(el('span', label));
  const field = el('select');
  options.forEach(([value, text]) => { const option = el('option', text); option.value = value; field.append(option); });
  field.value = current || '';
  field.addEventListener('change', () => onChange(field.value));
  row.append(field);
  return row;
}

function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}
function validBox(box) {
  return Array.isArray(box) && box.length === 4 && box.every(v => typeof v === 'number' && Number.isFinite(v)) &&
    box[0] >= 0 && box[1] >= 0 && box[2] <= 1 && box[3] <= 1 && box[0] < box[2] && box[1] < box[3];
}
function render(data) {
  results.replaceChildren();
  for (const name of names) {
    const result = data.providers[name];
    const card = el('article', undefined, 'card');
    const header = el('header');
    header.append(el('h2', name), el('p', result.model, 'muted'));
    if (result.status === 'running') header.append(el('p', 'Scanning…', 'muted'));
    else header.append(el('p', `${result.status} · ${result.response_seconds} s`));
    card.append(header);
    const wrap = el('div', undefined, 'photo-wrap');
    const image = el('img');
    image.src = `/api/photos/${encodeURIComponent(data.photo)}`;
    image.alt = `Selected fridge photo for ${name}`;
    wrap.append(image);
    const items = Array.isArray(result.parsed_response?.items) ? result.parsed_response.items : [];
    items.forEach((item, i) => {
      if (!item || !validBox(item.box)) return;
      const [left, top, right, bottom] = item.box;
      const box = el('div', undefined, 'box');
      Object.assign(box.style, {left: `${left*100}%`, top: `${top*100}%`, width: `${(right-left)*100}%`, height: `${(bottom-top)*100}%`});
      box.append(el('span', String(i+1)));
      wrap.append(box);
    });
    const review = reviewFor(name);
    review.missed.forEach((item, i) => {
      if (!validBox(item.box)) return;
      const [left, top, right, bottom] = item.box;
      const box = el('div', undefined, 'box missed-box');
      Object.assign(box.style, {left: `${left*100}%`, top: `${top*100}%`, width: `${(right-left)*100}%`, height: `${(bottom-top)*100}%`});
      box.append(el('span', `M${i+1}`)); wrap.append(box);
    });
    if (review.drawing) wrap.classList.add('drawing');
    wrap.addEventListener('pointerdown', event => {
      if (!review.drawing || event.button !== 0) return;
      event.preventDefault();
      const rect = wrap.getBoundingClientRect();
      const point = e => [Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width)), Math.max(0, Math.min(1, (e.clientY - rect.top) / rect.height))];
      const start = point(event);
      wrap.setPointerCapture(event.pointerId);
      wrap.onpointerup = endEvent => {
        const end = point(endEvent);
        const box = [Math.min(start[0], end[0]), Math.min(start[1], end[1]), Math.max(start[0], end[0]), Math.max(start[1], end[1])];
        if (!validBox(box) || box[2] - box[0] < .005 || box[3] - box[1] < .005) return;
        const description = window.prompt('Describe the missed item:');
        if (!description?.trim()) return;
        review.missed.push({description: description.trim(), box}); review.drawing = false;
        saveOrReport(name); render(data);
      };
    });
    card.append(wrap);
    const details = el('div', undefined, 'details');
    if (result.usage) details.append(el('p', `Tokens: input ${result.usage.input ?? 'not reported'} · output ${result.usage.output ?? 'not reported'}${result.usage.thinking != null ? ` · thinking ${result.usage.thinking}` : ''}`, 'muted'));
    if (result.error) details.append(el('p', result.error, 'error'));
    if (result.save_error) details.append(el('p', result.save_error, 'error'));
    if (result.validation_errors?.length) details.append(el('p', result.validation_errors.join('\n'), 'error'));
    if (items.length && data.complete) {
      const list = el('ol');
      items.forEach((item, i) => {
        const li = el('li');
        li.append(el('strong', item && typeof item === 'object' ? `${item.name ?? 'Unnamed item'}${item.identified === false ? ' (unidentified)' : ''} · amount: ${item.amount ?? 'missing'}` : 'Invalid item'));
        const values = review.detections[i] ??= {};
        const update = (field, value) => { values[field] = value; saveOrReport(name); };
        li.append(rating('Identity', [['','Not reviewed'],['correct','Correct'],['wrong','Wrong'],['appropriately_unidentified','Appropriately unidentified'],['should_identify','Should be identifiable'],['invented','Invented'],['duplicate','Duplicate']], values.identity, value => update('identity', value)));
        li.append(rating('Box', [['','Not reviewed'],['usable','Usable'],['needs_correction','Needs correction']], values.box, value => update('box', value)));
        li.append(rating('Amount', [['','Not reviewed'],['correct','Correct'],['wrong','Wrong'],['unknown','Unknown']], values.amount, value => update('amount', value)));
        const correction = el('input'); correction.type = 'text'; correction.placeholder = 'Correction or note (optional)'; correction.value = values.note || '';
        correction.addEventListener('change', () => update('note', correction.value));
        li.append(correction);
        list.append(li);
      });
      details.append(list);
    } else if (result.status === 'success') details.append(el('p', 'No items detected.', 'muted'));
    if (result.status !== 'running' && data.complete) {
      const controls = el('div', undefined, 'review-controls');
      const clock = el('strong', `Review time ${formatTime(elapsed(review))}`);
      clock.dataset.reviewClock = name;
      const start = el('button', review.started === null ? (review.elapsed_seconds ? 'Resume review' : 'Start review') : 'Pause review');
      start.type = 'button';
      start.addEventListener('click', () => {
        if (review.started === null) { review.started = Date.now(); review.finished = false; }
        else { review.elapsed_seconds = elapsed(review); review.started = null; }
        saveOrReport(name); render(data);
      });
      const finish = el('button', 'Finish review'); finish.type = 'button';
      finish.addEventListener('click', () => { review.elapsed_seconds = elapsed(review); review.started = null; review.finished = true; saveOrReport(name); render(data); });
      const add = el('button', review.drawing ? 'Cancel drawing' : 'Add missed item'); add.type = 'button';
      add.addEventListener('click', () => { review.drawing = !review.drawing; render(data); });
      controls.append(clock, start, finish, add);
      if (review.finished) controls.append(el('span', 'Review finished', 'muted'));
      if (review.drawing) controls.append(el('p', 'Drag across the photo to box a missed item.', 'muted'));
      details.append(controls);
      if (review.missed.length) {
        const missedList = el('ul');
        review.missed.forEach((item, i) => {
          const li = el('li', `M${i+1}: ${item.description} `);
          const remove = el('button', 'Remove'); remove.type = 'button';
          remove.addEventListener('click', () => { review.missed.splice(i, 1); saveOrReport(name); render(data); });
          li.append(remove); missedList.append(li);
        });
        details.append(missedList);
      }
    }
    card.append(details);
    results.append(card);
  }
}
async function poll(id) {
  try {
    const response = await fetch(`/api/scans/${id}`);
    if (!response.ok) throw new Error('Could not load scan status.');
    const data = await response.json();
    select.value = data.photo;
    render(data);
    if (data.complete) {
      button.disabled = false;
      const saveFailed = Object.values(data.providers).some(result => result.save_error);
      message.textContent = saveFailed ? 'Scan complete, but at least one result could not be saved. See details below.' : `Scan complete. Results saved under initial_model_testing/results/${id}/.`;
    } else timer = setTimeout(() => poll(id), 1500);
  } catch (error) { button.disabled = false; message.textContent = error.message; }
}
reopen.addEventListener('click', async () => {
  clearTimeout(timer); button.disabled = true; reopen.disabled = true;
  try {
    const latest = await fetch('/api/latest-scan');
    if (!latest.ok) throw new Error('No completed saved scan was found.');
    const {run_id} = await latest.json();
    const saved = await fetch(`/api/scans/${run_id}/reviews`);
    if (!saved.ok) throw new Error('Could not load saved reviews.');
    const records = await saved.json();
    reviews = {};
    for (const [name, record] of Object.entries(records)) {
      reviews[name] = {detections: record.detections || {}, missed: record.missed || [], elapsed_seconds: record.elapsed_seconds || 0, started: null, finished: record.finished || false, drawing: false};
    }
    activeRun = run_id;
    message.textContent = 'Opening saved scan…';
    await poll(run_id);
  } catch (error) { button.disabled = false; message.textContent = error.message; }
  finally { reopen.disabled = false; }
});
form.addEventListener('submit', async event => {
  event.preventDefault(); clearTimeout(timer); button.disabled = true; results.replaceChildren();
  reviews = {};
  message.textContent = 'Starting scan…';
  try {
    const response = await fetch('/api/scans', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({photo:select.value})});
    if (!response.ok) throw new Error('Could not start scan. Check the server output.');
    const data = await response.json();
    activeRun = data.run_id;
    message.textContent = 'Scanning all three models…'; poll(data.run_id);
  } catch (error) { button.disabled = false; message.textContent = error.message; }
});
async function loadPhotos() {
  try {
    const response = await fetch('/api/photos');
    if (!response.ok) throw new Error('Could not load photos.');
    const photos = await response.json();
    select.replaceChildren();
    if (!photos.length) { select.append(el('option', 'No photos found')); return; }
    photos.forEach(photo => { const option = el('option', photo); option.value = photo; select.append(option); });
    button.disabled = false;
  } catch (error) { message.textContent = error.message; }
}
loadPhotos();
setInterval(() => document.querySelectorAll('[data-review-clock]').forEach(node => {
  node.textContent = `Review time ${formatTime(elapsed(reviewFor(node.dataset.reviewClock)))}`;
}), 1000);
