"""Turn the US county map file into ready-to-draw shapes for one state's web map.

You only need to run this again to draw a different state. Its output is committed.

    1. Download https://cdn.jsdelivr.net/npm/us-atlas@3.0.1/counties-10m.json into data/raw/
    2. python3 -m src.county_shapes            # Michigan
       python3 -m src.county_shapes --state 39  # another state, by its 2-digit FIPS code

The file comes from the US Census Bureau's county boundaries, packaged by us-atlas (ISC licence).
It is TopoJSON: borders are stored once as "arcs" and each county lists the arcs around it.
Uses only the standard library.
"""
import argparse
import json
import math
from pathlib import Path

ROOT = Path(__file__).parent.parent
ATLAS = ROOT / "data" / "raw" / "counties-10m.json"
OUT = ROOT / "public" / "data" / "county_shapes.json"
MICHIGAN = "26"
WIDTH = 800


def decode_arcs(topology):
    """Undo TopoJSON's compression: each arc becomes a list of (longitude, latitude)."""
    (sx, sy), (tx, ty) = topology["transform"]["scale"], topology["transform"]["translate"]
    arcs = []
    for arc in topology["arcs"]:
        x = y = 0
        points = []
        for dx, dy in arc:
            x, y = x + dx, y + dy
            points.append((x * sx + tx, y * sy + ty))
        arcs.append(points)
    return arcs


def ring_points(arc_ids, arcs):
    """Join arcs into one closed outline. A negative id ~i means arc i drawn backwards."""
    ring = []
    for i in arc_ids:
        points = arcs[i] if i >= 0 else arcs[~i][::-1]
        ring.extend(points[1:] if ring else points)
    return ring


def rings_of(geometry, arcs):
    polygons = [geometry["arcs"]] if geometry["type"] == "Polygon" else geometry["arcs"]
    return [ring_points(r, arcs) for polygon in polygons for r in polygon]


def albers(lon_mid, lat_low, lat_high):
    """An equal-area projection centred on the state, so no county looks bigger than it is."""
    p1, p2 = math.radians(lat_low), math.radians(lat_high)
    n = (math.sin(p1) + math.sin(p2)) / 2
    c = math.cos(p1) ** 2 + 2 * n * math.sin(p1)

    def project(lon, lat):
        r = math.sqrt(c - 2 * n * math.sin(math.radians(lat))) / n
        a = n * math.radians(lon - lon_mid)
        return r * math.sin(a), r * math.cos(a)  # y grows downwards, as on a screen
    return project


def build(topology, state=MICHIGAN, width=WIDTH):
    arcs = decode_arcs(topology)
    counties = [(str(g["id"]), g["properties"]["name"], rings_of(g, arcs))
                for g in topology["objects"]["counties"]["geometries"]
                if str(g["id"]).startswith(state)]
    if not counties:
        raise ValueError(f"No counties found for state code {state}")

    points = [p for _, _, rings in counties for ring in rings for p in ring]
    lons, lats = [p[0] for p in points], [p[1] for p in points]
    project = albers((min(lons) + max(lons)) / 2, min(lats), max(lats))
    flat = [project(*p) for p in points]
    left, top = min(p[0] for p in flat), min(p[1] for p in flat)
    scale = width / (max(p[0] for p in flat) - left)
    height = math.ceil((max(p[1] for p in flat) - top) * scale)

    out = []
    for fips, name, rings in sorted(counties):
        parts = []
        for ring in rings:
            xy = [project(*p) for p in ring]
            parts.append("M" + "L".join(f"{(x - left) * scale:.1f},{(y - top) * scale:.1f}"
                                        for x, y in xy) + "Z")
        out.append({"fips": fips, "name": name, "path": "".join(parts)})
    return {"state": state, "source": "US Census Bureau county boundaries, via us-atlas 3.0.1",
            "width": width, "height": height, "counties": out}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--state", default=MICHIGAN)
    ap.add_argument("--atlas", type=Path, default=ATLAS)
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args()
    shapes = build(json.loads(args.atlas.read_text()), args.state)
    args.out.write_text(json.dumps(shapes, separators=(",", ":")) + "\n")
    print(f"Wrote {len(shapes['counties'])} counties to {args.out}")
