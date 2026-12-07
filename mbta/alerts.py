import re
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from functools import lru_cache
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from .network import BRANCHES, line_for, normalize, path_segments, segment_id
from .sources import SOURCES


EASTERN = ZoneInfo("America/New_York")
HEADER = "header_text.translation.text"
DESCRIPTION = "description_text.translation.text"
START = "active_period.start_timestamp"
END = "active_period.end_timestamp"
ROUTE = "informed_entity.route_id"
STOP = "informed_entity.stop_id"
DIRECTION = "informed_entity.direction_id"
ACTIVITIES = "informed_entity.activities"
TYPES = ("SHUTTLE", "SUSPENSION", "STATION_CLOSURE", "STOP_CLOSURE", "SERVICE_CHANGE")
PLANNED = re.compile(r"\b(track ?work|track (?:and tie|replacement|repairs?)|construction|demolition|upgrades?|inspections?|maintenance|renovations?|improvement project|planned work)\b", re.I)
UNPLANNED = re.compile(r"\b(disabled train|accident|medical emergency|police activity|police action|fire|signal (?:issues?|problems?)|overhead wire (?:issues?|problems?)|switch problems?|weather|power (?:issues?|outage)|temporarily suspended)\b", re.I)


def midnight(day):
    return int(datetime.combine(day, time.min, EASTERN).timestamp())


def local_day(timestamp):
    return datetime.fromtimestamp(timestamp, EASTERN).date()


def service_day(timestamp):
    value = datetime.fromtimestamp(timestamp, EASTERN)
    return value.date() - timedelta(days=1) if value.time() < time(3) else value.date()


def classify(row):
    text = row.get(HEADER) or ""
    cause, detail = row.get("cause"), row.get("cause_detail")
    if cause in {"CONSTRUCTION", "MAINTENANCE"} or detail in {"CONSTRUCTION", "MAINTENANCE"} or PLANNED.search(text):
        return "planned"
    if cause in {"ACCIDENT", "TECHNICAL_PROBLEM", "WEATHER", "POLICE_ACTIVITY", "MEDICAL_EMERGENCY"} or UNPLANNED.search(text):
        return "unplanned"
    return "unknown"


def route_branches(route):
    if not route:
        return set()
    if route in BRANCHES:
        return set(BRANCHES[route])
    return {route} if route in BRANCHES.get(line_for(route), ()) else set()


@lru_cache(maxsize=64)
def station_lookup(name_ids):
    lookup = defaultdict(set)
    extras = {
        "place-jfk": ["JFK", "JFK UMass", "JFK / UMass"],
        "place-mdftf": ["Medford Tufts", "Medford"],
        "place-brntn": ["Braintree"],
        "place-dwnxg": ["Downtown Crossing", "DTX"],
        "place-haecl": ["Haymarket"],
        "place-harsq": ["Harvard Square"],
        "place-pktrm": ["Park St"],
    }
    for sid, name in name_ids:
        names = {name, re.sub(r"\s+(?:Station|Stop)$", "", name, flags=re.I), *extras.get(sid, [])}
        for alias in names:
            if alias:
                lookup[normalize(alias)].add(sid)
    return lookup, re.compile(r"\b(?:" + "|".join(map(re.escape, sorted(lookup, key=lambda item: (-len(item), item)))) + r")\b")


def names_in(snapshot, text, branches):
    allowed = {sid for branch in branches for sid in snapshot["paths"].get(branch, [])}
    names = tuple(sorted((sid, snapshot["stations"][sid]["name"]) for sid in allowed))
    if not names:
        return []
    lookup, pattern = station_lookup(names)
    return [next(iter(ids)) for match in pattern.finditer(normalize(text))
            if len(ids := lookup[match.group()]) == 1]


def edges_between(snapshot, branches, a, b):
    return {sid for branch in branches for sid in path_segments(snapshot, branch, a, b)}


def stated_segments(snapshot, branches, header):
    after = re.split(r"\bbetween\b", header, flags=re.I, maxsplit=1)
    if len(after) != 2 or not re.search(r"replace|suspend|shuttle|no (?:train|service)|discontinued|operate", after[0], re.I):
        return set()
    corridor = re.split(r"[.;]\s|\b(?:due to|because|while|starting|from \d|for track)\b", after[1], maxsplit=1, flags=re.I)[0]
    stations = list(dict.fromkeys(names_in(snapshot, corridor, branches)))
    if len(stations) == 2:
        return edges_between(snapshot, branches, *stations)
    return set()


def match_tracker(network, contents):
    results = []
    for route, records in contents.items():
        line = route.title()
        if line not in BRANCHES:
            continue
        for record in records:
            try:
                start = date.fromisoformat(record["start_date"])
                end = date.fromisoformat(record["stop_date"])
            except (KeyError, ValueError, TypeError):
                continue
            if start > network.feeds[-1][1] or end < network.feeds[0][0]:
                continue
            snapshot = network.at(start) or network.at(end)
            segments = set()
            if snapshot:
                a = names_in(snapshot, record["start_station"], BRANCHES[line])
                b = names_in(snapshot, record["end_station"], BRANCHES[line])
                if len(a) == len(b) == 1:
                    segments = edges_between(snapshot, BRANCHES[line], a[0], b[0])
            source = record.get("alert") or ""
            parsed = urlparse(source)
            news = source if parsed.scheme == "https" and parsed.hostname in {"www.mbta.com", "mbta.com"} and "/news/" in parsed.path else ""
            results.append({
                "line": line, "from": start.isoformat(), "to": end.isoformat(),
                "a": record["start_station"], "b": record["end_station"], "segments": sorted(segments), "url": news,
            })
    return results


def tracker_candidates(tracker, line, start, end):
    first, last = service_day(start), service_day(max(start, (end or start) - 1))
    for record in tracker[line]:
        a, b = date.fromisoformat(record["from"]), date.fromisoformat(record["to"])
        if max(a, first) <= min(b, last) and abs((a - first).days) <= 1 and abs((b - last).days) <= 1:
            yield record


def locate(snapshot, branches, entities, row, station_only, corroboration):
    if not snapshot:
        return set(), set(), "route", set(branches)
    affected = defaultdict(set)
    for route, _, stop, _ in entities:
        station = snapshot["stop_map"].get(stop)
        if station:
            candidates = route_branches(route) if route else branches
            for branch in candidates:
                if station in snapshot["paths"].get(branch, ()):
                    affected[branch].add(station)
    text = row.get(HEADER) or ""
    if station_only:
        stations = set().union(*affected.values())
        if not stations:
            stations = set(names_in(snapshot, text, branches))
        return set(), stations, "station" if stations else "route", set(affected) if stations and affected else set(branches)

    edges = stated_segments(snapshot, branches, text)
    structured = {
        segment_id(branch, a, b) for branch, served in affected.items()
        for a, b in zip(snapshot["paths"][branch], snapshot["paths"][branch][1:]) if {a, b} <= served
    }
    if edges:
        method = "text"
    elif structured:
        edges, method = structured, "entities"
    else:
        alternatives = {tuple(item["segments"]) for item in corroboration if item["segments"]}
        named = set(names_in(snapshot, text, branches))
        if len(alternatives) == 1 and (named or classify(row) == "planned"):
            edges = set(next(iter(alternatives))) & snapshot["segments"].keys()
        method = "tracker" if edges else "route"
    eligible = {branch for edge in edges for branch in snapshot["segments"][edge]["branches"]} & set(branches)
    # Keep the branch scope on shared track. The segment is shared, but a B-branch
    # advisory does not become a closure on every route that runs over that track.
    return edges, set(), method, eligible or set(branches)


def alert_groups(path, lower, upper):
    columns = [
        "id", "effect", "effect_detail", "cause", "cause_detail", "duration_certainty",
        HEADER, DESCRIPTION, "service_effect_text.translation.text", "timeframe_text.translation.text",
        "recurrence_text.translation.text", "last_modified_timestamp", "created_timestamp", "closed_timestamp",
        START, END, ROUTE, STOP, DIRECTION, ACTIVITIES,
    ]
    records, withdrawn = defaultdict(dict), {}
    file = pq.ParquetFile(path)
    for batch in file.iter_batches(batch_size=120_000, columns=columns):
        table = pa.Table.from_batches([batch])
        active = pc.and_kleene(
                pc.less(table[START], upper),
                pc.or_kleene(pc.greater(table[END], lower), pc.greater_equal(table[START], lower)),
        )
        closures = pc.is_valid(table["closed_timestamp"])
        selected = pc.and_kleene(pc.is_in(table["effect_detail"], pa.array(TYPES)),
                                 pc.or_kleene(active, closures))
        for row in table.filter(selected).to_pylist():
            start = row[START]
            closed = row["closed_timestamp"]
            if closed and (row["id"] not in withdrawn or closed > withdrawn[row["id"]]):
                withdrawn[row["id"]] = closed
            if start is None or start >= upper or (start < lower and (row[END] or 0) <= lower):
                continue
            if row[ROUTE] and not route_branches(row[ROUTE]):
                continue
            group = records[row["id"]]
            modified = row["last_modified_timestamp"] or row["created_timestamp"] or 0
            existing = group.get(start)
            if existing is None or modified > existing[0]:
                group[start] = (modified, row, set())
            elif modified < existing[0]:
                continue
            elif (row[END] or 0) > (existing[1][END] or 0):
                group[start] = (modified, row, existing[2])
            group[start][2].add((row[ROUTE], row[DIRECTION], row[STOP], row[ACTIVITIES]))
    return records, withdrawn


def effective_end(start, scheduled_end, withdrawn, certainty):
    if withdrawn is not None and start >= withdrawn:
        return None
    if scheduled_end is None or scheduled_end <= start:
        return None, "missing"
    if withdrawn is not None and scheduled_end > withdrawn:
        return withdrawn, "withdrawn"
    return scheduled_end, (certainty or "unknown").lower()


def make_events(path, network, tracker_rows, first, last):
    tracker = defaultdict(list)
    for row in tracker_rows:
        tracker[row["line"]].append(row)
    events = []
    lower, upper = midnight(first), midnight(last + timedelta(days=1))
    groups, withdrawals = alert_groups(path, lower, upper)
    for alert_id, periods in groups.items():
        retained = {
            start: (modified, row, entities, result)
            for start, (modified, row, entities) in periods.items()
            if (result := effective_end(start, row[END], withdrawals.get(alert_id), row["duration_certainty"])) is not None
        }
        if not retained:
            continue
        modified, latest, _, _ = max(retained.values(), key=lambda value: value[0])
        header, desc = latest.get(HEADER) or "", latest.get(DESCRIPTION) or ""
        detail = latest["effect_detail"]
        if detail == "SERVICE_CHANGE" and not re.search(
            r"bypass|skip(?:ping)?|will (?:be closed|not stop)|suspend(?:ed)?|shuttle buses replac|no (?:train |rail )?service",
            header, re.I,
        ):
            continue
        station_only = detail in {"STATION_CLOSURE", "STOP_CLOSURE"} or (
            detail == "SERVICE_CHANGE" and bool(re.search(r"bypass|skip(?:ping)?|will (?:be closed|not stop)", header, re.I))
        )
        event = {
            "id": f"mbta-{alert_id}", "alert_ids": [alert_id], "type": classify(latest),
            "kind": "station" if station_only else "shutdown",
            "shuttle": detail == "SHUTTLE" or bool(re.search(r"\bshuttles?\b", " ".join((header, desc)), re.I)),
            "title": header.strip(), "description": desc.strip(), "cause": latest.get("cause_detail") or latest.get("cause"),
            "effect": detail, "recurrence": latest.get("recurrence_text.translation.text"),
            "timeframe": latest.get("timeframe_text.translation.text"), "source": SOURCES["alerts"],
            "announcements": [], "spans": [],
        }
        for start, (_, row, raw_entities, (end, certainty)) in sorted(retained.items()):
            snapshot = network.at(max(first, local_day(start)))
            if (end or start + 1) <= lower:
                continue
            branches = {branch for route, *_ in raw_entities for branch in route_branches(route)}
            if not branches and snapshot:
                station_ids = {snapshot["stop_map"].get(stop) for _, _, stop, _ in raw_entities}
                branches = {branch for branch, sequence in snapshot["paths"].items() if station_ids.intersection(sequence)}
            for line in sorted({line_for(branch) for branch in branches}):
                selected = {branch for branch in branches if line_for(branch) == line}
                entities = [item for item in raw_entities if not item[0] or line_for(item[0]) == line]
                corroboration = list(tracker_candidates(tracker, line, start, end))
                segments, stations, method, branch_scope = locate(snapshot, selected, entities, row, station_only, corroboration)
                if segments:
                    event["announcements"].extend(item["url"] for item in corroboration
                                                  if item["url"] and segments.intersection(item["segments"]))
                    if event["type"] == "unknown" and any(segments.intersection(item["segments"]) for item in corroboration):
                        event["type"] = "planned"
                area_map = {sid: snapshot["segments"][sid]["areas"] for sid in segments}
                area_map.update({sid: snapshot["stations"][sid]["areas"] for sid in stations})
                directions = [] if any(item[1] is None for item in entities) else sorted({item[1] for item in entities})
                target_branches = {sid: sorted(branch_scope.intersection(snapshot["segments"][sid]["branches"]))
                                   for sid in segments}
                target_branches.update({sid: sorted(branch for branch in branch_scope
                                                    if sid in snapshot["paths"][branch]) for sid in stations})
                event["spans"].append({
                    "start": start, "end": end, "certainty": certainty, "scheduled_end": row[END],
                    "line": line, "branches": sorted(branch_scope), "segments": sorted(segments),
                    "stations": sorted(stations), "locating": method, "areas": area_map,
                    "target_branches": target_branches, "directions": directions,
                })
        if event["spans"]:
            event["announcements"] = sorted(set(event["announcements"]))
            events.append((modified, event))
    return deduplicate(events)


def impact(span):
    return (span["line"], tuple(span["branches"]), tuple(span["segments"]),
            tuple(span["stations"]), tuple(span["directions"]))


def extent(event):
    spans = event["spans"]
    return min(s["start"] for s in spans), max(s["end"] or s["start"] for s in spans)


def is_revision(prior, current):
    a, b = extent(prior)
    c, d = extent(current)
    same_window = a == c and b == d
    titles = [normalize(re.sub(r"\bupdate\b", "", event["title"], flags=re.I)) for event in (prior, current)]
    if same_window and titles[0] and titles[0] == titles[1]:
        return True
    if not any(span["segments"] or span["stations"] for span in current["spans"]):
        return False
    if prior["type"] == current["type"] == "planned":
        old_ends = {s["scheduled_end"] for s in prior["spans"] if s["scheduled_end"]}
        new_ends = {s["scheduled_end"] for s in current["spans"] if s["scheduled_end"]}
        return c <= b + 2 * 3600 and bool(old_ends & new_ends) and (same_window or b > c or any(
            s["certainty"] == "withdrawn" for s in prior["spans"]))
    return same_window and prior["cause"] == current["cause"] and prior["effect"] == current["effect"]


def deduplicate(events):
    groups = defaultdict(list)
    for modified, event in sorted(events, key=lambda item: (extent(item[1])[0], item[0], item[1]["id"])):
        key = event["kind"], tuple(sorted({impact(span) for span in event["spans"]}))
        candidates = groups[key]
        match = next((index for index in range(len(candidates) - 1, -1, -1)
                      if is_revision(candidates[index][1], event)), None)
        if match is None:
            candidates.append((modified, event))
            continue
        older_modified, older = candidates[match]
        latest = dict(event if modified >= older_modified else older)
        latest["alert_ids"] = sorted(set(older["alert_ids"] + event["alert_ids"]))
        latest["announcements"] = sorted(set(older["announcements"] + event["announcements"]))
        latest["shuttle"] = event["shuttle"] or older["shuttle"]
        latest["id"] = f"mbta-{latest['alert_ids'][0]}"
        phases = {(span["start"], span["end"], span["certainty"], impact(span)): span
                  for span in older["spans"] + event["spans"]}
        latest["spans"] = sorted(phases.values(), key=lambda span: (span["start"], span["line"], span["end"] or 0))
        candidates[match] = max(older_modified, modified), latest
    return sorted((event for group in groups.values() for _, event in group),
                  key=lambda item: (item["spans"][0]["start"], item["id"]))
