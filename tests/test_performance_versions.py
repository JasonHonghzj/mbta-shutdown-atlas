import unittest
from datetime import date
from types import SimpleNamespace

from mbta.alerts import midnight
from mbta.performance import comparisons, spans_for_reopening


SEGMENT = "Green:kenmore:riverside"
START = midnight(date(2025, 10, 24)) + 20 * 3600
END = midnight(date(2025, 11, 1)) + 3 * 3600
BRANCH = "Green-D"


def phase(start, end, certainty, **overrides):
    return {
        "start": start, "end": end, "certainty": certainty,
        "line": "Green", "branches": [BRANCH], "segments": [SEGMENT], "stations": [],
        "target_branches": {SEGMENT: [BRANCH]}, "directions": [0, 1], **overrides,
    }


class ReopeningVersionsTests(unittest.TestCase):
    def test_withdrawn_duplicate_does_not_exclude_the_confirmed_halloween_window(self):
        capped = phase(START, START + 7 * 3600, "withdrawn")
        known = phase(START, END, "known")
        event = {"id": "halloween", "kind": "shutdown", "spans": [capped, known]}
        network = SimpleNamespace(at=lambda _: {"segments": {SEGMENT: {"branches": [BRANCH]}}})
        before, after = date(2025, 10, 17), date(2025, 11, 7)
        observations = {
            before: {(SEGMENT, BRANCH, 0): [(before.weekday(), bucket, 120, 10, 600, 10) for bucket in (3, 4, 5)]},
            after: {(SEGMENT, BRANCH, 0): [(after.weekday(), bucket, 100, 10, 590, 10) for bucket in (3, 4, 5)]},
        }

        results = comparisons([event], observations, network)

        self.assertEqual(len(results), 1)
        self.assertEqual((results[0]["from"], results[0]["to"]), ("2025-10-24", "2025-11-01"))
        self.assertEqual(results[0]["travel"]["delta"], -20)
        self.assertEqual(event["spans"], [capped, known])

    def test_bounded_uncertain_interval_requires_full_known_coverage_in_same_footprint(self):
        known_a = phase(START, START + 2 * 3600, "known")
        known_b = phase(START + 2 * 3600, END, "known")
        covered = phase(START, END, "estimated")
        extends = phase(START, END + 3600, "withdrawn")
        no_end = phase(START, None, "missing")
        other_direction = phase(START, END, "estimated", directions=[1])
        other_branch = phase(START, END, "estimated", target_branches={SEGMENT: ["Green-E"]})
        phases = [known_a, covered, extends, no_end, other_direction, other_branch, known_b]

        self.assertEqual(list(spans_for_reopening(phases)),
                         [known_a, extends, no_end, other_direction, other_branch, known_b])
        known_after_gap = phase(START + 3 * 3600, END, "known")
        self.assertEqual(list(spans_for_reopening([known_a, covered, known_after_gap])),
                         [known_a, covered, known_after_gap])


if __name__ == "__main__":
    unittest.main()
