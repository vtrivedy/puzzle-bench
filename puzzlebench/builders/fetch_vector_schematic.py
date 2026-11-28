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
    def merc_y(lat_deg: float) -> float:
        lat_r = math.radians(lat_deg)
        return math.log(math.tan(math.pi / 4 + lat_r / 2))

    x = (lon - west) / (east - west) * size
    y_top, y_bot = merc_y(north), merc_y(south)
    y = (y_top - merc_y(lat)) / (y_top - y_bot) * size
    return x, y


def overpass_query(south: float, west: float, north: float, east: float) -> dict:
    q = f"""
    [out:json][timeout:90];
    (
      way["highway"~"^(motorway|trunk|primary|secondary|tertiary|residential|unclassified|service|living_street|pedestrian|footway|cycleway|path)$"]({south},{west},{north},{east});
      way["waterway"~"^(river|canal|stream)$"]({south},{west},{north},{east});
      way["natural"="water"]({south},{west},{north},{east});
      relation["natural"="water"]({south},{west},{north},{east});
      way["natural"="coastline"]({south},{west},{north},{east});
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
        except Exception as exc:
            last = exc
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"overpass failed: {last}")


def _way_coords(el: dict) -> list[tuple[float, float]]:
    geom = el.get("geometry") or []
    return [(p["lon"], p["lat"]) for p in geom if "lon" in p and "lat" in p]


def _rings(segments: list[list[tuple[float, float]]]) -> list[list[tuple[float, float]]]:
    open_parts = [list(s) for s in segments if len(s) >= 2]
    rings = []
    while open_parts:
        ring = open_parts.pop(0)
        while ring[0] != ring[-1]:
            for i, part in enumerate(open_parts):
                if part[0] == ring[-1]:
                    ring += part[1:]
                elif part[-1] == ring[-1]:
                    ring += part[-2::-1]
                else:
                    continue
                open_parts.pop(i)
                break
            else:
                raise ValueError("multipolygon ring does not close")
        rings.append(ring)
    return rings


def water_areas(osm: dict) -> list[tuple[list, list]]:
    areas = []
    for el in osm.get("elements", []):
        tags = el.get("tags") or {}
        if tags.get("natural") != "water":
            continue
        if el["type"] == "way":
            coords = _way_coords(el)
            if len(coords) >= 4 and coords[0] == coords[-1]:
                areas.append(([coords], []))
        elif el["type"] == "relation":
            members = [m for m in el.get("members", []) if m.get("type") == "way"]
            outer = [_way_coords(m) for m in members if m.get("role", "outer") in ("outer", "")]
            inner = [_way_coords(m) for m in members if m.get("role") == "inner"]
            areas.append((_rings(outer), _rings(inner)))
    return areas


def sea_mask(osm: dict, size: int, pix) -> Image.Image:
    """Sea inside the frame: coastline ways keep land on their left, so flood the right side."""
    sea = Image.new("L", (size, size), 0)
    draw = ImageDraw.Draw(sea)
    lines = []
    for el in osm.get("elements", []):
        if (el.get("tags") or {}).get("natural") == "coastline":
            pts = [pix(lon, lat) for lon, lat in _way_coords(el)]
            if len(pts) >= 2:
                draw.line(pts, fill=128, width=3)
                lines.append(pts)
    for pts in lines:
        for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
            length = math.hypot(x1 - x0, y1 - y0)
            if length < 1:
                continue
            sx = (x0 + x1) / 2 - 5 * (y1 - y0) / length
            sy = (y0 + y1) / 2 + 5 * (x1 - x0) / length
            seed = (int(sx), int(sy))
            if 0 <= seed[0] < size and 0 <= seed[1] < size and sea.getpixel(seed) == 0:
                ImageDraw.floodfill(sea, seed, 255)
    return sea.point(lambda v: 255 if v else 0)


def render(cfg: dict, osm: dict) -> Image.Image:
    size = cfg["size"]
    paper = (252, 250, 242)
    road = (20, 22, 28)
    water = (55, 95, 140)
    building = (100, 98, 92)
    img = Image.new("RGB", (size, size), paper)
    draw = ImageDraw.Draw(img)

    def pix(lon, lat):
        return lonlat_to_pixel(lon, lat, cfg["west"], cfg["north"], cfg["east"], cfg["south"], size)

    mask = Image.new("L", (size, size), 0)
    mask_draw = ImageDraw.Draw(mask)
    for outer, inner in water_areas(osm):
        hole = Image.new("L", (size, size), 0)
        hole_draw = ImageDraw.Draw(hole)
        for ring in outer:
            hole_draw.polygon([pix(lon, lat) for lon, lat in ring], fill=255)
        for ring in inner:
            hole_draw.polygon([pix(lon, lat) for lon, lat in ring], fill=0)
        mask.paste(255, (0, 0), hole)
    for el in osm.get("elements", []):
        tags = el.get("tags") or {}
        coords = _way_coords(el)
        if el["type"] != "way" or len(coords) < 2:
            continue
        pts = [pix(lon, lat) for lon, lat in coords]
        if tags.get("waterway") in {"river", "canal"}:
            mask_draw.line(pts, fill=255, width=5)
        elif tags.get("waterway") == "stream":
            mask_draw.line(pts, fill=255, width=2)
    mask.paste(255, (0, 0), sea_mask(osm, size, pix))
    img.paste(water, (0, 0), mask)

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
        draw.polygon(pts, outline=building, fill=(235, 233, 225))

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
    ap.add_argument("--osm", type=Path, help="render a saved Overpass response instead of querying")
    args = ap.parse_args()
    cfg = BOSTON
    if args.osm:
        osm = json.loads(args.osm.read_text())
    else:
        print("querying overpass…", cfg["south"], cfg["west"], cfg["north"], cfg["east"])
        osm = overpass_query(cfg["south"], cfg["west"], cfg["north"], cfg["east"])
    n = len(osm.get("elements", []))
    print(f"elements: {n}")
    args.out.mkdir(parents=True, exist_ok=True)
    raw_path = args.out / f"{cfg['name']}_overpass.json"
    raw_path.write_text(json.dumps({"count": n, "bbox": cfg}))
    img = render(cfg, osm)
    out = args.out / f"{cfg['name']}_vector_schematic_z16.png"
    img.info.clear()
    img.save(out, compress_level=9)
    arr = np.asarray(img, dtype=float)
    print("wrote", out, "std", float(arr.std()), "mean", float(arr.mean()))
    if not args.osm:
        (args.out / f"{cfg['name']}_overpass_full.json").write_text(json.dumps(osm))


if __name__ == "__main__":
    main()
