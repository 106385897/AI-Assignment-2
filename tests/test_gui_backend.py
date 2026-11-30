# Tests for the GUI helper code in gui/backend.py (Assignment 2B, Person 4).
# Run from the project root:  python -m unittest discover -s tests -v
#
# Group A (A1-A15): unit tests. They need no window, no models and no routing data.
# Group I (I1-I4):  integration tests. They use the real routing service and are
#                   skipped automatically if the routing package cannot be imported.

import csv
import os
import sys
import tempfile
import unittest

# make "gui" and "routing" importable no matter where the tests are started from
PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, PROJECT_ROOT)

from gui import backend  # noqa: E402

SITES = {2000: "A", 3002: "B", 970: "C"}


def sample_routes(count=3):
    """Small fake route list in the shape routing.route_service returns."""
    return [{
        "route_number": i + 1,
        "travel_time_seconds": 600 + 60 * i,
        "distance_km": 3.25,
        "scats_sites": [2000, 970, 3002],
        "flow_sources": ["Random Forest prediction"],
    } for i in range(count)]


class TestSiteValidation(unittest.TestCase):
    def test_a1_plain_number(self):
        self.assertEqual(backend.validate_site("2000", SITES), 2000)

    def test_a2_dropdown_text(self):
        self.assertEqual(backend.validate_site("970 - WARRIGAL/HIGH ST RD", SITES), 970)

    def test_a3_empty_input(self):
        for text in ("", "   "):
            with self.assertRaises(ValueError):
                backend.validate_site(text, SITES)

    def test_a4_letters(self):
        with self.assertRaises(ValueError):
            backend.validate_site("abc", SITES)

    def test_a5_negative_and_decimal(self):
        for text in ("-5", "2000.5"):
            with self.assertRaises(ValueError):
                backend.validate_site(text, SITES)

    def test_a6_unknown_site(self):
        with self.assertRaises(ValueError):
            backend.validate_site("9999", SITES)

    def test_a7_same_origin_and_destination(self):
        with self.assertRaises(ValueError):
            backend.validate_pair(2000, 2000)
        backend.validate_pair(2000, 3002)  # a different pair is accepted


class TestRouteCount(unittest.TestCase):
    def test_a8_clamp(self):
        self.assertEqual(backend.clamp_routes("0"), 1)
        self.assertEqual(backend.clamp_routes("3"), 3)
        self.assertEqual(backend.clamp_routes("99"), 5)
        self.assertEqual(backend.clamp_routes("abc"), 5)


class TestConfig(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)

    def path(self, name):
        return os.path.join(self.folder.name, name)

    def test_a9_missing_file_uses_defaults(self):
        config = backend.load_config(self.path("missing.yaml"))
        self.assertEqual(config["gui"]["default_origin"], 2000)
        self.assertEqual(config["gui"]["default_destination"], 3002)
        self.assertEqual(config["routing"]["max_routes"], 5)

    def test_a10_bad_yaml_uses_defaults(self):
        with open(self.path("bad.yaml"), "w", encoding="utf-8") as handle:
            handle.write("::: [not valid yaml")
        config = backend.load_config(self.path("bad.yaml"))
        self.assertEqual(config["routing"]["max_routes"], 5)
        self.assertTrue(config["routing"]["use_traffic"])

    def test_a11_save_then_load(self):
        config = backend.load_config(self.path("missing.yaml"))
        config["gui"]["default_origin"] = 970
        config["routing"]["max_routes"] = 3
        config["routing"]["use_traffic"] = False
        backend.save_config(config, self.path("saved.yaml"))
        loaded = backend.load_config(self.path("saved.yaml"))
        self.assertEqual(loaded["gui"]["default_origin"], 970)
        self.assertEqual(loaded["routing"]["max_routes"], 3)
        self.assertFalse(loaded["routing"]["use_traffic"])


class TestRouteRows(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)

    def test_a12_rows_convert_seconds_to_minutes(self):
        rows = backend.routes_to_rows(sample_routes(2))
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["travel_time_min"], 10.0)
        self.assertEqual(rows[1]["travel_time_min"], 11.0)
        self.assertEqual(rows[0]["sites"], 3)
        self.assertEqual(rows[0]["path"], "2000 > 970 > 3002")

    def test_a12b_missing_time_is_none(self):
        routes = sample_routes(1)
        routes[0]["travel_time_seconds"] = None  # distance-only mode
        self.assertIsNone(backend.routes_to_rows(routes)[0]["travel_time_min"])

    def test_a13_csv_export_row_count(self):
        target = os.path.join(self.folder.name, "routes.csv")
        backend.export_routes_csv(sample_routes(4), target)
        with open(target, newline="", encoding="utf-8") as handle:
            lines = list(csv.reader(handle))
        self.assertEqual(len(lines), 5)  # header + 4 routes
        self.assertIn("travel_time_min", lines[0])

    def test_a14_export_with_no_routes(self):
        with self.assertRaises(ValueError):
            backend.export_routes_csv([], os.path.join(self.folder.name, "none.csv"))


class TestPathExtraction(unittest.TestCase):
    def test_a15_extract_path(self):
        self.assertEqual(backend._extract_path({"path": [1, 2, 3], "nodes_created": 9}), [1, 2, 3])
        self.assertEqual(backend._extract_path(([1, 2], 5)), [1, 2])
        self.assertIsNone(backend._extract_path({"path": ["1", "2"]}))  # string IDs are rejected
        self.assertIsNone(backend._extract_path(None))
        self.assertIsNone(backend._extract_path({"path": []}))


# ------------------------------------------------------------ integration
try:
    from routing import route_service  # noqa: F401
    ROUTING_AVAILABLE = True
except Exception:
    ROUTING_AVAILABLE = False


@unittest.skipUnless(ROUTING_AVAILABLE, "routing package not importable")
class TestRoutingIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        backend.use_project_root()  # routing reads data/... with relative paths

    def test_i1_normal_trip_traffic_aware(self):
        routes = backend.get_top_routes(2000, 3002, use_traffic=True)
        self.assertTrue(1 <= len(routes) <= 5)
        times = [r["travel_time_seconds"] for r in routes]
        self.assertTrue(all(t is not None and t > 0 for t in times))
        self.assertEqual(times, sorted(times))  # fastest first

    def test_i2_sites_without_predictions_do_not_crash(self):
        for destination in (3685, 4264):
            routes = backend.get_top_routes(2000, destination, use_traffic=True)
            self.assertGreaterEqual(len(routes), 1)

    def test_i3_invalid_site_gives_no_routes(self):
        self.assertEqual(backend.get_top_routes(9999, 3002, use_traffic=True), [])

    def test_i4_all_seven_algorithms_run(self):
        rows = backend.run_algorithms(2000, 3002)
        self.assertEqual(len(rows), 7)
        self.assertEqual([r["algorithm"] for r in rows],
                         ["BFS", "DFS", "GBFS", "A*", "UCS", "CUS1", "CUS2"])
        for row in rows:
            self.assertEqual(row["error"], "", f"{row['algorithm']} raised an error")
            self.assertTrue(row["found"], f"{row['algorithm']} found no path")


if __name__ == "__main__":
    unittest.main()