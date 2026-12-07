import assert from 'node:assert/strict';
import test from 'node:test';
import { bostonMidnight, comparisonApplies, filterData, monthly, selectedView, stats, unionLength } from '../web/model.js';

const from = '2024-03-09';
const to = '2024-03-13';
const start = bostonMidnight('2024-03-10') + 3600;
const filters = { from, to, line: '', branch: '', area: '', type: '', shuttle: '' };
const segments = ['Red:a:b', 'Red:b:c'];
const span = {
  start, end: start + 7200, branches: ['Red-A', 'Red-B'], segments, stations: [], line: 'Red',
  areas: { 'Red:a:b': ['town:Boston'], 'Red:b:c': ['town:Cambridge'] },
  certainty: 'known', target_branches: { 'Red:a:b': ['Red-A', 'Red-B'], 'Red:b:c': ['Red-B'] }
};
const data = {
  events: [
    { id: 'a', type: 'planned', shuttle: true, spans: [span, { ...span, start: start + 3600, end: start + 10800 }] },
    { id: 'b', type: 'unplanned', shuttle: false, spans: [{ ...span, start: start + 86400, end: null, certainty: 'missing' }] }
  ],
  restrictions: [{
    id: 'r', line: 'Red', days_to_clear: 9, recurs_after: { 'Red:a:b': 'prior' },
    spans: [{ ...span, from: '2024-03-09', to: '2024-03-13' }]
  }]
};

test('Boston calendar filters include 23-hour and 25-hour DST days', () => {
  assert.equal(bostonMidnight('2024-03-11') - bostonMidnight('2024-03-10'), 23 * 3600);
  assert.equal(bostonMidnight('2024-11-04') - bostonMidnight('2024-11-03'), 25 * 3600);
});

test('a corridor counts each event once and unions overlapping hours', () => {
  const targets = new Set(segments);
  const selection = selectedView(filterData(data, filters), [{ ids: segments }]);
  const result = stats(selection, targets);
  assert.equal(result.shutdowns, 2);
  assert.equal(result.hours, 3);
  assert.equal(result.missing, 1);
  assert.deepEqual(monthly(selection, from, to), [{ month: '2024-03', planned: 1, unplanned: 1, unknown: 0 }]);
  assert.equal(unionLength([[0, 3], [2, 5], [10, 12]]), 7);
});

test('branch and town constraints apply to each target and slow-zone event overlap', () => {
  const filtered = filterData(data, { ...filters, type: 'planned', shuttle: 'yes', branch: 'Red-A', area: 'town:Boston' });
  assert.deepEqual(filtered.events[0].spans[0].segments, ['Red:a:b']);
  assert.equal(stats(filtered, new Set()).restriction_days, 1);
  assert.equal(stats(filtered, new Set()).recurrences, 1);
  assert.equal(selectedView(filtered, [{ ids: ['Red:b:c'] }]).events.length, 0);
});

test('branch-scoped corridors include only their services and count overlapping selections once', () => {
  const [shared] = segments;
  const onlyB = {
    ...data.events[1],
    spans: [{ ...span, branches: ['Red-B'], segments: [shared], target_branches: { [shared]: ['Red-B'] } }]
  };
  const fixture = { ...data, events: [data.events[0], onlyB] };
  const all = filterData(fixture, filters);
  const branchA = { ids: segments, branch: 'Red-A' };
  const branchB = { ids: [shared], branch: 'Red-B' };
  const unscoped = { ids: [shared] };
  const a = selectedView(all, [branchA]);
  assert.deepEqual(a.events.map(event => event.id), ['a']);
  assert.deepEqual(a.events[0].spans[0].target_branches, { [shared]: ['Red-A'] });
  assert.deepEqual(a.restrictions[0].spans[0].target_branches, { [shared]: ['Red-A'] });
  assert.deepEqual(monthly(a, from, to), [{ month: '2024-03', planned: 1, unplanned: 0, unknown: 0 }]);
  assert.deepEqual(selectedView(all, [branchA, branchB, unscoped]).events.map(event => event.id), ['a', 'b']);
  assert.deepEqual(selectedView(all, [unscoped, branchA]).events.map(event => event.id), ['a', 'b']);
  const filtered = filterData(fixture, { ...filters, branch: 'Red-B' });
  assert.equal(selectedView(filtered, [branchA]).events.length, 0);
});

test('reopening comparisons keep covered directions and exclude line aggregates for partial branches', () => {
  const [shared] = segments;
  const topology = { [shared]: [{ from, to, branches: ['Red-A', 'Red-B'] }] };
  const row = { segment: shared, service: 'Red-B', direction: 0 };
  const all = filterData(data, filters);
  const a = selectedView(all, [{ ids: [shared], branch: 'Red-A' }]);
  const scoped = a.events[0].spans.map(item => ({ ...item, directions: [0] }));
  assert.equal(comparisonApplies(row, scoped, topology), false);
  assert.equal(comparisonApplies({ ...row, service: 'Red-A' }, scoped, topology), true);
  assert.equal(comparisonApplies({ ...row, service: 'Red-A', direction: 1 }, scoped, topology), false);
  assert.equal(comparisonApplies({ ...row, service: 'Red' }, scoped, topology), false);
  assert.equal(comparisonApplies({ ...row, service: 'Red' }, all.events[0].spans, topology), true);
});
