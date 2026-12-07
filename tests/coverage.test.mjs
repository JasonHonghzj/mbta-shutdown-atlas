import assert from 'node:assert/strict';
import test from 'node:test';
import { speedCoverage, stats } from '../web/model.js';

const view = { events: [], restrictions: [] };

test('no source dates yield missing speed metrics while covered dates can have zero matching records', () => {
  const dates = ['2024-12-22', '2024-12-30'];
  const holiday = speedCoverage(dates, { from: '2024-12-24', to: '2024-12-25' });
  assert.deepEqual(holiday, { observed: 0, total: 2 });
  const missing = stats(view, new Set(), Boolean(holiday.observed));
  assert.equal(missing.restriction_days, null);
  assert.equal(missing.restriction_count, null);
  assert.equal(missing.recurrences, null);
  assert.equal(missing.shutdowns, 0);
  const partial = speedCoverage(dates, { from: '2024-12-22', to: '2024-12-25' });
  assert.deepEqual(partial, { observed: 1, total: 4 });
  const observed = stats(view, new Set(), Boolean(partial.observed));
  assert.equal(observed.restriction_days, 0);
  assert.equal(observed.restriction_count, 0);
});

test('source dates and the denominator count Boston calendar days across daylight saving changes', () => {
  const days = ['2024-03-10', '2024-03-10', '2024-03-11'];
  assert.deepEqual(speedCoverage(days, { from: '2024-03-09', to: '2024-03-11' }), { observed: 2, total: 3 });
});
