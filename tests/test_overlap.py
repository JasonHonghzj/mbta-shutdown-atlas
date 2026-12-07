import json
import unittest
from datetime import datetime
from pathlib import Path

from mbta.restrictions import attach_overlaps


class RestrictionOverlapTests(unittest.TestCase):
    def test_overlap_contract(self):
        fixture = json.loads(Path(__file__).with_name("overlap-fixture.json").read_text(encoding="utf-8"))
        station = fixture["target"]
        start = int(datetime.fromisoformat(fixture["starts"].replace("Z", "+00:00")).timestamp())
        end = int(datetime.fromisoformat(fixture["ends"].replace("Z", "+00:00")).timestamp())
        events = [{
            "id": row["id"],
            "spans": [{
                "start": start, "end": end if row["end"] else None, "line": row["line"],
                "segments": [], "stations": [station], "directions": row["direction"],
                "target_branches": {station: [row["branch"]]},
            }],
        } for row in fixture["events"]]
        restrictions = [{
            "id": row["id"], "direction": row["direction"], "line": "Green",
            "spans": [{
                "from": row["from"], "to": row["to"], "segments": [], "stations": [],
                row["kind"]: [station], "target_branches": {station: ["Green-D"]},
            }],
        } for row in fixture["restrictions"]]
        attach_overlaps(restrictions, events)
        for item, row in zip(restrictions, fixture["restrictions"]):
            with self.subTest(item=item["id"]):
                self.assertEqual(item["overlaps"], row["expected"])
