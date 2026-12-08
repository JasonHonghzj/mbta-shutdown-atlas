export const colors = { Red: 'var(--route-red)', Orange: 'var(--route-orange)', Blue: 'var(--route-blue)', Green: 'var(--route-green)' };
export const lines = Object.keys(colors);
const L = globalThis.L;

function xy(coordinates) {
  return coordinates.map(([x, y]) => [y, x]);
}

function addLabel(group, name, center) {
  const text = document.createElement('span');
  text.textContent = name;
  const icon = L.divIcon({ className: 'map-area-label', html: text, iconSize: [0, 0] });
  L.marker(center, { icon, interactive: false, keyboard: false, pane: 'boundaries' }).addTo(group);
}

export function createMap(data, click, changeLanguage) {
  const map = L.map('map', { zoomSnap: .5, minZoom: 9, maxZoom: 17, scrollWheelZoom: true });
  map.createPane('boundaries').style.zIndex = 385;
  map.createPane('routes').style.zIndex = 420;
  map.createPane('stops').style.zIndex = 440;
  map.attributionControl.setPrefix(false);
  map.attributionControl.addAttribution('MassGIS · Boston Planning Department');
  const tiles = L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
    maxNativeZoom: 19, maxZoom: 19,
    attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a>'
  });
  const towns = L.layerGroup(), neighborhoods = L.layerGroup();
  const track = L.layerGroup().addTo(map);
  const stops = L.layerGroup().addTo(map);
  const labels = L.layerGroup().addTo(map);
  const withinBoston = L.latLngBounds([42.18, -71.28], [42.47, -70.99]);
  for (const feature of data.areas.features) {
    const town = feature.properties.level === 'town';
    const layer = L.geoJSON(feature, {
      pane: 'boundaries', interactive: false,
      style: town
        ? { color: 'var(--map-town-edge)', weight: 1, opacity: .7, fillColor: 'var(--map-town-fill)', fillOpacity: .37 }
        : { color: 'var(--map-neighborhood-edge)', weight: 1, opacity: .73, fillColor: 'var(--map-neighborhood-fill)', fillOpacity: .18, dashArray: '4 4' }
    }).addTo(town ? towns : neighborhoods);
    const center = layer.getBounds().getCenter();
    if (withinBoston.contains(center) && (town || feature.properties.name !== 'Harbor Islands')) {
      addLabel(town ? towns : neighborhoods, feature.properties.name, center);
    }
  }
  const bounds = L.latLngBounds(Object.values(data.stations).map(station => [station.point[1], station.point[0]]));
  map.fitBounds(bounds.pad(.025), { padding: [30, 28], animate: false });
  new ResizeObserver(() => map.invalidateSize({ debounceMoveend: true })).observe(map.getContainer());
  const updateLayers = (control, layer) => {
    const checkbox = document.getElementById(control);
    const update = () => checkbox.checked ? layer.addTo(map) : layer.removeFrom(map);
    checkbox.addEventListener('change', update);
    update();
  };
  updateLayers('towns', towns);
  updateLayers('neighborhoods', neighborhoods);
  updateLayers('basemap', tiles);
  const onZoom = () => {
    if (map.getZoom() >= 13.5) labels.addTo(map);
    else labels.removeFrom(map);
  };
  map.on('zoomend', onZoom);
  onZoom();
  changeLanguage(map);
  return { map, track, stops, labels, click };
}

export function fitSelection(view, selection, versions, stations) {
  const coordinates = selection.flatMap(id =>
    versions.has(id) ? xy(versions.get(id).coordinates) : stations[id] ? xy([stations[id].point]) : []);
  if (coordinates.length) view.map.fitBounds(L.latLngBounds(coordinates).pad(.16), {
    padding: [65, 55], maxZoom: 14,
    animate: !matchMedia('(prefers-reduced-motion: reduce)').matches
  });
}

export function drawMap(view, versions, ranks, stationHits, selected, layer, text, tooltip, data) {
  view.track.clearLayers();
  view.stops.clearLayers();
  view.labels.clearLayers();
  const thresholds = ranks.map(row => row[layer]).filter(Boolean).sort((a, b) => a - b);
  const low = thresholds[Math.floor(thresholds.length / 3)] || 0;
  const high = thresholds[Math.floor(thresholds.length * 2 / 3)] || 0;
  const values = new Map(ranks.map(row => [row.id, row[layer]]));
  const visibleStations = new Set();
  const order = [...versions].sort(([a], [b]) => Number(selected.has(a)) - Number(selected.has(b)));
  for (const [id, segment] of order) {
    const active = selected.has(id);
    const value = values.get(id);
    const rank = !value ? 0 : value <= low ? 1 : value <= high ? 2 : 3;
    const coordinates = xy(segment.coordinates);
    visibleStations.add(segment.a);
    visibleStations.add(segment.b);
    if (active) {
      L.polyline(coordinates, { pane: 'routes', interactive: false, color: 'var(--map-selected-edge)', weight: 12, opacity: .9 }).addTo(view.track);
      L.polyline(coordinates, { pane: 'routes', interactive: false, color: 'var(--map-selected-fill)', weight: 9, opacity: .95 }).addTo(view.track);
    }
    const line = L.polyline(coordinates, {
      pane: 'routes', color: colors[segment.line], weight: active ? 6 : [3, 4, 5.5, 7.5][rank],
      opacity: active ? 1 : [.45, .66, .87, .98][rank], dashArray: value === null ? '4 4' : null
    }).addTo(view.track);
    line.bindTooltip(() => tooltip(id, value, segment), { className: 'map-tip', sticky: true });
    line.on('click', () => view.click(id));
    L.polyline(coordinates, { pane: 'routes', color: '#fff', opacity: 0, weight: active ? 14 : 13 })
      .bindTooltip(() => tooltip(id, value, segment), { className: 'map-tip', sticky: true })
      .on('click', () => view.click(id)).addTo(view.track);
  }
  for (const id of new Set([...visibleStations, ...stationHits.keys()])) {
    const station = data.stations[id];
    if (!station) continue;
    const hits = stationHits.get(id);
    const count = (layer === 'restriction_days' ? hits?.restriction_count : hits?.shutdowns) || 0;
    const marker = L.circleMarker([station.point[1], station.point[0]], {
      pane: 'stops', radius: selected.has(id) ? 6 : count ? 4.5 : 2.1,
      interactive: Boolean(count), fillColor: count ? 'var(--map-closure-fill)' : 'var(--map-station-fill)', fillOpacity: 1,
      color: count ? 'var(--purple)' : 'var(--map-station-edge)', weight: count ? 2 : 1, opacity: .94
    }).addTo(view.stops);
    if (!count) {
      const label = document.createElement('span');
      label.textContent = station.name;
      const node = document.createElement('span');
      node.append(label);
      const icon = L.divIcon({ className: 'station-name', html: node, iconSize: [0, 0] });
      L.marker([station.point[1], station.point[0]], {
        icon, pane: 'stops', interactive: false, keyboard: false
      }).addTo(view.labels);
    } else {
      const tip = document.createElement('span');
      tip.textContent = station.name + ' · ' + text(layer === 'restriction_days' ? 'restrictions' : 'station');
      marker.bindTooltip(tip, { className: 'map-tip' }).on('click', () => view.click(id));
    }
  }
}
