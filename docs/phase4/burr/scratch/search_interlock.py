"""Enumerate small hand-built interlocking candidates; report key-last ones."""
from __future__ import annotations
from collections import deque
from itertools import permutations
import json, pathlib

AXES = {'+x':(1,0,0),'-x':(-1,0,0),'+y':(0,1,0),'-y':(0,-1,0),'+z':(0,0,1),'-z':(0,0,-1)}

def cells(vox, at):
    ax,ay,az=at
    return {(x+ax,y+ay,z+az) for x,y,z in vox}

def in_bounds(c,b):
    mn,mx=b
    return mn[0]<=c[0]<mx[0] and mn[1]<=c[1]<mx[1] and mn[2]<=c[2]<mx[2]

def legal_step(vox,at,axis,fix,others,bounds):
    d=AXES[axis]; nxt=(at[0]+d[0],at[1]+d[1],at[2]+d[2])
    for c in cells(vox,nxt):
        if not in_bounds(c,bounds) or c in fix or c in others: return None
    return nxt

def sk(ats): return tuple(sorted(ats.items()))

def occ(pieces,ats):
    o=set()
    for p,v in pieces.items(): o |= cells(v,ats[p])
    return o

def bb_of(o):
    xs=[c[0] for c in o]; ys=[c[1] for c in o]; zs=[c[2] for c in o]
    return min(xs),min(ys),min(zs),max(xs)+1,max(ys)+1,max(zs)+1

def outside(c,bb):
    return not (bb[0]<=c[0]<bb[3] and bb[1]<=c[1]<bb[4] and bb[2]<=c[2]<bb[5])

def can_escape(pid,pieces,ats,fix,bounds,abb,limit=30_000):
    vox=pieces[pid]
    others=set()
    for oid,oat in ats.items():
        if oid!=pid: others |= cells(pieces[oid],oat)
    q=deque([ats[pid]]); seen={ats[pid]}
    while q and len(seen)<=limit:
        at=q.popleft()
        if all(outside(c,abb) for c in cells(vox,at)): return True
        for axis in AXES:
            nxt=legal_step(vox,at,axis,fix,others,bounds)
            if nxt is None or nxt in seen: continue
            seen.add(nxt); q.append(nxt)
    return False

def interlock(pieces,ats,fix,bounds):
    abb=bb_of(occ(pieces,ats))
    free=[p for p in pieces if can_escape(p,pieces,ats,fix,bounds,abb)]
    return (0 if free else 1), free, abb

def no_overlap(pieces,ats):
    s=set()
    for p,v in pieces.items():
        c=cells(v,ats[p])
        if c&s: return False
        s|=c
    return True

def bfs(pieces,start,goal,fix,bounds,limit=150_000):
    q=deque([(start,[])]); seen={sk(start)}
    while q and len(seen)<=limit:
        ats,route=q.popleft()
        if ats==goal: return route,len(seen)
        for pid,vox in pieces.items():
            others=set()
            for oid,oat in ats.items():
                if oid!=pid: others |= cells(pieces[oid],oat)
            for axis in AXES:
                nxt=legal_step(vox,ats[pid],axis,fix,others,bounds)
                if nxt is None: continue
                n=dict(ats); n[pid]=nxt; key=sk(n)
                if key in seen: continue
                seen.add(key); q.append((n,route+[{'id':pid,'axis':axis,'steps':1}]))
    return None,len(seen)

def settle(pieces,start,goal,fix,bounds,limit=40_000):
    ids=list(pieces); out=[]
    for order in permutations(ids):
        settled=set(); ats=dict(start); ok=True
        for pid in order:
            q=deque([ats]); seen={sk(ats)}; found=None
            while q and found is None and len(seen)<=limit:
                cur=q.popleft()
                if cur[pid]==goal[pid]: found=cur; break
                for mid,vox in pieces.items():
                    if mid in settled: continue
                    others=set()
                    for oid,oat in cur.items():
                        if oid!=mid: others |= cells(pieces[oid],oat)
                    for axis in AXES:
                        nxt=legal_step(vox,cur[mid],axis,fix,others,bounds)
                        if nxt is None: continue
                        n=dict(cur); n[mid]=nxt; key=sk(n)
                        if key in seen: continue
                        seen.add(key); q.append(n)
            if found is None: ok=False; break
            ats=found; settled.add(pid)
        if ok: out.append(order)
    return out

def run(name, pieces, goal, start, ws):
    bounds=(tuple(ws[0]),tuple(ws[1])); fix=set()
    goal={p:tuple(a) for p,a in goal.items()}; start={p:tuple(a) for p,a in start.items()}
    if not no_overlap(pieces,goal):
        print(name,'GOAL OVERLAP'); return None
    il,free,abb=interlock(pieces,goal,fix,bounds)
    route,seen=bfs(pieces,start,goal,fix,bounds)
    orders=settle(pieces,start,goal,fix,bounds) if route is not None else []
    lasts={}
    for o in orders: lasts[o[-1]]=lasts.get(o[-1],0)+1
    print(f"{name}: vol={len(occ(pieces,goal))} il={il} free={free} short={None if route is None else len(route)} seen={seen} orders={len(orders)} lasts={lasts}")
    for o in orders: print(' ',''.join(o))
    return dict(name=name,il=il,free=free,short=None if route is None else len(route),
                orders=[''.join(o) for o in orders],lasts=lasts,goal=goal,start=start,
                pieces={p:[list(x) for x in v] for p,v in pieces.items()},ws=ws,
                target=sorted(occ(pieces,goal)),oracle=route,abb=abb)

# --- Hand candidates ---
cands=[]

# H1: plate with hole + shaft with double crossbar (T through plate) + keeper
# Plate A: 3x3x1 with center hole — but hole needs thickness 1; shaft has bars on BOTH sides → must assemble by sliding bar from side through a slot.
# Slot plate: missing an edge so barb can enter, then slide to lock. Keeper C closes the slot.

# A: 3x3 floor with hole (1,1), plus slot open at y=0 for entry of barb
# Actually: A is U-channel extruded:
A = [(0,0,0),(1,0,0),(2,0,0),(0,1,0),(2,1,0),(0,2,0),(1,2,0),(2,2,0),  # z=0 U open at (1,1)? closed at y=0 and y=2
     (0,0,1),(2,0,1),(0,1,1),(2,1,1),(0,2,1),(2,2,1)]  # walls z=1 open top center
# That's messy. Cleaner H1:

# "Coffin key": 
# Frame F has a square ring in xy at z=1: (0,0,1),(1,0,1),(2,0,1),(0,1,1),(2,1,1),(0,2,1),(1,2,1),(2,2,1)
# and posts at corners down to z=0.
# Key K is cross that slides in.

# H1 — Ring + bar key + cap (3 pieces)
# Ring R (8): square loop in z=1
R = [(0,0,0),(1,0,0),(2,0,0),(0,1,0),(2,1,0),(0,2,0),(1,2,0),(2,2,0)]
# Cap C (9): solid 3x3 that sits at z=-1 relative... 
# Key K (5): plus shape that sits in ring hole and extends below/above to lock
# K local: center (1,1,0) arm + vertical
K = [(1,1,0),(1,1,1),(1,1,2),(0,1,1),(2,1,1)]  # vertical through ring + horizontal bar at ring height
# For K to be insertable: ring at z=1 world, K slides along z?
# Place R at (0,0,1), K at (0,0,0) → K cells (1,1,0),(1,1,1),(1,1,2),(0,1,1),(2,1,1)
# Ring at z=1: occupies (0,0,1)... hole (1,1,1) free — K has (1,1,1) in hole and bar (0,1,1),(2,1,1) OVERLAPS ring!

# Key without horizontal at ring plane — barb below and above only:
K = [(0,0,0),(0,0,1),(0,0,2)]  # straight — not locked
# Barb key: shaft + barb that seats in a side pocket after insertion along y
# Ring open as a C (missing one edge), key inserts, then cap closes C.

# H2: C-frame + key + closer
# C-frame (open +y): 
F = [(0,0,0),(1,0,0),(2,0,0),  # -y edge
     (0,1,0),(2,1,0),
     (0,2,0),(2,2,0),
     (0,0,1),(1,0,1),(2,0,1),
     (0,1,1),(2,1,1),
     (0,2,1),(2,2,1)]  # open at x=1,y=2 for both z — actually open channel
# Closer L: plugs the +y opening
L = [(0,0,0),(1,0,0),(2,0,0),(0,0,1),(1,0,1),(2,0,1)]
# Key: fills interior
K = [(0,0,0),(0,1,0),(0,0,1),(0,1,1)]
# Goals: F(0,0,0), L(0,2,0), K(1,0,0)
# Interior filled by K at x=1,y=0..1,z=0..1; L closes y=2

cands.append(run('H2_C_closer_key',
    {'F':F,'L':L,'K':K},
    {'F':(0,0,0),'L':(0,2,0),'K':(1,0,0)},
    {'F':(0,0,3),'L':(4,0,0),'K':(1,4,0)},
    ([0,0,0],[7,7,5])))

# H3: mutual hooks (2 pieces) + key
# A hook:
A = [(0,0,0),(1,0,0),(2,0,0),(2,1,0),(2,2,0),(1,2,0),(1,2,1),(1,1,1)]
B = [(0,0,0),(0,1,0),(0,2,0),(1,2,0),(2,2,0),(2,1,0),(2,1,1),(1,1,1)]
# Check overlap at various offsets for A at origin and B shifted
print('\n-- H3 hook offset search --')
for bx in range(-1,4):
  for by in range(-1,4):
    for bz in range(-1,3):
      pieces={'A':A,'B':B,'K':[(0,0,0),(1,0,0),(0,1,0)]}  # temp K
      # first check A,B only interlocking as 2-piece (may be level 0)
      ats={'A':(1,1,1),'B':(1+bx,1+by,1+bz)}
      if not no_overlap({'A':A,'B':B},ats): continue
      # expand ws
      o=occ({'A':A,'B':B},ats)
      if len(o)<12: continue
      bounds=((0,0,0),(10,10,8))
      # shift so min>=1
      il,free,abb=interlock({'A':A,'B':B},ats,set(),bounds)
      if il==1:
        print('2pc interlock',ats,'free',free,'vol',len(o))

# H4: well-known "triplet lock" — three identical Z-hooks
Z = [(0,0,0),(1,0,0),(1,0,1),(1,1,1),(2,1,1)]
# Place three Z's in rotational symmetry around center
# Z0 at (0,0,0), Z1 rotated 120 — on cubic lattice use 4-fold:
# Z along x, Z along y, Z along z interlocking at center cube
Zx = [(0,1,1),(1,1,1),(2,1,1),(2,1,0),(2,0,0)]
Zy = [(1,0,1),(1,1,1),(1,2,1),(0,2,1),(0,2,0)]
Zz = [(1,1,0),(1,1,1),(1,1,2),(1,0,2),(0,0,2)]
# Check overlap at identity anchors in [0,3)^3
pieces={'X':Zx,'Y':Zy,'Z':Zz}
ats={'X':(0,0,0),'Y':(0,0,0),'Z':(0,0,0)}
print('\nH4 triple Z overlap', not no_overlap(pieces,ats), 'vol', len(occ(pieces,ats)) if no_overlap(pieces,ats) else None)
if no_overlap(pieces,ats):
  cands.append(run('H4_tripleZ', pieces, ats,
    {'X':(0,0,4),'Y':(5,0,0),'Z':(0,5,0)}, ([0,0,0],[8,8,6])))

# H5: shaft-through-two-plates with end caps (key has two barbs)
# Plate A at z=1: 3x3 with hole (1,1)
A = [(x,y,0) for x in range(3) for y in range(3) if not (x==1 and y==1)]
# Plate B at z=3: same
B = list(A)
# Key: shaft (1,1,0)..(1,1,4) with barbs at z=0 and z=4
K = [(0,0,0),(0,0,1),(0,0,2),(0,0,3),(0,0,4), (-1,0,0),(1,0,0), (-1,0,4),(1,0,4)]
# Normalize K to min 0: shift +1x
K = [(x+1,y,z) for x,y,z in K]
# Goals: A(0,0,1), B(0,0,3), K(1,1,0) — shaft through holes
# Problem: how does K get in? Must assemble plates around key or slide through open side.
# Open one plate as C for entry — plate A missing y=0 edge cells to allow barb entry then slide.
A_slot = [(x,y,0) for x in range(3) for y in range(3) if not (x==1 and y==1) and not (y==0 and x==1)]
# Still can't insert T-barb through slot easily on lattice.

# H5b: assemble plates first with gap, slide key without far barb, then... can't add barb.
# So key must be last with single entry direction and a keeper locks it — back to H2.

# H6: refine H2 — make F+L interlocking with K so only K-last works and il=1
# Enlarge: F is a box missing +y face; L is +y face with inward finger; K fills and blocks L removal.
F = []
for z in range(2):
  for y in range(3):
    for x in range(3):
      if x in (0,2) or y==0:  # walls x=0,2 and floor y=0
        F.append((x,y,z))
# also top/bottom? z walls already via loop. Add z-floor/ceiling partial:
for y in range(3):
  for x in range(3):
    if x in (0,2) or y==0:
      pass  # already
# ceiling/floor over the U:
for x in range(3):
  for y in range(3):
    F.append((x,y,-1))  # floor below — normalize later
# Let me rebuild cleanly:
# Hollow open box open +y: walls at x=0,x=2,z=0,z=2, and back y=0
F=[]
for y in range(3):
  for z in range(3):
    F.append((0,y,z)); F.append((2,y,z))  # sides
for x in range(3):
  for z in range(3):
    F.append((x,0,z))  # back
for x in range(3):
  for y in range(3):
    F.append((x,y,0)); F.append((x,y,2))  # floor/ceil
F=sorted(set(F))
# remove duplicate logic — F includes interior of walls. Hole interior x=1,y=1..2,z=1
L=[(0,0,0),(1,0,0),(2,0,0),(0,0,1),(1,0,1),(2,0,1),(0,0,2),(1,0,2),(2,0,2)]  # door
K=[(0,0,0),(0,1,0)]  # 2-voxel key interior
# normalize F to min0
mx=min(v[0] for v in F); my=min(v[1] for v in F); mz=min(v[2] for v in F)
F=[(x-mx,y-my,z-mz) for x,y,z in F]
print('F size',len(F),'F',F[:20],'...')
# Goal positions need computing so L closes open face and K inside
# F at (0,0,0); open at y=max. F y span:
ys=sorted({v[1] for v in F}); xs=sorted({v[0] for v in F}); zs=sorted({v[2] for v in F})
print('F span',xs,ys,zs)

# Interior empty cells of bbox not in F:
bbox={(x,y,z) for x in range(min(xs),max(xs)+1) for y in range(min(ys),max(ys)+1) for z in range(min(zs),max(zs)+1)}
interior=bbox-set(F)
print('interior',sorted(interior))

# Simpler H7: "staple lock"
# A: staple shape (U extruded)
A=[(0,0,0),(0,1,0),(0,2,0),(0,0,1),(0,2,1),(0,0,2),(0,1,2),(0,2,2)]  # C in yz at x=0
B=[(0,0,0),(1,0,0),(2,0,0),(0,0,1),(2,0,1),(0,0,2),(1,0,2),(2,0,2)]  # C in xz at y=0  
K=[(0,0,0),(1,0,0),(0,1,0)] 
# Try goals A(0,0,0) B(0,0,0) — likely overlap

for dx,dy,dz in [(0,0,0),(1,0,0),(0,1,0),(0,0,1),(1,1,0),(1,0,1),(0,1,1),(1,1,1)]:
  ats={'A':(0,0,0),'B':(dx,dy,dz)}
  if no_overlap({'A':A,'B':B},ats):
    il,free,_=interlock({'A':A,'B':B},ats,set(),((0,0,0),(8,8,8)))
    if il: print('staple AB',ats,free)

# H8: Construct interlocking by design — key trapped in cavity with one entrance, entrance blocked by second piece
# Piece J (jaw): creates a pocket open only in +y
J=[(0,0,0),(1,0,0),(2,0,0),
   (0,1,0),(2,1,0),
   (0,2,0),(1,2,0),(2,2,0),
   (0,0,1),(1,0,1),(2,0,1),
   (0,1,1),(2,1,1),
   (0,2,1),(1,2,1),(2,2,1),
   (0,0,2),(1,0,2),(2,0,2),
   (0,1,2),(2,1,2),
   (0,2,2),(1,2,2),(2,2,2)]
# Pocket interior: (1,1,0)? wait z0-2 filled on boundary; interior (1,1,1) only if we leave it out
J=sorted(set(J)-{(1,1,1)})  # single cell pocket — too small for a piece
# Bigger pocket (1,1,1),(1,1,0) — open through floor? 
# Pocket cells: (1,1,1) only, entrance from +y at (1,3,1) but jaw only to y=2.
# Open entrance: remove (1,2,1) so pocket opens +y
J=sorted(set(J)-{(1,1,1),(1,2,1)})
print('J size',len(J),'pocket entrance')
# K sits at (1,1,1) — 1 voxel — trivial
# Use 2-voxel key in pocket (1,1,1)+(1,0,1) but (1,0,1) is jaw back wall.

# Pocket as 2x1x1: remove (1,1,1),(1,1,0) and entrance (1,2,1)
Jbase=[(x,y,z) for x in range(3) for y in range(3) for z in range(3)
       if not (x==1 and y in (1,2) and z==1)]  # tunnel from y=1..2 at (1,*,1); still open
# Actually want cavity with single opening:
# cells removed: (1,1,1) cavity, opening (1,2,1)
J=[(x,y,z) for x in range(3) for y in range(3) for z in range(3)
   if (x,y,z) not in {(1,1,1),(1,2,1)}]
# Gate G blocks opening at (1,2,1) — single voxel gate... use bigger gate piece
G=[(0,0,0),(1,0,0),(2,0,0),(1,0,1)]  # blocks + extends
K=[(0,0,0)]  # 1-voxel key — too trivial for eval

# Scale up pocket to 2 voxels and key 2 voxels
# Cavity: (1,1,1),(1,1,0); opening through (1,2,1),(1,2,0)
J=[(x,y,z) for x in range(3) for y in range(3) for z in range(3)
   if (x,y,z) not in {(1,1,0),(1,1,1),(1,2,0),(1,2,1)}]
K=[(0,0,0),(0,0,1)]  # fills cavity when at (1,1,0)
G=[(0,0,0),(1,0,0),(2,0,0),(0,0,1),(1,0,1),(2,0,1)]  # door at y=2
# Goals: J(0,0,0), K(1,1,0), G(0,2,0)
cands.append(run('H8_pocket_gate',
    {'J':J,'K':K,'G':G},
    {'J':(0,0,0),'K':(1,1,0),'G':(0,2,0)},
    {'J':(0,0,4),'K':(5,1,0),'G':(0,5,0)},
    ([0,0,0],[8,8,6])))

# H9: make gate the KEY that goes last (rename)
# Same geometry: settle order should force G last if K is inside
# Also check K last / J last

pathlib.Path('/workspace/fleet-burr-order/docs/phase4/burr/scratch/search_out.json').write_text(
    json.dumps([{k:v for k,v in c.items() if k!='oracle'} for c in cands if c], indent=2))
print('done', len(cands))
