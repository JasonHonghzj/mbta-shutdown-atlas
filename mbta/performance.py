from collections import defaultdict
from datetime import date, datetime, timedelta
from statistics import median

import pyarrow.parquet as pq

from .alerts import EASTERN, impact, local_day
from .network import line_for, segment_id
from .sources import atomic_json, read_json


WINDOW = 28
MIN_PAIRS = 3
MIN_SAMPLES = 20
DAY = timedelta(days=1)


def pull_day(cache, row):
    day = row["service_date"]
    return cache.get(f"performance-{day}.parquet", row["file_url"], version=row["last_modified"], size=int(row["size_bytes"]))


def day_observations(raw, snapshot):
    columns = [
        "route_id", "branch_route_id", "trip_id", "stop_sequence", "direction_id", "parent_station", "stop_id",
        "stop_timestamp", "travel_time_seconds", "headway_branch_seconds", "headway_trunk_seconds",
    ]
    trip_stops = defaultdict(list)
    stop_map = snapshot["stop_map"]
    for r in zip(*pq.read_table(raw, columns=columns).to_pydict().values()):
        if r[2] is not None and r[3] is not None:
            trip_stops[r[0], r[2]].append(r)
    groups = defaultdict(lambda: ([], []))
    for (route, _), rows in trip_stops.items():
        if not route:
            continue
        line = line_for(route)
        branch = next((row[1] for row in rows if row[1]), route)
        rows.sort(key=lambda row: row[3])
        for previous, row in zip(rows, rows[1:]):
            _, _, _, _, direction, parent, stop, stamp, travel, head_branch, head_trunk = row
            a, b = stop_map.get(previous[5] or previous[6]), stop_map.get(parent or stop)
            if not a or not b or a == b or direction is None or not stamp:
                continue
            edge = segment_id(route, a, b)
            if edge not in snapshot["segments"]:
                continue
            snapshot_branches = snapshot["segments"][edge]["branches"]
            if branch != line and branch not in snapshot_branches:
                continue
            local = datetime.fromtimestamp(stamp, EASTERN)
            weekday = local.weekday()
            bucket = local.hour // 2
            for service, headway in {line: head_trunk, branch: head_branch if branch != line else head_trunk}.items():
                journey, gap = groups[edge, service, int(direction), weekday, bucket]
                if travel is not None and 0 < travel <= 3600:
                    journey.append(travel)
                if headway is not None and 0 < headway <= 7200:
                    gap.append(headway)
    return [
        [*key, median(journey) if journey else None, len(journey), median(gap) if gap else None, len(gap)]
        for key, (journey, gap) in groups.items() if journey or gap
    ]


def load_day(cache, row, snapshot, feed_tag):
    raw = pull_day(cache, row)
    derived = cache.directory / f"metrics-v1-{feed_tag}-{row['service_date']}.json"
    if derived.exists() and derived.stat().st_mtime >= raw.stat().st_mtime:
        return read_json(derived)
    result = day_observations(raw, snapshot)
    atomic_json(derived, result)
    return result


def disrupted_days(events):
    result = defaultdict(set)
    for event in events:
        if event["kind"] != "shutdown":
            continue
        for span in event["spans"]:
            first = local_day(span["start"])
            last = local_day(max(span["start"], (span["end"] or span["start"]) - 1))
            for sid in span["segments"]:
                for route in {*span["target_branches"].get(sid, []), span["line"]}:
                    result[sid, route].update(first + i * DAY for i in range((last - first).days + 1))
    return result


def metric_result(pairs, value_index):
    matched = [(left, right) for left, right in pairs
               if left[value_index] is not None and right[value_index] is not None]
    before_n = sum(left[value_index + 1] for left, _ in matched)
    after_n = sum(right[value_index + 1] for _, right in matched)
    if len(matched) < MIN_PAIRS or min(before_n, after_n) < MIN_SAMPLES:
        return None
    before = round(median(left[value_index] for left, _ in matched), 1)
    after = round(median(right[value_index] for _, right in matched), 1)
    return {"before": before, "after": after, "before_n": before_n, "after_n": after_n,
            "delta": round(after - before, 1), "pairs": len(matched)}


def spans_for_reopening(spans):
    def footprint(span):
        return impact(span), tuple((sid, tuple(span["target_branches"].get(sid, ()))) for sid in span["segments"])

    confirmed = defaultdict(list)
    for span in spans:
        start, end = span["start"], span["end"]
        if span["certainty"] == "known" and end is not None and end > start:
            confirmed[footprint(span)].append((start, end))
    for windows in confirmed.values():
        windows.sort()

    # A complete version can cover a bounded, less certain version without erasing the source alert.
    for span in spans:
        start, end = span["start"], span["end"]
        if span["certainty"] == "known" or end is None or end <= start:
            yield span
            continue
        covered_until = start
        for window_start, window_end in confirmed.get(footprint(span), ()):
            if window_start > covered_until:
                break
            covered_until = max(covered_until, window_end)
            if covered_until >= end:
                break
        if covered_until < end:
            yield span


def comparisons(events, daily, network):
    blocked = disrupted_days(events)
    results = []
    for event in events:
        if event["kind"] != "shutdown":
            continue
        spans = defaultdict(list)
        for span in spans_for_reopening(event["spans"]):
            for sid in span["segments"]:
                branches = span["target_branches"].get(sid, [])
                snapshot = network.at(local_day(span["start"]))
                all_branches = snapshot["segments"][sid]["branches"] if snapshot and sid in snapshot["segments"] else branches
                services = [span["line"]] if len(all_branches) > 1 and set(branches) == set(all_branches) else branches
                for service in services:
                    for direction in span["directions"] or (0, 1):
                        spans[sid, service, direction].append(span)
        for (sid, service, direction), values in spans.items():
            if any(value["certainty"] != "known" or value["end"] is None or value["end"] <= value["start"]
                   for value in values):
                continue
            starts, ends = [v["start"] for v in values], [v["end"] for v in values]
            first, last = local_day(min(starts)), local_day(max(ends) - 1)
            before, after = defaultdict(list), defaultdict(list)
            for i in range(1, WINDOW + 1):
                for day, group in ((first - i * DAY, before), (last + i * DAY, after)):
                    if day in blocked[sid, service] or day - DAY in blocked[sid, service]:
                        continue
                    for weekday, bucket, *numbers in daily.get(day, {}).get((sid, service, direction), ()):
                        group[weekday, bucket].append(numbers)
            pairs = [pair for key, earlier in before.items() for pair in zip(earlier, after[key])]
            travel, headway = metric_result(pairs, 0), metric_result(pairs, 2)
            if travel or headway:
                results.append({
                    "event": event["id"], "segment": sid, "service": service, "direction": direction,
                    "from": first.isoformat(), "to": last.isoformat(), "travel": travel, "headway": headway,
                })
    return results
