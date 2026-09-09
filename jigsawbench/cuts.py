"""Cut a raster by assigning each pixel to exactly one owner.

No independent polygon rasterization, antialiasing, overlapping edge pixels,
gaps, or subpixel operations. Shared seams are modified exactly once.
"""
import numpy as np
from .common import Stream

ALGORITHMS = ("square", "classic", "organic")
CUT_VERSION = "ownership-tabs-v1"


def ownership(width: int, height: int, rows: int, cols: int,
              algorithm: str, seed: str) -> tuple[np.ndarray, int]:
    if algorithm not in ALGORITHMS:
        raise ValueError(f"algorithm must be one of {ALGORITHMS}")
    if rows < 1 or cols < 1 or rows * cols < 2:
        raise ValueError("A puzzle needs at least two pieces")
    if width % cols or height % rows:
        raise ValueError(
            f"Image {width}x{height} is not divisible by {cols} columns and {rows} rows. "
            "Choose compatible dimensions; no silent resize or crop is performed.")
    cw, ch = width // cols, height // rows
    if min(cw, ch) < 24:
        raise ValueError("Each core cell must be at least 24x24 pixels")
    yy, xx = np.ogrid[:height, :width]
    labels = ((yy // ch) * cols + xx // cw).astype(np.int32)
    if algorithm == "square":
        return labels, 0
    rng = Stream(seed, "geometry-v1")
    # max protrusion = 2.2r, always < 1/4 of the smaller core dimension.
    radius_max = max(2, min(cw, ch) * 105 // 1000)
    padding = 3 * radius_max + 2

    def tab(vertical: bool, boundary: int, start: int, length: int,
            first: int, second: int):
        if algorithm == "classic":
            radius, center, sign = radius_max, start + length // 2, 1
        else:
            radius = max(2, radius_max * (72 + rng.below(29)) // 100)
            center = start + length * (38 + rng.below(25)) // 100
            sign = 1 if rng.below(2) else -1
        normal = boundary + sign * (radius * 6 // 5)
        # Work on one small seam neighborhood; integer pixel-center geometry.
        if vertical:
            x0, x1 = max(0, boundary-padding), min(width, boundary+padding)
            y0, y1 = max(0, center-radius-1), min(height, center+radius+2)
            y, x = np.ogrid[y0:y1, x0:x1]
            n, t = x, y
        else:
            x0, x1 = max(0, center-radius-1), min(width, center+radius+2)
            y0, y1 = max(0, boundary-padding), min(height, boundary+padding)
            y, x = np.ogrid[y0:y1, x0:x1]
            n, t = y, x
        # Doubled coordinates represent centers (x+1/2, y+1/2) exactly.
        circle = (2*n+1-2*normal)**2 + (2*t+1-2*center)**2 <= (2*radius)**2
        neck = ((n >= min(boundary, normal)) & (n < max(boundary, normal))
                & (abs(2*t+1-2*center) <= max(2, radius)))
        region = labels[y0:y1, x0:x1]
        selected = circle | neck
        if np.any(selected & (region != first) & (region != second)):
            raise AssertionError("A tab crossed an unrelated seam")
        region[selected] = first if sign == 1 else second

    for r in range(rows):
        for c in range(cols-1):
            tab(True, (c+1)*cw, r*ch, ch, r*cols+c, r*cols+c+1)
    for r in range(rows-1):
        for c in range(cols):
            tab(False, (r+1)*ch, c*cw, cw, r*cols+c, (r+1)*cols+c)
    return labels, padding
