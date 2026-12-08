import csv
import json
from collections import defaultdict
from datetime import date, timedelta
from statistics import median

from .alerts import local_day, midnight, service_day
from .restrictions import DAY


def union_length(ranges):
    total, previous = 0, None
    for start, end in sorted(ranges):
        if end > start:
            total += max(0, end - max(start, previous if previous is not None else start))
            previous = end if previous is None else max(previous, end)
    return total


def coverage(dates):
    return {"from": min(dates), "to": max(dates), "days": len(set(dates))} if dates else None


def segment_summary(data):
    lower = midnight(date.fromisoformat(data["from"]))
    upper = midnight(date.fromisoformat(data["to"]) + DAY)
    start_day = date.fromisoformat(data["from"]).toordinal()
    end_day = date.fromisoformat(data["to"]).toordinal() + 1
    speed_source_days = len({day for day in data["speed_coverage"] if data["from"] <= day <= data["to"]})
    hits, limits = defaultdict(dict), defaultdict(dict)
    for event in data["events"]:
        for span in event["spans"]:
            for sid in span["segments"]:
                ranges = hits[sid].setdefault(event["id"], [])
                if span["end"]:
                    ranges.append((max(span["start"], lower), min(span["end"], upper)))
    for item in data["restrictions"]:
        for span in item["spans"]:
            a = max(start_day, date.fromisoformat(span["from"]).toordinal())
            b = min(end_day, date.fromisoformat(span["to"]).toordinal())
            if a < b:
                for sid in span["segments"]:
                    limits[sid].setdefault(item["id"], []).append((a, b))
    events_by_id = {event["id"]: event for event in data["events"]}
    restrictions_by_id = {item["id"]: item for item in data["restrictions"]}
    result = []
    for sid, versions in data["segments"].items():
        active = [v for v in versions if v["from"] <= data["to"] and v["to"] >= data["from"]]
        if not active:
            continue
        segment = active[-1]
        event_durations = {eid: union_length(ranges) / 3600 for eid, ranges in hits[sid].items() if ranges}
        ranked_events = sorted(event_durations, key=event_durations.get, reverse=True)
        clear_days = [restrictions_by_id[rid]["days_to_clear"] for rid in limits[sid]
                      if restrictions_by_id[rid]["days_to_clear"] is not None]
        result.append({
            "segment": sid, "line": segment["line"],
            "start_station": data["stations"][segment["a"]]["name"], "end_station": data["stations"][segment["b"]]["name"],
            "branches": sorted({b for version in active for b in version["branches"]}),
            "areas": sorted({area for version in active for area in version["areas"]}),
            "shutdowns": len(hits[sid]),
            "planned": sum(events_by_id[eid]["type"] == "planned" for eid in hits[sid]),
            "unplanned": sum(events_by_id[eid]["type"] == "unplanned" for eid in hits[sid]),
            "unknown": sum(events_by_id[eid]["type"] == "unknown" for eid in hits[sid]),
            "shuttle_share": round(sum(events_by_id[eid]["shuttle"] for eid in hits[sid]) / len(hits[sid]), 4) if hits[sid] else None,
            "hours": round(union_length([r for ranges in hits[sid].values() for r in ranges]) / 3600, 2),
            "median_hours": round(median(event_durations.values()), 2) if event_durations else None,
            "short_events": sum(value <= 6 for value in event_durations.values()),
            "long_events": sum(value >= 24 for value in event_durations.values()),
            "restriction_count": len(limits[sid]) if speed_source_days else None,
            "restriction_days": union_length([r for ranges in limits[sid].values() for r in ranges]) if speed_source_days else None,
            "speed_source_days": speed_source_days, "speed_window_days": end_day - start_day,
            "median_days_to_clear": median(clear_days) if clear_days else None,
            "recurrences": sum(sid in restrictions_by_id[rid]["recurs_after"] for rid in limits[sid]) if speed_source_days else None,
            "geometry": segment["geometry"], "event_ids": sorted(hits[sid]),
            "restriction_ids": sorted(limits[sid]), "largest_event_ids": ranked_events[:3],
        })
    return sorted(result, key=lambda row: (row["line"], row["start_station"], row["end_station"]))


def monthly_breakdown(data):
    first, last = date.fromisoformat(data["from"]), date.fromisoformat(data["to"])
    groups = defaultdict(dict)
    for event in data["events"]:
        for span in event["spans"]:
            first_day = max(first, local_day(span["start"]))
            last_day = min(last, local_day(max(span["start"], (span["end"] or span["start"]) - 1)))
            month = first_day.replace(day=1)
            keys = [("line", span["line"])]
            keys.extend(("segment", sid) for sid in span["segments"])
            keys.extend(("station", sid) for sid in span["stations"])
            keys.extend(("area", area) for area in {name for areas in span["areas"].values() for name in areas})
            while month <= last_day:
                next_month = (month.replace(day=28) + timedelta(days=4)).replace(day=1)
                for dimension, value in keys:
                    bucket = groups[month.isoformat()[:7], dimension, value, event["type"]]
                    periods, _ = bucket.setdefault(event["id"], ([], event["shuttle"]))
                    if span["end"]:
                        periods.append((max(span["start"], midnight(max(first, month))),
                                        min(span["end"], midnight(min(last + DAY, next_month)))))
                month = next_month
    return [{
        "month": month, "dimension": dimension, "value": value, "event_type": kind,
        "count": len(events), "hours": round(union_length([r for ranges, _ in events.values() for r in ranges]) / 3600, 2),
        "shuttle_count": sum(shuttle for _, shuttle in events.values()),
    } for (month, dimension, value, kind), events in sorted(groups.items())]


def tracker_audit(tracker, events):
    output = []
    for record in tracker:
        expected = set(record["segments"])
        candidates = []
        for event in events:
            if event["kind"] != "shutdown":
                continue
            spans = [s for s in event["spans"] if s["line"] == record["line"]]
            if not spans:
                continue
            actual = {sid for s in spans for sid in s["segments"]}
            fraction = len(expected & actual) / len(expected) if expected else 0
            start = service_day(min(s["start"] for s in spans))
            end = service_day(max(max(s["start"], (s["end"] or s["start"]) - 1) for s in spans))
            a, b = date.fromisoformat(record["from"]), date.fromisoformat(record["to"])
            overlap = max(0, (min(end, b) - max(start, a)).days + 1)
            if overlap and fraction:
                candidates.append((fraction, overlap / max((b - a).days + 1, (end - start).days + 1), event["id"], start, end))
        _, _, event_id, start, end = max(candidates, default=(0, 0, "", None, None))
        complete = bool(candidates and max(candidates)[:2] == (1, 1))
        output.append({
            **record, "status": "matched" if complete else "partial" if candidates else "unmatched",
            "event_id": event_id, "alert_from": start.isoformat() if start else "", "alert_to": end.isoformat() if end else "",
        })
    return output


def summarize(data, rows, review):
    events = data["events"]
    matched = {x["event"] for x in data["comparisons"]}
    by_segment = defaultdict(list)
    for result in data["comparisons"]:
        by_segment[result["segment"]].append(result)
    reopen = []
    for sid, values in by_segment.items():
        travel = [r["travel"]["delta"] for r in values if r["travel"]]
        headway = [r["headway"]["delta"] for r in values if r["headway"]]
        reopen.append({
            "segment": sid, "travel": median(travel) if travel else None, "headway": median(headway) if headway else None,
            "comparisons": len(values), "mixed": min(travel, default=0) < 0 < max(travel, default=0)
            or min(headway, default=0) < 0 < max(headway, default=0),
        })
    return {
        "quality": {
            "events": len(events),
            "route_only": sum(not any(s["segments"] or s["stations"] for s in e["spans"]) for e in events),
            "missing_end": sum(any(s["end"] is None for s in e["spans"]) for e in events),
            "estimated_end": sum(any(s["end"] and s["certainty"] in {"estimated", "unknown"} for s in e["spans"]) for e in events),
            "withdrawn": sum(any(s["certainty"] == "withdrawn" for s in e["spans"]) for e in events),
            "compared": len(matched),
            "segment_shutdowns": sum(any(s["segments"] for s in e["spans"]) for e in events),
            "tracker_matched": sum(r["status"] == "matched" for r in review),
            "tracker_partial": sum(r["status"] == "partial" for r in review), "tracker_total": len(review),
        },
        "rankings": {metric: sorted((r for r in rows if r[metric]), key=lambda r: (-r[metric], r["segment"]))[:8]
                     for metric in ("shutdowns", "hours", "restriction_days")},
        "reopening": sorted(reopen, key=lambda r: (-r["comparisons"], r["segment"]))[:8],
    }


def write_csv(path, rows, fields=()):
    fields = list(fields or (rows[0].keys() if rows else ()))
    with path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fields)
        writer.writeheader()
        for row in rows:
            values = {}
            for key in fields:
                value = row.get(key)
                if isinstance(value, (list, dict)):
                    value = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
                if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
                    value = "'" + value
                values[key] = value
            writer.writerow(values)


def write_report(path, data, summary):
    lines = [f"# MBTA Subway Shutdowns and Speed Restrictions | {data['from']} to {data['to']}", "",
             f"Snapshot updated on {data['updated']} (Eastern Time).", "", "## Most Affected Segments", ""]
    for metric, label, unit in (("shutdowns", "Shutdown count", "events"), ("hours", "Total shutdown hours", "hours"),
                                ("restriction_days", "Days with speed restrictions", "days")):
        lines.append(f"**{label}**")
        lines.append("")
        for row in summary["rankings"][metric][:3]:
            lines.append(f"- {row['line']} · {row['start_station']} – {row['end_station']} ({row[metric]:g} {unit})")
        if metric == "restriction_days" and not data["speed_coverage"]:
            lines.append("No speed restriction source records are available for the selected dates.")
        lines.append("")
    titles = {e["id"]: e["title"] for e in data["events"]}
    lines += ["## Segments with the Most Shutdown Hours", ""]
    for row in summary["rankings"]["hours"][:3]:
        events = ", ".join(f"{eid} ({titles[eid]})" for eid in row["largest_event_ids"])
        slow_days = row["restriction_days"]
        speed_note = f" Speed restrictions were reported on {slow_days} days." if slow_days is not None else ""
        lines.append(f"- {row['start_station']} – {row['end_station']} had {row['short_events']} events lasting "
                     f"6 hours or less and {row['long_events']} lasting at least 24 hours.{speed_note} "
                     f"The longest recorded events were {events}.")
    q = summary["quality"]
    pct = lambda n, d: f"{n/d:.1%}" if d else "—"
    lines += ["", "## Observed Changes After Reopening", ""]
    lines.append(f"Of the {q['segment_shutdowns']} shutdowns mapped to a segment, {q['compared']} qualified for "
                 f"before-and-after comparisons ({pct(q['compared'], q['segment_shutdowns'])}). The table shows "
                 "median changes in seconds across events and directions, calculated as after reopening minus before shutdown.")
    if summary["reopening"]:
        lines += ["", "| Segment | Travel time (s) | Headway (s) | Comparisons | Both increases and decreases |",
                  "| --- | ---: | ---: | ---: | --- |"]
        for row in summary["reopening"]:
            v = data["segments"][row["segment"]][-1]
            names = f"{data['stations'][v['a']]['name']} – {data['stations'][v['b']]['name']}"
            travel = f"{row['travel']:+g}" if row["travel"] is not None else "Insufficient data"
            headway = f"{row['headway']:+g}" if row["headway"] is not None else "Insufficient data"
            lines.append(f"| {names} | {travel} | {headway} | {row['comparisons']} | {'Yes' if row['mixed'] else '—'} |")
    total_days = (date.fromisoformat(data["to"]) - date.fromisoformat(data["from"])).days + 1
    lines += ["", "The table describes observed changes. Estimating the causal effect of the work requires a separate study design.",
              "", "## Data Quality and Validation", "",
              f"- The speed restriction source provided at least one record on {len(data['speed_coverage']):,} "
              f"of the {total_days:,} days in scope.",
              f"- Of {q['events']} events, {q['route_only']} could only be mapped to a route ({pct(q['route_only'], q['events'])}). "
              f"At least one interval had a missing end time in {q['missing_end']} events ({pct(q['missing_end'], q['events'])}), "
              f"an estimated or uncertain end time in {q['estimated_end']} ({pct(q['estimated_end'], q['events'])}), "
              f"or a duration cut short at alert withdrawal in {q['withdrawn']} ({pct(q['withdrawn'], q['events'])}).",
              f"- Of {q['tracker_total']} TransitMatters Shutdown Tracker records, {q['tracker_matched']} matched "
              f"on segments and service dates and {q['tracker_partial']} matched partially. [Tracker audit](tracker-audit.csv)",
              "- [Source alerts and event IDs](events.csv) · [Segment statistics](segments.csv) · "
              "[Speed restriction records](restrictions.csv) · [Reopening comparisons and sample sizes](comparisons.csv)",
              ""]
    path.write_text("\n".join(lines), encoding="utf-8")
