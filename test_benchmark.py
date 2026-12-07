import gzip
import json
import unittest

from benchmark import LEVELS, PROFILES, generate_logs, run_study, summarize


class BenchmarkTests(unittest.TestCase):
    def test_profiles_only_change_trace_id(self):
        left, right = [generate_logs(256, profile, 42) for profile in PROFILES]
        self.assertEqual(len(left), len(right))
        self.assertEqual(left, generate_logs(256, PROFILES[0], 42))
        left_events = [json.loads(line) for line in left.splitlines()]
        right_events = [json.loads(line) for line in right.splitlines()]
        for a, b in zip(left_events, right_events, strict=True):
            self.assertNotEqual(a.pop("trace_id"), b.pop("trace_id"))
            self.assertEqual(a, b)

    def test_round_trip_and_archive_are_reproducible(self):
        data = generate_logs(100, PROFILES[1], 42)
        for level in LEVELS:
            archive = gzip.compress(data, compresslevel=level, mtime=0)
            self.assertEqual(gzip.decompress(archive), data)
            self.assertEqual(archive, gzip.compress(data, compresslevel=level, mtime=0))

    def test_each_round_contains_all_levels(self):
        samples, metadata = run_study(events=32, repeats=3, seed=42)
        self.assertEqual(len(samples), 18)
        self.assertEqual(len(summarize(samples)), 6)
        self.assertEqual(len(metadata["datasets"]), 2)
        for profile in PROFILES:
            for round_number in range(1, 4):
                batch = [s for s in samples if (s.profile, s.round) == (profile, round_number)]
                self.assertEqual(sorted(s.order for s in batch), [1, 2, 3])
                self.assertEqual(sorted(s.level for s in batch), list(LEVELS))
