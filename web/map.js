export const colors = { Red: '#c63d44', Orange: '#af580b', Blue: '#1c699c', Green: '#217552' };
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
  const tiles = L.tileLayer('https://{s}.basemaps.cartocdn.com/light_all/{z}/{x}/{y}.png?key=cb1_5moi_1_58711311b3ade873fe7fe64f', {
    subdomains: 'abcd', maxZoom: 19, attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> · © <a href="https://carto.com/attributions">CARTO</a>'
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
        ? { color: '#9daea9', weight: 1, opacity: .7, fillColor: '#f5f6f0', fillOpacity: .37 }
        : { color: '#526e65', weight: 1, opacity: .73, fillColor: '#e0ebde', fillOpacity: .18, dashArray: '4 4' }
    }).addTo(town ? towns : neighborhoods);
    const center = layer.getBounds().getCenter();
    if (withinBoston.contains(center) && (town || feature.properties.name !== 'Harbor Islands')) {
      addLabel(town ? towns : neighborhoods, feature.properties.name, center);
    }
  }
  const bounds = L.latLngBounds(Object.values(data.stations).map(station => [station.point[1], station.point[0]]));
  map.fitBounds(bounds.pad(.025), { padding: [30, 28], animate: false });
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
      L.polyline(coordinates, { pane: 'routes', interactive: false, color: '#123a3c', weight: 12, opacity: .9 }).addTo(view.track);
      L.polyline(coordinates, { pane: 'routes', interactive: false, color: '#fff', weight: 9, opacity: .95 }).addTo(view.track);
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
      interactive: Boolean(count), fillColor: count ? '#faf6ff' : '#f6fbf8', fillOpacity: 1,
      color: count ? '#593b83' : '#526b70', weight: count ? 2 : 1, opacity: .94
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
