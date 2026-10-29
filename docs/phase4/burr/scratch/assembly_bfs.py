"""Assembly-state BFS for interlocking burr tasks (fixed orientations, unit slides)."""
from __future__ import annotations
from collections import deque
from itertools import permutations
import json

AXES = {
    '+x': (1, 0, 0), '-x': (-1, 0, 0),
    '+y': (0, 1, 0), '-y': (0, -1, 0),
    '+z': (0, 0, 1), '-z': (0, 0, -1),
}

def cells(vox, at):
    ax, ay, az = at
    return {(x + ax, y + ay, z + az) for x, y, z in vox}

def in_bounds(c, bounds):
    mn, mx = bounds
    return mn[0] <= c[0] < mx[0] and mn[1] <= c[1] < mx[1] and mn[2] <= c[2] < mx[2]

def legal_step(vox, at, axis, fixture, others, bounds):
    dx, dy, dz = AXES[axis]
    nxt = (at[0] + dx, at[1] + dy, at[2] + dz)
    swept = cells(vox, nxt)
    for c in swept:
        if not in_bounds(c, bounds) or c in fixture or c in others:
            return None
    return nxt

def state_key(ats):
    return tuple(sorted((pid, at) for pid, at in ats.items()))

def occupancy(pieces, ats):
    occ = set()
    for pid, vox in pieces.items():
        occ |= cells(vox, ats[pid])
    return occ

def overlaps(pieces, ats, fixture):
    seen = set(fixture)
    for pid, vox in pieces.items():
        c = cells(vox, ats[pid])
        if c & seen:
            return True
        seen |= c
    return False

def ray_escape(pid, pieces, ats, fixture, bounds, max_steps=64):
    """True if piece can translate to infinity (leave workspace) with others fixed."""
    vox = pieces[pid]
    others = set()
    for oid, oat in ats.items():
        if oid != pid:
            others |= cells(pieces[oid], oat)
    at0 = ats[pid]
    for axis, (dx, dy, dz) in AXES.items():
        at = at0
        ok = True
        for _ in range(max_steps):
            nxt = legal_step(vox, at, axis, fixture, others, bounds)
            if nxt is None:
                ok = False
                break
            at = nxt
        if ok:
            # escaped through max_steps without collision — treat as free escape
            return True
    return False

def interlocking_level(pieces, ats, fixture, bounds):
    """Level 1 = no piece has a straight-line escape with others fixed."""
    free = [pid for pid in pieces if ray_escape(pid, pieces, ats, fixture, bounds)]
    return 0 if free else 1, free

def bfs_to_target(pieces, start, target_occ, fixture, bounds, max_states=500_000):
    q = deque([(start, [])])
    seen = {state_key(start)}
    best = None
    explored = 0
    while q:
        ats, route = q.popleft()
        explored += 1
        if explored > max_states:
            break
        occ = occupancy(pieces, ats)
        if occ == target_occ and not overlaps(pieces, ats, fixture):
            best = route
            break
        for pid, vox in pieces.items():
            others = set()
            for oid, oat in ats.items():
                if oid != pid:
                    others |= cells(pieces[oid], oat)
            for axis in AXES:
                nxt = legal_step(vox, ats[pid], axis, fixture, others, bounds)
                if nxt is None:
                    continue
                nats = dict(ats); nats[pid] = nxt
                sk = state_key(nats)
                if sk in seen:
                    continue
                seen.add(sk)
                q.append((nats, route + [{'id': pid, 'axis': axis, 'steps': 1}]))
    return {
        'shortest_route_len': None if best is None else len(best),
        'oracle_route': best,
        'bfs_states_explored': explored,
        'seen_states': len(seen),
        'exhausted': explored <= max_states and not q if best is None else True,
    }

def fillings(pieces, target_occ, bounds, fixture):
    """Enumerate exact covers of target with fixed orientations."""
    ids = list(pieces)
    options = []
    mn, mx = bounds
    for pid in ids:
        vox = pieces[pid]
        opts = []
        # try all anchors where transformed voxels subset of target
        # bounding: anchor = target_cell - local_cell for some pair
        for tx, ty, tz in target_occ:
            for lx, ly, lz in vox:
                at = (tx - lx, ty - ly, tz - lz)
                c = cells(vox, at)
                if c <= target_occ and all(in_bounds(p, bounds) for p in c) and not (c & fixture):
                    opts.append(at)
        options.append(sorted(set(opts)))
    sols = []
    def rec(i, used, ats):
        if i == len(ids):
            if used == target_occ:
                sols.append(dict(ats))
            return
        for at in options[i]:
            c = cells(pieces[ids[i]], at)
            if c & used:
                continue
            used2 = used | c
            ats[ids[i]] = at
            rec(i + 1, used2, ats)
            del ats[ids[i]]
    rec(0, set(), {})
    return sols

def settle_orders(pieces, start, goal_ats, fixture, bounds, max_states=200_000):
    """Feasible permutations of final-settle order (piece arrives at goal and never moves after)."""
    ids = list(pieces)
    feasible = []
    for order in permutations(ids):
        # Check existence of a route where each piece's LAST move ends at its goal,
        # and pieces settle in `order`.
        # Practical proxy: BFS restricted so once a piece hits its goal it cannot move,
        # and pieces may only first-hit-goal in order-prefix sequence... 
        # Simpler strong check: try to move pieces to goal one-by-one in order,
        # never moving an already-settled piece; allow unsettled to move freely.
        settled = set()
        ats = dict(start)
        ok = True
        for pid in order:
            # BFS moving only unsettled pieces until pid at goal
            q = deque([ats])
            seen = {state_key(ats)}
            found = None
            steps = 0
            while q and found is None and steps < max_states:
                cur = q.popleft(); steps += 1
                if cur[pid] == goal_ats[pid]:
                    found = cur
                    break
                for mid, vox in pieces.items():
                    if mid in settled:
                        continue
                    others = set()
                    for oid, oat in cur.items():
                        if oid != mid:
                            others |= cells(pieces[oid], oat)
                    for axis in AXES:
                        nxt = legal_step(vox, cur[mid], axis, fixture, others, bounds)
                        if nxt is None:
                            continue
                        n = dict(cur); n[mid] = nxt
                        sk = state_key(n)
                        if sk in seen:
                            continue
                        seen.add(sk)
                        q.append(n)
            if found is None:
                ok = False
                break
            ats = found
            settled.add(pid)
        if ok and all(ats[p] == goal_ats[p] for p in ids):
            feasible.append(order)
    return feasible

def analyze(instance):
    pieces = {p['id']: [tuple(v) for v in p['voxels']] for p in instance['pieces']}
    start = {p['id']: tuple(p['at']) for p in instance['initial']}
    fixture = {tuple(v) for v in instance.get('fixture', {}).get('voxels', [])}
    bounds = (tuple(instance['workspace']['min']), tuple(instance['workspace']['max']))
    target = {tuple(v) for v in instance['reference']['voxels']}
    fills = fillings(pieces, target, bounds, fixture)
    print(f"fillings: {len(fills)}")
    if not fills:
        return {'error': 'no fillings'}
    # pick filling matching provided goals if any
    goals = instance.get('goals')
    if goals:
        goal_ats = {pid: tuple(at) for pid, at in goals.items()}
    else:
        goal_ats = fills[0]
    print('goal_ats', goal_ats)
    ilvl, free = interlocking_level(pieces, goal_ats, fixture, bounds)
    print(f"interlocking_level={ilvl} free_escapes={free}")
    # separated start?
    assem_box = (
        min(v[0] for v in target), min(v[1] for v in target), min(v[2] for v in target),
        max(v[0] for v in target)+1, max(v[1] for v in target)+1, max(v[2] for v in target)+1,
    )
    separated = True
    for pid, vox in pieces.items():
        for c in cells(vox, start[pid]):
            if (assem_box[0] <= c[0] < assem_box[3] and
                assem_box[1] <= c[1] < assem_box[4] and
                assem_box[2] <= c[2] < assem_box[5]):
                separated = False
    print(f"start_fully_outside_assembly_bbox={separated}")
    cert = bfs_to_target(pieces, start, target, fixture, bounds)
    print(f"shortest={cert['shortest_route_len']} seen={cert['seen_states']} explored={cert['bfs_states_explored']}")
    orders = settle_orders(pieces, start, goal_ats, fixture, bounds)
    print(f"feasible_settle_orders={len(orders)}/{len(list(__import__('itertools').permutations(pieces)))}")
    for o in orders:
        print(' ', o)
    # deadlock: orders that are NOT feasible
    return {
        'n_fillings': len(fills),
        'goal_ats': {k: list(v) for k, v in goal_ats.items()},
        'interlocking_level': ilvl,
        'free_escapes': free,
        'start_separated': separated,
        'shortest_route_len': cert['shortest_route_len'],
        'seen_states': cert['seen_states'],
        'feasible_settle_orders': [list(o) for o in orders],
        'oracle_route': cert['oracle_route'],
    }

# --- B1 candidate: two C jaws + key ---
# Jaw L (5 voxels): a C opening +x
#   z=1: (0,0),(0,1),(0,2)
#   z=0: (0,0)       (0,2)  -- wait, need tunnel along an axis
# Better: tunnel along +y
# Piece A (jaw): voxels forming U opening +y
#   (0,0,0),(1,0,0),(2,0,0), (0,0,1),(2,0,1)  — back wall + two arms at z=1? 
# Classic: two C's facing, key through.
# A local: (0,0,0),(0,1,0),(0,2,0),(1,0,0),(1,2,0)  # C opening +x in xy, flat z=0 — planar, not interlocking in 3D
# Need thickness. 3D C:
# A: ring segment
#   bottom: (0,0,0),(1,0,0),(2,0,0)
#   left:   (0,0,1)
#   right:  (2,0,1)
#   top-left/right arms extending in y for depth:
# Actually for a tunnel along y:
# A (south jaw): 
#   (0,0,0),(1,0,0),(2,0,0), (0,0,1),(2,0,1), (0,0,2),(1,0,2),(2,0,2)  # wall at y=0 with hole? that's a full wall
# Simpler interlocking from literature polycube "hook":
# Piece A: (0,0,0),(1,0,0),(0,1,0),(0,0,1)  # triomino corner + stub — too small

# Concrete B1v1:
# A (5): C in xz opening +x, extruded? 
# A: (0,0,0),(0,1,0),(0,2,0), (0,0,1),(0,2,1)   # C opening +z? no
# Let's define assembled target as 3x3x3 minus corners and some, with three pieces.

# B1v1 geometry (hand):
# A jaw at assembled at=(1,1,1): local voxels
A = [(0,0,0),(1,0,0),(2,0,0),(0,1,0),(0,2,0),(2,1,0),(2,2,0)]  # U in xy opening +y? missing center channel
# That's a U: bottom row x=0..2 y=0, arms at x=0 and x=2 for y=1,2. Hole at (1,1,0),(1,2,0).
A = [(0,0,0),(1,0,0),(2,0,0),(0,1,0),(2,1,0),(0,2,0),(2,2,0)]  # 7 cells U opening through y at x=1
# B same U but mirrored/rotated to stack in z forming a square tunnel:
# B local: U in xy at z=0 same? For interlocking we need B to be a U in xz or offset.
# Better known: "triple lock"
# A: bar with hook
#   A = [(0,0,0),(1,0,0),(2,0,0),(2,1,0),(2,1,1)]
# B = [(0,0,0),(0,1,0),(0,2,0),(1,2,0),(1,2,1)]
# K = [(0,0,0),(1,0,0),(2,0,0)]

# Redesign B1 as "box with key":
# Two L-shaped shells that form a hollow 3x3x2 ring; key fills the center column.
# A local (8): floor+two walls of a channel
A = [
    (0,0,0),(1,0,0),(2,0,0),  # floor row y=0
    (0,1,0),(2,1,0),          # sides
    (0,2,0),(1,2,0),(2,2,0),  # floor row y=2 — wait this closes. Channel along y at (1,1,0) only one cell.
]
# Channel along y through center:
# Floor U: (0,0,0),(1,0,0),(2,0,0),(0,1,0),(2,1,0),(0,2,0),(2,2,0) — open at (1,1) and open ends? ends open at y for x=1? 
# At y=0: (0,0),(1,0),(2,0) — closed end. For tunnel along y, ends should be open:
A = [
    (0,0,0),(2,0,0),
    (0,1,0),(2,1,0),
    (0,2,0),(2,2,0),
    (0,0,1),(2,0,1),
    (0,1,1),(2,1,1),
    (0,2,1),(2,2,1),
]  # two walls x=0 and x=2, y=0..2, z=0..1 — tunnel along y at x=1, z=0..1 (2 cells tall, 1 wide, 3 deep)
# B adds the roof/floor to close interlocking:
B = [
    (0,0,0),(1,0,0),(2,0,0),  # floor z=0 y=0
    (0,1,0),(1,1,0),(2,1,0),
    (0,2,0),(1,2,0),(2,2,0),
]  # full floor 3x3 — but then overlaps walls
# Place A at (0,0,0), B as roof at (0,0,2) covering z=2:
B = [
    (0,0,0),(1,0,0),(2,0,0),
    (0,1,0),(1,1,0),(2,1,0),
    (0,2,0),(1,2,0),(2,2,0),
]
# K key fills tunnel: (1,0,0),(1,1,0),(1,2,0),(1,0,1),(1,1,1),(1,2,1) — 6-voxel key
K = [(0,0,0),(0,1,0),(0,2,0),(0,0,1),(0,1,1),(0,2,1)]

# Assembled: A at (0,0,0), B roof at (0,0,2), K at (1,0,0)
# Target = union
def union_at(pieces_ats):
    occ=set()
    for vox,at in pieces_ats:
        occ |= cells(vox, at)
    return occ

target = union_at([
    (A,(0,0,0)),
    (B,(0,0,2)),
    (K,(1,0,0)),
])
print('target size', len(target), sorted(target)[:20], '...')

# Interlocking check: with A,B,K assembled, can K escape along +/-y?
inst = {
    'pieces': [
        {'id':'A','voxels':A},
        {'id':'B','voxels':B},
        {'id':'K','voxels':K},
    ],
    'initial': [
        # separated starts outside assembly bbox [0,3)x[0,3)x[0,3)
        {'id':'A','at':(0,0,4)},   # above
        {'id':'B','at':(4,0,0)},   # +x
        {'id':'K','at':(0,4,0)},   # +y
    ],
    'fixture': {'voxels': []},
    'workspace': {'min':[0,0,0],'max':[8,8,7]},
    'reference': {'voxels': sorted(target)},
    'goals': {'A':(0,0,0),'B':(0,0,2),'K':(1,0,0)},
}
print('=== B1v1 ===')
r = analyze(inst)
print(json.dumps({k:v for k,v in r.items() if k!='oracle_route'}, indent=2))
