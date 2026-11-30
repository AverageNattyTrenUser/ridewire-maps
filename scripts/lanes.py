#!/usr/bin/env python3
"""Adds the lane arrows at junctions to a region's place list, for Ridewire's lane guidance.

Input:  lanes.geojsonseq  the region's roads with lane arrows, from `osmium export` (see the
                          workflow): ways tagged turn:lanes, turn:lanes:forward or
                          turn:lanes:backward, as lines
Output: table lane(lat, lon, bearing, lanes) in the place list (added; the rest is left as is)
        lat, lon  where the road meets the junction (the end of the way, in the direction the
                  arrows are for)
        bearing   the direction of travel arriving there, degrees clockwise from north, over the
                  last 25 m or so
        lanes     the arrows, left to right, as OpenStreetMap has them: "left|through|through;right"

turn:lanes on a one-way road is for its direction; on a two-way road only the :forward and
:backward versions say which way they're for (plain turn:lanes there is ambiguous, so it's left
out). A value with anything but the standard arrows is left out too.

Usage: lanes.py lanes.geojsonseq places.db
"""
import json
import math
import sqlite3
import sys

ARROWS = {
    "", "none", "through", "left", "right", "slight_left", "slight_right", "sharp_left",
    "sharp_right", "reverse", "merge_to_left", "merge_to_right",
}
MAX_LANES = 10
BACK_M = 25.0


def dist(a, b):
    """Metres between two [lon, lat] points (equirectangular: fine over a few hundred metres)."""
    lat = math.radians((a[1] + b[1]) / 2)
    dx = math.radians(b[0] - a[0]) * math.cos(lat)
    dy = math.radians(b[1] - a[1])
    return 6371000.0 * math.hypot(dx, dy)


def bearing(a, b):
    """Degrees clockwise from north, from [lon, lat] a to b."""
    la1, la2 = math.radians(a[1]), math.radians(b[1])
    dl = math.radians(b[0] - a[0])
    y = math.sin(dl) * math.cos(la2)
    x = math.cos(la1) * math.sin(la2) - math.sin(la1) * math.cos(la2) * math.cos(dl)
    return (math.degrees(math.atan2(y, x)) + 360.0) % 360.0


def clean(v):
    """The arrows as the app reads them, or None if the value isn't a lane list."""
    if not isinstance(v, str):
        return None
    lanes = [";".join(a.strip().lower() for a in lane.split(";")) for lane in v.strip().split("|")]
    if not v.strip() or len(lanes) > MAX_LANES:
        return None
    for lane in lanes:
        if any(a not in ARROWS for a in lane.split(";")):
            return None
    return "|".join(lanes)


def arriving(coords):
    """Where a way ends and the direction it arrives in: (lat, lon, bearing), or None."""
    end = coords[-1]
    i = len(coords) - 2
    while i > 0 and dist(coords[i], end) < BACK_M:
        i -= 1
    if i < 0 or dist(coords[i], end) < 1.0:
        return None
    return round(end[1], 6), round(end[0], 6), round(bearing(coords[i], end), 1)


def spots(feature):
    """The lane lists a way carries, each with where and which way it applies."""
    g = feature.get("geometry") or {}
    if g.get("type") != "LineString":
        return []
    coords = g.get("coordinates") or []
    if len(coords) < 2:
        return []
    t = feature.get("properties") or {}
    oneway = t.get("oneway")
    forward_only = oneway in ("yes", "1", "true") or t.get("highway") in ("motorway", "motorway_link") \
        or t.get("junction") in ("roundabout", "circular")
    backward_only = oneway in ("-1", "reverse")
    out = []
    fwd = t.get("turn:lanes:forward") or (t.get("turn:lanes") if forward_only and not backward_only else None)
    bwd = t.get("turn:lanes:backward") or (t.get("turn:lanes") if backward_only else None)
    for lanes, line in ((fwd, coords), (bwd, list(reversed(coords)))):
        v = clean(lanes)
        if v is None:
            continue
        at = arriving(line)
        if at is not None:
            out.append(at + (v,))
    return out


def main(src, db):
    rows = set()
    with open(src, encoding="utf-8") as f:
        for line in f:
            line = line.strip().lstrip("\x1e")
            if not line:
                continue
            try:
                feature = json.loads(line)
            except ValueError:
                continue
            rows.update(spots(feature))
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE IF NOT EXISTS lane (lat REAL NOT NULL, lon REAL NOT NULL, bearing REAL NOT NULL, lanes TEXT NOT NULL)")
    con.execute("DELETE FROM lane")
    con.executemany("INSERT INTO lane (lat, lon, bearing, lanes) VALUES (?, ?, ?, ?)", sorted(rows))
    con.execute("CREATE INDEX IF NOT EXISTS lane_lat ON lane (lat)")
    con.commit()
    con.execute("VACUUM")
    con.close()
    print(f"{len(rows)} lane lists")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    main(sys.argv[1], sys.argv[2])
