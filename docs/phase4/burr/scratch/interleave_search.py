"""Search for fixture-free polycube assemblies that REQUIRE piece interleaving.
Interleaving necessity: no permutation of pieces admits a solution where each
piece moves in one contiguous block from start to goal (never resumes).
Also check: unique cover, wall-free translation escape, 3-axis near assembly.
"""
from __future__ import annotations
from collections import deque
from itertools import permutations, product
import json, time

AXES = {'+x':(1,0,0),'-x':(-1,0,0),'+y':(0,1,0),'-y':(0,-1,0),'+z':(0,0,1),'-z':(0,0,-1)}

def cells(vox, at):
    ax,ay,az=at
    return {(x+ax,y+ay,z+az) for x,y,z in vox}

def in_bounds(c,b):
    mn,mx=b
    return mn[0]<=c[0]<mx[0] and mn[1]<=c[1]<mx[1] and mn[2]<=c[2]<mx[2]

def legal_step(vox,at,axis,others,bounds):
    d=AXES[axis]; nxt=(at[0]+d[0],at[1]+d[1],at[2]+d[2])
    for c in cells(vox,nxt):
        if not in_bounds(c,bounds) or c in others: return None
    return nxt

def sk(ats): return tuple(sorted(ats.items()))

def normalize(vox):
    xs=[c[0] for c in vox]; ys=[c[1] for c in vox]; zs=[c[2] for c in vox]
    mnx,mny,mnz=min(xs),min(ys),min(zs)
    return sorted((x-mnx,y-mny,z-mnz) for x,y,z in vox)

def occ(pieces,ats):
    o=set()
    for p,v in pieces.items(): o |= cells(v,ats[p])
    return o

def no_overlap(pieces,ats):
    s=set()
    for p,v in pieces.items():
        c=cells(v,ats[p])
        if c&s: return False
        s|=c
    return True

def bb_of(o):
    xs=[c[0] for c in o]; ys=[c[1] for c in o]; zs=[c[2] for c in o]
    return (min(xs),min(ys),min(zs),max(xs)+1,max(ys)+1,max(zs)+1)

def outside(c,bb):
    return not (bb[0]<=c[0]<bb[3] and bb[1]<=c[1]<bb[4] and bb[2]<=c[2]<bb[5])

def can_escape(pid,pieces,ats,limit=80_000):
    """Wall-free: flood free anchors; escape if all voxels leave obstacle bbox."""
    vox=pieces[pid]
    others=set()
    for oid,oat in ats.items():
        if oid!=pid: others |= cells(pieces[oid],oat)
    # Forbidden anchors = other_voxel - mover_local
    forbidden=set()
    for oc in others:
        for lv in vox:
            forbidden.add((oc[0]-lv[0], oc[1]-lv[1], oc[2]-lv[2]))
    # Bounding box of forbidden
    if not forbidden:
        return True
    xs=[a[0] for a in forbidden]; ys=[a[1] for a in forbidden]; zs=[a[2] for a in forbidden]
    pad=max(len(vox)+2, 4)
    lo=(min(xs)-pad, min(ys)-pad, min(zs)-pad)
    hi=(max(xs)+pad+1, max(ys)+pad+1, max(zs)+pad+1)
    start=ats[pid]
    if start in forbidden: return False  # shouldn't happen
    q=deque([start]); seen={start}
    while q and len(seen)<=limit:
        at=q.popleft()
        # escaped if outside the padded forbidden bbox
        if not (lo[0]<=at[0]<hi[0] and lo[1]<=at[1]<hi[1] and lo[2]<=at[2]<hi[2]):
            return True
        for dx,dy,dz in AXES.values():
            nxt=(at[0]+dx,at[1]+dy,at[2]+dz)
            if nxt in seen or nxt in forbidden: continue
            # also stay somewhat near for search bound
            if abs(nxt[0]-start[0])>40 or abs(nxt[1]-start[1])>40 or abs(nxt[2]-start[2])>40:
                return True  # far away = escaped
            seen.add(nxt); q.append(nxt)
    return False  # exhausted interior without escape

def unique_covers(pieces, goals_target, bounds_loose=None):
    """Enumerate exact covers of target with fixed orients. goals_target = set of cells."""
    ids=list(pieces)
    # candidate anchors per piece: those with cells(vox,at) subset target
    cands={}
    tgt=set(map(tuple, goals_target))
    for pid,vox in pieces.items():
        opts=[]
        # derive possible ats from aligning each local voxel to each target cell
        for tv in tgt:
            for lv in vox:
                at=(tv[0]-lv[0], tv[1]-lv[1], tv[2]-lv[2])
                c=cells(vox,at)
                if c<=tgt:
                    opts.append(at)
        cands[pid]=sorted(set(opts))
    covers=[]
    def rec(i, used, ats):
        if i==len(ids):
            covers.append(dict(ats)); return
        pid=ids[i]; vox=pieces[pid]
        for at in cands[pid]:
            c=cells(vox,at)
            if c&used: continue
            used2=used|c; ats[pid]=at
            rec(i+1, used2, ats)
            del ats[pid]
            if len(covers)>5: return
    rec(0,set(),{})
    # filter exact cover
    exact=[a for a in covers if occ(pieces,a)==tgt]
    return exact

def bfs_any(pieces,start,goal,bounds,limit=400_000):
    q=deque([(start,[])]); seen={sk(start)}
    while q and len(seen)<=limit:
        ats,route=q.popleft()
        if ats==goal: return route,len(seen)
        for pid,vox in pieces.items():
            others=set()
            for oid,oat in ats.items():
                if oid!=pid: others |= cells(pieces[oid],oat)
            for axis in AXES:
                nxt=legal_step(vox,ats[pid],axis,others,bounds)
                if nxt is None: continue
                n=dict(ats); n[pid]=nxt; key=sk(n)
                if key in seen: continue
                seen.add(key); q.append((n,route+[(pid,axis)]))
    return None,len(seen)

def block_solve(pieces,start,goal,bounds,order,limit=80_000):
    """Try solving with each piece in `order` getting one contiguous block to its goal."""
    ats=dict(start)
    full_route=[]
    for pid in order:
        # BFS moving ONLY pid until at goal[pid]
        target=goal[pid]
        if ats[pid]==target:
            continue
        q=deque([(ats[pid],[])]); seen={ats[pid]}
        others0=set()
        for oid,oat in ats.items():
            if oid!=pid: others0 |= cells(pieces[oid],oat)
        found=None
        while q and len(seen)<=limit:
            at,rt=q.popleft()
            if at==target:
                found=rt; break
            for axis in AXES:
                nxt=legal_step(pieces[pid],at,axis,others0,bounds)
                if nxt is None or nxt in seen: continue
                seen.add(nxt); q.append((nxt,rt+[(pid,axis)]))
        if found is None:
            return None
        for pid2,axis in found:
            d=AXES[axis]
            ats[pid2]=(ats[pid2][0]+d[0],ats[pid2][1]+d[1],ats[pid2][2]+d[2])
        full_route.extend(found)
    return full_route if ats==goal else None

def any_block_solution(pieces,start,goal,bounds,limit=80_000):
    for order in permutations(pieces):
        r=block_solve(pieces,start,goal,bounds,order,limit=limit)
        if r is not None:
            return order,r
    return None,None

def near_axes(route,goal,r=2):
    # assembly bbox
    # approximate: use goal positions' cells
    axes=set(); near=0
    # build goal occ bbox
    return axes  # filled by caller

def analyze(name, pieces, goals, start, ws=24):
    pieces={k:normalize(v) for k,v in pieces.items()}
    # rebuild goals/start after normalize? assume already consistent local frames
    bounds=((0,0,0),(ws,ws,ws))
    # shift so everything fits
    allc=set()
    for p,v in pieces.items():
        allc |= cells(v,start[p]); allc |= cells(v,goals[p])
    if any(c[0]<0 or c[1]<0 or c[2]<0 or c[0]>=ws or c[1]>=ws or c[2]>=ws for c in allc):
        return {'name':name,'error':'oob'}
    if not no_overlap(pieces,goals) or not no_overlap(pieces,start):
        return {'name':name,'error':'overlap'}
    target=sorted(occ(pieces,goals))
    covers=unique_covers(pieces,target)
    t0=time.time()
    route,seen=bfs_any(pieces,start,goals,bounds,limit=500_000)
    t1=time.time()
    if route is None:
        return {'name':name,'covers':len(covers),'solvable':False,'seen':seen,'dt':t1-t0}
    # interleaving on this route
    blocks=[]; last=None; n=0
    for pid,ax in route:
        if pid!=last:
            if last is not None: blocks.append((last,n))
            last=pid; n=1
        else: n+=1
    if last: blocks.append((last,n))
    # block-restricted necessity
    bord,broute=any_block_solution(pieces,start,goals,bounds,limit=100_000)
    # escapes
    trapped=[]
    for pid in pieces:
        if not can_escape(pid,pieces,goals):
            trapped.append(pid)
    # near axes on route
    gocc=occ(pieces,goals)
    bb=bb_of(gocc)
    def near_at(at,vox):
        for c in cells(vox,at):
            if abs(c[0]-((bb[0]+bb[3])/2))<= (bb[3]-bb[0])/2+2 and \
               abs(c[1]-((bb[1]+bb[4])/2))<= (bb[4]-bb[1])/2+2 and \
               abs(c[2]-((bb[2]+bb[5])/2))<= (bb[5]-bb[2])/2+2:
                # simpler: any cell within r=2 of assembly aabb
                if (bb[0]-2<=c[0]<bb[3]+2 and bb[1]-2<=c[1]<bb[4]+2 and bb[2]-2<=c[2]<bb[5]+2):
                    return True
        return False
    # track positions along route
    ats=dict(start); axes=set(); near_moves=0; near_by={p:0 for p in pieces}
    for pid,ax in route:
        d=AXES[ax]
        ats[pid]=(ats[pid][0]+d[0],ats[pid][1]+d[1],ats[pid][2]+d[2])
        if near_at(ats[pid],pieces[pid]) or near_at((ats[pid][0]-d[0],ats[pid][1]-d[1],ats[pid][2]-d[2]),pieces[pid]):
            axes.add(ax[-1]); near_moves+=1; near_by[pid]+=1
    # goal departures
    at_goal={p: start[p]==goals[p] for p in pieces}
    deps=0; ats=dict(start)
    for pid,ax in route:
        d=AXES[ax]
        was=at_goal[pid]
        ats[pid]=(ats[pid][0]+d[0],ats[pid][1]+d[1],ats[pid][2]+d[2])
        now=ats[pid]==goals[pid]
        if was and not now: deps+=1
        at_goal[pid]=now
    return {
        'name':name,
        'covers':len(covers),
        'solvable':True,
        'route_len':len(route),
        'route_blocks':blocks,
        'n_blocks':len(blocks),
        'block_solvable': bord is not None,
        'block_order': list(bord) if bord else None,
        'interleave_necessary': bord is None,
        'trapped':trapped,
        'near_axes':sorted(axes),
        'near_moves':near_moves,
        'near_by':near_by,
        'goal_departures':deps,
        'seen':seen,
        'dt':t1-t0,
        'route':route,
        'pieces':{k:list(map(list,v)) for k,v in pieces.items()},
        'goals':{k:list(v) for k,v in goals.items()},
        'start':{k:list(v) for k,v in start.items()},
        'target':list(map(list,target)),
        'ws':ws,
    }

# ---- Candidate geometries ----
cands=[]

# M1: mutual arch lock — A must enter under B's arch while B is offset, then B slides down/sideways; neither can fully seat first.
# A: bar along x
# B: arch over (opens downward) — legs + top
A=[(0,0,0),(1,0,0),(2,0,0),(3,0,0)]
B=[(0,0,0),(0,0,1),(0,0,2), (1,0,2),(2,0,2), (3,0,0),(3,0,1),(3,0,2)]  # arch spanning x
# Goal: A under arch at z=0, B at same xy. A at (0,0,0), B at (0,0,0) — A cells (0..3,0,0), B legs at x=0 and x=3 z=0..2, top z=2. Overlap at (0,0,0) and (3,0,0)!
# Fix: A is shorter and centered: A at (1,0,0) with cells (1,0,0)(2,0,0) only under the top, not under legs.
A=[(0,0,0),(1,0,0)]
# B arch width 4: legs at 0 and 3
B=[(0,0,0),(0,0,1),(0,0,2),(1,0,2),(2,0,2),(3,0,0),(3,0,1),(3,0,2)]
# goals: A at (1,0,0) relative world, B at (0,0,0) — A occupies (1,0,0)(2,0,0); B top (1,0,2)(2,0,2); no overlap. Good.
# But can A slide in from +y while B is at goal? A's path at z=0: legs block x=0 and x=3 only; A is at x=1,2 so can slide ±y freely under the arch. Trivial.
# Need the arch to have a floor or side walls that force entry from one end.

# M2: sleeve + rod + pin (classic)
# Rod R: long bar (0..5,0,0)
# Sleeve S: hollow tube segment that wraps rod — but polycube tube is thick
# Pin P: goes through aligned holes in sleeve+rod locking them

# Simpler M3: "drawer + crossbar"
# Box shell with open front. Drawer slides in. Crossbar drops into slots after drawer is in,
# BUT to drop crossbar you need drawer partially in, and to fully seat drawer you need crossbar UP,
# and crossbar's goal is DOWN — so: drawer partial → crossbar down → ... can't finish drawer.
# That's unsolvable or needs crossbar up at goal.
# Crossbar goal = seated in slots THROUGH the drawer (drawer has a slot). Order: drawer in → crossbar through both.

# M4: Forced dance — piece Gate blocks Cargo's final cell until Gate moves aside briefly,
# but Gate's own goal IS the blocking position. Cargo's path to goal must cross Gate's goal cell
# that Cargo does NOT occupy at its own goal.
# Gate G: single cell at goal (3,3,1)
# Cargo C: tromino that at goal occupies (3,2,1)(3,3,2)(3,4,1) — wait doesn't need (3,3,1)
# Path for C into a pocket: the only entry goes through (3,3,1).
# Shell creates the pocket.

# SHELL: open box
def box_shell(w=4,d=3,h=3):
    cells_=[]
    for x in range(w):
      for y in range(d):
        cells_.append((x,y,0))  # floor
    for z in range(1,h):
      for x in range(w):
        cells_.append((x,0,z)); cells_.append((x,d-1,z))
      for y in range(1,d-1):
        cells_.append((0,y,z)); cells_.append((w-1,y,z))
    # open top, remove front wall center for door at y=0 mid
    door={(w//2,0,1),(w//2,0,2)}
    return [c for c in cells_ if c not in door]

# Actually for forced interleave without monotone Cargo→Gate:
# Gate at goal blocks the door. Cargo must enter through door. So Gate must be OUT while Cargo enters, then Gate seats.
# That's monotone Cargo→Gate — Astra's cut reason!
# To FORCE interleave, Cargo must also need Gate to be IN at some intermediate moment.
# E.g. Cargo rests on Gate as a temporary platform / Cargo's only staging inside requires Gate present,
# then Gate must move to final pose after Cargo is past.
# Pattern: "elevator" — Gate lifts Cargo into an upper chamber, then Gate slides to side goal, Cargo settles.
# With only slides (no gravity), "lift" means: Cargo sits on top of Gate; Gate moves +z carrying... NO carrying! Pieces don't push each other.
# No pushing — each piece moves independently. So elevator doesn't work.

# Forced interleave WITHOUT pushing:
# Piece A's only path to goal goes through a corridor that piece B must OPEN by being in a non-goal pose,
# AND B's only path to goal goes through a corridor that A must OPEN by being in a non-goal pose.
# Mutual dependency → interleave.

# Concrete mutual corridor (planar, then thicken for 3D):
# Corridor for A is along x at y=1; B's body at goal blocks it; B must be shifted to y=2 temporarily.
# Corridor for B is along y at x=1; A's body at goal blocks it; A must be shifted to x=2 temporarily.
# Goals: A at (0,1,0) with shape that blocks x=1 when at goal; B at (1,0,0) similarly.

# A: 2x2 square at goal covering (0,0)(0,1)(1,0)(1,1) — blocks B
# Too strong — may make unsolvable.

# Narrower:
# A is a bar along y at x=0: (0,0,0)(0,1,0)(0,2,0) — at goal. B wants to cross to x-negative through y=1.
# Let's look at known "Rush Hour" style 3D.

# M5: Three-piece "corner lock" where each blocks the next cyclically.
# A blocks B's path, B blocks C's path, C blocks A's path at goals.
# Solvable by partial moves in cycle.

# A bar along x at y=2,z=0: (0,2,0)(1,2,0)(2,2,0)
# B bar along y at x=2,z=0: (2,0,0)(2,1,0)(2,2,0) — shares (2,2,0) with A! overlap.

# A: (0,2,0)(1,2,0)(2,2,0)
# B: (2,0,0)(2,1,0)(2,2,1)  # mostly y-bar but z bump instead of (2,2,0)
# C: ...

# Try the classic polycube "skewb" style translation puzzle from literature:
# Two U-shapes interlocked:

U_A = [(0,0,0),(1,0,0),(2,0,0),(0,1,0),(0,2,0),(1,2,0),(2,2,0)]  # C opening +x at mid? wait opening is missing (2,1,0) — opens + toward x if we remove right... 
# C opening to +x means missing the +x side middle: cells form U
U_A = [(0,0,0),(0,1,0),(0,2,0),(1,0,0),(1,2,0)]  # U opening +x
U_B = [(0,0,0),(1,0,0),(2,0,0),(0,1,0),(2,1,0)]  # U opening +y
# Place B rotated in placement: B goal at (0,0,1) so B occupies z=1 layer interlocking through A's opening
# A at (0,0,0): cells (0,0,0)(0,1,0)(0,2,0)(1,0,0)(1,2,0)
# B at (0,1,0): B local (0,0,0)->(0,1,0), (1,0,0)->(1,1,0), (2,0,0)->(2,1,0), (0,1,0)->(0,2,0), (2,1,0)->(2,2,0)
# Overlap (0,1,0)? A has (0,1,0), B has (0,1,0). Yes overlap.
# B at (1,1,0): B -> (1,1,0)(2,1,0)(3,1,0)(1,2,0)(3,2,0). A has (1,2,0). Overlap.

# Linked rings need thickness in z. A in z=0 and z=1 (vertical C), B in y...

# Triple-layer ring A:
# A square ring in xy at z=0 with one gap, plus posts...
# This is taking too long by hand. Use a generative search:

# Generate small 3-piece assemblies from polycubes of size 3-6, random goals that don't overlap,
# filter unique cover + trapped >=1 + NOT block_solvable + solvable.

import random
random.seed(42)

def gen_poly(n):
    cells={(0,0,0)}
    while len(cells)<n:
        c=random.choice(list(cells))
        d=random.choice(list(AXES.values()))
        nxt=(c[0]+d[0],c[1]+d[1],c[2]+d[2])
        cells.add(nxt)
    return normalize(cells)

def pack_goals(pieces, base=(4,4,4)):
    # place pieces at base with offsets trying to interlock
    ids=list(pieces)
    goals={}
    # try small offsets
    for dx in range(0,3):
      for dy in range(0,3):
        for dz in range(0,3):
          pass
    # greedy: place first at base, subsequent try offsets that cause AABB overlap but no cell overlap
    goals[ids[0]]=base
    used=cells(pieces[ids[0]],base)
    for pid in ids[1:]:
        vox=pieces[pid]
        found=None
        for ox,oy,oz in product(range(-2,5), repeat=3):
            at=(base[0]+ox, base[1]+oy, base[2]+oz)
            c=cells(vox,at)
            if c&used: continue
            # prefer AABB overlap
            bb1=bb_of(used); bb2=bb_of(c)
            if bb1[3]<=bb2[0] or bb2[3]<=bb1[0]: continue
            if bb1[4]<=bb2[1] or bb2[4]<=bb1[1]: continue
            if bb1[5]<=bb2[2] or bb2[5]<=bb1[2]: continue
            found=at; break
        if found is None:
            return None
        goals[pid]=found
        used |= cells(vox,found)
    return goals

results=[]
# Hand candidates first
hand=[]

# H1: sleeve-rod with pin requiring partial insert
# Rod: (0,0,0)(1,0,0)(2,0,0)(3,0,0)(4,0,0) with hole notch missing — actually solid with pin hole conceptually as gap
# Simpler H1: "claw grab"
# Claw C: two jaws that must close around Gem after Gem is in place — but jaws are ONE piece.
# Two-jaw as two pieces L and R that close, Gem in middle — monotone Gem→L→R or Gem→R→L.

# H2: The "bolt and nut" translation analog — threaded via staggered stops:
# Bolt has teeth. Nut must advance one step, bolt rotate (can't — fixed orient), so instead:
# Nut advances, stop-piece slides in, nut advances more — stop-piece must move multiple times.
# Pieces: Bolt (static-ish long bar with grooves as missing cells — it's the shape), Nut (C that slides along), Stop (peg).
# Nut slides +x one cell, Stop drops into groove blocking -x retreat and also blocking further +x until Stop lifts,
# Nut goes further after Stop lifts, Stop reseats in next groove = Stop's goal.
# For Stop goal = final groove: sequence Nut+ → Stop down → Nut can't go → need Stop up → Nut+ → Stop down final.
# That's Stop interleaving with Nut. Is there a monotone order? Nut fully then Stop: if Nut can go fully without Stop, yes monotone. So grooves must physically require Stop as stepping stone — without Stop, Nut falls through / can't support... but no gravity.
# Without gravity, Stop can't be a stepping stone. Only collision blocking.

# With only collision, forced interleave means: every single-block order is blocked.
# I.e. for every order, some piece cannot reach its goal while previous pieces are frozen at goals.

# Constructive approach for 3 pieces A,B,C:
# - With only A at goal (B,C at start): B cannot reach goal AND C cannot reach goal? Too strong.
# - block_solve(A,B,C) fails: after A seats, B can't seat with A frozen; similarly all 6 orders fail.
# For order A,B,C: after A at goal, B path blocked by A; fail.
# For order B,A,C: after B at goal, A path blocked by B; fail.
# etc.
# AND there exists a free (interleaved) solution.

# Geometric construction — "crossing dogs":
# A and B are identical L-trominoes that hook:
# A goal: (0,0,0)(1,0,0)(1,1,0)
# B goal: (1,1,0)(1,2,0)(0,2,0) — share (1,1,0)! no.

# A: (0,0,0)(1,0,0)(1,1,0)
# B: (1,1,1)(1,2,1)(0,2,1)  # parallel plane — no interaction

# Use z-hooks:
# A: (0,0,0)(1,0,0)(1,0,1)(1,1,1)  # hook
# B: (1,1,0)(1,1,1)(0,1,1)(0,1,0)  # complementary hook through
# Check overlap at goals with A at (0,0,0), B at (0,0,0):
# A: (0,0,0)(1,0,0)(1,0,1)(1,1,1)
# B: (1,1,0)(1,1,1)(0,1,1)(0,1,0) — share (1,1,1)! 

# A: (0,0,0)(1,0,0)(1,0,1)(1,1,1)
# B: (1,1,0)(2,1,0)(2,1,1)(2,0,1)  
# A at (0,0,0), B at (0,0,0): no shared cells. Linked?

hand.append(('hooks2',
  {'A':[(0,0,0),(1,0,0),(1,0,1),(1,1,1)],
   'B':[(0,0,0),(1,0,0),(1,0,1),(1,-1,1)]},
  # goals placed to interlock: A at (5,5,5), B at (5,6,5) 
  # A: (5,5,5)(6,5,5)(6,5,6)(6,6,6)
  # B at (6,6,5): B local (0,0,0)->(6,6,5), (1,0,0)->(7,6,5), (1,0,1)->(7,6,6), (1,-1,1)->(7,5,6)
  # Overlap? no. 
  {'A':(5,5,5),'B':(6,6,5)},
  {'A':(5,2,5),'B':(9,6,5)},  # separated starts
))

# Fix B shape for true link — classic:
# A hook and B hook that each go through the other's opening
hand.append(('hooks3',
  {'A':[(0,0,0),(1,0,0),(2,0,0),(2,0,1),(2,1,1),(1,1,1)],
   'B':[(0,0,0),(0,1,0),(0,2,0),(1,2,0),(1,2,1),(1,1,1)]},
  {'A':(4,4,4),'B':(5,4,4)},  # may overlap — check in analyze
  {'A':(4,4,1),'B':(5,8,4)},
))

# H3: 3-piece chokepoint dance
# Frame F with tunnel along x. Plug P sits in tunnel at goal. Key K must pass through tunnel to far side.
# Same monotone problem unless Key must also leave a temporary seat that Plug needs...
# Key's goal is on the FAR side. Plug's goal is IN the tunnel. Monotone: Key through (plug out) then Plug seats.
# Still monotone!

# WHEN is monotone impossible for Key-then-Plug?
# If Key's goal is ON THE WAY and Key must park past the tunnel, but Plug must be inserted while Key is mid-tunnel
# blocking Key from finishing first... 
# Key mid-tunnel → Plug inserts into a side slot that KEY OCCUPIES at mid but not at goal —
# so Key must partially enter, Plug inserts into slot through Key's notch, Key advances to goal.
# That's Key-Plug-Key interleave! And Plug-first: Plug at goal blocks Key. Key-first fully: without Plug, Key can go to goal (empty tunnel). Monotone Key→Plug still works!

# To kill Key→Plug monotone: Key's final goal must be BLOCKED unless Plug is already in (Plug creates a stop/catch that Key hooks onto) — but no gravity/catch, only collision. Collision can only BLOCK not ENABLE (except by... not occupying a cell Key needs — that's removing obstruction). Collision never enables a path that was blocked by empty space.
# WAIT. Empty space never blocks. Only occupied cells block. So placing Plug can ONLY restrict Key's motion, never enable it.
# Therefore: if Key can reach goal with Plug at start (out of the way), then order Key→Plug works as monotone!
# The ONLY way Key→Plug fails is if Plug at START already blocks Key — but then Plug must move first (partially), which is interleave or Plug→Key.

# CRITICAL INSIGHT: With only collision constraints (no gravity, no support), placing a piece at goal can only make things harder for others. So if each piece can reach its goal with all others at START, then ANY order of single-block seating works (each seats from start with others still at start / already at goals which only adds obstacles — wait, already at goals ADDS obstacles, so might block later pieces).

# For order P1..Pn single-block:
# When seating Pi, pieces P1..P{i-1} are at goals and P{i+1}..Pn are at starts.
# So obstacles = goals of earlier + starts of later.
# Monotone order works if there exists an order where each piece can path to goal amid {earlier at goals, later at starts}.

# For ALL orders to fail: for every permutation, some prefix blocks the next piece.
# For 2 pieces A,B:
# Order A,B fails ⟺ B cannot reach goal with A at goal and B starting (A blocks B)
# Order B,A fails ⟺ A cannot reach goal with B at goal and A starting (B blocks A)
# So mutual blocking at goals, while still solvable with interleaving (both move partially).

# For 2 pieces with mutual goal-blocking + interleaved solution = THE target!

# Construct 2-piece mutual block with interleaved assembly:
# A at goal blocks all paths of B from start to goal.
# B at goal blocks all paths of A from start to goal.
# But there exist intermediate poses where they can "slide past" each other into goals.

# Classic: two L-pieces in a tight space (Rush Hour / sliding puzzle).
# Or linked rings that assemble by going through each other.

# Linked rings assembly (2 pieces):
# Start separated. To link, pass one through the other's gap, then close.
# At goal they're linked (each traps the other).
# From start with A frozen at goal (linked pose): B is at start outside — can B reach its linked goal? 
# Entering the link may require A to be in an OPEN intermediate, not closed goal. If A's goal is the closed linked pose, B can't enter. Good — order A,B fails.
# Similarly B,A fails.
# Interleaved: A opens (non-goal) → B enters → A closes to goal → B to goal (or similar).

# Polycube ring (square loop with gap = C):
Ring = [(0,0,0),(1,0,0),(2,0,0),(0,1,0),(2,1,0),(0,2,0),(1,2,0),(2,2,0)]  # gap none — full square missing center. Center (1,1) empty. That's a ring. Escape through center? For a 1-thick ring, another 1-thick ring can pass if oriented right — with FIXED orientations both in xy, they can't link (need perpendicular).
# Perpendicular rings:
RingXY = [(0,0,0),(1,0,0),(2,0,0),(0,1,0),(2,1,0),(0,2,0),(1,2,0),(2,2,0)]  # z=0
RingXZ = [(0,0,0),(1,0,0),(2,0,0),(0,0,1),(2,0,1),(0,0,2),(1,0,2),(2,0,2)]  # y=0 plane
# Place RingXZ through RingXY's center:
# XY at (0,0,0), XZ at (0,1,-1): XZ cells (0,1,-1)(1,1,-1)(2,1,-1)(0,1,0)(2,1,0)(0,1,1)(1,1,1)(2,1,1)
# XY has (0,1,0) and (2,1,0) — OVERLAP with XZ.

# Thicker / offset rings for polycube Hopf link are known to need at least certain sizes.
# From candidates3 hopf2: trapped=[] — both free! So not linked.

print('hopf2 from candidates3 was not trapped')

# Try 3-piece with cyclic blocking (each order fails)
# This is like traffic jam: A blocks B, B blocks C, C blocks A at goals,
# but partial moves create space.

# Sliding block puzzle "traffic" in 3D with goals = specific positions (not just escape).

# Board 5x5x1 planar for starters (then lift to 3D axes):
# Pieces as rectangles. Goals specific.
# A 2x1 at goal (0,2); B 2x1 at goal (2,0); etc. — Rush Hour style.

# Planar sliding with 3 pieces in 5x4:
pieces_traffic = {
  'A':[(0,0,0),(1,0,0)],  # horizontal domino
  'B':[(0,0,0),(0,1,0)],  # vertical
  'C':[(0,0,0),(1,0,0),(2,0,0)],  # tri
}
# Goals that mutually interfere — use a small workspace so paths are forced
# ws small = fixture-like walls! Astra said empty fixture but workspace bounds exist.
# Constraints that SURVIVE workspace enlargement are required. So walls of ws can't be the lock.
# The mutual blocking must be from pieces themselves, surviving large ws.

# With large empty space, can pieces always detour around?
# YES unless they're truly linked/interlocked or the goal position is enclosed.
# For B blocked by A-at-goal with large ws: A must enclose or occupy every path to B's goal — impossible in open space unless A traps B's goal in a pocket of A's shape (cavity) or they're linked.
# So A at goal must form a cavity/enclosure around the region B needs to transit, OR B's goal is inside a pocket of A.

# CHEST2 style: Body encloses Gem. Order Gem→Body works (monotone)! That's why chest2 failed.
# Enclosure enables Gem→Body monotone, kills Body→Gem.

# For mutual: A encloses something B needs AND B encloses something A needs — classic link.

# FOCUS: find polycube Hopf link (2 rings) with fixed orientations that are truly trapped, with an assembly path from unlinked start that requires interleaving.

def ring_xy(s=3):
    # square ring side s exterior, hole (s-2)^2
    cells=[]
    for i in range(s):
        cells.append((i,0,0)); cells.append((i,s-1,0))
        cells.append((0,i,0)); cells.append((s-1,i,0))
    return normalize(cells)

def ring_xz(s=3):
    cells=[]
    for i in range(s):
        cells.append((i,0,0)); cells.append((i,0,s-1))
        cells.append((0,0,i)); cells.append((s-1,0,i))
    return normalize(cells)

# For s=3: ring_xy = 8 cells (3x3 square outline). Hole at (1,1,0).
# ring_xz through hole: need xz ring's y positioned at 1, and xz ring passing through (1,1,*).
# Overlap problem at the 4-cell crossing — need thicker rings or rectangular.

# Use rectangular rings with offset:
# XY ring in z=0,1 (two layers) with hole, XZ ring in y=0,1...
# Simpler known: "U" + "U" link

# U_A opening +x at z=0: arms length 3
UA = [(0,0,0),(0,1,0),(0,2,0),(1,0,0),(1,2,0),(2,0,0),(2,2,0)]
# UB opening -z (or +y) that goes through UA
UB = [(0,0,0),(1,0,0),(2,0,0),(0,0,1),(2,0,1),(0,0,2),(1,0,2),(2,0,2)]  # U in xz opening +y? that's a U in xz plane opening toward - wait
# UB as U in yz: 
UB = [(0,0,0),(0,1,0),(0,2,0),(0,0,1),(0,2,1),(0,0,2),(0,1,2),(0,2,2)]  # O-ish

# I'll run generative: random 4-6 cell pieces, try to place interlocking goals, check criteria.

gen_hits=[]
for trial in range(200):
    n=random.randint(3,6)
    pcs={'A':gen_poly(n),'B':gen_poly(n)}
    if random.random()<0.5:
        pcs['C']=gen_poly(random.randint(3,5))
    g=pack_goals(pcs, base=(8,8,8))
    if g is None: continue
    # starts: far away separated
    st={}
    base_s=0
    for i,pid in enumerate(pcs):
        st[pid]=(2+i*5, 2, 2)  # may overlap — spread more
    st={pid:(2+i*6, 2+i, 2) for i,pid in enumerate(pcs)}
    # ensure start no overlap and away from goal bbox
    if not no_overlap(pcs,st): continue
    # quick escape/trapped filter at goals
    trapped=[pid for pid in pcs if not can_escape(pid,pcs,g,limit=20_000)]
    if len(trapped)<1: continue
    # skip if block-solvable quickly — check first
    bounds=((0,0,0),(28,28,28))
    # ensure goals in bounds
    if any(c[0]<0 or c[0]>=28 for c in occ(pcs,g)): continue
    bord,br=any_block_solution(pcs,st,g,bounds,limit=30_000)
    if bord is not None: continue  # monotone exists
    # expensive: full BFS solvability
    route,seen=bfs_any(pcs,st,g,bounds,limit=200_000)
    if route is None: continue
    gen_hits.append((trial,list(pcs),trapped,len(route),seen))
    print('HIT',trial,trapped,'len',len(route),flush=True)
    if len(gen_hits)>=3: break

print('gen_hits',len(gen_hits))

# Analyze hand candidates that don't error
for item in hand:
    name,pcs,gl,st=item
    # expand starts into larger ws
    r=analyze(name,pcs,gl,st,ws=22)
    print(name, {k:r[k] for k in r if k not in ('route','pieces','goals','start','target','near_by')}, flush=True)
    if r.get('interleave_necessary') and r.get('solvable') and r.get('covers')==1:
        results.append(r)

# Write results
Path=None
import pathlib
out=pathlib.Path('interleave_hits.json')
# Also re-analyze cage_top for block solvability
cert=json.loads(pathlib.Path('CERTIFIED.json').read_text())
for nm in ['chest2','cage_top']:
    c=cert[nm]
    pcs=c['pieces']
    r=analyze(nm+'_recheck',
              {k:[tuple(x) for x in v] for k,v in pcs.items()},
              {k:tuple(v) for k,v in c['goals'].items()},
              {k:tuple(v) for k,v in c['start'].items()},
              ws=c.get('ws',26))
    print('RECHECK',nm, {k:r[k] for k in r if k not in ('route','pieces','goals','start','target','near_by')})

out.write_text(json.dumps({'gen_hits':gen_hits,'hand_pass':[{k:v for k,v in r.items() if k!='route'} for r in results]}, indent=2))
print('done')
