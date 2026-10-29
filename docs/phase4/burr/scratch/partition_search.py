"""Search polycube partitions with single-piece non-escape (others fixed) + assemblable from outside."""
from __future__ import annotations
from collections import deque
import itertools, json, random, time

DIRS = [(1,0,0),(-1,0,0),(0,1,0),(0,-1,0),(0,0,1),(0,0,-1)]

def neighbors(c):
    x,y,z=c
    for dx,dy,dz in DIRS:
        yield (x+dx,y+dy,z+dz)

def connected(cells):
    cells=set(cells)
    if not cells: return False
    start=next(iter(cells)); seen={start}; q=deque([start])
    while q:
        c=q.popleft()
        for n in neighbors(c):
            if n in cells and n not in seen:
                seen.add(n); q.append(n)
    return len(seen)==len(cells)

def normalize(vox):
    mx=min(v[0] for v in vox); my=min(v[1] for v in vox); mz=min(v[2] for v in vox)
    return tuple(sorted((x-mx,y-my,z-mz) for x,y,z in vox))

def cells_at(vox, at):
    ax,ay,az=at
    return {(x+ax,y+ay,z+az) for x,y,z in vox}

def single_piece_escape(mover_vox, mover_at, obstacle_cells, margin=2):
    """Exact translation escape: flood free anchors; escape if can go beyond obstacle bbox+margin.
    Forbidden anchors = obstacle_voxel - local_voxel for any local cell.
    """
    # Work in unbounded integer space. Anchor = position of local origin.
    obs=set(obstacle_cells)
    if not obs:
        return True
    xs=[c[0] for c in obs]; ys=[c[1] for c in obs]; zs=[c[2] for c in obs]
    # Exterior box around obstacles expanded
    box=(min(xs)-margin, min(ys)-margin, min(zs)-margin,
         max(xs)+1+margin, max(ys)+1+margin, max(zs)+1+margin)
    # Forbidden anchors: any at where cells_at intersects obs
    # Free anchors inside a large search box containing start and exterior
    sx,sy,sz=mover_at
    search=(min(box[0],sx)-1, min(box[1],sy)-1, min(box[2],sz)-1,
            max(box[3],sx+1)+1, max(box[4],sy+1)+1, max(box[5],sz+1)+1)
    def forbidden(at):
        return bool(cells_at(mover_vox, at) & obs)
    def outside(at):
        # all voxels of piece outside obstacle bbox (not expanded)
        obb=(min(xs),min(ys),min(zs),max(xs)+1,max(ys)+1,max(zs)+1)
        return all(not (obb[0]<=c[0]<obb[3] and obb[1]<=c[1]<obb[4] and obb[2]<=c[2]<obb[5])
                   for c in cells_at(mover_vox, at))
    if forbidden(mover_at):
        return False  # overlapping — invalid
    q=deque([mover_at]); seen={mover_at}
    while q:
        at=q.popleft()
        if outside(at):
            return True
        for dx,dy,dz in DIRS:
            nat=(at[0]+dx,at[1]+dy,at[2]+dz)
            if nat in seen: continue
            if not (search[0]<=nat[0]<search[3] and search[1]<=nat[1]<search[4] and search[2]<=nat[2]<search[5]):
                # exited search box — treat as escaped if not forbidden
                if not forbidden(nat):
                    return True
                continue
            if forbidden(nat): continue
            seen.add(nat); q.append(nat)
    return False

def interlocked_partition(parts_world):
    """parts_world: dict id -> set of world cells. Return free piece ids."""
    free=[]
    for pid, cells in parts_world.items():
        others=set()
        for oid, oc in parts_world.items():
            if oid!=pid: others |= oc
        vox=normalize(cells)
        # recover at: world = R*local + at with identity R, at = min corner of world cells
        at=(min(c[0] for c in cells), min(c[1] for c in cells), min(c[2] for c in cells))
        # verify
        assert cells_at(vox, at)==set(cells)
        if single_piece_escape(vox, at, others):
            free.append(pid)
    return free

def grow_partition(shape, sizes, rng, max_tries=5000):
    """Random grow connected partitions of given sizes."""
    shape=set(shape)
    for _ in range(max_tries):
        remaining=set(shape)
        parts=[]
        ok=True
        for sz in sizes:
            if len(remaining)<sz: ok=False; break
            start=rng.choice(tuple(remaining))
            part={start}; remaining.remove(start)
            while len(part)<sz:
                frontier=[n for c in part for n in neighbors(c) if n in remaining]
                if not frontier: ok=False; break
                pick=rng.choice(frontier)
                part.add(pick); remaining.remove(pick)
            if not ok: break
            parts.append(part)
        if ok and not remaining and all(connected(p) for p in parts):
            yield parts

def assembly_exists(pieces, goal_ats, start_ats, ws_max=10, limit=100_000):
    """BFS with generous empty workspace [0,ws_max)^3 — pieces must fit."""
    bounds=((0,0,0),(ws_max,ws_max,ws_max))
    def legal(vox,at,axis,others):
        d=dict(zip(['+x','-x','+y','-y','+z','-z'], DIRS))[axis] if False else None
    axes={'+x':(1,0,0),'-x':(-1,0,0),'+y':(0,1,0),'-y':(0,-1,0),'+z':(0,0,1),'-z':(0,0,-1)}
    def step(vox,at,axis,others):
        dx,dy,dz=axes[axis]; nat=(at[0]+dx,at[1]+dy,at[2]+dz)
        for c in cells_at(vox,nat):
            if not (0<=c[0]<ws_max and 0<=c[1]<ws_max and 0<=c[2]<ws_max): return None
            if c in others: return None
        return nat
    def key(ats): return tuple(sorted(ats.items()))
    start={p:tuple(a) for p,a in start_ats.items()}
    goal={p:tuple(a) for p,a in goal_ats.items()}
    # shift all so everything in workspace: compute mins
    q=deque([(start,[])]); seen={key(start)}
    while q and len(seen)<=limit:
        ats,route=q.popleft()
        if ats==goal: return route
        for pid,vox in pieces.items():
            others=set()
            for oid,oat in ats.items():
                if oid!=pid: others |= cells_at(pieces[oid], oat)
            for axis in axes:
                nat=step(vox, ats[pid], axis, others)
                if nat is None: continue
                n=dict(ats); n[pid]=nat; k=key(n)
                if k in seen: continue
                seen.add(k); q.append((n, route+[(pid,axis)]))
    return None

def main():
    rng=random.Random(0)
    # Search shape: 3x3x3 solid, or 3x3x3 minus corners (19), or 4x3x3
    shapes={
        '3x3x3':[(x,y,z) for x in range(3) for y in range(3) for z in range(3)],
        '3x3x3_nocorners':[(x,y,z) for x in range(3) for y in range(3) for z in range(3)
                           if not ((x in (0,2)) and (y in (0,2)) and (z in (0,2)))],
        '4x3x3':[(x,y,z) for x in range(4) for y in range(3) for z in range(3)],
        '3x3x4':[(x,y,z) for x in range(3) for y in range(3) for z in range(4)],
    }
    found=[]
    t0=time.time()
    for sname, shape in shapes.items():
        n=len(shape)
        # try equal-ish 3-way splits
        size_opts=[]
        for a in range(n//4, n//2+1):
            for b in range(n//4, n-a-n//4+1):
                c=n-a-b
                if c>=n//4 and a<=b<=c:
                    size_opts.append((a,b,c))
        print(sname, 'vol', n, 'size_opts', size_opts[:5], '...')
        tries=0
        for sizes in size_opts:
            for parts in grow_partition(shape, sizes, rng, max_tries=2000):
                tries+=1
                labels=['A','B','C']
                pw={labels[i]:set(parts[i]) for i in range(3)}
                free=interlocked_partition(pw)
                if free:
                    continue
                # interlocking! now check assemblability
                pieces={}; goals={}
                for pid, cells in pw.items():
                    vox=normalize(cells)
                    at=(min(c[0] for c in cells), min(c[1] for c in cells), min(c[2] for c in cells))
                    # shift assembly into workspace center
                    pieces[pid]=vox; goals[pid]=at
                # shift goals so min corner at (2,2,2)
                gx=min(goals[p][0] for p in goals); gy=min(goals[p][1] for p in goals); gz=min(goals[p][2] for p in goals)
                goals={p:(goals[p][0]-gx+2, goals[p][1]-gy+2, goals[p][2]-gz+2) for p in goals}
                # starts outside: along +x,+y,+z
                # place starts with separation
                start={'A':(2,2,7),'B':(7,2,2),'C':(2,7,2)}
                # ensure start cells in bounds — check piece extents
                ok_start=True
                ws=12
                for pid,vox in pieces.items():
                    for c in cells_at(vox, start[pid]):
                        if not (0<=c[0]<ws and 0<=c[1]<ws and 0<=c[2]<ws):
                            ok_start=False
                if not ok_start:
                    start={'A':(1,1,8),'B':(8,1,1),'C':(1,8,1)}
                route=assembly_exists(pieces, goals, start, ws_max=ws, limit=80_000)
                if route is None:
                    # try alternate starts
                    for st in [
                        {'A':(0,0,6),'B':(6,0,0),'C':(0,6,0)},
                        {'A':(1,1,7),'B':(7,1,1),'C':(1,7,1)},
                    ]:
                        route=assembly_exists(pieces, goals, st, ws_max=ws, limit=80_000)
                        if route is not None:
                            start=st; break
                if route is None:
                    continue
                rec=dict(shape=sname, sizes=sizes, pieces={p:[list(x) for x in pieces[p]] for p in pieces},
                         goals={p:list(goals[p]) for p in goals}, start={p:list(start[p]) for p in start},
                         route_len=len(route), free=[], target=[list(c) for c in sorted(set().union(*[cells_at(pieces[p],goals[p]) for p in pieces]))])
                print('FOUND', sname, sizes, 'route', len(route), 'vols', {p:len(pieces[p]) for p in pieces})
                found.append(rec)
                if len(found)>=5:
                    break
            if len(found)>=5: break
        print(f'  tries~{tries} found_so_far={len(found)} elapsed={time.time()-t0:.1f}s')
        if len(found)>=5: break
    pathlib= __import__('pathlib')
    pathlib.Path('/workspace/fleet-burr-order/docs/phase4/burr/scratch/partition_hits.json').write_text(json.dumps(found, indent=2))
    print('total found', len(found))

if __name__=='__main__':
    main()
