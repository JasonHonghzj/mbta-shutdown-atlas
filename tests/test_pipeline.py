import io
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from urllib.error import HTTPError
from unittest.mock import patch

from mbta.alerts import deduplicate, effective_end, midnight, service_day
from mbta.network import path_segments
from mbta.performance import metric_result
from mbta.report import segment_summary, union_length
from mbta.sources import Cache


class AnalysisTests(unittest.TestCase):
    def test_alert_withdrawal_caps_current_period_and_removes_future_periods(self):
        self.assertEqual(effective_end(100, 220, 200, "KNOWN"), (200, "withdrawn"))
        self.assertIsNone(effective_end(210, 250, 200, "KNOWN"))
        self.assertEqual(effective_end(100, None, 200, None), (None, "missing"))
        self.assertEqual(effective_end(100, 180, 200, "ESTIMATED"), (180, "estimated"))

    def test_overlapping_nights_are_unioned_without_counting_the_gap(self):
        self.assertEqual(union_length([(0, 4), (2, 5), (16, 20), (18, 20)]), 9)
        self.assertEqual(union_length([(12, 7), (18, 20)]), 2)

    def test_after_midnight_service_still_belongs_to_the_previous_service_date(self):
        day = date(2024, 9, 30)
        self.assertEqual(service_day(midnight(day) + 2 * 3600), date(2024, 9, 29))
        self.assertEqual(service_day(midnight(day) + 4 * 3600), day)

    def test_segment_export_distinguishes_no_speed_data_from_zero(self):
        data = {
            "from": "2024-12-24", "to": "2024-12-25", "events": [], "restrictions": [],
            "speed_coverage": [], "stations": {"a": {"name": "A"}, "b": {"name": "B"}},
            "segments": {"Orange:a:b": [{
                "from": "2024-12-01", "to": "2024-12-31", "line": "Orange",
                "a": "a", "b": "b", "branches": ["Orange"], "areas": [], "geometry": "shapes",
            }]},
        }
        missing, = segment_summary(data)
        self.assertIsNone(missing["restriction_days"])
        self.assertIsNone(missing["restriction_count"])
        self.assertEqual((missing["speed_source_days"], missing["speed_window_days"]), (0, 2))
        data["speed_coverage"] = ["2024-12-24"]
        covered, = segment_summary(data)
        self.assertEqual((covered["restriction_days"], covered["restriction_count"]), (0, 0))
        self.assertEqual((covered["speed_source_days"], covered["speed_window_days"]), (1, 2))

    def test_corridor_uses_adjacent_stations_and_keeps_branch_direction_independent(self):
        snapshot = {"paths": {"Red-A": ["a", "b", "c"], "Red-B": ["a", "b", "d"]}}
        self.assertEqual(path_segments(snapshot, "Red-A", "c", "a"), ["Red:a:b", "Red:b:c"])
        self.assertEqual(path_segments(snapshot, "Red-B", "c", "a"), [])

    def test_two_live_versions_of_the_same_work_share_an_event(self):
        def event(alert_id, start, end, certainty):
            return {
                "id": f"mbta-{alert_id}", "alert_ids": [alert_id], "announcements": [],
                "kind": "shutdown", "type": "planned", "effect": "SHUTTLE", "cause": "CONSTRUCTION",
                "title": "Closure update " + str(alert_id), "shuttle": True,
                "spans": [{
                    "line": "Orange", "branches": ["Orange"], "segments": ["Orange:a:b"],
                    "stations": [], "directions": [], "start": start, "end": end,
                    "scheduled_end": 300, "certainty": certainty,
                }],
            }
        merged = deduplicate([(10, event(501, 100, 180, "withdrawn")), (11, event(502, 170, 300, "known"))])
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0]["alert_ids"], [501, 502])
        self.assertEqual(union_length((s["start"], s["end"]) for s in merged[0]["spans"]), 200)

    def test_performance_requires_paired_windows_and_both_sample_sizes(self):
        before, after = [100, 8, None, 0], [92, 7, 220, 5]
        self.assertIsNone(metric_result([(before, after)] * 2, 0))
        self.assertIsNone(metric_result([(before, after)] * 3, 2))
        self.assertEqual(metric_result([(before, after)] * 3, 0), {
            "before": 100, "after": 92, "before_n": 24, "after_n": 21, "delta": -8, "pairs": 3,
        })


class CacheTests(unittest.TestCase):
    def test_etag_reused_and_304_preserves_source(self):
        class Response(io.BytesIO):
            headers = {"ETag": '"mbta-1"'}

        with tempfile.TemporaryDirectory() as directory:
            cache = Cache(Path(directory))
            url = "https://example.com/alerts.json"
            with patch("mbta.sources.urlopen", return_value=Response(b'{"id": 1}')):
                path = cache.get("alerts.json", url)
            before = path.stat().st_mtime_ns
            def unchanged(request, **_):
                self.assertEqual(request.get_header("If-none-match"), '"mbta-1"')
                raise HTTPError(url, 304, "Not Modified", {}, None)
            with patch("mbta.sources.urlopen", side_effect=unchanged):
                cache.get("alerts.json", url)
            self.assertEqual(path.stat().st_mtime_ns, before)
            self.assertEqual(json.loads(path.read_text()), {"id": 1})


if __name__ == "__main__":
    unittest.main()
