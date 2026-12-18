// The report and the AI specialist use the same backend calculation.
const byId = id => document.getElementById(id);
const low = byId('low'), unknown = byId('unknown'), duplicates = byId('duplicates');
function node(tag, text, className) {
  const element = document.createElement(tag);
  element.textContent = text;
  if (className) element.className = className;
  return element;
}
function quantity(item) {
  const unit = item.unit === 'fl_oz' ? 'fl oz' : item.unit === 'item' ? 'items' : item.unit;
  return item.remaining_quantity == null ? 'Amount unknown' : item.remaining_quantity + ' ' + unit + ' remaining';
}
function showRecords(list, entries, emptyId) {
  list.replaceChildren();
  byId(emptyId).hidden = entries.length > 0;
  for (const item of entries) {
    const row = node('li', '', 'record');
    const info = node('div', '');
    info.append(node('strong', item.name), node('small', quantity(item)));
    row.append(info, node('span', item.percent_full == null ? 'Unknown' : item.percent_full + '%', 'value'));
    list.append(row);
  }
}
async function loadReport() {
  byId('status').textContent = 'Loading report…';
  try {
    const response = await fetch('/api/analytics?threshold=' + encodeURIComponent(byId('threshold').value));
    if (!response.ok) throw Error('Could not load the inventory. Please try again.');
    const report = await response.json();
    byId('status').textContent = report.total_records ? '' : 'No saved items yet. Finish a scan to build your inventory.';
    byId('content').hidden = !report.total_records;
    byId('total').textContent = report.total_records;
    const overview = byId('overview');
    overview.replaceChildren();
    for (const [key, label] of [['full', 'Full'], ['partial', 'Partly full'], ['empty', 'Empty'], ['unknown', 'Unknown']]) {
      const box = node('div', '', 'overview-item');
      box.append(node('strong', String(report.fullness_overview[key])), node('span', label));
      box.style.setProperty('--share', (100 * report.fullness_overview[key] / (report.total_records || 1)) + '%');
      overview.append(box);
    }
    const chart = byId('container-chart');
    chart.replaceChildren();
    for (const [name, count] of Object.entries(report.container_breakdown)) {
      const row = node('div', '', 'chart-row');
      const bar = node('div', '', 'chart-bar');
      const fill = node('span', '', 'chart-fill');
      fill.style.width = (count / report.total_records * 100) + '%';
      bar.append(fill);
      row.append(node('span', name), bar, node('strong', String(count)));
      chart.append(row);
    }
    byId('low-count').textContent = report.at_or_below_threshold.length;
    byId('unknown-count').textContent = report.unknown_fullness.length;
    showRecords(low, report.at_or_below_threshold, 'no-low');
    showRecords(unknown, report.unknown_fullness, 'no-unknown');
    duplicates.replaceChildren();
    byId('no-duplicates').hidden = report.duplicate_names.length > 0;
    for (const group of report.duplicate_names) {
      const row = node('li', '', 'record');
      row.append(node('strong', group[0].name), node('span', group.length + ' records', 'value'));
      duplicates.append(row);
    }
  } catch (error) {
    byId('status').textContent = error.message || 'Could not load the report.';
  }
}
byId('threshold').onchange = loadReport;
byId('print').onclick = () => window.print();
loadReport();

document.addEventListener('visibilitychange', () => { if (!document.hidden) loadReport(); });
window.addEventListener('pageshow', event => { if (event.persisted) loadReport(); });
