"""Render a clean vector schematic (roads/water/buildings) for map-aerial.

Uses Overpass API → WebMercator projection matching the USGS/OSM z16 mosaic
bounds. No POI, no labels. ODbL — credit OSM.
"""
from __future__ import annotations

import argparse
import json
import math
import time
import urllib.parse
import urllib.request
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

UA = "puzzle-bench-map-aerial/0.2 (+https://github.com/vtrivedy/puzzle-bench)"
OVERPASS = "https://overpass-api.de/api/interpreter"

# Boston v3 mosaic bounds (z16 origin 19826,24237, n=6)
BOSTON = {
    "name": "boston",
    "west": -71.092529296875,
    "south": 42.34636533160187,
    "east": -71.0595703125,
    "north": 42.37072014353195,
    "size": 1536,
}


def lonlat_to_pixel(lon: float, lat: float, west: float, north: float,
                    east: float, south: float, size: int) -> tuple[float, float]:
    """Project lon/lat into image pixels matching WebMercator tile mosaic."""
    def merc_y(lat_deg: float) -> float:
        lat_r = math.radians(lat_deg)
        return math.log(math.tan(math.pi / 4 + lat_r / 2))

    x = (lon - west) / (east - west) * size
    y_top, y_bot = merc_y(north), merc_y(south)
    y = (y_top - merc_y(lat)) / (y_top - y_bot) * size
    return x, y


def overpass_query(south: float, west: float, north: float, east: float) -> dict:
    # Pull ways/relations we need; drop names via out geom only.
    q = f"""
    [out:json][timeout:90];
    (
      way["highway"~"^(motorway|trunk|primary|secondary|tertiary|residential|unclassified|service|living_street|pedestrian|footway|cycleway|path)$"]({south},{west},{north},{east});
      way["waterway"~"^(river|canal|stream)$"]({south},{west},{north},{east});
      way["natural"="water"]({south},{west},{north},{east});
      relation["natural"="water"]({south},{west},{north},{east});
      way["building"]({south},{west},{north},{east});
    );
    out body geom;
    >;
    out skel qt;
    """
    data = urllib.parse.urlencode({"data": q}).encode()
    req = urllib.request.Request(
        OVERPASS, data=data, headers={"User-Agent": UA, "Content-Type": "application/x-www-form-urlencoded"}
    )
    last = None
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                return json.loads(resp.read().decode())
        except Exception as exc:  # noqa: BLE001
            last = exc
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"overpass failed: {last}")


def _way_coords(el: dict) -> list[tuple[float, float]]:
    geom = el.get("geometry") or []
    return [(p["lon"], p["lat"]) for p in geom if "lon" in p and "lat" in p]


def render(cfg: dict, osm: dict) -> Image.Image:
    size = cfg["size"]
    paper = (252, 250, 242)
    road = (20, 22, 28)
    water = (40, 70, 110)
    building = (90, 88, 82)
    img = Image.new("RGB", (size, size), paper)
    draw = ImageDraw.Draw(img)

    def pix(lon, lat):
        return lonlat_to_pixel(lon, lat, cfg["west"], cfg["north"], cfg["east"], cfg["south"], size)

    # Water polygons / lines first
    for el in osm.get("elements", []):
        tags = el.get("tags") or {}
        coords = _way_coords(el)
        if len(coords) < 2:
            continue
        pts = [pix(lon, lat) for lon, lat in coords]
        if tags.get("natural") == "water" or tags.get("waterway") in {"river", "canal"}:
            if coords[0] == coords[-1] and len(coords) >= 4:
                draw.polygon(pts, fill=water)
            else:
                draw.line(pts, fill=water, width=5)
        elif tags.get("waterway") == "stream":
            draw.line(pts, fill=water, width=2)

    # Buildings
    for el in osm.get("elements", []):
        tags = el.get("tags") or {}
        if "building" not in tags:
            continue
        coords = _way_coords(el)
        if len(coords) < 3:
            continue
        pts = [pix(lon, lat) for lon, lat in coords]
        if coords[0] != coords[-1]:
            pts.append(pts[0])
        draw.polygon(pts, outline=building, fill=(230, 228, 220))

    # Roads by importance (wider first underlay feel — draw major last on top)
    road_w = {
        "motorway": 7, "trunk": 6, "primary": 5, "secondary": 4,
        "tertiary": 3, "residential": 2, "unclassified": 2,
        "service": 1, "living_street": 2, "pedestrian": 1,
        "footway": 1, "cycleway": 1, "path": 1,
    }
    for el in osm.get("elements", []):
        tags = el.get("tags") or {}
        hw = tags.get("highway")
        if not hw:
            continue
        coords = _way_coords(el)
        if len(coords) < 2:
            continue
        pts = [pix(lon, lat) for lon, lat in coords]
        draw.line(pts, fill=road, width=road_w.get(hw, 2))

    return img


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=Path("output/map-aerial/raw"))
    ap.add_argument("--scene", default="boston", choices=["boston"])
    args = ap.parse_args()
    cfg = BOSTON
    print("querying overpass…", cfg["south"], cfg["west"], cfg["north"], cfg["east"])
    osm = overpass_query(cfg["south"], cfg["west"], cfg["north"], cfg["east"])
    n = len(osm.get("elements", []))
    print(f"elements: {n}")
    args.out.mkdir(parents=True, exist_ok=True)
    raw_path = args.out / f"{cfg['name']}_overpass.json"
    raw_path.write_text(json.dumps({"count": n, "bbox": cfg}))
    # Save slim meta only; full OSM can be large — keep geom render input transient
    img = render(cfg, osm)
    out = args.out / f"{cfg['name']}_vector_schematic_z16.png"
    img.info.clear()
    img.save(out, compress_level=9)
    arr = np.asarray(img, dtype=float)
    print("wrote", out, "std", float(arr.std()), "mean", float(arr.mean()))
    # also dump full osm for audit (may be big)
    (args.out / f"{cfg['name']}_overpass_full.json").write_text(json.dumps(osm))


if __name__ == "__main__":
    main()
