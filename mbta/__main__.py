import argparse
import os
import shutil
import sqlite3
import sys
import uuid
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from datetime import date, datetime
from pathlib import Path

from .alerts import EASTERN, local_day, make_events, match_tracker
from .network import Network, load_feed, parse_date, region_shapes
from .performance import WINDOW, comparisons, load_day
from .report import coverage, monthly_breakdown, segment_summary, summarize, tracker_audit, write_csv, write_report
from .restrictions import DAY, attach_overlaps, make_restrictions
from .sources import SOURCES, Cache, atomic_json, csv_rows, read_json


ROOT = Path(__file__).resolve().parents[1]


def announce(message):
    print(message, flush=True)


def add_source_metadata(data, gtfs_days, speed_days, performance_days, tracker):
    alert_days = {max(data["from"], local_day(span["start"]).isoformat())
                  for event in data["events"] for span in event["spans"]}
    dates = {
        "alerts": coverage(sorted(alert_days)),
        "gtfs": coverage(gtfs_days),
        "speed": coverage(speed_days),
        "performance": coverage(performance_days),
        "tracker": coverage([day for entry in tracker for day in (entry["from"], entry["to"])]),
    }
    data["sources"] = [{"key": key, "url": SOURCES[key], "coverage": dates.get(key)}
                       for key in ("alerts", "gtfs", "speed", "performance", "tracker", "towns", "neighborhoods")]


def publish(output, data, segments, review):
    output.parent.mkdir(parents=True, exist_ok=True)
    run = uuid.uuid4().hex
    stage = output.parent / f".build-{run}"
    backup = output.parent / f".previous-{run}"
    stage.mkdir()
    try:
        atomic_json(stage / "dataset.json", data)
        write_csv(stage / "events.csv", data["events"],
                  ("id", "alert_ids", "type", "kind", "shuttle", "title", "description", "cause", "effect",
                   "recurrence", "timeframe", "source", "announcements", "spans"))
        write_csv(stage / "segments.csv", segments)
        write_csv(stage / "monthly.csv", monthly_breakdown(data),
                  ("month", "dimension", "value", "event_type", "count", "hours", "shuttle_count"))
        write_csv(stage / "restrictions.csv", data["restrictions"],
                  ("id", "official_id", "line", "direction", "reported", "cleared", "location", "reason", "speed",
                   "miles", "source", "spans", "days_to_clear", "recurs_after", "overlaps"))
        write_csv(stage / "comparisons.csv", data["comparisons"],
                  ("event", "segment", "service", "direction", "from", "to", "travel", "headway"))
        write_csv(stage / "tracker-audit.csv", review,
                  ("line", "from", "to", "a", "b", "segments", "url", "status", "event_id", "alert_from", "alert_to"))
        write_report(stage / "summary.md", data, data["summary"])
        if output.exists():
            output.rename(backup)
        try:
            stage.rename(output)
        except OSError:
            if backup.exists():
                backup.rename(output)
            raise
        if backup.exists():
            shutil.rmtree(backup)
    finally:
        if stage.exists():
            shutil.rmtree(stage)


def build(args):
    first, last = args.first, args.last
    padding = 0 if args.skip_performance else WINDOW + 2
    earliest, latest = first - padding * DAY, last + padding * DAY
    cache = Cache(args.cache, args.offline)
    announce("Checking MBTA LAMP, GTFS, ArcGIS and TransitMatters versions")
    alerts_file = cache.source("alerts", "alerts.parquet")
    gtfs_file = cache.source("gtfs", "gtfs-index.csv")
    tracker_file = cache.source("tracker", "tracker.json")
    speed_meta = read_json(cache.source("speed_metadata", "speed-meta.json"))
    speed_file = cache.source("speed", "speed.download", version=speed_meta["modified"], size=speed_meta.get("size"))
    features = region_shapes(
        read_json(cache.source("towns", "towns.geojson")),
        read_json(cache.source("neighborhoods", "neighborhoods.geojson")),
    )
    feeds = [(parse_date(r["feed_start_date"]), parse_date(r["feed_end_date"]), r) for r in csv_rows(gtfs_file)]
    feeds = sorted((a, b, r) for a, b, r in feeds if a <= latest and b >= earliest)
    if not feeds:
        raise ValueError("No GTFS archive overlaps the requested dates")
    announce(f"Loading {len(feeds)} dated GTFS snapshots")
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        tasks = [(a, b, pool.submit(load_feed, cache, row)) for a, b, row in feeds]
        snapshots = []
        for index, (a, b, task) in enumerate(tasks, 1):
            snapshots.append((a, b, task.result()))
            if index % 50 == 0:
                announce(f"GTFS snapshots: {index}/{len(tasks)}")
    network = Network(snapshots, features)
    gtfs_days = [(first + i * DAY).isoformat() for i in range((last - first).days + 1) if network.at(first + i * DAY)]
    if not gtfs_days:
        raise ValueError("The selected period has no valid GTFS service dates")

    announce("Resolving alerts, speed restrictions and official geography")
    tracker = match_tracker(network, read_json(tracker_file))
    tracker = [r for r in tracker if r["from"] <= last.isoformat() and r["to"] >= first.isoformat()]
    events = make_events(alerts_file, network, tracker, first, last)
    restrictions, speed_days = make_restrictions(speed_file, network, first, last)
    attach_overlaps(restrictions, events)
    review = tracker_audit(tracker, events)

    daily = {}
    target_segments = {sid for e in events for s in e["spans"] if s["certainty"] == "known" for sid in s["segments"]}
    if not args.skip_performance:
        index_file = cache.source("performance", "performance-index.csv")
        rows = [(parse_date(r["service_date"]), r) for r in csv_rows(index_file)
                if earliest.isoformat() <= r["service_date"] <= latest.isoformat()]
        announce(f"Checking and analyzing up to {len(rows)} daily train files")
        with ProcessPoolExecutor(max_workers=args.workers) as pool:
            jobs = []
            for day, row in rows:
                feed = network.feed_at(day)
                if feed:
                    start, _, snapshot = feed
                    tag = start.strftime("%Y%m%d")
                    jobs.append((day, pool.submit(load_day, cache, row, snapshot, tag)))
            for count, (day, job) in enumerate(jobs, 1):
                groups = defaultdict(list)
                for sid, service, direction, *metrics in job.result():
                    if sid in target_segments:
                        groups[sid, service, direction].append(metrics)
                daily[day] = groups
                if count % 150 == 0:
                    announce(f"Performance days: {count}/{len(jobs)}")

    announce("Computing before/after comparisons and exports")
    data = {
        "updated": datetime.now(EASTERN).isoformat(timespec="seconds"),
        "from": first.isoformat(), "to": last.isoformat(), "network_first": gtfs_days[0],
        "network_last": gtfs_days[-1], "paths": dict(network.paths), "stations": network.stations,
        "segments": network.segments, "areas": {"type": "FeatureCollection", "features": features},
        "events": events, "restrictions": restrictions, "comparisons": comparisons(events, daily, network),
        "speed_coverage": speed_days,
    }
    add_source_metadata(data, gtfs_days, speed_days, [d.isoformat() for d in daily], tracker)
    segments = segment_summary(data)
    data["summary"] = summarize(data, segments, review)
    publish(args.output, data, segments, review)
    announce(f"{len(events)} events, {len(segments)} segments, {len(restrictions)} restrictions and "
             f"{len(data['comparisons'])} performance comparisons written to {args.output}")


def main():
    parser = argparse.ArgumentParser(description="Refresh the MBTA shutdown and restriction explorer.")
    parser.add_argument("--from", dest="first", type=date.fromisoformat, default=date(2023, 1, 1))
    parser.add_argument("--to", dest="last", type=date.fromisoformat, default=date(2025, 12, 31))
    parser.add_argument("--cache", type=Path, default=ROOT / ".cache")
    parser.add_argument("--output", type=Path, default=ROOT / "web" / "data")
    parser.add_argument("--offline", action="store_true", help="Use the existing source cache without network access.")
    parser.add_argument("--skip-performance", action="store_true", help="Build a map-only snapshot without train files.")
    parser.add_argument("--workers", type=int, default=min(8, os.cpu_count() or 1))
    args = parser.parse_args()
    if args.first > args.last or not 1 <= args.workers <= 32:
        parser.error("Invalid dates or worker count")
    args.cache, args.output = args.cache.resolve(), args.output.resolve()
    default_output = ROOT / "web" / "data"
    if args.output.exists() and any(args.output.iterdir()) and not (args.output / "dataset.json").is_file():
        parser.error(f"Refusing to replace unrelated output directory: {args.output}")
    if args.skip_performance and args.output == default_output and (default_output / "dataset.json").exists():
        parser.error("Use --output to build a map-only snapshot alongside the full dataset")
    args.cache.mkdir(parents=True, exist_ok=True)
    try:
        with sqlite3.connect(args.cache / "build.lock.sqlite", timeout=1, isolation_level=None) as lock:
            lock.execute("BEGIN EXCLUSIVE")
            build(args)
    except (OSError, ValueError, KeyError, sqlite3.Error) as error:
        print(f"Build failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
