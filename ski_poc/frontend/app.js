// All inventory changes are saved by the server. Chat memory stays in this tab.
const $ = selector => document.querySelector(selector);
const escapeHTML = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const history = [];
let pendingProposal = null;

async function api(url, options = {}) {
  const response = await fetch(url, options);
  const data = await response.json();
  if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Please check the required fields.');
  return data;
}
const jsonOptions = body => ({method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)});

function finderFields() {
  return `<div class="fields finder-fields"><label class="field">Full name<input name="full_name" required maxlength="150"></label><label class="field">Phone number<input name="phone" required maxlength="80"></label><label class="field">Email<input name="email" type="email" required maxlength="254"></label><label class="field">Lift ticket number<input name="lift_ticket" required maxlength="100"></label></div>`;
}
function readFinder(container) {
  return Object.fromEntries(['full_name','phone','email','lift_ticket'].map(name => [name, container.querySelector(`[name="${name}"]`).value.trim()]));
}
const TYPE_LABELS = {ski:'Skis', snowboard:'Snowboard', poles:'Poles'};
const STATUS_LABELS = {lost:'lost', found:'picked up'};
function typeSelect(selected) {
  return `<select name="item_type" required>${Object.entries(TYPE_LABELS).map(([value, label]) => `<option value="${value}"${value === selected ? ' selected' : ''}>${label}</option>`).join('')}</select>`;
}
let records = [];
let statusFilter = '';
async function refreshInventory() {
  $('#refresh').disabled = true;
  try {
    records = (await api('/api/inventory')).items;
    renderInventory();
  } catch (error) { $('#inventory').textContent = error.message; }
  finally { $('#refresh').disabled = false; }
}

function renderInventory() {
  const query = $('#search').value.toLowerCase().trim();
  const type = $('#type').value;
  const matches = records.filter(item => (!type || item.item_type === type) &&
    [item.name, item.description].some(value => value.toLowerCase().includes(query)));
  $('#count').textContent = matches.length;
  for (const status of ['lost','found']) {
    $('#' + status).textContent = matches.filter(item => item.status === status).length;
  }
  const items = matches.filter(item => !statusFilter || item.status === statusFilter);
  const empty = records.length ? '<p class="empty">No matches. Change your filters or search.</p>' :
    '<div class="empty"><img src="/static/gear.svg" width="220" height="136" alt=""><h2>No gear logged yet</h2><p>Start with a photo of skis, snowboards or poles.</p><button class="secondary" id="first-scan">Log your first item</button></div>';
  $('#inventory').innerHTML = items.length ? items.map(item => `<article class="ski-row"><div class="ski-info"><strong>${escapeHTML(item.name)}</strong> <span class="muted">· ${escapeHTML(TYPE_LABELS[item.item_type] || item.item_type)}</span><p>${escapeHTML(item.description)}</p><p class="muted">Logged ${when(item.created_at)}${item.released_at ? ` · Picked up ${when(item.released_at)}` : ''}</p>${item.status === 'found' ? `<details><summary>Pickup details</summary><p>${escapeHTML(item.finder_name)}<br>${escapeHTML(item.finder_phone)}<br>${escapeHTML(item.finder_email)}<br>Ticket: ${escapeHTML(item.lift_ticket)}</p></details>` : ''}<details class="history" data-id="${escapeHTML(item.id)}"><summary>History</summary><p class="muted">Loading…</p></details></div><div class="row-actions"><span class="badge ${escapeHTML(item.status)}">${escapeHTML(STATUS_LABELS[item.status] || item.status)}</span><button class="secondary" data-gear="${escapeHTML(item.id)}">${item.status === 'lost' ? 'Record pickup' : 'Edit record'}</button></div></article>`).join('') : empty;
}

$('#search').oninput = renderInventory;
$('#type').onchange = renderInventory;
document.querySelectorAll('[data-status]').forEach(button => button.onclick = () => {
  statusFilter = button.dataset.status;
  document.querySelectorAll('[data-status]').forEach(tab => tab.setAttribute('aria-pressed', tab === button));
  renderInventory();
});
$('#open-scan').onclick = () => $('#scan-dialog').showModal();
$('#close-scan').onclick = () => $('#scan-dialog').close();
$('#open-chat').onclick = () => $('#assistant').classList.add('open');
$('#close-chat').onclick = () => $('#assistant').classList.remove('open');
$('#inventory').onclick = event => {
  if (event.target.id === 'first-scan') $('#open-scan').click();
  const item = records.find(row => row.id === event.target.dataset.gear);
  if (!item) return;
  $('#open-chat').click();
  const input = $('#chat-input');
  const target = JSON.stringify(item.name) + ' (ID ' + item.id + ')';
  input.value = item.status === 'lost' ? 'Record pickup for ' + target : 'Update ' + target + ' — ';
  input.focus();
};

const when = value => value ? escapeHTML(new Date(value).toLocaleString()) : 'before timestamps were recorded';
const EVENT_LABELS = {created:'Logged', released:'Picked up', returned_to_lost:'Returned to lost', pickup_corrected:'Pickup details corrected', updated:'Details updated'};
// History is loaded only when opened. It is the permanent custody record.
$('#inventory').addEventListener('toggle', async event => {
  const details = event.target;
  if (!details.classList?.contains('history') || !details.open || details.dataset.loaded) return;
  try {
    const {events} = await api(`/api/skis/${encodeURIComponent(details.dataset.id)}/history`);
    details.dataset.loaded = 'true';
    details.querySelector('p').innerHTML = events.length ? events.map(e => {
      const pickup = e.details.pickup;
      return `${when(e.at)} · ${escapeHTML(EVENT_LABELS[e.event] || e.event)}${pickup ? ` by ${escapeHTML(pickup.full_name)} (ticket ${escapeHTML(pickup.lift_ticket)})` : ''}`;
    }).join('<br>') : 'No history recorded for this item.';
  } catch (error) { details.querySelector('p').textContent = error.message; }
}, true);
$('#refresh').addEventListener('click', refreshInventory);
$('#photo').addEventListener('change', event => {
  const file = event.target.files[0];
  const preview = $('#preview');
  if (preview.src) URL.revokeObjectURL(preview.src);
  preview.hidden = !file;
  if (file) preview.src = URL.createObjectURL(file);
  $('#scan-results').replaceChildren();
  $('#file-name').textContent = file ? file.name : 'Choose a photo';
  $('#scan').disabled = !file;
  $('#scan-status').textContent = '';
});
$('#scan').addEventListener('click', async () => {
  const file = $('#photo').files[0];
  if (!file) return;
  const button = $('#scan');
  button.disabled = $('#photo').disabled = true;
  $('#scan-status').textContent = 'Analyzing photo… this may take a moment.';
  $('#scan-results').innerHTML = '';
  try {
    const data = new FormData(); data.append('file', file);
    const result = await api('/api/scan', {method:'POST', body:data});
    if (!result.items.length) { $('#scan-status').textContent = 'No skis, snowboards or poles found. Try another photo or ask the assistant to add one.'; return; }
    $('#scan-status').textContent = `Review ${result.items.length} suggested record${result.items.length === 1 ? '' : 's'}. Each is logged as lost.`;
    $('#scan-results').innerHTML = `<form id="review-form">${result.items.map((item, i) => `<div class="detection"><div class="card-heading"><h3>Suggested item ${i+1}</h3><button class="icon-button remove-detection" type="button" title="Remove suggestion" aria-label="Remove suggestion">×</button></div><div class="fields"><label class="field full">Type${typeSelect(item.item_type)}</label><label class="field full">Name<input name="name" value="${escapeHTML(item.name)}" required maxlength="150"></label><label class="field full">Description<textarea name="description" rows="2" required maxlength="1000">${escapeHTML(item.description)}</textarea></label></div></div>`).join('')}<div class="review-actions"><button type="submit" class="primary">Log reviewed gear as lost</button></div></form>`;
    $('#review-form').addEventListener('click', e => { if (e.target.classList.contains('remove-detection')) e.target.closest('.detection').remove(); });
    $('#review-form').addEventListener('submit', saveReview);
  } catch (error) { $('#scan-status').textContent = error.message; }
  finally { $('#photo').disabled = false; button.disabled = !$('#photo').files.length; }
});
async function saveReview(event) {
  event.preventDefault();
  const button = event.submitter; const cards = [...document.querySelectorAll('.detection')];
  if (!cards.length) { $('#scan-status').textContent = 'Keep at least one item to save.'; return; }
  const items = cards.map(card => ({item_type:card.querySelector('[name=item_type]').value, name:card.querySelector('[name=name]').value.trim(), description:card.querySelector('[name=description]').value.trim()}));
  button.disabled = $('#photo').disabled = $('#scan').disabled = true;
  try { await api('/api/inventory', jsonOptions({items})); $('#scan-results').innerHTML = ''; $('#scan-dialog').close();
    $('#photo').value = '';
    $('#photo').dispatchEvent(new Event('change'));
    $('#search').value = $('#type').value = '';
    document.querySelector('[data-status="lost"]').click();
    await refreshInventory(); }
  catch (error) {
    $('#scan-status').textContent = error.message;
    $('#scan-status').scrollIntoView({block:'nearest'});
    button.disabled = false;
  } finally {
    $('#photo').disabled = false;
    $('#scan').disabled = !$('#photo').files.length;
  }
}
function bubble(role, content) {
  $('.welcome')?.remove();
  const node = document.createElement('div'); node.className = `bubble ${role}`; if (role === 'assistant') formatAnswer(node, content); else node.textContent = content; $('#messages').append(node); scrollChat();
}
function scrollChat() { $('#messages').scrollTop = $('#messages').scrollHeight; }
// IRIS activity events: action is the tool name, output is the tool result as text.
const parseOutput = output => { try { return JSON.parse(output); } catch { return output; } };
function showActivity(events) {
  const calls = events.filter(e => e.status === 'returned' || e.status === 'failed');
  if (!calls.length) return;
  const details = document.createElement('details'); details.className = 'activity';
  const failed = calls.filter(e => e.status === 'failed').length;
  const summary = document.createElement('summary'); summary.textContent = `View activity · ${calls.length} tool call${calls.length === 1 ? '' : 's'}${failed ? ` · ${failed} failed` : ''}`; details.append(summary);
  for (const event of calls) {
    const output = parseOutput(event.output);
    const item = document.createElement('div');
    const title = document.createElement('p'); title.textContent = `${event.action.replaceAll('_', ' ')} · ${event.status}${event.detail ? ` · ${event.detail}` : ''}`; item.append(title);
    const pre = document.createElement('pre'); pre.textContent = typeof output === 'string' ? output : JSON.stringify(output, null, 2); item.append(pre); details.append(item);
    if (output && output.proposal_id && output.status === 'awaiting_confirmation') {
      const button = document.createElement('button'); button.className = 'secondary proposal-button'; button.textContent = 'Review proposed change'; button.type = 'button';
      button.addEventListener('click', () => openProposal(output, button));
      $('#messages').append(button);
    }
  }
  $('#messages').append(details); scrollChat();
}
let activeButton;
function openProposal(proposal, button) {
  pendingProposal = proposal; activeButton = button;
  const after = proposal.after || {};
  $('#proposal-preview').innerHTML = `<strong>${escapeHTML(proposal.operation === 'add' ? 'Log new item' : 'Update item')}</strong><br>${escapeHTML(TYPE_LABELS[after.item_type] || after.item_type)} · ${escapeHTML(after.name)}<br>${escapeHTML(after.description)}<br>Status: ${escapeHTML(STATUS_LABELS[after.status] || after.status)}`;
  $('#confirm-finder').innerHTML = proposal.requires_finder ? '<p class="muted">Who picked it up?</p>' + finderFields() : '';
  $('#confirm-error').textContent = ''; $('#confirm-dialog').showModal();
}
$('#close-dialog').addEventListener('click', () => $('#confirm-dialog').close());
$('#cancel-dialog').addEventListener('click', () => $('#confirm-dialog').close());
$('#confirm-form').addEventListener('submit', async event => {
  event.preventDefault(); const button = event.submitter; button.disabled = true;
  try {
    const finder = pendingProposal.requires_finder ? readFinder($('#confirm-finder')) : null;
    const result = await api(`/api/proposals/${encodeURIComponent(pendingProposal.proposal_id)}/confirm`, jsonOptions({finder}));
    $('#confirm-dialog').close(); activeButton.disabled = true; activeButton.textContent = result.status === 'applied' ? 'Saved' : 'Already saved';
    bubble('assistant', result.status === 'applied' ? 'The confirmed change has been saved.' : 'This change was already saved.'); await refreshInventory();
  } catch (error) { $('#confirm-error').textContent = error.message; }
  finally { button.disabled = false; }
});
$('#chat-input').onkeydown = event => {
  if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    $('#chat-form').requestSubmit();
  }
};
$('#chat-form').addEventListener('submit', async event => {
  event.preventDefault(); const input = $('#chat-input'); const message = input.value.trim(); if (!message) return;
  const button = event.submitter || $('#chat-form button'); if (button.disabled) return;
  button.disabled = true; button.textContent = 'Sending…'; input.value = ''; bubble('user', message);
  try {
    const result = await api('/api/chat', jsonOptions({message, history:history.slice(-20)}));
    bubble('assistant', result.answer); showActivity(result.activity || []); history.push({role:'user',content:message},{role:'assistant',content:result.answer});
  } catch (error) { bubble('assistant', error.message); }
  finally { button.disabled = false; button.textContent = 'Send ↑'; input.focus(); }
});
document.querySelectorAll('[data-suggest]').forEach(button => button.addEventListener('click', () => { $('#chat-input').value = button.dataset.suggest; $('#chat-form').requestSubmit(); }));
refreshInventory();
