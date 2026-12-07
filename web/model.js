const zoneOffset = new Intl.DateTimeFormat('en-US', {
  timeZone: 'America/New_York', timeZoneName: 'shortOffset'
});
const easternDate = new Intl.DateTimeFormat('en-CA', {
  timeZone: 'America/New_York', year: 'numeric', month: '2-digit', day: '2-digit'
});

export function dayNumber(iso) {
  return Date.parse(iso + 'T00:00:00Z') / 86400000;
}

export function isoDay(number) {
  return new Date(number * 86400000).toISOString().slice(0, 10);
}

export function speedCoverage(dates, { from, to }) {
  return {
    observed: new Set((dates || []).filter(day => day >= from && day <= to)).size,
    total: dayNumber(to) - dayNumber(from) + 1
  };
}

export function bostonMidnight(iso) {
  const midnight = Date.parse(iso + 'T00:00:00Z');
  // 05:00 UTC is midnight or 1 AM in Boston, before the DST transition.
  const part = zoneOffset.formatToParts(midnight + 18000000).find(p => p.type === 'timeZoneName');
  return midnight / 1000 - Number(part.value.replace('GMT', '')) * 3600;
}

export function dateInBoston(seconds) {
  const fields = Object.fromEntries(easternDate.formatToParts(seconds * 1000).map(p => [p.type, p.value]));
  return [fields.year, fields.month, fields.day].join('-');
}

export function unionLength(ranges) {
  let length = 0;
  let last = -Infinity;
  for (const [start, end] of [...ranges].sort((a, b) => a[0] - b[0])) {
    if (end <= start) continue;
    length += Math.max(0, end - Math.max(start, last));
    last = Math.max(end, last);
  }
  return length;
}

export function median(values) {
  if (!values.length) return null;
  const sorted = [...values].sort((a, b) => a - b);
  const mid = Math.floor(sorted.length / 2);
  return sorted.length % 2 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
}

export function versionFor(versions, from, to, branch = '') {
  return versions.findLast(version => version.from <= to && version.to >= from
    && (!branch || version.branches?.includes(branch)));
}

function scopedTargets(span, scopeFor) {
  const target_branches = {};
  const areas = {};
  const passes = id => {
    const scope = scopeFor(id);
    if (scope === undefined) return false;
    const branches = span.target_branches[id] || [];
    const matches = scope === null ? branches : branches.filter(branch => scope.has(branch));
    if (scope !== null && !matches.length) return false;
    target_branches[id] = matches;
    areas[id] = span.areas[id] || [];
    return true;
  };
  const segments = span.segments.filter(passes);
  const stations = span.stations.filter(passes);
  if (!segments.length && !stations.length) return null;
  const branches = [...new Set(Object.values(target_branches).flat())];
  return { segments, stations, target_branches, areas, branches: branches.length ? branches : span.branches };
}

export function spanTargets(span, filters) {
  if (!span.segments.length && !span.stations.length) {
    if (filters.area || (filters.branch && !span.branches.includes(filters.branch))) return null;
    return filters.branch ? { branches: [filters.branch] } : {};
  }
  const branches = filters.branch ? new Set([filters.branch]) : null;
  return scopedTargets(span, id => !filters.area || (span.areas[id] || []).includes(filters.area) ? branches : undefined);
}

export function selectedView(view, groups) {
  const scope = new Map();
  for (const { ids, branch } of groups) for (const id of ids) {
    if (!branch) scope.set(id, null);
    else if (!scope.has(id)) scope.set(id, new Set([branch]));
    else scope.get(id)?.add(branch);
  }
  if (!scope.size) return view;
  function subset(rows) {
    return rows.flatMap(row => {
      const spans = row.spans.flatMap(span => {
        const targets = scopedTargets(span, id => scope.get(id));
        return targets ? [{ ...span, ...targets }] : [];
      });
      return spans.length ? [{ ...row, spans }] : [];
    });
  }
  return { ...view, events: subset(view.events), restrictions: subset(view.restrictions) };
}

export function comparisonApplies(row, spans, segments) {
  return spans?.some(span => {
    if (!span.segments.includes(row.segment) || (span.directions?.length && !span.directions.includes(row.direction))) {
      return false;
    }
    const branches = span.target_branches[row.segment] || [];
    if (branches.includes(row.service)) return true;
    if (row.service !== span.line || branches.length < 2) return false;
    const day = dateInBoston(span.start);
    const allBranches = versionFor(segments[row.segment] || [], day, day)?.branches;
    return Boolean(allBranches?.length && allBranches.every(branch => branches.includes(branch)));
  }) ?? false;
}

const trackDirections = { Red: ['SB', 'NB'], Orange: ['SB', 'NB'], Blue: ['WB', 'EB'], Green: ['WB', 'EB'] };
const compassDirections = new Set(['NB', 'SB', 'EB', 'WB']);

function alertOverlapDays(span) {
  const [start, end] = span.clipped || [span.start, span.end ?? span.start + 1];
  return [dayNumber(dateInBoston(start)), dayNumber(dateInBoston(end - 1)) + 1];
}

function restrictionOverlap(alert, item, slow, target, alertDays, slowDays) {
  if (alert.line !== item.line) return null;
  const left = Math.max(alertDays[0], slowDays[0]), right = Math.min(alertDays[1], slowDays[1]);
  if (left >= right || !(alert.segments.includes(target) && slow.segments.includes(target)
    || alert.stations.includes(target) && slow.stations.includes(target))) return null;
  const branches = (slow.target_branches[target] || []).filter(branch => alert.target_branches[target]?.includes(branch));
  if (!branches.length) return null;
  const track = (item.direction || '').trim().toUpperCase();
  const directions = (alert.directions || []).map(code => trackDirections[alert.line]?.[code]).filter(Boolean);
  // An unspecified direction is compatible with either track.
  if (directions.length && compassDirections.has(track) && !directions.includes(track)) return null;
  return { clipped: [left, right], branches };
}

export function coincides(event, item) {
  return event.spans.some(alert => {
    const alertDays = alertOverlapDays(alert);
    return item.spans.some(slow => {
      const slowDays = slow.clipped || [dayNumber(slow.from), dayNumber(slow.to)];
      return [...alert.segments, ...alert.stations].some(target =>
        restrictionOverlap(alert, item, slow, target, alertDays, slowDays));
    });
  });
}

export function eventsOverlappingRestriction(item, events) {
  const candidates = new Set(item.overlaps);
  return events.filter(event => candidates.has(event.id) && coincides(event, item));
}

export function filterData(data, filters) {
  const lower = bostonMidnight(filters.from);
  const upperDay = dayNumber(filters.to) + 1;
  const upper = bostonMidnight(isoDay(upperDay));
  const lowerDay = dayNumber(filters.from);
  const events = data.events.flatMap(event => {
    if (filters.type && event.type !== filters.type) return [];
    if (filters.shuttle && event.shuttle !== (filters.shuttle === 'yes')) return [];
    const spans = event.spans.flatMap(span => {
      if (filters.line && span.line !== filters.line) return [];
      if (!(span.start < upper && (span.end ?? span.start + 1) > lower)) return [];
      const targets = spanTargets(span, filters);
      if (!targets) return [];
      return [{ ...span, ...targets, clipped: span.end ? [Math.max(lower, span.start), Math.min(upper, span.end)] : null }];
    });
    return spans.length ? [{ ...event, spans }] : [];
  });
  const hasEventFilters = Boolean(filters.type || filters.shuttle);
  const eventRanges = new Map();
  if (hasEventFilters) {
    for (const event of events) for (const span of event.spans) {
      const days = alertOverlapDays(span);
      for (const target of [...span.segments, ...span.stations]) {
        if (!eventRanges.has(target)) eventRanges.set(target, []);
        eventRanges.get(target).push({ span, days });
      }
    }
  }
  const restrictions = data.restrictions.flatMap(item => {
    if (filters.line && item.line !== filters.line) return [];
    const spans = item.spans.flatMap(span => {
      const a = Math.max(lowerDay, dayNumber(span.from));
      const b = Math.min(upperDay, dayNumber(span.to));
      if (a >= b) return [];
      const targets = spanTargets(span, filters);
      if (!targets) return [];
      const slow = { ...span, ...targets, clipped: [a, b] };
      if (!hasEventFilters) return [slow];
      return [...slow.segments, ...slow.stations].flatMap(target =>
        (eventRanges.get(target) || []).flatMap(({ span: alert, days }) => {
          const overlap = restrictionOverlap(alert, item, slow, target, days, slow.clipped);
          if (!overlap) return [];
          return [{
            ...slow, ...overlap,
            segments: slow.segments.includes(target) ? [target] : [],
            stations: slow.stations.includes(target) ? [target] : [],
            target_branches: { [target]: overlap.branches }, areas: { [target]: slow.areas[target] || [] }
          }];
        }));
    });
    return spans.length ? [{ ...item, spans }] : [];
  });
  return { events, restrictions };
}

export function stats(view, targetIds, speedAvailable = true) {
  const knownSpans = view.events.map(event => event.spans.map(span => span.clipped).filter(Boolean));
  const missing = view.events.filter(event => event.spans.some(span => span.certainty === 'missing')).length;
  const estimated = view.events.filter(event => event.spans.some(span => span.end && ['estimated', 'unknown'].includes(span.certainty))).length;
  const withdrawn = view.events.filter(event => event.spans.some(span => span.certainty === 'withdrawn')).length;
  return {
    shutdowns: view.events.length,
    hours: unionLength(knownSpans.flat()) / 3600,
    median_hours: median(knownSpans.filter(ranges => ranges.length).map(ranges => unionLength(ranges) / 3600)),
    restriction_count: speedAvailable ? view.restrictions.length : null,
    restriction_days: speedAvailable ? unionLength(view.restrictions.flatMap(record => record.spans.map(span => span.clipped))) : null,
    medianClear: speedAvailable ? median(view.restrictions.map(record => record.days_to_clear).filter(n => n !== null)) : null,
    recurrences: speedAvailable ? view.restrictions.filter(record => Object.keys(record.recurs_after).some(
      id => (!targetIds.size || targetIds.has(id)) && record.spans.some(span => span.segments.includes(id))
    )).length : null,
    shuttleShare: view.events.length ? view.events.filter(event => event.shuttle).length / view.events.length : null,
    missing, estimated, withdrawn
  };
}

export function indexByTarget(view) {
  const index = new Map();
  for (const key of ['events', 'restrictions']) {
    for (const item of view[key]) {
      const targets = new Map();
      for (const span of item.spans) for (const id of [...span.segments, ...span.stations]) {
        if (!targets.has(id)) targets.set(id, []);
        targets.get(id).push(span);
      }
      for (const [id, spans] of targets) {
        if (!index.has(id)) index.set(id, { events: [], restrictions: [] });
        index.get(id)[key].push({ ...item, spans });
      }
    }
  }
  return index;
}

export function monthly(view, from, to) {
  const totals = [];
  const start = dayNumber(from), end = dayNumber(to);
  const months = new Map();
  for (let day = start; day <= end; day += 1) {
    const key = isoDay(day).slice(0, 7);
    if (!months.has(key)) months.set(key, { planned: new Set(), unplanned: new Set(), unknown: new Set() });
  }
  for (const event of view.events) for (const span of event.spans) {
    const a = Math.max(start, dayNumber(dateInBoston(span.start)));
    const b = Math.min(end, dayNumber(dateInBoston((span.end ?? span.start + 1) - 1)));
    for (let day = a; day <= b; day += 1) {
      months.get(isoDay(day).slice(0, 7))[event.type].add(event.id);
    }
  }
  for (const [month, buckets] of months) {
    totals.push({ month, ...Object.fromEntries(Object.entries(buckets).map(([key, values]) => [key, values.size])) });
  }
  return totals;
}
