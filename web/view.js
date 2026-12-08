import { coincides, comparisonApplies, dateInBoston, dayNumber, eventsOverlappingRestriction, isoDay, monthly, selectedView, stats } from './model.js';

export const empty = { events: [], restrictions: [] };
const categoryColors = {
  planned: 'var(--trend-planned)', unplanned: 'var(--trend-unplanned)', unknown: 'var(--trend-unknown)'
};

export function h(tag, text = '', className = '') {
  const element = document.createElement(tag);
  if (text !== '') element.textContent = text;
  if (className) element.className = className;
  return element;
}

export function link(url, label, external = false) {
  const element = h('a', label);
  const parsed = new URL(url, document.baseURI);
  if (['http:', 'https:'].includes(parsed.protocol)) element.href = parsed.href;
  if (external) {
    element.target = '_blank';
    element.rel = 'noopener noreferrer';
  }
  return element;
}

export function table(headers, rows) {
  const wrapper = h('div', '', 'table-scroll');
  const grid = h('table', '', 'data-table');
  const thead = grid.createTHead().insertRow();
  for (const header of headers) {
    const cell = h('th', header);
    cell.scope = 'col';
    thead.append(cell);
  }
  const body = grid.createTBody();
  for (const row of rows) {
    const output = body.insertRow();
    for (const item of row) {
      const cell = output.insertCell();
      cell.append(item instanceof Node ? item : String(item ?? '—'));
    }
  }
  wrapper.append(grid);
  return wrapper;
}

export function readout(value, ctx, signed = false) {
  if (value == null) return '—';
  return new Intl.NumberFormat(ctx.locale, {
    maximumFractionDigits: 1, signDisplay: signed ? 'exceptZero' : 'auto'
  }).format(value);
}

export function percentage(value, ctx) {
  return value == null ? '—' : new Intl.NumberFormat(ctx.locale, { style: 'percent', maximumFractionDigits: 1 }).format(value);
}

function styleKey(label, color) {
  const output = h('span', '', 'legend-item');
  const dot = h('i', '', 'swatch');
  dot.style.background = color;
  output.append(dot, label);
  return output;
}

export function showTrend(content, legend, view, ctx) {
  const { t, filters, locale } = ctx;
  legend.replaceChildren(...Object.entries(categoryColors).map(([key, color]) => styleKey(t(key), color)));
  if (!view.events.length) {
    content.replaceChildren(h('p', t('noEvents'), 'empty'));
    return;
  }
  const data = monthly(view, filters.from, filters.to);
  const peak = Math.max(1, ...data.map(row => row.planned + row.unplanned + row.unknown));
  const grid = h('div', '', 'trend-grid');
  for (const row of data) {
    const date = new Date(row.month + '-15T12:00:00Z');
    const month = new Intl.DateTimeFormat(locale, { month: 'short', timeZone: 'UTC' }).format(date);
    const monthFull = new Intl.DateTimeFormat(locale, { month: 'long', year: 'numeric', timeZone: 'UTC' }).format(date);
    const title = monthFull + ' · ' + Object.keys(categoryColors).map(key => t(key) + ' ' + row[key]).join(' · ');
    const column = h('div', '', 'trend-column');
    column.setAttribute('role', 'img');
    column.setAttribute('aria-label', title);
    column.title = title;
    const stack = h('div', '', 'stack');
    for (const [key, color] of Object.entries(categoryColors)) {
      const swatch = h('span');
      swatch.style.cssText = 'height:' + (100 * row[key] / peak) + 'px;background:' + color;
      stack.append(swatch);
    }
    column.append(stack, h('small', row.month.endsWith('-01') ? row.month.slice(0, 4) : month));
    grid.append(column);
  }
  content.replaceChildren(grid);
}

function addInfo(parent, tag, label, value) {
  const output = h(tag);
  output.append(h('strong', label), ' · ' + value);
  parent.append(output);
}

function timestamp(value, ctx) {
  return new Intl.DateTimeFormat(ctx.locale, {
    dateStyle: 'medium', timeStyle: 'short', timeZone: 'America/New_York'
  }).format(value * 1000);
}

function direction(line, value, ctx) {
  const codes = ['Red', 'Orange'].includes(line.split('-')[0]) ? ['South', 'North'] : ['West', 'East'];
  const compass = { NB: 'North', SB: 'South', EB: 'East', WB: 'West' };
  const key = compass[value] || codes[value];
  return key ? ctx.t(key) : value ?? '—';
}

function performanceValue(metrics, ctx) {
  if (!metrics) return '—';
  return [readout(metrics.before, ctx), ' → ', readout(metrics.after, ctx), ' ', ctx.t('seconds'),
    ' (', readout(metrics.delta, ctx, true), '), n=', metrics.before_n, ' / ', metrics.after_n].join('');
}

export function comparisonTable(records, ctx, showEvent = false) {
  if (!records.length) return h('p', ctx.t('noPerformance'), 'empty');
  const headers = ['segment', 'lineBranch', 'direction', 'travel', 'headway'];
  if (showEvent) headers.unshift('events');
  return table(headers.map(ctx.t), records.map(record => {
    const row = [
      ctx.name(record.segment), ctx.t(record.service), direction(record.service, record.direction, ctx),
      performanceValue(record.travel, ctx), performanceValue(record.headway, ctx)
    ];
    if (showEvent) row.unshift(evidenceLink(record.event, record.event, 'events', ctx));
    return row;
  }));
}

function evidenceLink(id, text, kind, ctx) {
  const button = h('button', text, 'text-button record-link');
  button.type = 'button';
  button.addEventListener('click', () => ctx.openEvidence(id, kind));
  return button;
}

function sectionOpen(id, open, focused) {
  return open.has(id) || focused === id;
}

export function eventDetails(event, ctx) {
  const { t, view, focused, open, data } = ctx;
  const output = h('details', '', 'event');
  output.dataset.record = event.id;
  output.open = sectionOpen(event.id, open, focused);
  output.addEventListener('toggle', () => output.open ? open.add(event.id) : open.delete(event.id));
  const headline = h('summary');
  headline.append(h('strong', event.title || event.id));
  const spans = event.spans;
  const start = Math.min(...spans.map(span => span.start));
  headline.append(h('small', [
    [...new Set(spans.map(span => t(span.line)))].join(' / '), dateInBoston(start),
    t(event.type), event.kind === 'station' ? t('station') : t('shutdowns'),
    t('shuttle') + ' ' + t(event.shuttle ? 'yes' : 'no')
  ].join(' · ')));
  const body = h('div', '', 'event-body');
  if (event.description) body.append(h('p', event.description));
  if (event.cause) addInfo(body, 'p', t('reason'), event.cause);
  if (event.recurrence) addInfo(body, 'p', t('effective'), event.recurrence);
  body.append(h('h3', t('effective')));
  const intervals = h('ul');
  for (const span of spans) {
    const targets = [...span.segments, ...span.stations].map(ctx.name).join(' / ');
    const certainty = span.end ? span.certainty === 'withdrawn' ? t('withdrawn')
      : span.certainty === 'known' ? '' : t('estimated') : t('missing');
    const method = span.locating === 'route' ? t('routeOnly') : t(span.locating);
    intervals.append(h('li', [
      timestamp(span.start, ctx) + (span.end ? ' → ' + timestamp(span.end, ctx) : ''),
      certainty, t('direction') + ' ' + (span.directions.length
        ? span.directions.map(value => direction(span.line, value, ctx)).join(', ') : t('both')), method, targets
    ].filter(Boolean).join(' · ')));
  }
  body.append(intervals);
  const sources = h('div', '', 'inline-links');
  sources.append(link(event.source, t('original') + ' · ' + event.alert_ids.join(', '), true));
  event.announcements.forEach(url => sources.append(link(url, t('notice'), true)));
  body.append(sources);
  const related = view.restrictions.filter(item => item.overlaps.includes(event.id) && coincides(event, item));
  if (related.length) {
    const overlaps = h('div', '', 'inline-links');
    overlaps.append(h('span', t('overlapRestrictions')));
    related.slice(0, 5).forEach(item => overlaps.append(evidenceLink(item.id, item.official_id, 'restrictions', ctx)));
    body.append(overlaps);
  }
  if (event.kind === 'shutdown') {
    body.append(h('h3', t('beforeAfter')));
    const eventSpans = view.events.find(item => item.id === event.id)?.spans;
    const matching = data.comparisons.filter(row => row.event === event.id
      && comparisonApplies(row, eventSpans, data.segments));
    body.append(comparisonTable(matching, ctx));
  }
  output.append(headline, body);
  return output;
}

export function restrictionDetails(item, ctx) {
  const { t, view, focused, open } = ctx;
  const output = h('details', '', 'event');
  output.dataset.record = item.id;
  output.open = sectionOpen(item.id, open, focused);
  output.addEventListener('toggle', () => output.open ? open.add(item.id) : open.delete(item.id));
  const headline = h('summary');
  headline.append(h('strong', item.location || item.official_id));
  headline.append(h('small', [t(item.line), item.speed, item.id, item.reason].filter(Boolean).join(' · ')));
  const body = h('div', '', 'event-body');
  for (const [label, value] of [
    ['startReported', item.reported], ['endCleared', item.cleared], ['direction', direction(item.line, item.direction, ctx)],
    ['distance', readout(item.miles, ctx)], ['daysToClear', readout(item.days_to_clear, ctx)]
  ]) addInfo(body, 'p', t(label), value || '—');
  body.append(h('h3', t('effective')));
  const periods = h('ul');
  const seen = new Set();
  for (const span of item.spans) {
    const a = span.clipped ? isoDay(span.clipped[0]) : span.from;
    const b = isoDay((span.clipped?.[1] ?? dayNumber(span.to)) - 1);
    const names = [...span.segments, ...span.stations].map(ctx.name);
    const text = [a === b ? a : a + ' → ' + b, names.length ? names.join(' / ') : t('routeOnly')].join(' · ');
    if (!seen.has(text)) periods.append(h('li', text));
    seen.add(text);
  }
  body.append(periods);
  const matchedEvents = eventsOverlappingRestriction(item, view.events);
  if (matchedEvents.length) {
    const group = h('div', '', 'inline-links');
    group.append(h('span', t('overlap')));
    matchedEvents.forEach(event => group.append(evidenceLink(event.id, event.id, 'events', ctx)));
    body.append(group);
  }
  const targets = new Set(item.spans.flatMap(span => span.segments));
  const prior = Object.entries(item.recurs_after).filter(([sid]) => targets.has(sid));
  if (prior.length) {
    const group = h('div', '', 'inline-links');
    group.append(h('span', t('recurrence')));
    [...new Set(prior.map(([, id]) => id))].forEach(id => group.append(evidenceLink(id, id, 'restrictions', ctx)));
    body.append(group);
  }
  body.append(link(item.source, t('official'), true));
  output.append(headline, body);
  return output;
}

export function showComparison(output, selectedViews, ctx, baseView) {
  const { t, data, view } = ctx;
  const metrics = ['shutdowns', 'hours', 'median_hours', 'restriction_count', 'restriction_days', 'recurrences',
    'medianClear', 'shuttleShare', 'missing', 'estimated', 'withdrawn'];
  const rows = selectedViews.map(group => {
    const targets = new Set(group.ids);
    const groupView = selectedView(baseView, [group]);
    return { group, measures: stats(groupView, targets, ctx.speedAvailable) };
  });
  const affected = new Map(view.events.map(event => [event.id, event.spans]));
  const comparisons = data.comparisons.filter(row => comparisonApplies(row, affected.get(row.event), data.segments));
  const items = rows.map(({ group, measures }) => [group.name, ...metrics.map(metric => {
    if (!ctx.speedAvailable && ['restriction_count', 'restriction_days', 'recurrences', 'medianClear'].includes(metric)) {
      return t('noData');
    }
    if (metric === 'shuttleShare') return percentage(measures[metric], ctx);
    if (['estimated', 'missing', 'withdrawn'].includes(metric) && measures.shutdowns) {
      return percentage(measures[metric] / measures.shutdowns, ctx);
    }
    return readout(measures[metric], ctx);
  })]);
  output.replaceChildren(
    table(['segment', ...metrics].map(t), items),
    h('p', t('selectedCoverage'), 'method'),
    h('h3', t('beforeAfter'), 'comparison-subtitle'),
    h('p', t('pairedMethod'), 'method'),
    comparisonTable(comparisons.slice(0, 12), ctx, true)
  );
  if (comparisons.length > 12) {
    const details = h('details', '', 'more-comparisons');
    details.append(h('summary', t('more') + ' · ' + (comparisons.length - 12)), comparisonTable(comparisons.slice(12), ctx, true));
    output.append(details);
  }
}

export function showResults(output, ctx) {
  const { data, t } = ctx;
  const result = data.summary;
  const grid = h('div', '', 'results-grid');
  for (const metric of ['shutdowns', 'hours', 'restriction_days']) {
    const block = h('div');
    block.append(h('h3', t(metric)));
    const ordered = h('ol');
    for (const row of result.rankings[metric].slice(0, 3)) {
      const item = h('li', t(row.line) + ' · ' + ctx.name(row.segment) + ' · ' + readout(row[metric], ctx));
      ordered.append(item);
    }
    block.append(metric === 'restriction_days' && !data.speed_coverage?.length
      ? h('p', t('noSpeedData'), 'empty') : ordered);
    grid.append(block);
  }
  const drivers = h('div', '', 'results-grid');
  for (const row of result.rankings.hours.slice(0, 3)) {
    const block = h('div');
    block.append(h('h3', ctx.name(row.segment)));
    block.append(h('p', [t('short') + ' ' + row.short_events, t('long') + ' ' + row.long_events,
      t('restriction_days') + ' ' + (row.restriction_days == null ? t('noData') : readout(row.restriction_days, ctx))].join(' · ')));
    const links = h('div', '', 'inline-links');
    for (const id of row.largest_event_ids) links.append(evidenceLink(id, id, 'events', ctx));
    block.append(links);
    drivers.append(block);
  }
  const q = result.quality;
  const quality = table([t('quality'), t('coverage')], [
    ['routeOnly', q.route_only, q.events], ['missing', q.missing_end, q.events],
    ['estimated', q.estimated_end, q.events], ['withdrawn', q.withdrawn, q.events],
    ['matchedEvents', q.compared, q.segment_shutdowns],
    ['trackerMatched', q.tracker_matched, q.tracker_total], ['trackerPartial', q.tracker_partial, q.tracker_total]
  ].map(([key, n, d]) => [t(key), n + '/' + d + ' · ' + percentage(d ? n / d : null, ctx)]));
  const reopening = table(['segment', 'travel', 'headway', 'metricsCount', 'mixed'].map(t), result.reopening.map(row => [
    ctx.name(row.segment), readout(row.travel, ctx, true) + ' ' + t('seconds'),
    readout(row.headway, ctx, true) + ' ' + t('seconds'), row.comparisons, row.mixed ? t('yes') : '—'
  ]));
  output.replaceChildren(
    h('p', t('summaryCoverage') + ' · ' + data.from + ' → ' + data.to, 'method'), grid,
    h('h3', t('drivers'), 'comparison-subtitle'), drivers,
    h('h3', t('beforeAfter'), 'comparison-subtitle'),
    result.reopening.length ? reopening : h('p', t('noPerformance'), 'empty'),
    h('p', t('pairedMethod'), 'method'), h('h3', t('quality'), 'comparison-subtitle'), quality
  );
}

export function showSources(output, ctx) {
  const { data, t } = ctx;
  const links = h('div', '', 'inline-links');
  for (const [file, label] of Object.entries({
    events: 'exportEvents', segments: 'exportSegments', restrictions: 'exportRestrictions',
    comparisons: 'exportPerformance', monthly: 'exportMonthly', 'tracker-audit': 'audit'
  })) {
    const anchor = link('data/' + file + '.csv', t(label));
    anchor.download = '';
    links.append(anchor);
  }
  output.replaceChildren(
    h('p', t('updated') + ' · ' + timestamp(Date.parse(data.updated) / 1000, ctx), 'method'),
    table([t('source'), t('coverage')], data.sources.map(source => {
      const key = ['tracker', 'towns', 'neighborhoods'].includes(source.key) ? source.key + 'Source' : source.key;
      const range = source.coverage;
      return [link(source.url, t(key), true),
        range ? range.from + ' → ' + range.to + (source.key === 'speed' ? ' · ' + range.days + ' ' + t('days') : '') : '—'];
    })),
    h('p', t('method'), 'method'), links
  );
}

export function downloadCsv(name, columns, rows) {
  function cell(value) {
    if (typeof value === 'object' && value !== null) value = JSON.stringify(value);
    if (typeof value === 'string' && /^\s*[=+@-]/.test(value)) value = "'" + value;
    return '"' + String(value ?? '').replaceAll('"', '""') + '"';
  }
  const records = [columns, ...rows.map(row => columns.map(key => row[key]))];
  const blob = new Blob(['\uFEFF' + records.map(row => row.map(cell).join(',')).join('\r\n')], { type: 'text/csv;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const anchor = link(url, '');
  anchor.href = url;
  anchor.download = name;
  anchor.click();
  setTimeout(() => URL.revokeObjectURL(url), 5000);
}
