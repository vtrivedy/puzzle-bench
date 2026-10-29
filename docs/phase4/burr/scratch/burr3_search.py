"""Notched 3-bar and closable-link candidates; certify via disassembly + block-necessity."""
from __future__ import annotations
from collections import deque, defaultdict
from itertools import permutations, product
import json, time, pathlib

AXES = {'+x':(1,0,0),'-x':(-1,0,0),'+y':(0,1,0),'-y':(0,-1,0),'+z':(0,0,1),'-z':(0,0,-1)}

def cells(vox, at):
    ax,ay,az=at
    return {(x+ax,y+ay,z+az) for x,y,z in vox}

def legal_step(vox,at,axis,others,bounds):
    d=AXES[axis]; nxt=(at[0]+d[0],at[1]+d[1],at[2]+d[2])
    mn,mx=bounds
    for c in cells(vox,nxt):
        if not (mn[0]<=c[0]<mx[0] and mn[1]<=c[1]<mx[1] and mn[2]<=c[2]<mx[2]) or c in others:
            return None
    return nxt

def sk(ats): return tuple(sorted(ats.items()))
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

def normalize(vox):
    xs=[c[0] for c in vox]; ys=[c[1] for c in vox]; zs=[c[2] for c in vox]
    m=min(xs),min(ys),min(zs)
    return sorted((x-m[0],y-m[1],z-m[2]) for x,y,z in vox)

def can_escape(pid,pieces,ats,limit=100_000):
    vox=pieces[pid]
    others=set()
    for oid,oat in ats.items():
        if oid!=pid: others |= cells(pieces[oid],oat)
    forbidden=set()
    for oc in others:
        for lv in vox:
            forbidden.add((oc[0]-lv[0], oc[1]-lv[1], oc[2]-lv[2]))
    if not forbidden: return True
    xs=[a[0] for a in forbidden]; ys=[a[1] for a in forbidden]; zs=[a[2] for a in forbidden]
    pad=max(len(vox)+3,5)
    lo=(min(xs)-pad,min(ys)-pad,min(zs)-pad)
    hi=(max(xs)+pad+1,max(ys)+pad+1,max(zs)+pad+1)
    start=ats[pid]
    q=deque([start]); seen={start}
    while q and len(seen)<=limit:
        at=q.popleft()
        if not (lo[0]<=at[0]<hi[0] and lo[1]<=at[1]<hi[1] and lo[2]<=at[2]<hi[2]):
            return True
        for dx,dy,dz in AXES.values():
            nxt=(at[0]+dx,at[1]+dy,at[2]+dz)
            if nxt in seen or nxt in forbidden: continue
            if abs(nxt[0]-start[0])>50 or abs(nxt[1]-start[1])>50 or abs(nxt[2]-start[2])>50:
                return True
            seen.add(nxt); q.append(nxt)
    return False

def unique_covers(pieces, target):
    tgt=set(map(tuple,target)); ids=list(pieces); cands={}
    for pid,vox in pieces.items():
        opts=set()
        for tv in tgt:
            for lv in vox:
                at=(tv[0]-lv[0],tv[1]-lv[1],tv[2]-lv[2])
                if cells(vox,at)<=tgt: opts.add(at)
        cands[pid]=sorted(opts)
    covers=[]
    def rec(i,used,ats):
        if len(covers)>3: return
        if i==len(ids):
            if occ(pieces,ats)==tgt: covers.append(dict(ats))
            return
        pid=ids[i]
        for at in cands[pid]:
            c=cells(pieces[pid],at)
            if c&used: continue
            ats[pid]=at; rec(i+1,used|c,ats); del ats[pid]
    rec(0,set(),{})
    return covers

def separated(pieces,ats,gap=2):
    ids=list(pieces)
    for i,a in enumerate(ids):
        ca=cells(pieces[a],ats[a])
        for b in ids[i+1:]:
            cb=cells(pieces[b],ats[b])
            # chebyshev gap
            for xa,ya,za in ca:
                for xb,yb,zb in cb:
                    if max(abs(xa-xb),abs(ya-yb),abs(za-zb)) < gap:
                        return False
    return True

def disassemble(pieces,goals,bounds,sep_gap=2,limit=500_000):
    """BFS from goals; success when pairwise separated. Returns reverse route (assembly)."""
    q=deque([(dict(goals),[])]); seen={sk(goals)}
    while q and len(seen)<=limit:
        ats,route=q.popleft()
        if separated(pieces,ats,sep_gap):
            # reverse route for assembly; starts=ats
            assem=[]
            for pid,axis in reversed(route):
                # invert axis
                inv={'+x':'-x','-x':'+x','+y':'-y','-y':'+y','+z':'-z','-z':'+z'}[axis]
                assem.append((pid,inv))
            return ats,assem,len(seen)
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
    return None,None,len(seen)

def block_solve(pieces,start,goal,bounds,order,limit=120_000):
    ats=dict(start); full=[]
    for pid in order:
        target=goal[pid]
        if ats[pid]==target: continue
        others=set()
        for oid,oat in ats.items():
            if oid!=pid: others |= cells(pieces[oid],oat)
        q=deque([(ats[pid],[])]); seen={ats[pid]}; found=None
        while q and len(seen)<=limit:
            at,rt=q.popleft()
            if at==target: found=rt; break
            for axis in AXES:
                nxt=legal_step(pieces[pid],at,axis,others,bounds)
                if nxt is None or nxt in seen: continue
                seen.add(nxt); q.append((nxt,rt+[(pid,axis)]))
        if found is None: return None
        for p2,ax in found:
            d=AXES[ax]; ats[p2]=(ats[p2][0]+d[0],ats[p2][1]+d[1],ats[p2][2]+d[2])
        full.extend(found)
    return full if ats==goal else None

def any_block(pieces,start,goal,bounds):
    for order in permutations(pieces):
        r=block_solve(pieces,start,goal,bounds,order)
        if r is not None: return list(order),r
    return None,None

def analyze(name, pieces, goals, ws=30, sep=2):
    pieces={k:normalize(v) for k,v in pieces.items()}
    # WARNING: normalize shifts local frame — goals must match already-normalized voxels
    if not no_overlap(pieces,goals):
        return {'name':name,'error':'goal_overlap'}
    bounds=((0,0,0),(ws,ws,ws))
    # shift goals into positive ws with margin
    allc=occ(pieces,goals)
    mnx=min(c[0] for c in allc); mny=min(c[1] for c in allc); mnz=min(c[2] for c in allc)
    # we'll use goals as given; check bounds
    if min(mnx,mny,mnz)<0 or max(c[0] for c in allc)>=ws or max(c[1] for c in allc)>=ws or max(c[2] for c in allc)>=ws:
        return {'name':name,'error':'oob', 'bb':(mnx,mny,mnz,max(c[0] for c in allc),max(c[1] for c in allc),max(c[2] for c in allc))}
    target=sorted(occ(pieces,goals))
    covers=unique_covers(pieces,target)
    trapped=[p for p in pieces if not can_escape(p,pieces,goals)]
    t0=time.time()
    start,route,seen=disassemble(pieces,goals,bounds,sep_gap=sep,limit=800_000)
    dt=time.time()-t0
    if route is None:
        return {'name':name,'covers':len(covers),'trapped':trapped,'solvable':False,'seen':seen,'dt':dt}
    # verify assembly
    ats=dict(start)
    for pid,ax in route:
        others=set()
        for oid,oat in ats.items():
            if oid!=pid: others |= cells(pieces[oid],oat)
        nxt=legal_step(pieces[pid],ats[pid],ax,others,bounds)
        assert nxt is not None, (pid,ax,ats)
        ats[pid]=nxt
    assert ats==goals
    blocks=[]; last=None; n=0
    for pid,ax in route:
        if pid!=last:
            if last is not None: blocks.append((last,n))
            last=pid; n=1
        else: n+=1
    if last: blocks.append((last,n))
    bord,br=any_block(pieces,start,goals,bounds)
    # near axes
    gocc=occ(pieces,goals)
    xs=[c[0] for c in gocc]; ys=[c[1] for c in gocc]; zs=[c[2] for c in gocc]
    bb=(min(xs)-2,min(ys)-2,min(zs)-2,max(xs)+3,max(ys)+3,max(zs)+3)
    ats=dict(start); axes=set(); near=0; near_by=defaultdict(int)
    for pid,ax in route:
        d=AXES[ax]
        prev=ats[pid]
        ats[pid]=(prev[0]+d[0],prev[1]+d[1],prev[2]+d[2])
        def near_pose(at):
            for c in cells(pieces[pid],at):
                if bb[0]<=c[0]<bb[3] and bb[1]<=c[1]<bb[4] and bb[2]<=c[2]<bb[5]:
                    return True
            return False
        if near_pose(prev) or near_pose(ats[pid]):
            axes.add(ax[-1]); near+=1; near_by[pid]+=1
    # goal deps on this route
    atg={p:start[p]==goals[p] for p in pieces}; deps=0; ats=dict(start)
    for pid,ax in route:
        was=atg[pid]; d=AXES[ax]
        ats[pid]=(ats[pid][0]+d[0],ats[pid][1]+d[1],ats[pid][2]+d[2])
        now=ats[pid]==goals[pid]
        if was and not now: deps+=1
        atg[pid]=now
    return {
        'name':name,'covers':len(covers),'trapped':trapped,'solvable':True,
        'route_len':len(route),'n_blocks':len(blocks),'blocks':blocks,
        'block_solvable':bord is not None,'block_order':bord,
        'interleave_necessary':bord is None,
        'near_axes':sorted(axes),'near_moves':near,'near_by':dict(near_by),
        'goal_departures':deps,'seen':seen,'dt':dt,'ws':ws,
        'start':{k:list(v) for k,v in start.items()},
        'goals':{k:list(v) for k,v in goals.items()},
        'pieces':{k:list(map(list,v)) for k,v in pieces.items()},
        'target':list(map(list,target)),
        'route':[(p,a) for p,a in route],
    }

# --- 3-bar notched burrs ---
# X bar along x through origin, with notch (missing cells) allowing Y/Z to pass during assembly
# Classic: each bar is 5 long with middle notch of width 1 in the two cross dimensions

def bar_x(length=5, notch_at=2, notch_dims='yz'):
    cells_=[(i,0,0) for i in range(length)]
    # add thickness except at notch
    out=[]
    for i in range(length):
        out.append((i,0,0))
        if i==notch_at:
            continue  # thin at notch — only centerline
        if 'y' in notch_dims: out.append((i,1,0))
        if 'z' in notch_dims: out.append((i,0,1))
    return normalize(out)

# Better classic three-piece: 
# Piece X: voxels along x with a slot
# From burr literature (translation polycubes):

candidates=[]

# B1: Simple notched triad
# X: ####### along x at y=1,z=1, with gap allowing Y
# Let's define goals first at a common center (8,8,8)

# X-piece: bar along x, cross-section 2x2 except middle slot
def make_xbar():
    v=[]
    for x in range(7):
        for y in range(2):
            for z in range(2):
                # notch: remove cells that Y and Z need at center
                if x in (2,3,4) and y==1 and z==1:
                    continue
                if x in (3,) and y==0 and z==1:
                    continue
                if x in (3,) and y==1 and z==0:
                    continue
                v.append((x,y,z))
    return normalize(v)

# Actually use a known-small interlocking from recreational math:
# "The Diabolical Cube" needs rotations. Skip.
# "Two-piece polycube hermaphrodite" — 

# Closable link with 3 rigid pieces:
# Half-ring L, Half-ring R, Through-bar T
# Goals: L and R form a complete ring; T passes through the hole.
# Disassembly: L and R must separate (move apart) before T can leave — so from assembled,
# T is trapped until L or R moves. For assembly from separated:
# L and R must be apart (not both at goal) while T enters the hole region, then L and R close.
# Monotone L→R→T: after L,R at goals forming closed ring, T cannot enter → FAIL
# Monotone T→L→R: T goes to goal (center of where hole will be) in open space first, then L,R close around it → might WORK!
# That's the chest pattern again (contents first).

# So T→L→R is monotone and kills interleave necessity UNLESS T cannot sit at its goal before L,R close —
# e.g. T's goal is "locked" by needing to be past a flange that only exists when... no that requires enabling.

# UNLESS starts matter: if T's start is outside and T's path to the pre-close parking spot is fine,
# T→L→R works.

# THE ONLY WAY to kill contents-first monotone: contents cannot reach their goal before the shell
# is partially in place. That means the shell at START (not at goal) blocks contents? 
# Or the contents' goal is not reachable in open space — goal is defined as a pose that requires
# going through a shell tunnel, and shell at start is elsewhere so open space path exists to the
# geometric location of the goal... In open space, any pose is reachable for a free piece!
# With empty fixture and large ws, a SINGLE piece alone can always reach any pose (translate freely).
# Therefore block_solve for order [contents..., shells...] ALWAYS finds a path for each contents piece
# while shells are still at start (out of the way), unless the START positions of shells block the path
# AND shells can't be avoided by detour — i.e. shells at start form an unavoidable barrier.
# If starts are fully separated in open space, shells at start don't block anything far away.
# Contents can go to their goal poses in open space (the goal pose coordinates are just empty space
# before shells arrive). Then shells come wrap them. MONOTONE always works for enclosure!

# CRITICAL THEOREM:
# With (1) empty fixture (2) large workspace (3) separated starts in open space (4) rigid translations only:
# Any assembly whose pieces are NOT mutually preventing each other's goal poses via the goal
# configuration itself (topological link) admits a contents-first monotone assembly:
# move each "inner" piece to its goal in open space, then move shells.
# For topological links of 2 rings: fix ring A at goal, thread B — also monotone!
# For links of 3+ where threading requires a partial open state of a multi-piece ring:
#   if the ring is two pieces L+R, order T→L→R is monotone (T parks, L+R close).

# Is T→L→R always possible? T's goal pose is in empty space at start — yes T goes there.
# L and R close around T — need paths for L and R that don't collide with T at goal.
# If L and R can approach from outside around T, yes. That's standard and monotone.

# When does T→L→R fail? When L (or R) cannot reach its goal with T already at goal.
# I.e. freeze{T}=False for seating L. The shell cannot close if contents already seated.
# AND T cannot reach goal with L,R at goal (closed). Mutual.
# Then we need interleave: L partial → T partial → L close → T finish → R ... etc.

# Construct: L is a piece that must swing through the space T occupies at goal to reach L's goal.
# With translations only (no rotation), "swing" = slide through T's goal footprint.
# L's path from start to goal is blocked by T-at-goal, AND every path is blocked (T occupies a cut).
# In open 3D space, a single finite T cannot cut all paths from start to L's goal — you can always detour around a finite obstacle!

# THEOREM 2: In unbounded open space, a finite set of obstacle cells cannot prevent a piece from
# reaching any collision-free target pose by translations, UNLESS the piece's own shape cannot
# fit through the gaps in the obstacle (i.e. the free configuration space of the moving piece
# among fixed obstacles is disconnected). That's the translation-escape / cavities in the obstacle.

# So L cannot reach goal with T fixed iff T's geometry disconnects L's C-space between start and goal.
# T must form a barrier that L's shape cannot pass — e.g. T is a large wall with a hole smaller than L,
# and L's start and goal are on opposite sides. But then T is a fixture-like wall. Empty fixture means
# no immovable walls; T is movable. For monotone T→L: T goes first to goal (the wall pose). Then L
# cannot cross. So T→L fails. For L→T: L goes to goal first. Can L reach goal with T at start?
# If T's start is not blocking, yes. Then T→ to goal: can T reach wall-pose with L at goal?
# If L at goal is on one side and doesn't block T's assembly of the wall, T seats. Monotone L→T!

# Unless L's goal is ON BOTH SIDES somehow (impossible) or L at goal blocks T from reaching the wall pose
# that would separate L's start from L's goal — circular.

# Mutual C-space disconnection:
# T at goal disconnects L's start from L's goal.
# L at goal disconnects T's start from T's goal.
# Both true + interleaved path exists.

# Example in 2D (known): two pieces in a bounded region (Rush Hour). Bounding walls are the fixture!
# Without walls, detours exist.

# Example without walls: linked rings (topological).
# A at goal (ring): B's C-space has two components — linked vs unlinked. B's start is unlinked,
# B's goal is linked. They're disconnected in C-space with A fixed! Threading path requires B to
# pass through A's hole — that path EXISTS as a continuous translation path. So they are CONNECTED
# via the threading path. Order A→B works (thread B with A fixed).

# When is threading path blocked with A at goal? When A's goal pose has a hole too small, or hole
# closed. Rigid A with a hole: if hole is large enough to thread, A→B works. If hole too small,
# B can never link → unsolvable.

# CONCLUSION: With rigid polycubes, fixed orientations, empty fixture, unbounded space:
# Unavoidable interleaving may be IMPOSSIBLE or extremely rare. Gate-02 needs its FIXTURE to
# create the corridors that force interleaving/retractions. The burr-order task's "empty fixture"
# novelty bar may be structurally unsatisfiable under Astra's interleave-necessity requirement!

# Verify: recheck gate-02 with empty fixture (remove fixture cells) — does block_solve succeed?
# And: is interleave necessary for gate-02 WITH fixture?

print('=== THEOREM CHECK: gate-02 with/without fixture ===')
# Load gate-02
import json as _json
t=_json.load(open('/workspace/jigsaw-extend/jigsawbench/candidates/motion-gate-02/environment/puzzle/task.json'))
pieces={p['id']: [tuple(v) for v in p['voxels']] for p in t['pieces']}
# initial = start, reference = target occupancy — need goal anchors from solution or certificate
# Use oracle route end state from motion_certificate - actually initial is START; goals from packing reference
# For motion tasks, goals are the unique packing matching reference.
# Get from solution
sol_path='/workspace/jigsaw-extend/jigsawbench/candidates/motion-gate-02/solution'
import os
print('solution dir', os.listdir(sol_path) if os.path.isdir(sol_path) else sol_path)
# read certificate oracle and apply to initial to get goals — or read key
key=_json.load(open('/workspace/jigsaw-extend/jigsawbench/candidates/motion-gate-02/tests/key.json'))
print('key keys', key.keys() if isinstance(key,dict) else type(key))
# construction
con=_json.load(open('/workspace/jigsaw-extend/jigsawbench/candidates/motion-gate-02/tests/construction.json'))
print('construction keys', con.keys())

# Compute goals from reference packing - use extend's approach
ref=set(map(tuple, t['reference']['voxels']))
# enumerate unique cover as goals
covers=unique_covers(pieces, sorted(ref))
print('n covers', len(covers))
if covers:
    goals=covers[0]
    start={p['id']: tuple(p['at']) for p in t['initial']}
    fix=set(map(tuple, t['fixture']['voxels']))
    ws=t['workspace']
    bounds=(tuple(ws['min']), tuple(ws['max']))
    print('start',start)
    print('goals',goals)
    # With fixture: simulate by adding fixture as immovable — our legal_step uses others only.
    # Hack: add fixture as a frozen piece
    pieces_f=dict(pieces); pieces_f['FIX']=sorted(fix)
    # normalize FIX already world cells — treat as piece at (0,0,0) with world voxels... 
    # better: modify legal_step callers to include fixture set.
    
    def block_solve_fix(pieces,start,goal,bounds,order,fixture,limit=50_000):
        ats=dict(start); full=[]
        for pid in order:
            target=goal[pid]
            if ats[pid]==target: continue
            others=set(fixture)
            for oid,oat in ats.items():
                if oid!=pid: others |= cells(pieces[oid],oat)
            q=deque([(ats[pid],[])]); seen={ats[pid]}; found=None
            while q and len(seen)<=limit:
                at,rt=q.popleft()
                if at==target: found=rt; break
                for axis in AXES:
                    nxt=legal_step(pieces[pid],at,axis,others,bounds)
                    if nxt is None or nxt in seen: continue
                    seen.add(nxt); q.append((nxt,rt+[(pid,axis)]))
            if found is None: return None
            for p2,ax in found:
                d=AXES[ax]; ats[p2]=(ats[p2][0]+d[0],ats[p2][1]+d[1],ats[p2][2]+d[2])
            full.extend(found)
        return full if ats==goal else None
    
    def any_block_fix(pieces,start,goal,bounds,fixture):
        for order in permutations(pieces):
            r=block_solve_fix(pieces,start,goal,bounds,order,fixture)
            if r is not None: return list(order), len(r)
        return None, None
    
    # Enlarge bounds for no-fixture test
    big=((0,0,0),(20,20,5))
    bord,bl=any_block_fix(pieces,start,goals,bounds,fix)
    print('gate-02 WITH fixture block_solvable', bord is not None, 'order', bord, 'len', bl)
    bord2,bl2=any_block_fix(pieces,start,goals,big,set())
    print('gate-02 NO fixture big ws block_solvable', bord2 is not None, 'order', bord2, 'len', bl2)
    bord3,bl3=any_block_fix(pieces,start,goals,bounds,set())
    print('gate-02 NO fixture same ws block_solvable', bord3 is not None, 'order', bord3)

# Try to find ANY 2-3 piece example with interleave necessary in large empty ws
print('\n=== Search small structured candidates ===')
hits=[]

# Candidate: two rings hopf — check block solvability  
def ring_xy(s=4):
    v=[]
    for i in range(s):
        for j in range(s):
            if i in (0,s-1) or j in (0,s-1):
                v.append((i,j,0))
    return normalize(v)
def ring_xz(s=4):
    v=[]
    for i in range(s):
        for k in range(s):
            if i in (0,s-1) or k in (0,s-1):
                v.append((i,0,k))
    return normalize(v)

# Place XZ ring through XY hole. s=4 hole is 2x2 at (1,1),(1,2),(2,1),(2,2).
# XZ ring at y=1.5 approx y=1 or 2. Thickness 1.
# XY at (5,5,5), XZ at (5,6,4): 
# Need careful non-overlap. Use s=5 for bigger hole.

for s in [5,6]:
    A=ring_xy(s); B=ring_xz(s)
    # goals: A at (8,8,8), B at (8, 8+(s//2), 8-(s//2)+1) 
    ga=(8,8,8)
    # B should pass through A's hole center (8+s//2, 8+s//2, 8)
    gb=(8, 8+s//2, 8 - s//2)
    pcs={'A':A,'B':B}
    gl={'A':ga,'B':gb}
    if no_overlap(pcs,gl):
        r=analyze(f'hopf_s{s}', pcs, gl, ws=28, sep=2)
        print(f'hopf_s{s}', {k:r[k] for k in r if k not in ('route','pieces','start','goals','target','near_by','blocks')})
        if r.get('interleave_necessary'):
            hits.append(r)
    else:
        # find non-overlapping gb
        found=False
        for dy,dz in product(range(0,s+1), range(-(s),1)):
            gb=(8,8+dy,8+dz)
            gl={'A':ga,'B':gb}
            if no_overlap(pcs,gl):
                r=analyze(f'hopf_s{s}_dy{dy}_dz{dz}', pcs, gl, ws=28, sep=2)
                print(f'hopf_s{s} dy{dy} dz{dz}', {k:r[k] for k in r if k not in ('route','pieces','start','goals','target','near_by','blocks')})
                if r.get('interleave_necessary'):
                    hits.append(r)
                found=True
                break
        if not found:
            print(f'hopf_s{s} no non-overlap placement')

# Triple bar classic (small)
# X along x: cells (0..4,1,1) plus thicken
# Y along y: (1,0..4,1)
# Z along z: (1,1,0..4)
# Notches at center so they can occupy without overlap:
# X has gap at x=1 for Y and Z cross sections
Xb=[(0,1,1),(0,1,2),(0,2,1),(2,1,1),(2,1,2),(2,2,1),(3,1,1),(3,1,2),(3,2,1),(4,1,1),(4,1,2),(4,2,1)]
# actually include x=1 with only some cells
Xb=[(i,1,1) for i in range(5)] + [(i,1,2) for i in range(5) if i!=1] + [(i,2,1) for i in range(5) if i!=1]
Yb=[(1,j,1) for j in range(5)] + [(1,j,2) for j in range(5) if j!=1] + [(2,j,1) for j in range(5) if j!=1]
Zb=[(1,1,k) for k in range(5)] + [(1,2,k) for k in range(5) if k!=1] + [(2,1,k) for k in range(5) if k!=1]
# Check overlap at common anchor
pcs={'X':normalize(Xb),'Y':normalize(Yb),'Z':normalize(Zb)}
# Place so centers align — after normalize, origins differ. Manually set goals.
# Compute by putting world cells directly as piece-at-origin with world coords baked in:
pcs={'X':sorted(set(Xb)),'Y':sorted(set(Yb)),'Z':sorted(set(Zb))}
# shift to ws
off=8
gl={'X':(off,off,off),'Y':(off,off,off),'Z':(off,off,off)}
# pieces already in world-relative coords from 0; goals at off means cells+off
if no_overlap({k:[(x,y,z) for x,y,z in v] for k,v in pcs.items()}, {k:(0,0,0) for k in pcs}):
    # redefine: bake offset into start/goal style — use goals at (0,0,0) with pieces including offset... 
    pcs2={k:normalize([(x+off,y+off,z+off) for x,y,z in v]) for k,v in pcs.items()}
    # after normalize mins go to 0 — messes alignment. DON'T normalize triad.
    pass

# Direct world-cell pieces with at always (0,0,0) — hack by using absolute voxels as local and goals (0,0,0)
# Our analyze normalizes — bad. Patch: skip normalize for triad test

def analyze_raw(name, pieces, goals, ws=30, sep=2):
    # pieces already min-aligned consistently with goals
    if not no_overlap(pieces,goals):
        return {'name':name,'error':'goal_overlap'}
    bounds=((0,0,0),(ws,ws,ws))
    allc=occ(pieces,goals)
    if any(min(c)<0 or c[0]>=ws or c[1]>=ws or c[2]>=ws for c in allc):
        return {'name':name,'error':'oob'}
    target=sorted(allc)
    covers=unique_covers(pieces,target)
    trapped=[p for p in pieces if not can_escape(p,pieces,goals)]
    t0=time.time()
    start,route,seen=disassemble(pieces,goals,bounds,sep_gap=sep,limit=500_000)
    dt=time.time()-t0
    if route is None:
        return {'name':name,'covers':len(covers),'trapped':trapped,'solvable':False,'seen':seen,'dt':dt}
    blocks=[]; last=None; n=0
    for pid,ax in route:
        if pid!=last:
            if last is not None: blocks.append((last,n))
            last=pid; n=1
        else: n+=1
    if last: blocks.append((last,n))
    bord,br=any_block(pieces,start,goals,bounds)
    return {'name':name,'covers':len(covers),'trapped':trapped,'solvable':True,
            'route_len':len(route),'n_blocks':len(blocks),'blocks':blocks,
            'block_solvable':bord is not None,'block_order':bord,
            'interleave_necessary':bord is None,'seen':seen,'dt':dt,
            'start':{k:list(v) for k,v in start.items()},
            'goals':{k:list(v) for k,v in goals.items()},
            'pieces':{k:list(map(list,v)) for k,v in pieces.items()},
            'route':route}

# Triad with absolute local frames (not normalized independently)
Xb=[(i,1,1) for i in range(5)]+[(i,1,2) for i in range(5) if i!=2]+[(i,2,1) for i in range(5) if i!=2]
Yb=[(1,j,1) for j in range(5)]+[(1,j,2) for j in range(5) if j!=2]+[(2,j,1) for j in range(5) if j!=2]
Zb=[(1,1,k) for k in range(5)]+[(1,2,k) for k in range(5) if k!=2]+[(2,1,k) for k in range(5) if k!=2]
# Move to center of ws
off=10
pcs={'X':[(x+off,y+off,z+off) for x,y,z in Xb],
     'Y':[(x+off,y+off,z+off) for x,y,z in Yb],
     'Z':[(x+off,y+off,z+off) for x,y,z in Zb]}
# Use at=(0,0,0) for all — local voxels are world coords
pcs={k:sorted(set(v)) for k,v in pcs.items()}
gl={k:(0,0,0) for k in pcs}
print('triad overlap', not no_overlap(pcs,gl))
if no_overlap(pcs,gl):
    r=analyze_raw('triad1', pcs, gl, ws=28, sep=2)
    print('triad1', {k:r[k] for k in r if k not in ('route','pieces','start','goals')})
    if r.get('interleave_necessary'): hits.append(r)

pathlib.Path('burr3_hits.json').write_text(json.dumps({
    'hits':[{k:v for k,v in h.items() if k!='route'} for h in hits],
    'n':len(hits),
}, indent=2, default=str))
print('HITS', len(hits))
print('done')
