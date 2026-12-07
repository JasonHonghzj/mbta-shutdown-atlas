import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';

import { coincides, eventsOverlappingRestriction, filterData } from '../web/model.js';

const fixture = JSON.parse(readFileSync(new URL('overlap-fixture.json', import.meta.url), 'utf8'));
const target = fixture.target;
const events = fixture.events.map(row => ({
  id: row.id, type: 'planned',
  spans: [{
    line: row.line, directions: row.direction, start: Date.parse(fixture.starts) / 1000,
    end: row.end ? Date.parse(fixture.ends) / 1000 : null,
    segments: [], stations: [target], branches: [row.branch],
    target_branches: { [target]: [row.branch] }, areas: {}
  }]
}));
const restrictions = fixture.restrictions.map(row => ({
  id: row.id, line: 'Green', direction: row.direction, overlaps: events.map(event => event.id),
  spans: [{
    from: row.from, to: row.to, segments: [], stations: [], [row.kind]: [target],
    branches: ['Green-D'], target_branches: { [target]: ['Green-D'] }, areas: {}
  }]
}));

test('browser evidence and filtered export use the same overlap contract as the CSV', () => {
  for (const [index, item] of restrictions.entries()) {
    const expected = fixture.restrictions[index].expected;
    assert.deepEqual(events.filter(event => coincides(event, item)).map(event => event.id).sort(), expected);
    assert.deepEqual(eventsOverlappingRestriction(item, events).map(event => event.id).sort(), expected);
  }
});

test('planned-event restriction filter retains only the overlapping Boston civil dates and branches', () => {
  const east = events.find(event => event.id === 'green-east');
  const filtered = filterData({ events: [east], restrictions }, {
    from: '2024-12-25', to: '2024-12-26', type: 'planned', line: '', area: '', branch: '', shuttle: ''
  });
  assert.deepEqual(filtered.restrictions.map(item => item.id), ['east', 'unknown']);
  for (const item of filtered.restrictions) {
    assert.deepEqual(item.spans[0].target_branches[target], ['Green-D']);
  }
});
