const test = require('node:test');
const assert = require('node:assert/strict');
const {batches, prefill, keepBetterEstimates, parseAdditions, remaining, hasUnknown, canConfirm, acceptEstimate} = require('../frontend/inventory.js');

test('old drafts get editable defaults without overwriting explicit decisions', () => {
  const old = {name: 'Milk', capacitySource: 'unknown', identificationStatus: 'identified'};
  const filled = prefill(old);
  assert.equal(filled.fullnessSource, 'assumed');
  assert.ok(canConfirm(filled));
  assert.equal(acceptEstimate(filled).remainingQuantity, 0.5);
  assert.equal(old.capacity, undefined);
  assert.equal(prefill({...old, percent: 0}).percent, 0);
  for (const item of [{...old, reviewed: true}, {capacitySource: 'not_applicable'}]) {
    assert.equal(prefill(item), item);
  }
  assert.equal(batches([filled, {...filled, fullnessSource: 'estimated'}]).length, 2);
});

test('a close-up with defaults retains stronger evidence and compatible confirmed amounts', () => {
  const original = {name: 'Salsa', capacity: 400, unit: 'g', capacitySource: 'label',
    containerType: 'jar', fullnessSource: 'estimated', percent: 25};
  const retake = prefill({name: 'Salsa'});
  keepBetterEstimates(retake, original);
  assert.equal(retake.capacity, 400);
  assert.equal(retake.percent, 25);
  assert.equal(retake.fullnessSource, 'estimated');
  keepBetterEstimates(retake, acceptEstimate(original));
  assert.equal(retake.remainingQuantity, 100);
  assert.equal(retake.percent, null);
  assert.equal(prefill(retake).percent, null);
});

test('only identified products with complete proposals get one-tap confirmation', () => {
  const bottle = {name: 'Mustard', identificationStatus: 'identified', capacitySource: 'estimated',
    containerType: 'bottle', capacity: 200, unit: 'mL', percent: 50, reviewed: false};
  assert.ok(canConfirm(bottle));
  assert.equal(acceptEstimate(bottle).remainingQuantity, 100);
  assert.equal(bottle.reviewed, false);
  assert.equal(acceptEstimate({...bottle, percent: 0}).remainingQuantity, 0);
  for (const missing of [{percent: null}, {capacity: null}, {containerType: null},
    {identificationStatus: 'possible'}, {identificationStatus: 'unidentified'}]) {
    assert.ok(!canConfirm({...bottle, ...missing}));
  }
  assert.equal(batches([bottle, {...bottle, percent: 25}]).length, 2);
});

test('a full size and a percentage give the amount left in the original unit', () => {
  assert.equal(remaining(200, 50, 'mL'), 100);
  assert.equal(remaining(1, 50, 'lb'), 0.5);
  assert.equal(remaining(12, 75, 'item'), 9);
  assert.equal(remaining(500, 0, 'g'), 0);
  assert.equal(remaining(null, 50, 'g'), null);
  assert.equal(remaining(200, null, 'mL'), null);
});

test('unknown details are distinct from zero or loose items', () => {
  assert.ok(hasUnknown({containerType: 'bottle', capacity: 100, remainingQuantity: null}));
  assert.ok(!hasUnknown({containerType: 'bottle', capacity: 100, remainingQuantity: 0}));
  assert.ok(!hasUnknown({capacitySource: 'not_applicable'}));
  assert.ok(hasUnknown({capacitySource: 'not_applicable', nameUnknown: true}));
});

test('batch editing keeps the original entries and respects different sizes and amounts', () => {
  const yogurt = {name: 'Yogurt', capacity: 150, unit: 'g', identificationStatus: 'identified'};
  const same = {...yogurt, name: 'yogurt'};
  const groups = batches([yogurt, same, {...yogurt, capacity: 200}, {...yogurt, remainingQuantity: 40}]);
  assert.equal(groups.length, 3);
  assert.deepEqual(groups[0], [yogurt, same]);
  const unknown = {name: 'Jar', identificationStatus: 'unidentified'};
  assert.equal(batches([{...unknown, draftItemId: 'a'}, {...unknown, draftItemId: 'b'}]).length, 2);
});

test('manual additions accept counts and comma-separated names', () => {
  const added = parseAdditions(' Eggs, butter, 3 apples, ');
  assert.deepEqual(added.map(item => item.name), ['Eggs', 'butter', 'apples', 'apples', 'apples']);
  assert.equal(added.filter(item => item.loose).length, 3);
  assert.throws(() => parseAdditions(' , '));
  assert.throws(() => parseAdditions('0 apples'));
  assert.throws(() => parseAdditions('100 apples'));
});
