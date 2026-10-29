"""Search small interlocking assemblies with key-last settle order."""
from __future__ import annotations
from collections import deque
from itertools import permutations
import json

AXES = {'+x':(1,0,0),'-x':(-1,0,0),'+y':(0,1,0),'-y':(0,-1,0),'+z':(0,0,1),'-z':(0,0,-1)}

def cells(vox, at):
    ax,ay,az=at
    return {(x+ax,y+ay,z+az) for x,y,z in vox}

def in_bounds(c, bounds):
    mn,mx=bounds
    return mn[0]<=c[0]<mx[0] and mn[1]<=c[1]<mx[1] and mn[2]<=c[2]<mx[2]

def legal_step(vox, at, axis, fixture, others, bounds):
    dx,dy,dz=AXES[axis]
    nxt=(at[0]+dx,at[1]+dy,at[2]+dz)
    for c in cells(vox,nxt):
        if not in_bounds(c,bounds) or c in fixture or c in others:
            return None
    return nxt

def state_key(ats):
    return tuple(sorted((p,a) for p,a in ats.items()))

def occupancy(pieces, ats):
    o=set()
    for p,v in pieces.items():
        o |= cells(v, ats[p])
    return o

def bbox(occ):
    xs=[c[0] for c in occ]; ys=[c[1] for c in occ]; zs=[c[2] for c in occ]
    return (min(xs),min(ys),min(zs),max(xs)+1,max(ys)+1,max(zs)+1)

def outside_bbox(c, bb):
    return not (bb[0]<=c[0]<bb[3] and bb[1]<=c[1]<bb[4] and bb[2]<=c[2]<bb[5])

def can_escape(pid, pieces, ats, fixture, bounds, assem_bb, max_states=50_000):
    """BFS moving only pid; escape if all its voxels leave assembly bbox."""
    vox=pieces[pid]
    others=set()
    for oid,oat in ats.items():
        if oid!=pid: others |= cells(pieces[oid], oat)
    q=deque([ats[pid]]); seen={ats[pid]}
    while q and len(seen)<=max_states:
        at=q.popleft()
        if all(outside_bbox(c, assem_bb) for c in cells(vox,at)):
            return True
        for axis in AXES:
            nxt=legal_step(vox, at, axis, fixture, others, bounds)
            if nxt is None or nxt in seen: continue
            seen.add(nxt); q.append(nxt)
    return False

def interlocking(pieces, ats, fixture, bounds):
    occ=occupancy(pieces, ats)
    bb=bbox(occ)
    free=[p for p in pieces if can_escape(p, pieces, ats, fixture, bounds, bb)]
    return (0 if free else 1), free

def bfs_goal(pieces, start, goal_ats, fixture, bounds, max_states=200_000):
    q=deque([(start,[])]); seen={state_key(start)}
    while q and len(seen)<=max_states:
        ats,route=q.popleft()
        if all(ats[p]==goal_ats[p] for p in pieces):
            return route, len(seen)
        for pid,vox in pieces.items():
            others=set()
            for oid,oat in ats.items():
                if oid!=pid: others |= cells(pieces[oid], oat)
            for axis in AXES:
                nxt=legal_step(vox, ats[pid], axis, fixture, others, bounds)
                if nxt is None: continue
                n=dict(ats); n[pid]=nxt
                sk=state_key(n)
                if sk in seen: continue
                seen.add(sk)
                q.append((n, route+[{'id':pid,'axis':axis,'steps':1}]))
    return None, len(seen)

def settle_orders(pieces, start, goal_ats, fixture, bounds, max_states=80_000):
    ids=list(pieces); feas=[]
    for order in permutations(ids):
        settled=set(); ats=dict(start); ok=True
        for pid in order:
            q=deque([ats]); seen={state_key(ats)}; found=None
            while q and found is None and len(seen)<=max_states:
                cur=q.popleft()
                if cur[pid]==goal_ats[pid]:
                    found=cur; break
                for mid,vox in pieces.items():
                    if mid in settled: continue
                    others=set()
                    for oid,oat in cur.items():
                        if oid!=mid: others |= cells(pieces[oid], oat)
                    for axis in AXES:
                        nxt=legal_step(vox, cur[mid], axis, fixture, others, bounds)
                        if nxt is None: continue
                        n=dict(cur); n[mid]=nxt
                        sk=state_key(n)
                        if sk in seen: continue
                        seen.add(sk); q.append(n)
            if found is None:
                ok=False; break
            ats=found; settled.add(pid)
        if ok: feas.append(order)
    return feas

def fillings(pieces, target, bounds, fixture):
    ids=list(pieces); options=[]
    for pid in ids:
        vox=pieces[pid]; opts=[]
        for t in target:
            for loc in vox:
                at=(t[0]-loc[0], t[1]-loc[1], t[2]-loc[2])
                c=cells(vox,at)
                if c<=target and not (c&fixture) and all(in_bounds(p,bounds) for p in c):
                    opts.append(at)
        options.append(sorted(set(opts)))
    sols=[]
    def rec(i, used, ats):
        if i==len(ids):
            if used==target: sols.append(dict(ats))
            return
        for at in options[i]:
            c=cells(pieces[ids[i]], at)
            if c&used: continue
            ats[ids[i]]=at; rec(i+1, used|c, ats); del ats[ids[i]]
    rec(0,set(),{}); return sols

def analyze(name, pieces_def, goals, start, workspace, fixture=()):
    pieces={p:v for p,v in pieces_def.items()}
    bounds=(tuple(workspace[0]), tuple(workspace[1]))
    fixture=set(map(tuple, fixture))
    goal_ats={p:tuple(a) for p,a in goals.items()}
    start={p:tuple(a) for p,a in start.items()}
    target=occupancy(pieces, goal_ats)
    print(f'\n=== {name} target={len(target)} ws={workspace} ===')
    # overlap check
    seen=set(fixture)
    for p,v in pieces.items():
        c=cells(v, goal_ats[p])
        if c&seen:
            print('OVERLAP at goal', p); return
        seen |= c
    fills=fillings(pieces, target, bounds, fixture)
    print('fillings', len(fills))
    ilvl, free = interlocking(pieces, goal_ats, fixture, bounds)
    print('interlock', ilvl, 'free', free)
    # separated?
    bb=bbox(target)
    sep=all(all(outside_bbox(c,bb) for c in cells(pieces[p], start[p])) for p in pieces)
    print('start_separated', sep, 'assem_bb', bb)
    route, seen_n = bfs_goal(pieces, start, goal_ats, fixture, bounds)
    print('shortest', None if route is None else len(route), 'seen', seen_n)
    orders=settle_orders(pieces, start, goal_ats, fixture, bounds)
    print('settle_orders', len(orders), '/', 6 if len(pieces)==3 else 'n!')
    for o in orders: print(' ', ''.join(o))
    # key-last?
    lasts={}
    for o in orders:
        lasts[o[-1]] = lasts.get(o[-1],0)+1
    print('last_piece_counts', lasts)
    return {
        'name': name, 'n_fillings': len(fills), 'interlock': ilvl, 'free': free,
        'separated': sep, 'shortest': None if route is None else len(route),
        'orders': [''.join(o) for o in orders], 'lasts': lasts,
        'oracle': route, 'goal_ats': goal_ats, 'target': sorted(target),
        'pieces': {p:[list(v) for v in vs] for p,vs in pieces.items()},
        'start': start, 'workspace': workspace,
    }

# ---- candidates ----
# C1: notch tunnel — walls with roof notch, barbed key
# A = left wall + partial roof with notch hole
# Tunnel along y; barb on key needs +z slot then seats

# C1a: Two C-jaws facing (+x and -x), key through y with vertical barb into a pocket
# A (west jaw): 
A = [(0,0,0),(0,1,0),(0,2,0),(0,0,1),(0,1,1),(0,2,1),(1,0,1),(1,2,1)]  # wall + top lips at y=0,2
# B (east jaw):
B = [(1,0,0),(1,1,0),(1,2,0),(1,0,1),(1,1,1),(1,2,1),(0,0,1),(0,2,1)]  # wait overlaps
# Place A at (0,0,0), B at (2,0,0) with B local:
B = [(0,0,0),(0,1,0),(0,2,0),(0,0,1),(0,1,1),(0,2,1),(-1,0,1),(-1,2,1)]  # negative local — bad, normalize
# B local normalized (shift +1 x): lips at local x=0 (=world 2-1? )
# B world target cells: wall x=2 y0-2 z0-1, lips (1,0,1),(1,2,1)
B = [(0,0,0),(0,1,0),(0,2,0),(0,0,1),(0,1,1),(0,2,1),(-1,0,1),(-1,2,1)]
# normalize B: add (1,0,0)
B = [(x+1,y,z) for x,y,z in B]  # (0,0,1),(0,2,1) lips; wall at x=1
# Goal A at (0,0,0), B at (1,0,0) → wall A at x=0, wall B at x=2, lips from A at (1,0,1),(1,2,1), from B at (1,0,1),(1,2,1) OVERLAP lips!

# Fix: A has lips only at y=0, B only at y=2
A = [(0,0,0),(0,1,0),(0,2,0),(0,0,1),(0,1,1),(0,2,1),(1,0,1)]  # lip only y=0
B_raw = [(0,0,0),(0,1,0),(0,2,0),(0,0,1),(0,1,1),(0,2,1),(-1,2,1)]  # lip y=2 toward -x
B = [(x+1,y,z) for x,y,z in B_raw]  # wall x=1, lip (0,2,1)
# Goals: A(0,0,0), B(1,0,0) → walls x=0 and x=2, lips (1,0,1) from A and (1,2,1) from B
# Key: fills (1,0,0),(1,1,0),(1,2,0),(1,1,1) — barb up into center between lips
K = [(0,0,0),(0,1,0),(0,2,0),(0,1,1)]  # barb at middle

# Assembled: A(0,0,0), B(1,0,0), K(1,0,0)
# Workspace tight: assembly in [0,3)x[0,3)x[0,2); staging around
# Start A at (0,0,3) above, B at (4,0,0), K at (1,4,0)

results=[]
r=analyze('C1_notch',
    {'A':A,'B':B,'K':K},
    {'A':(0,0,0),'B':(1,0,0),'K':(1,0,0)},
    {'A':(0,0,3),'B':(4,0,0),'K':(1,4,0)},
    ([0,0,0],[7,7,5]),
)
results.append(r)

# C2: classic three-piece burr polycube (hooks)
# A: (0,0,0),(1,0,0),(2,0,0),(2,1,0),(2,1,1)
# B: (0,0,0),(0,1,0),(0,2,0),(1,2,0),(1,2,1)
# K: (0,0,0),(1,0,0),(1,1,0),(1,1,1),(2,1,1)
A2=[(0,0,0),(1,0,0),(2,0,0),(2,1,0),(2,1,1)]
B2=[(0,0,0),(0,1,0),(0,2,0),(1,2,0),(1,2,1)]
K2=[(0,0,0),(1,0,0),(1,1,0),(1,1,1),(2,1,1)]
# Need non-overlapping assembled poses — search small offsets
print('\n-- searching C2 offsets --')
found=False
for ax in range(0,3):
  for ay in range(0,3):
    for az in range(0,2):
      for bx in range(0,3):
        for by in range(0,3):
          for bz in range(0,2):
            for kx in range(0,3):
              for ky in range(0,3):
                for kz in range(0,2):
                  ga={'A':(ax,ay,az),'B':(bx,by,bz),'K':(kx,ky,kz)}
                  pieces={'A':A2,'B':B2,'K':K2}
                  # overlap?
                  seen=set(); bad=False
                  for p,v in pieces.items():
                    c=cells(v,ga[p])
                    if c&seen: bad=True; break
                    seen|=c
                  if bad or len(seen)<12: continue
                  ilvl,free=interlocking(pieces,ga,set(),((0,0,0),(8,8,6)))
                  if ilvl<1: continue
                  print('candidate goals',ga,'vol',len(seen),'free',free)
                  found=True
                  r=analyze(f'C2_{ga}',
                    pieces, ga,
                    {'A':(0,0,4),'B':(5,0,0),'K':(0,5,0)},
                    ([0,0,0],[8,8,6]))
                  results.append(r)
                  if r and r['lasts'] and set(r['lasts'])=={'K'} or (r and len(r['orders'])<=2):
                    print('PROMISING', r['orders'], r['lasts'])
                  if len(results)>8:
                    found='enough'; break
                if found=='enough': break
              if found=='enough': break
            if found=='enough': break
          if found=='enough': break
        if found=='enough': break
      if found=='enough': break
    if found=='enough': break
  if found=='enough': break

# Save promising
out=[x for x in results if x and x.get('shortest') is not None and x.get('interlock')==1]
print('\nSAVED', len(out))
Path=None
import pathlib
pathlib.Path('/workspace/fleet-burr-order/docs/phase4/burr/scratch/candidates.json').write_text(
  json.dumps([{k:v for k,v in r.items() if k!='oracle'} for r in results if r], indent=2)
)
print('wrote candidates.json')
