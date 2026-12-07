import bisect
import csv
import re
import unicodedata
import zipfile
from collections import defaultdict
from datetime import date, timedelta

from shapely.geometry import LineString, Point, shape
from shapely.ops import substring

from .sources import atomic_json, read_json, zip_rows


BRANCHES = {
    "Red": ("Red-A", "Red-B"),
    "Orange": ("Orange",),
    "Blue": ("Blue",),
    "Green": ("Green-B", "Green-C", "Green-D", "Green-E"),
}
GTFS_ROUTES = {"Red", "Orange", "Blue", *BRANCHES["Green"]}


def parse_date(value):
    return date.fromisoformat(value) if "-" in value else date(int(value[:4]), int(value[4:6]), int(value[6:]))


def line_for(branch):
    return branch.split("-")[0]


def segment_id(branch, a, b):
    return ":".join((line_for(branch), *sorted((a, b))))


def normalize(value):
    value = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode().lower()
    value = value.replace("'", "")
    value = re.sub(r"\b(square|sq)\b", "sq", value)
    value = re.sub(r"\b(street|st)\b", "st", value)
    value = re.sub(r"\b(avenue|ave)\b", "ave", value)
    return re.sub(r"[^a-z0-9]+", " ", value).strip()


def shape_slice(a, b, line, positions):
    if line is None:
        return [a, b], "stops"
    left, right = positions
    if left == right:
        return [a, b], "stops"
    if max(line.interpolate(left).distance(Point(a)), line.interpolate(right).distance(Point(b))) > 0.001:
        return [a, b], "stops"
    sub = substring(line, left, right).simplify(0.000025)
    coordinates = [a, *sub.coords, b]
    return [[round(x, 6), round(y, 6)] for x, y in coordinates], "gtfs"


def filtered_rows(archive, member, column, values):
    with archive.open(member) as handle:
        header = next(handle).decode("utf-8-sig").strip().split(",")
        index = header.index(column)
        needles = {value.encode() for value in values}
        matches = (raw.decode("utf-8") for raw in handle if raw.split(b",", index + 1)[index].strip() in needles)
        for row in csv.reader(matches):
            yield dict(zip(header, row))


def parse_feed(path):
    with zipfile.ZipFile(path) as archive:
        patterns = defaultdict(list)
        for row in zip_rows(archive, "route_patterns.txt"):
            route = row["route_id"]
            if route not in GTFS_ROUTES or row["direction_id"] != "0":
                continue
            if route == "Red":
                name = row["route_pattern_name"].lower()
                route = "Red-A" if "ashmont" in name else "Red-B" if "braintree" in name else ""
            if route:
                patterns[route].append(row)
        representatives = {
            branch: min(rows, key=lambda row: (
                row.get("canonical_route_pattern") != "1", row["route_pattern_typicality"] != "1",
                int(row.get("route_pattern_sort_order") or 0),
            ))["representative_trip_id"] for branch, rows in patterns.items()
        }
        trips = {r["trip_id"]: r["shape_id"] for r in filtered_rows(
            archive, "trips.txt", "trip_id", representatives.values()
        )}
        stop_times = defaultdict(list)
        for row in filtered_rows(archive, "stop_times.txt", "trip_id", representatives.values()):
            stop_times[row["trip_id"]].append((int(row["stop_sequence"]), row["stop_id"]))
        shapes = defaultdict(list)
        for row in filtered_rows(archive, "shapes.txt", "shape_id", set(trips.values()) - {""}):
            shapes[row["shape_id"]].append((int(row["shape_pt_sequence"]), (
                float(row["shape_pt_lon"]), float(row["shape_pt_lat"]),
            )))
        stops = {r["stop_id"]: r for r in zip_rows(archive, "stops.txt")}

    paths, stations, segments = {}, {}, {}
    for branch, trip_id in sorted(representatives.items()):
        sequence = []
        for _, stop in sorted(stop_times[trip_id]):
            parent = stops[stop]["parent_station"] or stop
            if not sequence or sequence[-1] != parent:
                sequence.append(parent)
            row = stops[parent]
            stations[parent] = {
                "name": row["stop_name"],
                "point": [float(row["stop_lon"]), float(row["stop_lat"])],
            }
        if len(sequence) < 2:
            raise ValueError(f"{path.name}: no representative station sequence for {branch}")
        paths[branch] = sequence
        points = [point for _, point in sorted(shapes[trips.get(trip_id)])]
        line = LineString(points) if len(points) > 1 else None
        positions = [line.project(Point(stations[s]["point"])) if line is not None else None for s in sequence]
        for index, (a, b) in enumerate(zip(sequence, sequence[1:])):
            key = segment_id(branch, a, b)
            if key not in segments:
                points_a, points_b = stations[a]["point"], stations[b]["point"]
                coordinates, quality = shape_slice(points_a, points_b, line, positions[index:index + 2])
                segments[key] = {
                    "line": line_for(branch), "a": a, "b": b, "coordinates": coordinates,
                    "geometry": quality, "branches": [],
                }
            segments[key]["branches"].append(branch)
    expected = {branch for values in BRANCHES.values() for branch in values}
    if set(paths) != expected:
        raise ValueError(f"{path.name}: missing canonical branches: {sorted(expected - set(paths))}")
    stop_map = {sid: row["parent_station"] or sid for sid, row in stops.items()
                if (row["parent_station"] or sid) in stations}
    return {"paths": paths, "stations": stations, "segments": segments, "stop_map": stop_map}


def load_feed(cache, row):
    tag = row["feed_start_date"]
    url = row["archive_url"]
    raw = cache.get(f"gtfs-{tag}.zip", url, immutable=True)
    parsed = cache.directory / f"network-v1-{tag}.json"
    if parsed.exists() and parsed.stat().st_mtime >= raw.stat().st_mtime:
        return read_json(parsed)
    result = parse_feed(raw)
    atomic_json(parsed, result)
    return result


def path_segments(snapshot, branch, start, end):
    stations = snapshot["paths"].get(branch, [])
    if start not in stations or end not in stations:
        return []
    a, b = sorted((stations.index(start), stations.index(end)))
    return [segment_id(branch, left, right) for left, right in zip(stations[a:b], stations[a + 1:b + 1])]


def region_shapes(towns, neighborhoods):
    features = []
    for data, level, field in ((towns, "town", "TOWN"), (neighborhoods, "neighborhood", "name")):
        if data.get("type") != "FeatureCollection" or not data.get("features"):
            raise ValueError(f"Missing {level} GeoJSON features")
        for feature in data["features"]:
            name = feature["properties"][field]
            name = name.title() if level == "town" else name
            features.append({**feature, "properties": {"id": f"{level}:{name}", "name": name, "level": level}})
    return features


class Network:
    def __init__(self, feeds, features):
        self.feeds = sorted(feeds, key=lambda feed: feed[0])
        self.starts = [feed[0] for feed in self.feeds]
        self.features = features
        self.stations = {}
        self.segments = {}
        self.paths = defaultdict(list)
        shapes = [(f["properties"]["id"], shape(f["geometry"]).buffer(0)) for f in features]
        areas_cache = {}

        def regions(coordinates, station=False):
            key = tuple(tuple(point) for point in coordinates)
            if key not in areas_cache:
                geometry = Point(key[0]) if station else LineString(key)
                areas_cache[key] = [name for name, boundary in shapes
                                    if boundary.intersects(geometry)
                                    and (station or boundary.intersection(geometry).length > 1e-7)]
            return areas_cache[key]

        for start, end, snapshot in self.feeds:
            period = {"from": start.isoformat(), "to": end.isoformat()}
            for sid, station in snapshot["stations"].items():
                station["areas"] = regions([station["point"]], True)
                self.stations[sid] = station
            for sid, segment in snapshot["segments"].items():
                segment["areas"] = regions(segment["coordinates"])
                versions = self.segments.setdefault(sid, [])
                self._add_version(versions, period, segment)
            for branch, path in snapshot["paths"].items():
                self._add_version(self.paths[branch], period, {"stations": path})

    @staticmethod
    def _add_version(versions, period, value):
        if versions and all(versions[-1][key] == item for key, item in value.items()):
            prior_end = date.fromisoformat(versions[-1]["to"])
            if date.fromisoformat(period["from"]) <= prior_end + timedelta(days=1):
                versions[-1]["to"] = max(period["to"], versions[-1]["to"])
                return
        versions.append({**period, **value})

    def feed_at(self, day):
        index = bisect.bisect_right(self.starts, day) - 1
        if index >= 0 and self.feeds[index][1] >= day:
            return self.feeds[index]
        return None

    def at(self, day):
        feed = self.feed_at(day)
        return feed[2] if feed else None
