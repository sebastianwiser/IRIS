document.querySelector('.routes a[href="' + location.pathname + '"]')?.setAttribute('aria-current', 'page');
// Only the selected chat ID goes back to the API. SQLite holds the conversation.
const byId = id => document.getElementById(id);
const messages = byId('messages');
const question = byId('question');
const panel = byId('history-panel');
let chatId = Number(new URLSearchParams(location.search).get('chat')) || null;
let inventory = [];
let busy = false;
const pageAgent = location.pathname === '/recipes' ? 'recipe'
  : location.pathname === '/analytics/chat' ? 'analytics' : 'coordinator';
byId('agent-choice').value = pageAgent;
if (pageAgent !== 'coordinator') {
  byId('agent-choice').disabled = true;
  byId('title').textContent = pageAgent === 'recipe' ? 'Recipe assistant' : 'Ask analytics';
  document.querySelector('title').textContent = byId('title').textContent + ' · Fridge Scan';
  const suggestions = pageAgent === 'recipe'
    ? ['What can I make in 15 minutes?', 'Suggest dinner for two', 'Estimate calories for a meal']
    : ['What’s half full or less?', 'Which items do I have multiples of?', 'Summarize my inventory'];
  [...byId('suggestions').children].forEach((button, index) => {
    const icon = button.querySelector('svg');
    button.replaceChildren(icon, document.createTextNode(suggestions[index]));
  });
}

async function api(url, options) {
  const response = await fetch(url, options);
  const result = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw Error(typeof result.detail === 'string' ? result.detail : 'Could not complete that request. Try again.');
  }
  return result;
}

// Searching and viewing quantities are entirely local, even with no API key.
function showInventory() {
  const filter = byId('filter').value.trim().toLowerCase();
  const list = byId('items');
  const icons = {bottle: 'bottle', bag: 'bag', pouch: 'bag', can: 'can', jar: 'can',
    carton: 'box', box: 'box', wrapper: 'wrapper'};
  list.replaceChildren();
  for (const item of inventory) {
    const {name, container_type: type, unit, capacity, remaining_quantity: left} = item;
    if (!name.toLowerCase().includes(filter)) continue;
    const row = byId('row').content.firstElementChild.cloneNode(true);
    const icon = type ? icons[type] || 'container' : 'loose';
    row.querySelector('use').setAttribute('href', '/static/packages.svg#' + icon);
    row.querySelector('strong').textContent = name;
    const size = capacity == null ? '' : amountLabel(capacity, unit);
    row.querySelector('small').textContent = [
      item.name_unknown ? 'Unidentified' : '', size, type || (unit === 'item' ? 'Loose' : '')
    ].filter(Boolean).join(' · ');
    const percent = left != null && capacity ? 100 * left / capacity : item.percent;
    row.querySelector('.amount span').textContent = left != null ? amountLabel(left, unit)
      : percent != null ? percent + '%' : 'Unknown';
    const level = row.querySelector('.level');
    level.hidden = percent == null;
    if (percent != null) {
      level.querySelector('i').style.width = percent + '%';
      level.classList.toggle('low', percent <= 25);
    }
    list.append(row);
  }
  byId('no-match').hidden = !!list.childElementCount;
}
byId('filter').oninput = showInventory;
byId('toggle-stock').onclick = () => {
  const open = document.body.classList.toggle('show-stock');
  byId('toggle-stock').textContent = open ? 'Back to chat' : 'Inventory';
  byId('toggle-stock').setAttribute('aria-expanded', String(open));
};

function message(text, role) {
  const node = document.createElement(role === 'answer' ? 'div' : 'p');
  node.className = role;
  if (role === 'answer') formatAnswer(node, text);
  else node.textContent = text;
  messages.append(node);
  return node;
}

function proposalView(proposal) {
  const box = document.createElement('div');
  box.className = 'proposal';
  const heading = document.createElement('strong');
  heading.textContent = proposal.operation === 'receipt' ? 'Review receipt purchases' : proposal.operation === 'add' ? 'Review new item' : proposal.operation === 'set_quantity' ? 'Review quantity change' : 'Review proposed deductions';
  box.append(heading);
  const receiptRows = [];
  if (proposal.operation === 'receipt') {
    for (const line of proposal.review) {
      const row = document.createElement('div');
      row.className = 'receipt-line';
      const include = document.createElement('input');
      include.type = 'checkbox'; include.checked = true;
      include.setAttribute('aria-label', 'Include ' + line.name);
      const name = document.createElement('input');
      name.value = line.name; name.maxLength = 150;
      name.setAttribute('aria-label', 'Item name');
      const capacity = document.createElement('input');
      capacity.type = 'number'; capacity.min = '0.000001'; capacity.step = 'any';
      capacity.value = line.capacity ?? '';
      capacity.placeholder = 'Unknown size';
      capacity.setAttribute('aria-label', 'Package size');
      const unit = document.createElement('select');
      unit.setAttribute('aria-label', 'Package unit');
      for (const value of ['', 'mg', 'g', 'kg', 'mL', 'L', 'oz', 'fl_oz', 'lb', 'item']) {
        const option = document.createElement('option');
        option.value = value; option.textContent = value || 'Unit';
        unit.append(option);
      }
      unit.value = line.unit || '';
      const meta = document.createElement('small');
      const price = line.line_price == null ? 'price unreadable' : '$' + Number(line.line_price).toFixed(2);
      meta.textContent = 'Receipt: ' + line.receipt_text + ' · ' + line.count + ' package(s) · ' + price + ' · size ' + line.size_source +
        (line.identification_status !== 'identified' ? ' · check name' : '') +
        (line.reason ? ' · ' + line.reason : '');
      row.append(include, name, capacity, unit, meta);
      for (const ref of line.price_references || []) {
        const note = document.createElement('small');
        note.textContent = '2023 US average: ' + ref.name + ' (' + ref.form + ') $' +
          Number(ref.price).toFixed(2) + ' ' + ref.price_unit + '.';
        row.append(note);
      }
      if (line.price_check) {
        const note = document.createElement('small');
        note.textContent = 'Price comparison per package: receipt $' +
          line.price_check.receipt_price_per_package.toFixed(2) + ', 2023 benchmark $' +
          line.price_check.historical_benchmark_per_package.toFixed(2) + '. ' + line.price_check.note;
        row.append(note);
      }
      box.append(row);
      receiptRows.push({include, name, capacity, unit, line});
    }
    const note = document.createElement('p');
    note.textContent = 'Edit or uncheck lines. New packages are marked full. If size is unknown, only 100% fullness is saved.';
    box.append(note);
  }
  const changes = proposal.operation === 'receipt' ? [] : proposal.changes || (proposal.operation === 'add'
    ? [{name: proposal.item.name, before: null, after: proposal.item.remaining_quantity, unit: proposal.item.unit}]
    : [{name: proposal.name, before: proposal.before, after: proposal.after, unit: proposal.unit}]);
  for (const change of changes) {
    const row = document.createElement('p');
    const label = value => value == null ? 'unknown' : value + (change.unit ? ' ' + change.unit : '');
    row.textContent = change.name + ' · ' + (proposal.operation === 'add'
      ? label(change.after) + ' remaining' : label(change.before) + ' → ' + label(change.after));
    box.append(row);
  }
  const button = document.createElement('button');
  button.type = 'button';
  button.textContent = proposal.operation ? 'Confirm change' : 'Confirm deductions';
  const status = document.createElement('p');
  status.setAttribute('role', 'status');
  button.onclick = async () => {
    button.disabled = true;
    status.textContent = 'Saving…';
    try {
      const route = proposal.operation ? '/api/inventory-proposals/' : '/api/usage/';
      const options = {method: 'POST'};
      if (proposal.operation === 'receipt') {
        options.headers = {'Content-Type': 'application/json'};
        options.body = JSON.stringify(receiptRows.map(({include, name, capacity, unit, line}) => ({
          include: include.checked, name: name.value.trim(),
          container_type: line.container_type, capacity: capacity.value ? Number(capacity.value) : null,
          unit: unit.value || null,
          name_unknown: line.identification_status === 'unidentified' && name.value.trim() === line.name,
        })));
      }
      const result = await api(route + encodeURIComponent(proposal.proposal_id) + '/confirm', options);
      status.textContent = result.status === 'already_applied' ? 'Already applied.' : 'Inventory updated.';
      const refreshed = await api('/api/inventory');
      inventory = refreshed.items.sort((a, b) => a.name.localeCompare(b.name));
      showInventory();
    } catch (error) {
      status.textContent = error.message;
      button.disabled = false;
    }
  };
  box.append(button, status);
  return box;
}

// Activity comes from SDK events recorded by the server, not the model's prose.
function showActivity(events, after) {
  const details = document.createElement('details');
  details.className = 'activity';
  const summary = document.createElement('summary');
  summary.textContent = events == null ? 'Activity unavailable for this older reply' : 'View activity';
  details.append(summary);
  if (events != null) {
    const intro = document.createElement('p');
    intro.textContent = 'Observed actions for this reply. Changes require your confirmation.';
    details.append(intro);
    const list = document.createElement('ol');
    const labels = {list_inventory: 'Read saved inventory', ask_analytics: 'Ask analytics specialist',
      ask_recipe: 'Ask recipe specialist', inventory_report: 'Calculate inventory report',
      search_nutrition: 'Search USDA nutrition', calculate_recipe: 'Calculate recipe estimates',
      web_search: 'Search the web', search_bls_prices: 'Find BLS food prices', estimate_bls_grocery_cost: 'Calculate BLS grocery estimate', search_food_prices: 'Find historical food prices', estimate_grocery_cost: 'Estimate grocery costs', calculate_calorie_goal: 'Calculate calorie target', inspect_receipt: 'Read receipt photo', propose_receipt_items: 'Propose receipt purchases', propose_recipe_usage: 'Propose ingredient deductions', propose_add_item: 'Propose new item', propose_set_quantity: 'Propose quantity change'};
    for (const event of events) {
      const item = document.createElement('li');
      const title = document.createElement('strong');
      title.textContent = labels[event.action] || event.action;
      const info = document.createElement('span');
      info.textContent = [event.agent, event.status, event.detail].filter(Boolean).join(' · ');
      item.append(title, info);
      if (event.input || event.output) {
        const payload = document.createElement('details');
        const label = document.createElement('summary');
        label.textContent = 'View input and result';
        payload.append(label);
        for (const [name, value] of [['Input', event.input], ['Result', event.output]]) {
          if (!value) continue;
          const heading = document.createElement('b');
          heading.textContent = name;
          const pre = document.createElement('pre');
          try { pre.textContent = JSON.stringify(JSON.parse(value), null, 2); }
          catch { pre.textContent = value; }
          payload.append(heading, pre);
        }
        item.append(payload);
      }
      list.append(item);
      if (['propose_recipe_usage', 'propose_add_item', 'propose_set_quantity', 'propose_receipt_items'].includes(event.action) && event.output) {
        try {
          const proposal = JSON.parse(event.output);
          if (proposal.status === 'awaiting_confirmation') item.append(proposalView(proposal));
        } catch { /* A malformed tool result cannot be confirmed. */ }
      }
    }
    if (!events.length) list.append(Object.assign(document.createElement('li'), {textContent: 'No tool activity recorded.'}));
    details.append(list);
  }
  if (events?.some(event => ['propose_recipe_usage', 'propose_add_item', 'propose_set_quantity', 'propose_receipt_items'].includes(event.action) && event.output)) details.open = true;
  after.insertAdjacentElement('afterend', details);
  return details;
}

function updateInput() {
  byId('send').disabled = busy || (!question.value.trim() && !byId('receipt-file').files.length);
  question.style.height = 'auto';
  question.style.height = question.scrollHeight + 'px';
}

async function ask(text, attachment = byId('receipt-file').files[0]) {
  if (busy || (!text && !attachment)) return;
  text ||= 'Please review this receipt and propose the purchased food and drinks.';
  busy = true;
  byId('welcome').hidden = true;
  byId('reset').hidden = false;
  byId('reset').disabled = true;
  question.value = '';
  updateInput();
  const prompt = message(text + (attachment ? '\n📎 ' + attachment.name : ''), 'user');
  const reply = message('Checking your inventory…', 'pending');
  prompt.scrollIntoView({block: 'start'});
  try {
    let response;
    if (attachment) {
      const body = new FormData();
      body.append('file', attachment);
      body.append('question', text);
      if (chatId) body.append('chat_id', chatId);
      response = await fetch('/api/chat/receipt', {method: 'POST', body});
    } else {
      response = await fetch('/api/chat/stream', {
        method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({chat_id: chatId, question: text, agent: byId("agent-choice").value}),
      });
    }
    if (!response.ok) {
      const error = await response.json().catch(() => ({}));
      throw Error(typeof error.detail === 'string' ? error.detail : 'Could not process the request.');
    }
    if (!response.body) throw Error('Could not receive the response.');
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '', activityView = null, result = null;
    while (true) {
      const {value, done} = await reader.read();
      buffer += decoder.decode(value || new Uint8Array(), {stream: !done});
      const lines = buffer.split('\n');
      buffer = lines.pop();
      for (const line of lines) {
        if (!line) continue;
        const event = JSON.parse(line);
        if (event.type === 'error') throw Error(event.message);
        if (event.type === 'activity') {
          const wasOpen = activityView?.open ?? true;
          activityView?.remove();
          activityView = showActivity(event.activity, reply);
          activityView.open = wasOpen;
        }
        if (event.type === 'answer') result = event;
      }
      if (done) break;
    }
    if (!result) throw Error('The response ended before an answer was saved.');
    if (attachment) {
      byId('receipt-file').value = '';
      byId('receipt-selected').hidden = true;
    }
    chatId = result.chat_id;
    window.history.replaceState(null, '', location.pathname + '?chat=' + chatId);
    const answer = document.createElement('div');
    answer.className = 'answer';
    formatAnswer(answer, result.answer);
    activityView?.remove();
    reply.replaceWith(answer);
    showActivity(result.activity, answer);
  } catch (error) {
    reply.className = 'failure';
    reply.textContent = error.message;
    const retry = document.createElement('button');
    retry.textContent = 'Retry';
    retry.onclick = () => {
      if (busy) return;
      prompt.remove();
      reply.remove();
      ask(text, attachment);
    };
    reply.append(retry);
  } finally {
    busy = false;
    byId('reset').disabled = false;
    updateInput();
    prompt.scrollIntoView({block: 'start'});
  }
}

byId('composer').onsubmit = event => {
  event.preventDefault();
  ask(question.value.trim());
};
question.oninput = updateInput;
byId('receipt-file').onchange = () => {
  const file = byId('receipt-file').files[0];
  byId('receipt-selected').hidden = !file;
  byId('receipt-name').textContent = file ? file.name + ' · sends photo to OpenAI' : '';
  updateInput();
};
byId('remove-receipt').onclick = () => {
  byId('receipt-file').value = '';
  byId('receipt-selected').hidden = true;
  updateInput();
};
question.onkeydown = event => {
  if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    byId('composer').requestSubmit();
  }
};
for (const button of byId('suggestions').children) {
  button.onclick = () => ask(button.textContent.trim());
}
byId('reset').onclick = () => location.assign(location.pathname);
byId('reload').onclick = () => location.reload();

async function removeChat(id, clearOnly) {
  const warning = clearOnly ? 'Clear every message and keep this empty chat?' : 'Delete this chat and its messages?';
  if (!confirm(warning)) return;
  try {
    await api('/api/chats/' + id + (clearOnly ? '/messages' : ''), {method: 'DELETE'});
    if (id === chatId) location.replace(clearOnly ? location.pathname + '?chat=' + id : location.pathname);
    else showHistory();
  } catch (error) {
    byId('history-status').textContent = error.message;
  }
}

async function showHistory() {
  if (!panel.open) panel.showModal();
  const list = byId('chat-list');
  list.replaceChildren();
  const status = byId('history-status');
  status.textContent = 'Loading chats…';
  try {
    const {chats} = await api('/api/chats');
    status.textContent = chats.length ? '' : 'Your chats will appear here after the first answer.';
    for (const chat of chats) {
      const row = byId('saved-chat').content.firstElementChild.cloneNode(true);
      row.querySelector('a').href = location.pathname + '?chat=' + chat.id;
      row.querySelector('strong').textContent = chat.title || 'Empty chat';
      const updated = new Date(chat.updated_at.replace(' ', 'T') + 'Z');
      row.querySelector('small').textContent = (chat.id === chatId ? 'Current · ' : '') +
        updated.toLocaleString(undefined, {dateStyle: 'medium', timeStyle: 'short'});
      row.querySelector('.clear').disabled = !chat.title;
      row.querySelector('.clear').onclick = () => removeChat(chat.id, true);
      row.querySelector('.delete').onclick = () => removeChat(chat.id, false);
      list.append(row);
    }
  } catch (error) {
    status.textContent = error.message;
  }
}
byId('history').onclick = showHistory;

async function load() {
  const subtitle = byId('subtitle');
  try {
    const {items} = await api('/api/inventory');
    if (!items.length) {
      byId('title').textContent = 'Save your inventory first';
      subtitle.textContent = 'Review a scan and finish setup to ask about your food.';
      byId('start').hidden = false;
      return;
    }
    inventory = items.sort((a, b) => a.name.localeCompare(b.name));
    byId('count').textContent = items.length;
    byId('stock').hidden = byId('toggle-stock').hidden = false;
    showInventory();
    if (chatId) {
      byId('reset').hidden = false;
      const chat = await api('/api/chats/' + chatId);
      for (const turn of chat.turns) {
        message(turn.question, 'user');
        const answer = message(turn.answer, 'answer');
        showActivity(turn.activity, answer);
      }
      byId('welcome').hidden = chat.turns.length > 0;
    }
    subtitle.textContent = pageAgent === 'recipe' ? 'Plan meals, explore nutrition and estimate costs.'
      : pageAgent === 'analytics' ? 'Ask about stock, quantities and current inventory.'
      : 'Check what’s left, find a quick meal or plan your next shop.';
    byId('suggestions').hidden = document.querySelector('footer').hidden = false;
    messages.lastChild?.scrollIntoView({block: 'end'});
    updateInput();
  } catch (error) {
    subtitle.textContent = error.message;
    byId('reload').hidden = false;
  }
}
load();

// Another tab can change the database while this page is in the background.
async function refreshInventoryView() {
  if (document.hidden) return;
  try {
    const {items} = await api('/api/inventory');
    inventory = items.sort((a, b) => a.name.localeCompare(b.name));
    byId('count').textContent = inventory.length;
    showInventory();
  } catch {
    // The last displayed data remains available until the next successful refresh.
  }
}
document.addEventListener('visibilitychange', refreshInventoryView);
window.addEventListener('pageshow', event => { if (event.persisted) refreshInventoryView(); });
