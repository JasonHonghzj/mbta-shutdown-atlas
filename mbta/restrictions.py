import csv
import math
import zipfile
from collections import defaultdict
from datetime import date, timedelta

from .alerts import local_day
from .network import BRANCHES, path_segments
from .sources import SOURCES, zip_rows


DAY = timedelta(days=1)
TRACK_DIRECTIONS = {"Red": ("SB", "NB"), "Orange": ("SB", "NB"),
                    "Blue": ("WB", "EB"), "Green": ("WB", "EB")}
COMPASS_DIRECTIONS = {"NB", "SB", "EB", "WB"}


def speed_rows(path):
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as archive:
            for member in sorted(name for name in archive.namelist() if name.lower().endswith(".csv")):
                yield from zip_rows(archive, member)
    else:
        with path.open(encoding="utf-8-sig", newline="") as handle:
            yield from csv.DictReader(handle)


def speed_branches(line, branch):
    if line == "Red" and "Ashmont" in branch:
        return ["Red-A"]
    if line == "Red" and "Braintree" in branch:
        return ["Red-B"]
    if line == "Green":
        if branch.endswith("Union"):
            return ["Green-D"]
        suffix = branch.rsplit(" - ", 1)[-1]
        if suffix in {"B", "C", "D", "E"}:
            return [f"Green-{suffix}"]
    return list(BRANCHES[line])


def speed_target(snapshot, line, branch, stop_ids):
    branches = speed_branches(line, branch)
    if not snapshot:
        return ((), (), tuple(branches), ())
    ids = [snapshot["stop_map"].get(sid, sid) for sid in stop_ids]
    ids = [sid for sid in ids if sid in snapshot["stations"]]
    pairs = set()
    if len(ids) > 1:
        for candidate in branches:
            pairs.update((sid, candidate) for a, b in zip(ids, ids[1:])
                         for sid in path_segments(snapshot, candidate, a, b))
    stations = set()
    if len(ids) == 1 and len(stop_ids) == 1:
        stations.update((ids[0], candidate) for candidate in branches if ids[0] in snapshot["paths"][candidate])
    areas = {(target, area) for target, _ in pairs for area in snapshot["segments"][target]["areas"]}
    areas.update((target, area) for target, _ in stations for area in snapshot["stations"][target]["areas"])
    return tuple(sorted(pairs)), tuple(sorted(stations)), tuple(branches), tuple(sorted(areas))


def number(value):
    try:
        result = float(value)
        return result if math.isfinite(result) else None
    except (TypeError, ValueError):
        return None


def make_restrictions(path, network, first, last):
    coverage = set()
    restrictions = {}
    mapping = {}
    for row in speed_rows(path):
        raw_day = row["Calendar_Date"]
        if not raw_day or not first.isoformat() <= raw_day <= last.isoformat():
            continue
        coverage.add(raw_day)
        line = row["Line"].removesuffix(" Line")
        branch = row["Branch"]
        if line not in BRANCHES or "Mattapan" in branch or not row["ID"]:
            continue
        rid = f"{row['ID']}:{row['Date_Restriction_Reported']}"
        if rid not in restrictions:
            restrictions[rid] = {
                "id": rid, "official_id": row["ID"], "line": line, "direction": row["Track_Direction"],
                "reported": row["Date_Restriction_Reported"] or None, "cleared": None,
                "location": row["Location_Description"], "reason": row["Restriction_Reason"],
                "speed": row["Restriction_Speed_MPH"], "miles": None,
                "source": SOURCES["speed"], "days": defaultdict(set),
            }
        item = restrictions[rid]
        if row["Date_Restriction_Cleared"]:
            item["cleared"] = row["Date_Restriction_Cleared"]
        miles = number(row["Restriction_Distance_Miles"])
        if miles is not None:
            item["miles"] = max(item["miles"] or 0, miles)
        stop_ids = tuple(value.strip() for value in row["Loc_GTFS_Stop_ID"].split("|") if value.strip())
        day = date.fromisoformat(raw_day)
        snapshot = network.at(day)
        key = id(snapshot), line, branch, stop_ids
        if key not in mapping:
            mapping[key] = speed_target(snapshot, line, branch, stop_ids)
        item["days"][mapping[key]].add(day)

    for item in restrictions.values():
        item["spans"] = []
        for (edges, stops, branch_list, area_pairs), observed in item.pop("days").items():
            target_branches, areas = defaultdict(list), defaultdict(list)
            for sid, branch in (*edges, *stops):
                target_branches[sid].append(branch)
            for sid, area in area_pairs:
                areas[sid].append(area)
            ranges = []
            for day in sorted(observed):
                if ranges and day == ranges[-1][1]:
                    ranges[-1][1] = day + DAY
                else:
                    ranges.append([day, day + DAY])
            item["spans"].extend({
                "from": a.isoformat(), "to": b.isoformat(), "segments": sorted({sid for sid, _ in edges}),
                "stations": sorted({sid for sid, _ in stops}), "branches": list(branch_list),
                "target_branches": dict(target_branches), "areas": dict(areas),
            } for a, b in ranges)
        item["spans"].sort(key=lambda span: span["from"])
        item["days_to_clear"] = ((date.fromisoformat(item["cleared"]) - date.fromisoformat(item["reported"])).days
                                 if item["reported"] and item["cleared"] else None)
        item["recurs_after"] = {}
        item["overlaps"] = []
    episodes = sorted(restrictions.values(), key=lambda item: (item["reported"] or "", item["id"]))
    attach_recurrence(episodes)
    return episodes, sorted(coverage)


def attach_recurrence(restrictions):
    history = defaultdict(list)
    for item in restrictions:
        if not item["reported"]:
            continue
        ids = {sid for span in item["spans"] for sid in span["segments"]}
        for sid in ids:
            prior = history[sid, item["direction"]]
            if matches := [entry for entry in prior if entry["cleared"] and entry["cleared"] <= item["reported"]]:
                last = max(matches, key=lambda entry: entry["cleared"])
                item["recurs_after"][sid] = last["id"]
            prior.append(item)


def attach_overlaps(restrictions, events):
    by_target = defaultdict(list)
    for event in events:
        for span in event["spans"]:
            start = local_day(span["start"]).isoformat()
            end = (local_day(max(span["start"], (span["end"] or span["start"]) - 1)) + DAY).isoformat()
            directions = {TRACK_DIRECTIONS[span["line"]][code]
                          for code in span["directions"] if code in (0, 1)}
            for kind in ("segments", "stations"):
                for sid in span[kind]:
                    for branch in span["target_branches"].get(sid, ()):
                        by_target[span["line"], kind, sid, branch].append((event["id"], start, end, directions))
    for item in restrictions:
        direction = (item["direction"] or "").strip().upper()
        # An unspecified direction is compatible with either track.
        item["overlaps"] = sorted({
            event for span in item["spans"] for kind in ("segments", "stations") for sid in span[kind]
            for branch in span["target_branches"].get(sid, ())
            for event, a, b, directions in by_target[item["line"], kind, sid, branch]
            if a < span["to"] and b > span["from"]
            and (not directions or direction not in COMPASS_DIRECTIONS or direction in directions)
        })
