"""Tests for scripts/lanes.py on a few made-up roads. Run: python3 -m unittest discover -s tests"""
import json
import os
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import lanes  # noqa: E402


def road(coords, **tags):
    return {"type": "Feature", "geometry": {"type": "LineString", "coordinates": coords}, "properties": tags}


# 100 m east along a street at about -33.9, then the junction at its east end.
EAST = [[18.4000, -33.9000], [18.4005, -33.9000], [18.40108, -33.9000]]


class LanesTest(unittest.TestCase):
    def test_a_one_way_road_gives_its_lanes_at_its_end(self):
        [(lat, lon, b, v)] = lanes.spots(road(EAST, oneway="yes", **{"turn:lanes": "left|through|through;right"}))
        self.assertEqual((lat, lon), (-33.9, 18.40108))
        self.assertAlmostEqual(b, 90.0, delta=0.5)
        self.assertEqual(v, "left|through|through;right")

    def test_forward_and_backward_on_a_two_way_road(self):
        got = lanes.spots(road(EAST, **{"turn:lanes:forward": "left|through", "turn:lanes:backward": "through|right"}))
        by_way = {round(b): (lat, lon, v) for lat, lon, b, v in got}
        self.assertEqual(by_way[90], (-33.9, 18.40108, "left|through"))
        self.assertEqual(by_way[270], (-33.9, 18.4, "through|right"))

    def test_plain_turn_lanes_on_a_two_way_road_is_ambiguous(self):
        self.assertEqual(lanes.spots(road(EAST, **{"turn:lanes": "left|through"})), [])

    def test_implied_one_ways_and_one_way_against_the_drawing(self):
        self.assertEqual(len(lanes.spots(road(EAST, highway="motorway", **{"turn:lanes": "through|through|slight_right"}))), 1)
        self.assertEqual(len(lanes.spots(road(EAST, junction="roundabout", **{"turn:lanes": "left|through"}))), 1)
        [(lat, lon, b, v)] = lanes.spots(road(EAST, oneway="-1", **{"turn:lanes": "left|right"}))
        self.assertEqual((lat, lon), (-33.9, 18.4))
        self.assertAlmostEqual(b, 270.0, delta=0.5)

    def test_odd_values_are_left_out_and_the_rest_cleaned(self):
        self.assertIsNone(lanes.clean("left|banana"))
        self.assertIsNone(lanes.clean(""))
        self.assertIsNone(lanes.clean("|".join(["through"] * 11)))
        self.assertEqual(lanes.clean(" Left |none||Through;Right "), "left|none||through;right")

    def test_the_direction_comes_from_the_last_stretch(self):
        # East, then a bend north just before the junction: it arrives heading north.
        bend = [[18.4000, -33.9000], [18.4010, -33.9000], [18.4010, -33.8995]]
        [(lat, lon, b, v)] = lanes.spots(road(bend, oneway="yes", **{"turn:lanes": "left|right"}))
        self.assertAlmostEqual(b, 0.0, delta=1.0)

    def test_a_too_short_way_or_no_line_gives_nothing(self):
        self.assertEqual(lanes.spots(road([[18.4, -33.9], [18.4, -33.9]], oneway="yes", **{"turn:lanes": "left"})), [])
        self.assertEqual(lanes.spots({"type": "Feature", "geometry": {"type": "Point", "coordinates": [18.4, -33.9]},
                                      "properties": {"turn:lanes": "left"}}), [])

    def test_the_table_is_added_to_the_place_list(self):
        with tempfile.TemporaryDirectory() as d:
            src = os.path.join(d, "lanes.geojsonseq")
            db = os.path.join(d, "places.db")
            con = sqlite3.connect(db)
            con.execute("CREATE TABLE place (id INTEGER PRIMARY KEY, name TEXT)")
            con.execute("INSERT INTO place VALUES (1, 'Kept')")
            con.commit()
            con.close()
            with open(src, "w") as f:
                for feat in (road(EAST, oneway="yes", **{"turn:lanes": "left|through"}),
                             road(EAST, oneway="yes", **{"turn:lanes": "left|through"}),
                             road(EAST, **{"turn:lanes:backward": "through|right"})):
                    f.write("\x1e" + json.dumps(feat) + "\n")
                f.write("not json\n")
            lanes.main(src, db)
            con = sqlite3.connect(db)
            self.assertEqual(con.execute("SELECT name FROM place").fetchall(), [("Kept",)])
            rows = con.execute("SELECT lat, lon, round(bearing), lanes FROM lane ORDER BY lanes").fetchall()
            self.assertEqual(rows, [(-33.9, 18.40108, 90.0, "left|through"), (-33.9, 18.4, 270.0, "through|right")])
            self.assertTrue(con.execute("SELECT 1 FROM sqlite_master WHERE name = 'lane_lat'").fetchone())
            con.close()


if __name__ == "__main__":
    unittest.main()
