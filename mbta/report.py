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
    lines = [f"# MBTA 地鐵停駛與限速｜{data['from']} 至 {data['to']}", "",
             f"資料更新於 {data['updated']}（美東時間）。", "", "## 停駛集中在哪裡？", ""]
    for metric, label, unit in (("shutdowns", "停駛次數", " 次"), ("hours", "累計停駛時數", " 小時"),
                                ("restriction_days", "限速天數", " 天")):
        lines.append(f"**{label}**")
        lines.append("")
        for row in summary["rankings"][metric][:3]:
            lines.append(f"- {row['line']} · {row['start_station']} – {row['end_station']}　{row[metric]:g}{unit}")
        if metric == "restriction_days" and not data["speed_coverage"]:
            lines.append("所選日期沒有任何限速來源紀錄。")
        lines.append("")
    titles = {e["id"]: e["title"] for e in data["events"]}
    lines += ["## 熱點是怎麼形成的？", ""]
    for row in summary["rankings"]["hours"][:3]:
        events = "、".join(f"{eid}（{titles[eid]}）" for eid in row["largest_event_ids"])
        slow_days = row["restriction_days"]
        speed_note = f"，另有 {slow_days} 天通報限速" if slow_days is not None else ""
        lines.append(f"- {row['start_station']} – {row['end_station']} 有 {row['short_events']} 件有時長紀錄且不超過 6 小時、"
                     f"{row['long_events']} 件達 24 小時{speed_note}。主要事件為 {events}。")
    q = summary["quality"]
    pct = lambda n, d: f"{n/d:.1%}" if d else "—"
    lines += ["", "## 復駛後有什麼可觀測的變化？", ""]
    lines.append(f"{q['compared']}/{q['segment_shutdowns']} 件定位到區段的停駛可配對"
                 f"（{pct(q['compared'], q['segment_shutdowns'])}）。表中的秒數為各事件與方向之「復駛後減復駛前」的中位數。")
    if summary["reopening"]:
        lines += ["", "| 區段 | 行車時間（秒） | 班距（秒） | 比較筆數 | 方向或事件間同時有增減 |",
                  "| --- | ---: | ---: | ---: | --- |"]
        for row in summary["reopening"]:
            v = data["segments"][row["segment"]][-1]
            names = f"{data['stations'][v['a']]['name']} – {data['stations'][v['b']]['name']}"
            travel = f"{row['travel']:+g}" if row["travel"] is not None else "資料不足"
            headway = f"{row['headway']:+g}" if row["headway"] is not None else "資料不足"
            lines.append(f"| {names} | {travel} | {headway} | {row['comparisons']} | {'有' if row['mixed'] else '—'} |")
    total_days = (date.fromisoformat(data["to"]) - date.fromisoformat(data["from"])).days + 1
    lines += ["", "數值反映觀測變化。施工因果效果需要獨立研究設計。", "", "## 資料品質與查核", "",
              f"- 限速來源在 {total_days} 天中有 {len(data['speed_coverage'])} 天提供至少一筆紀錄。",
              f"- {q['events']} 件事件中，{q['route_only']} 件僅能定位路線（{pct(q['route_only'], q['events'])}），"
              f"{q['missing_end']} 件至少有一段缺少結束時間（{pct(q['missing_end'], q['events'])}），"
              f"{q['estimated_end']} 件至少有一段使用估計或不確定的結束時間（{pct(q['estimated_end'], q['events'])}），"
              f"{q['withdrawn']} 件至少有一段時長截算至公告撤回（{pct(q['withdrawn'], q['events'])}）。",
              f"- Tracker 共 {q['tracker_total']} 條區間，{q['tracker_matched']} 條的區段與服務日期皆有對應，"
              f"{q['tracker_partial']} 條部分相符。[逐筆對照](tracker-audit.csv)",
              "- [原始公告與事件 ID](events.csv) · [區段統計](segments.csv) · [限速紀錄](restrictions.csv) · [行車配對與樣本](comparisons.csv)",
              ""]
    path.write_text("\n".join(lines), encoding="utf-8")
