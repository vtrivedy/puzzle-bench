import random,itertools,json,time
from pathlib import Path
rng=random.Random(13719)
def cross(a,b,c):return (b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0])
def on(a,b,p):return cross(a,b,p)==0 and min(a[0],b[0])<=p[0]<=max(a[0],b[0]) and min(a[1],b[1])<=p[1]<=max(a[1],b[1])
def hit(a,b,c,d):
 u,v,w,t=cross(a,b,c),cross(a,b,d),cross(c,d,a),cross(c,d,b)
 return ((u>0) != (v>0) and (w>0)!=(t>0)) or (u==0 and on(a,b,c)) or(v==0 and on(a,b,d))or(w==0 and on(c,d,a))or(t==0 and on(c,d,b))
def recthit(a,b,rect):
 x,y,X,Y=rect
 if x<=a[0]<=X and y<=a[1]<=Y:return True
 if x<=b[0]<=X and y<=b[1]<=Y:return True
 cs=[(x,y),(X,y),(X,Y),(x,Y)]
 return any(hit(a,b,cs[i],cs[(i+1)%4]) for i in range(4))
def count(points,edges,rects,cap=30):
 n=len(points);visible={(i,j):not any(recthit(points[i],points[j],r) for r in rects) for i in range(n) for j in range(n) if i!=j};neighbors={i:set() for i in range(8)}
 for a,b in edges:neighbors[a].add(b);neighbors[b].add(a)
 answer=[];nodes=0
 def rec(mapping):
  nonlocal nodes
  nodes+=1
  if len(answer)>=cap:return
  if len(mapping)==8:answer.append([mapping[i] for i in range(8)]);return
  best=None;bestc=None
  used=set(mapping.values());drawn=[(a,b,mapping[a],mapping[b]) for a,b in edges if a in mapping and b in mapping]
  for a in neighbors:
   if a in mapping:continue
   candidates=[]
   for i in range(n):
    if i in used:continue
    if any(on(points[k],points[l],points[i]) for _,_,k,l in drawn):continue
    ok=True
    for b in neighbors[a]&mapping.keys():
     j=mapping[b]
     if not visible[i,j] or any(on(points[i],points[j],points[k]) for c,k in mapping.items() if c!=b):ok=False;break
     if any(hit(points[i],points[j],points[k],points[l]) for u,v,k,l in drawn if b not in (u,v)):ok=False;break
    if ok:candidates.append(i)
   if not candidates:return
   if bestc is None or (len(candidates),-len(neighbors[a])) < (len(bestc),-len(neighbors[best])):best,bestc=a,candidates
  for i in bestc:rec({**mapping,best:i})
 rec({});return answer,nodes

if __name__=="__main__":
    data=json.loads((Path(__file__).parent/"assets/layout.json").read_text())
    result,nodes=count(data["points"],data["edges"],data["obstacles"],cap=100)
    print("valid assignments",len(result),"search nodes",nodes)
    print([[i+1 for i in row] for row in result])
