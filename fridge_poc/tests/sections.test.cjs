const test = require('node:test');
const assert = require('node:assert/strict');
const {groupSections, sectionContext} = require('../frontend/sections.js');

function item(box, identificationStatus = 'identified') {
  return {box, identificationStatus, reviewed: false};
}

test('uneven neighbors group together while a distant door stays separate', () => {
  const items = [
    item([.05, .21, .15, .39]), item([.16, .27, .24, .46]),
    item([.75, .25, .82, .39]), item([.83, .28, .91, .42]),
    item(null, 'manual'),
  ];
  const groups = groupSections(items, []);
  assert.deepEqual(groups.map(g => g.items), [items.slice(0, 2), items.slice(2, 4)]);
  assert.deepEqual(groupSections([], []), []);
});

test('a continuous gap between box centers separates two close columns', () => {
  const left = [], right = [];
  for (const y of [.1, .45, .8]) {
    left.push(item([.04, y, .2, y + .1]));
    right.push(item([.19, y, .35, y + .1]));
  }
  for (const group of groupSections([...left, ...right], [])) {
    assert(group.items.every(i => left.includes(i)) || group.items.every(i => right.includes(i)));
  }
});

test('overlapping drawings move items once and keep the review counts current', () => {
  const a = item([.1, .2, .2, .4], 'unidentified');
  const b = item([.2, .2, .3, .4], 'possible');
  const c = item([.7, .2, .8, .4], 'possible');
  const areas = [[.05, .1, .4, .5], [.21, .1, .85, .5]];
  const groups = groupSections([a, b, c], areas);
  assert.deepEqual(groups.map(g => g.items), [[b, c], [a]]);
  assert(groups.every(g => g.retake));
  a.reviewed = b.reviewed = c.reviewed = true;
  assert(groupSections([a, b, c], areas).every(g => !g.retake));
  assert(groupSections([], [areas[0]])[0].emptyArea);
});

test('identification scores include half credit for possible names and ignore fill guesses', () => {
  function score(clear, possible, unknown) {
    const items = [];
    for (const [status, total] of [['identified', clear], ['possible', possible], ['unidentified', unknown]]) {
      for (let i = 0; i < total; i++) {
        items.push({...item([.1, .1, .2, .2], status), fullnessSource: 'assumed'});
      }
    }
    return groupSections(items, [[0, 0, 1, 1]])[0];
  }
  assert.equal(score(0, 0, 0).score, null);
  assert.equal(score(0, 1, 0).score, 50);
  assert.equal(score(3, 0, 2).score, 60);
  assert.ok(score(3, 0, 2).retake);
  assert.equal(score(8, 1, 1).score, 85);
  assert.equal(score(8, 1, 1).retake, false);
  assert.equal(score(2, 0, 0).score, 100);
});

test('only selected items and their section-relative positions become close-up hints', () => {
  const a = {...item([.1, .1, .2, .2], 'possible'), number: 7, name: 'Juice', containerType: 'bottle'};
  const b = {...item([.7, .1, .8, .2]), number: 9, name: 'Milk'};
  const [group] = groupSections([a, b], [[0, 0, .3, .6]]);
  assert.deepEqual(sectionContext(group), [
    {number: 7, name: 'Juice', status: 'possible', container: 'bottle', x: .5, y: .25},
  ]);
});
