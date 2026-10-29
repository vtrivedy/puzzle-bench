"""Opus R1 candidate geometries (global goal voxels, fixed orientations)."""


def box(x0, x1, y0, y1, z0, z1):
    return {(x, y, z) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1)
            for z in range(z0, z1 + 1)}


def lock3():
    """Frame B, slider A, key C. Level-2: every piece trapped at goal."""
    A = {(x, 1, 3) for x in range(2, 6)}
    C = {(5, 1, 2), (5, 2, 2), (5, 2, 3), (4, 2, 3)}
    voids = ({(1, 1, 3)}                                  # A's one-unit play
             | {(x, 2, 3) for x in range(1, 4)}           # A's +y exit lane
             | {(x, 3, 3) for x in range(1, 5)}
             | {(5, 1, 4), (5, 2, 4), (4, 2, 4)})         # C's +z exit
    B = box(0, 6, 0, 3, 0, 4) - A - C - voids
    return {'A': A, 'B': B, 'C': C}


INSTANCES = {'lock3': lock3}
