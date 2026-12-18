// Use the normalized photo coordinates, so resizing the page never changes a group.
function center([left, top, right, bottom]) {
  return [(left + right) / 2, (top + bottom) / 2];
}

function bounds(items) {
  const boxes = items.map(item => item.box);
  return [Math.min(...boxes.map(b => b[0])), Math.min(...boxes.map(b => b[1])),
          Math.max(...boxes.map(b => b[2])), Math.max(...boxes.map(b => b[3]))];
}

function boxDistance(a, b) {
  // Keep a close-up local, even when a chain of packages touches edge to edge.
  const width = Math.max(a[2], b[2]) - Math.min(a[0], b[0]);
  const height = Math.max(a[3], b[3]) - Math.min(a[1], b[1]);
  if (width > 0.52 || height > 0.38) return Infinity;

  // Compare both centers and empty space. Side gaps often separate a door
  // from the main compartment. Allow some vertical offset for uneven rows.
  const [x, y] = center(a);
  const [u, v] = center(b);
  const gapX = Math.max(0, a[0] - b[2], b[0] - a[2]);
  const gapY = Math.max(0, a[1] - b[3], b[1] - a[3]);
  return Math.hypot(x - u, (y - v) * 1.4) + Math.hypot(4 * gapX, 2 * gapY);
}

// A gap running down the photo can separate a door from the main compartment.
// Use the middle 60% of each box so slightly overlapping edges don't hide it.
function clusterItems(items) {
  const boxes = items.filter(item => item.box).map(item => {
    const [left, , right] = item.box;
    const inset = (right - left) * 0.2;
    return {item, start: left + inset, end: right - inset};
  }).sort((a, b) => a.start - b.start);
  const columns = [[]];
  let edge = 0;
  boxes.forEach(({item, start, end}, i) => {
    // Require several detections on both sides before treating a gap as a divider.
    if (start - edge > 0.02 && columns.at(-1).length >= 3 && boxes.length - i >= 3) {
      columns.push([]);
    }
    columns.at(-1).push(item);
    edge = Math.max(edge, end);
  });
  return columns.flatMap(mergeNearby).sort((a, b) => bounds(a)[1] - bounds(b)[1]);
}

// Start with one group per detection. Repeatedly merge the closest two
// rectangles and measure again. Isolated items keep their own group.
function mergeNearby(items) {
  const groups = items.map(item => [item]);
  while (true) {
    const boxes = groups.map(bounds);
    let best = 0.30; // Maximum distance score for a merge.
    let pair;
    for (let i = 0; i < groups.length; i++) {
      for (let j = i + 1; j < groups.length; j++) {
        // Keep dense close-ups manageable. Drawn groups can be larger.
        if (groups[i].length + groups[j].length > 12) continue;
        const distance = boxDistance(boxes[i], boxes[j]);
        if (distance < best) {
          best = distance;
          pair = [i, j];
        }
      }
    }
    if (!pair) return groups;
    const [i, j] = pair;
    groups[i].push(...groups[j]);
    groups.splice(j, 1);
  }
}

function inside(box, area) {
  const [x, y] = center(box);
  return x >= area[0] && y >= area[1] && x <= area[2] && y <= area[3];
}

// Replay drawn areas over the automatic groups. Each item belongs to just
// one group, even when rectangles overlap. A new drawing takes priority.
function groupSections(items, drawings) {
  let groups = clusterItems(items).map(items => ({items}));
  for (const area of drawings) {
    const members = [];
    for (const group of groups) {
      members.push(...group.items.filter(item => inside(item.box, area)));
      group.items = group.items.filter(item => !inside(item.box, area));
    }
    groups = groups.filter(group => group.items.length || group.emptyArea);
    groups.unshift({items: members, area, emptyArea: !members.length});
  }

  for (const group of groups) {
    group.box = group.area || bounds(group.items);
    // Only detected identities count. No photo can tell us how many were missed.
    const count = group.items.length;
    const identified = group.items.filter(item => item.reviewed ? !item.nameUnknown :
      item.identificationStatus === 'identified').length;
    const possible = group.items.filter(item => !item.reviewed && item.identificationStatus === 'possible').length;
    group.identified = identified;
    group.possible = possible;
    group.score = count ? Math.round(100 * (identified + possible / 2) / count) : null;
    group.retake = group.score !== null && group.score < 85 &&
      group.items.some(item => !item.reviewed && item.identificationStatus !== 'identified');
  }
  return groups;
}

// Pass only the rough layout of this group. The close-up can be framed differently.
function sectionContext(group) {
  const [left, top, right, bottom] = group.box;
  return group.items.map(item => {
    const [x, y] = center(item.box);
    return {
      number: item.number, name: item.name.slice(0, 200), container: item.containerType,
      status: item.reviewed ? (item.nameUnknown ? 'unidentified' : 'confirmed') : item.identificationStatus,
      x: Number(((x - left) / (right - left)).toFixed(2)),
      y: Number(((y - top) / (bottom - top)).toFixed(2)),
    };
  });
}

function setupSections(getDraft) {
  const open = document.querySelector('#sections-button');
  const panel = document.querySelector('.section-panel');
  const overlay = document.querySelector('#section-overlay');
  const list = document.querySelector('#section-list');
  const help = document.querySelector('#section-help');
  const undo = document.querySelector('#undo-group');
  const draw = document.querySelector('#draw');
  const resetButton = document.querySelector('#reset-sections');
  const done = document.querySelector('#sections-done');
  let drawings = [], groups = [], selected = 0, drag = null;

  function reset(savedDrawings = []) {
    drawings = savedDrawings;
    selected = 0;
    if (!panel.hidden) refresh();
  }

  function summarize() {
    groups = groupSections(getDraft(), drawings);
    const count = groups.filter(group => group.retake).length;
    open.textContent = count && !finished ? `Sections · ${count}` : 'Sections';
    open.classList.toggle('suggested', count > 0 && !finished);
  }

  function refresh() {
    summarize();
    selected = Math.max(0, Math.min(selected, groups.length - 1));
    undo.disabled = resetButton.disabled = !drawings.length;
    setDrawing(false);
    update();
  }

  function setDrawing(active) {
    drag = null;
    overlay.querySelector('.drawing')?.remove();
    overlay.classList.toggle('placing', active);
    draw.setAttribute('aria-pressed', String(active));
    draw.textContent = active ? 'Cancel' : 'Draw section';
    help.textContent = active ? 'Drag around the items to group. Include the center of each item.'
      : groups.length ? 'Possible names count half. Check the photo for missed items.'
      : 'No items detected. Draw a section to scan a missed spot.';
  }

  function show(active) {
    for (const selector of ['.view-modes', '.draft-panel', '#view-hint', '#scan-info']) {
      document.querySelector(selector).hidden = active;
    }
    panel.hidden = overlay.hidden = document.querySelector('#section-tools').hidden = !active;
    if (active) {
      const weakest = groups.filter(g => g.retake).sort((a, b) => a.score - b.score)[0];
      selected = Math.max(0, groups.indexOf(weakest));
      refresh();
      list.children[selected]?.scrollIntoView({block: 'nearest'});
    } else setDrawing(false);
    (active ? done : open).focus({preventScroll: true});
  }

  function position(node, [left, top, right, bottom]) {
    Object.assign(node.style, {left: left * 100 + '%', top: top * 100 + '%',
      width: (right - left) * 100 + '%', height: (bottom - top) * 100 + '%'});
  }

  function update() {
    const current = groups[selected];
    const suggestions = groups.filter(group => group.retake).length;
    byId('sections-title').textContent = suggestions && !finished
      ? `${suggestions} optional rescan${suggestions === 1 ? '' : 's'}` : 'Section scores';
    byId('group-actions').hidden = !current || finished;
    byId('review-group').disabled = !current?.items.some(item => !item.reviewed);
    byId('retake').textContent = 'Rescan section ' + (selected + 1);
    byId('review-group').onclick = () => {
      show(false);
      startReview(null, current.items);
    };
    byId('retake').onclick = () => openRetake(current, selected + 1);
    overlay.replaceChildren();
    list.replaceChildren();
    groups.forEach((group, i) => {
      const active = selected === i;
      const name = 'Section ' + (i + 1);
      const flag = !group.retake ? '' : group.score < 60 ? 'unidentified' : 'possible';
      const row = element('button', undefined, 'section-row');
      const region = element('button', undefined, 'cluster');
      region.setAttribute('aria-label', name);
      region.append(element('span', String(i + 1)));
      position(region, group.box);
      for (const button of [row, region]) {
        button.setAttribute('aria-pressed', String(active));
        if (flag) button.dataset.flag = flag;
        button.onclick = event => {
          const keyboard = event.detail === 0;
          selected = i;
          setDrawing(false);
          update();
          const target = list.children[i];
          target.scrollIntoView({block: 'nearest'});
          if (keyboard) target.focus({preventScroll: true});
        };
      }
      const count = group.items.length;
      row.append(element('strong', name));
      if (count) {
        const action = flag === 'unidentified' ? 'Rescan recommended' : flag ? 'Rescan suggested'
          : group.items.every(item => item.reviewed) ? 'Reviewed' : group.score >= 85 ? 'Good' : 'Review manually';
        const unknown = count - group.identified - group.possible;
        const details = [action, group.identified + ' identified'];
        if (group.possible) details.push(group.possible + ' possible');
        if (unknown) details.push(unknown + ' unknown');
        row.append(element('strong', group.score + '%', 'section-score'),
          element('small', details.join(' · ')));
      } else row.append(element('small', 'No detections · Scan this area'));
      if (active && count) {
        row.append(element('span', group.items.map(item => item.name).join(', '), 'section-names'));
        // The outline may overlap other groups. Highlight only the actual members.
        for (const item of group.items) {
          const member = element('div', undefined, 'cluster-member');
          position(member, item.box);
          overlay.append(member);
        }
      }
      list.append(row);
      overlay.append(region);
    });
  }

  function point(event) {
    const rect = overlay.getBoundingClientRect();
    const clamp = value => Math.min(1, Math.max(0, value));
    return [clamp((event.clientX - rect.left) / rect.width), clamp((event.clientY - rect.top) / rect.height)];
  }

  overlay.addEventListener('pointerdown', event => {
    if (!overlay.classList.contains('placing') || event.button !== 0 || !event.isPrimary) return;
    const preview = element('div', undefined, 'drawing');
    overlay.append(preview);
    drag = {start: point(event), preview};
    overlay.setPointerCapture(event.pointerId);
  });
  function rectangle(event) {
    const [x, y] = point(event);
    const [u, v] = drag.start;
    return [Math.min(x, u), Math.min(y, v), Math.max(x, u), Math.max(y, v)];
  }
  overlay.addEventListener('pointermove', event => {
    if (drag && overlay.hasPointerCapture(event.pointerId)) position(drag.preview, rectangle(event));
  });
  overlay.addEventListener('pointerup', event => {
    if (!drag || !overlay.hasPointerCapture(event.pointerId)) return;
    const area = rectangle(event);
    if (area[2] - area[0] < .03 || area[3] - area[1] < .03) return setDrawing(true);
    drawings.push(area);
    selected = 0;
    refresh();
    saveSetup();
    list.scrollTop = 0;
  });
  overlay.addEventListener('pointercancel', () => setDrawing(false));
  open.onclick = () => show(true);
  done.onclick = () => show(false);
  draw.onclick = () => setDrawing(draw.getAttribute('aria-pressed') !== 'true');
  undo.onclick = () => { drawings.pop(); selected = 0; refresh(); saveSetup(); };
  resetButton.onclick = () => { reset(); saveSetup(); };
  return {reset, summarize, drawings: () => drawings, close: () => show(false),
    suggest: () => { if (groups.some(group => group.retake)) show(true); }};
}

// Allow the geometry checks to run in Node without a browser or dependencies.
if (typeof module !== 'undefined') module.exports = {groupSections, sectionContext};
