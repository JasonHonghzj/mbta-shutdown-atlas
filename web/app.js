import { createMap, drawMap, fitSelection, colors, lines } from './map.js';
import { languages, translate } from './locale.js';
import { eventsOverlappingRestriction, filterData, indexByTarget, selectedView, speedCoverage, stats, versionFor } from './model.js';
import {
  downloadCsv, empty, eventDetails, h, readout, restrictionDetails, showComparison, showResults, showSources, showTrend
} from './view.js';

const $ = id => document.getElementById(id);
const filterKeys = ['from', 'to', 'line', 'branch', 'area', 'type', 'shuttle'];
const routes = { Red: ['Red-A', 'Red-B'], Orange: ['Orange'], Blue: ['Blue'], Green: ['Green-B', 'Green-C', 'Green-D', 'Green-E'] };
const allBranches = Object.values(routes).flat();
const fields = ['shutdowns', 'hours', 'restriction_days'];
const t = key => translate(state.locale, key);
const state = {
  locale: 'en', layer: 'shutdowns', mode: 'single', selection: [], filters: null,
  evidence: 'events', limit: 12, rankLimit: 12, open: new Set(), focused: '', corridor: ''
};
const defaultFilters = data => ({ from: data.from, to: data.to, line: '', branch: '', area: '', type: '', shuttle: '' });
let data, map, view, versions, ranks, scoped, speedWindow;

function name(id) {
  const version = versions?.get(id) || data.segments[id]?.at(-1);
  if (version) return data.stations[version.a].name + ' – ' + data.stations[version.b].name;
  return data.stations[id]?.name || id;
}

function optionList(select, options, selected) {
  select.replaceChildren(...options.map(([value, label]) => new Option(label, value)));
  select.value = options.some(([value]) => value === selected) ? selected : options[0]?.[0] || '';
}

function options(values) {
  return values.map(value => [value, t(value || 'all')]);
}

function localize() {
  document.documentElement.lang = state.locale;
  document.title = 'MBTA ' + t('atlas');
  $('language').value = state.locale;
  document.querySelectorAll('[data-i]').forEach(node => { node.textContent = t(node.dataset.i); });
  document.querySelector('nav').setAttribute('aria-label', t('explore'));
  if (map) setZoomLabels(map.map);
}

function setZoomLabels(leaflet) {
  const labels = {
    en: ['Zoom in', 'Zoom out'], 'zh-Hant': ['放大地圖', '縮小地圖'],
    'zh-Hans': ['放大地图', '缩小地图'], es: ['Acercar', 'Alejar']
  }[state.locale];
  [...leaflet.getContainer().querySelectorAll('.leaflet-control-zoom a')].forEach((anchor, index) => {
    anchor.title = labels[index];
    anchor.setAttribute('aria-label', labels[index]);
  });
}

function updateControls() {
  const filters = state.filters;
  const branches = (filters.line ? routes[filters.line] : allBranches).filter(branch => !lines.includes(branch));
  if (filters.branch && !branches.includes(filters.branch)) filters.branch = '';
  optionList($('line'), options(['', ...lines]), filters.line);
  optionList($('branch'), options(['', ...branches]), filters.branch);
  $('branch').disabled = branches.length === 0;
  optionList($('type'), options(['', 'planned', 'unplanned', 'unknown']), filters.type);
  optionList($('shuttle'), options(['', 'yes', 'no']), filters.shuttle);
  const activeAreas = new Set(Object.values(data.segments).flatMap(value => value.flatMap(v => v.areas)));
  Object.values(data.stations).forEach(station => station.areas.forEach(area => activeAreas.add(area)));
  const regions = data.areas.features.map(feature => feature.properties).filter(area => activeAreas.has(area.id));
  const select = $('area');
  select.replaceChildren(new Option(t('all'), ''));
  for (const [level, label] of [['town', 'towns'], ['neighborhood', 'neighborhoods']]) {
    const group = h('optgroup');
    group.label = t(label);
    for (const region of regions.filter(region => region.level === level).sort((a, b) => a.name.localeCompare(b.name))) {
      group.append(new Option(region.name, region.id));
    }
    select.append(group);
  }
  select.value = filters.area;
  for (const key of ['from', 'to']) {
    $(key).min = data.from;
    $(key).max = data.to;
    $(key).value = filters[key];
  }
}

function corridorPath(branch) {
  const { from, to } = state.filters;
  return versionFor(data.paths[branch] || [], from, to)?.stations || [];
}

function updateCorridor() {
  const available = allBranches.filter(branch => corridorPath(branch).length > 1);
  const branch = available.includes(state.corridor) ? state.corridor
    : (state.filters.branch || available.find(item => item.split('-')[0] === state.filters.line) || available[0]);
  state.corridor = branch;
  optionList($('corridor-branch'), options(available), branch);
  const path = corridorPath(branch);
  const stations = path.map(id => [id, data.stations[id].name]);
  optionList($('origin'), stations, $('origin').value || path[0]);
  optionList($('destination'), stations, $('destination').value || path.at(-1));
  $('corridor-form').querySelector('button').disabled = path.length < 2 || $('origin').value === $('destination').value;
}

function syncPressed(root, key, current) {
  $(root).querySelectorAll('button').forEach(button => button.setAttribute('aria-pressed', String(button.dataset[key] === current)));
}

function chosen() {
  return new Set(state.selection.flatMap(group => group.ids));
}

function groupLabel(group) {
  return group.endpoints ? t(group.branch) + ' · ' + group.endpoints.map(id => data.stations[id].name).join(' – ') : name(group.ids[0]);
}

function choose(id) {
  const found = state.selection.findIndex(group => !group.branch && group.ids.length === 1 && group.ids[0] === id);
  if (state.mode === 'compare') {
    if (found >= 0) state.selection.splice(found, 1);
    else state.selection.push({ ids: [id] });
  } else {
    state.selection = found === 0 && state.selection.length === 1 ? [] : [{ ids: [id] }];
  }
  state.focused = '';
  state.limit = 12;
  if (state.layer === 'restriction_days') state.evidence = 'restrictions';
  render();
}

function openEvidence(id, kind) {
  state.evidence = kind;
  state.focused = id;
  state.open.add(id);
  renderEvidence(context(chosen(), scoped));
  const node = [...$('evidence-content').querySelectorAll('details')].find(detail => detail.dataset.record === id);
  if (node) {
    node.querySelector('summary').focus({ preventScroll: true });
    node.scrollIntoView({ block: 'start', behavior: 'instant' });
  }
}

function context(selected, activeView) {
  return { data, t, name, locale: state.locale, filters: state.filters, selected,
    view: activeView, open: state.open, focused: state.focused, openEvidence,
    speedWindow, speedAvailable: speedWindow.observed > 0 };
}

function tab(root, dataKey, callback) {
  $(root).addEventListener('click', event => {
    const button = event.target.closest('button');
    if (button?.dataset[dataKey]) callback(button.dataset[dataKey]);
  });
}

function filterChanged(event) {
  const key = event.target.id;
  if (!filterKeys.includes(key)) return;
  const next = { ...state.filters, [key]: event.target.value, from: $('from').value, to: $('to').value };
  if (key === 'line') next.branch = '';
  if (!next.from || !next.to || next.from > next.to || next.from < data.from || next.to > data.to) {
    $('date-error').hidden = false;
    return;
  }
  $('date-error').hidden = true;
  state.filters = next;
  state.limit = 12;
  state.rankLimit = 12;
  state.focused = '';
  updateControls();
  updateCorridor();
  render();
}

function setup() {
  state.filters = defaultFilters(data);
  $('period').textContent = data.from + ' — ' + data.to;
  $('load-status').hidden = true;
  $('workspace').hidden = false;
  map = createMap(data, choose, setZoomLabels);
  updateControls();
  updateCorridor();
  $('filters').addEventListener('change', filterChanged);
  $('filters').addEventListener('submit', event => event.preventDefault());
  $('filters').addEventListener('reset', event => {
    event.preventDefault();
    state.filters = defaultFilters(data);
    state.limit = 12;
    state.rankLimit = 12;
    state.focused = '';
    $('date-error').hidden = true;
    updateControls();
    updateCorridor();
    render();
  });
  tab('layers', 'layer', layer => {
    state.layer = layer;
    state.rankLimit = 12;
    render();
  });
  tab('modes', 'mode', mode => { state.mode = mode; render(); });
  tab('evidence-tabs', 'evidence', kind => {
    state.evidence = kind;
    state.limit = 12;
    state.focused = '';
    renderEvidence(context(chosen(), scoped));
  });
  $('clear-selection').addEventListener('click', () => {
    state.selection = [];
    state.focused = '';
    state.limit = 12;
    render();
  });
  $('corridor-branch').addEventListener('change', event => {
    state.corridor = event.target.value;
    $('origin').value = '';
    $('destination').value = '';
    updateCorridor();
  });
  $('origin').addEventListener('change', updateCorridor);
  $('destination').addEventListener('change', updateCorridor);
  $('corridor-form').addEventListener('submit', event => {
    event.preventDefault();
    const branch = state.corridor;
    const path = corridorPath(branch);
    const endpoints = [$('origin').value, $('destination').value];
    const [a, b] = endpoints.map(id => path.indexOf(id)).sort((left, right) => left - right);
    if (a < 0 || a === b) return;
    const edges = path.slice(a, b).map((station, index) =>
      [branch.split('-')[0], ...[station, path[a + index + 1]].sort()].join(':'));
    if (!state.selection.some(group => group.branch === branch && group.ids.join() === edges.join())) {
      state.selection.push({ ids: edges, endpoints, branch });
    }
    state.focused = '';
    state.limit = 12;
    render();
    fitSelection(map, edges, versions, data.stations);
  });
  $('more-ranks').addEventListener('click', () => {
    state.rankLimit += 18;
    renderRanking(context(chosen(), scoped));
  });
  $('more-evidence').addEventListener('click', () => {
    state.limit += 12;
    renderEvidence(context(chosen(), scoped));
  });
  render();
}

function render() {
  const { from, to, line, branch, area, type, shuttle } = state.filters;
  speedWindow = speedCoverage(data.speed_coverage, state.filters);
  view = filterData(data, state.filters);
  versions = new Map(Object.entries(data.segments).flatMap(([id, history]) => {
    const candidates = history.filter(version => (!area || version.areas.includes(area)) && (!line || version.line === line));
    const active = versionFor(candidates, from, to, branch);
    return active ? [[id, active]] : [];
  }));
  const index = indexByTarget(view);
  const selected = chosen();
  scoped = selectedView(view, state.selection);
  const scopedIndex = selected.size ? indexByTarget(scoped) : index;
  const ctx = context(selected, scoped);
  ranks = [...versions].map(([id, version]) => {
    const values = (selected.has(id) ? scopedIndex : index).get(id);
    return { ...stats(values || empty, new Set([id]), ctx.speedAvailable), id, line: version.line };
  });
  ranks.sort((a, b) => b[state.layer] - a[state.layer] || name(a.id).localeCompare(name(b.id)));
  const stationHits = new Map([...index].filter(([id]) => data.stations[id]).map(([id, values]) =>
    [id, stats(values, new Set([id]), ctx.speedAvailable)]));
  const tooltip = (id, value) => h('span', name(id) + ' · '
    + (value == null ? t('noData') : readout(value, ctx) + ' ' + t(state.layer)));
  drawMap(map, versions, ranks, stationHits, selected, state.layer, t, tooltip, data);
  syncPressed('layers', 'layer', state.layer);
  syncPressed('modes', 'mode', state.mode);
  $('corridor-form').hidden = state.mode !== 'corridor';
  $('mode-hint').textContent = t(state.mode + 'Hint');
  $('clear-selection').disabled = !selected.size;
  renderLegend(fields.includes(state.layer) && (type || shuttle), ctx.speedAvailable);
  const totals = stats(scoped, selected, ctx.speedAvailable);
  $('speed-coverage').textContent = t('speedCoverageWindow')
    .replace('{observed}', readout(speedWindow.observed, ctx)).replace('{total}', readout(speedWindow.total, ctx));
  $('headline-stats').replaceChildren(...[
    ['events', totals.shutdowns], ['hours', totals.hours], ['restriction_days', totals.restriction_days],
    ['tracks', selected.size ? [...selected].filter(id => versions.has(id)).length : versions.size]
  ].map(([key, value]) => {
    const span = h('span');
    span.append(h('strong', value == null ? t('noData') : readout(value, ctx)), t(key));
    return span;
  }));
  const named = state.selection.map(group => ({ ...group, name: groupLabel(group) }));
  $('selections').replaceChildren(...named.map((group, index) => {
    const row = h('div', '', 'selection-row');
    row.append(h('strong', group.name));
    const remove = h('button', t('remove'), 'text-button');
    remove.type = 'button';
    remove.setAttribute('aria-label', t('remove') + ' · ' + group.name);
    remove.addEventListener('click', () => { state.selection.splice(index, 1); state.focused = ''; render(); });
    row.append(remove);
    return row;
  }));
  $('comparison-section').hidden = !selected.size;
  if (selected.size) showComparison($('comparison'), named, ctx, view);
  renderRanking(ctx);
  showTrend($('trend-content'), $('trend-legend'), scoped, ctx);
  renderEvidence(ctx);
  showResults($('results-content'), ctx);
  showSources($('source-content'), ctx);
}

function renderLegend(eventFilters, speedAvailable) {
  const swatches = h('div', '', 'swatches');
  for (const [label, opacity, height] of [['zero', .45, 2], ['low', .72, 4], ['high', 1, 7]]) {
    const item = h('span');
    const bar = h('i', '', 'swatch');
    bar.style.cssText = 'background:var(--map-swatch);opacity:' + opacity + ';height:' + height + 'px';
    item.append(bar, t(label));
    swatches.append(item);
  }
  const station = h('p', '', 'legend-item');
  station.append(h('i', '', 'station-swatch'), t(state.layer === 'restriction_days' ? 'restrictions' : 'station'));
  $('legend').replaceChildren(h('strong', t(state.layer)));
  if (state.layer === 'restriction_days' && !speedAvailable) {
    $('legend').append(h('p', t('noSpeedData')));
  } else {
    $('legend').append(swatches, station);
    if (eventFilters && state.layer === 'restriction_days') $('legend').append(h('p', t('restrictionFilter')));
  }
  $('line-legend').replaceChildren(...lines.map(line => {
    const item = h('span', '', 'legend-item');
    const dot = h('i', '', 'swatch');
    dot.style.background = colors[line];
    item.append(dot, t(line));
    return item;
  }));
}

function renderRanking(ctx) {
  $('rank-metric').textContent = t(state.layer);
  if (state.layer === 'restriction_days' && !ctx.speedAvailable) {
    $('rank-list').replaceChildren(h('li', t('noSpeedData'), 'empty'));
    $('more-ranks').hidden = true;
    return;
  }
  const active = document.activeElement?.dataset.rank;
  $('rank-list').replaceChildren(...ranks.slice(0, state.rankLimit).map((row, index) => {
    const li = h('li');
    const button = h('button');
    button.type = 'button';
    button.dataset.rank = row.id;
    button.setAttribute('aria-pressed', String(ctx.selected.has(row.id)));
    const title = h('span', name(row.id), 'rank-body');
    const route = h('small');
    const dot = h('i', '', 'route-dot');
    dot.style.background = colors[row.line];
    route.append(dot, t(row.line));
    title.append(route);
    button.append(h('span', String(index + 1), 'rank-no'), title, h('span', readout(row[state.layer], ctx), 'rank-value'));
    button.addEventListener('click', () => choose(row.id));
    li.append(button);
    return li;
  }));
  if (!ranks.length) $('rank-list').append(h('li', t('noSegment'), 'empty'));
  if (active) [...$('rank-list').querySelectorAll('button')].find(node => node.dataset.rank === active)?.focus({ preventScroll: true });
  $('more-ranks').textContent = t('more') + ' · ' + Math.max(0, ranks.length - state.rankLimit);
  $('more-ranks').hidden = ranks.length <= state.rankLimit;
}

function renderEvidence(ctx) {
  syncPressed('evidence-tabs', 'evidence', state.evidence);
  const items = state.evidence === 'events'
    ? [...ctx.view.events].sort((a, b) => b.spans[0].start - a.spans[0].start)
    : [...ctx.view.restrictions].sort((a, b) => b.spans[0].from.localeCompare(a.spans[0].from));
  const visible = items.slice(0, state.limit);
  let outside = false;
  if (state.focused && !visible.some(item => item.id === state.focused)) {
    const matching = items.find(item => item.id === state.focused);
    const item = matching || data[state.evidence].find(item => item.id === state.focused);
    outside = Boolean(item && !matching);
    if (item) visible.unshift(item);
  }
  const renderRecord = state.evidence === 'events' ? eventDetails : restrictionDetails;
  $('evidence-content').replaceChildren(
    ...(outside ? [h('p', t('fullRecord'), 'method')] : []),
    ...visible.map(item => renderRecord(item, ctx)),
    ...(!visible.length ? [h('p', t(state.evidence === 'restrictions' && !ctx.speedAvailable ? 'noSpeedData' : 'noEvents'), 'empty')] : [])
  );
  $('more-evidence').textContent = t('more') + ' · ' + Math.max(0, items.length - state.limit);
  $('more-evidence').hidden = items.length <= state.limit;
  const exports = [
    ['exportEvents', () => downloadCsv('mbta-filtered-events.csv',
      ['id', 'alert_ids', 'type', 'kind', 'shuttle', 'title', 'cause', 'source', 'announcements', 'spans'], ctx.view.events)],
    ['exportSegments', () => downloadCsv('mbta-filtered-segments.csv',
      ['id', 'name', 'line', 'shutdowns', 'hours', 'median_hours', 'restriction_days', 'restriction_count', 'recurrences',
        'speed_source_days', 'speed_window_days'],
      ranks.filter(row => !ctx.selected.size || ctx.selected.has(row.id)).map(row => ({
        ...row, name: name(row.id), speed_source_days: ctx.speedWindow.observed, speed_window_days: ctx.speedWindow.total
      })))],
    ['exportRestrictions', () => downloadCsv('mbta-filtered-restrictions.csv',
      ['id', 'line', 'direction', 'location', 'reported', 'cleared', 'speed', 'reason', 'source', 'spans', 'overlaps'],
      ctx.view.restrictions.map(item => ({
        ...item, overlaps: eventsOverlappingRestriction(item, ctx.view.events).map(event => event.id).sort()
      })))]
  ];
  $('exports').replaceChildren(...exports.map(([label, fn]) => {
    const button = h('button', t(label), 'text-button record-link');
    button.type = 'button';
    button.addEventListener('click', fn);
    return button;
  }));
}

$('language').addEventListener('change', event => {
  state.locale = languages.includes(event.target.value) ? event.target.value : 'en';
  localize();
  if (data && map) {
    updateControls();
    updateCorridor();
    render();
  }
});

localize();
try {
  const response = await fetch('data/dataset.json', { cache: 'no-cache' });
  if (!response.ok) throw new Error('Dataset HTTP ' + response.status);
  data = await response.json();
  setup();
} catch (error) {
  console.error(error);
  $('workspace').hidden = true;
  const status = $('load-status');
  status.hidden = false;
  status.dataset.i = 'loadError';
  status.textContent = t('loadError');
}
