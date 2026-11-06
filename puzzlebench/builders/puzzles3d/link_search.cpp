// Organizer-only exact lattice-link certificate and complete compatibility search.
// Compile: c++ -O3 -std=c++17 link_search.cpp -o output/puzzle-3d/link-search
#include <algorithm>
#include <array>
#include <cassert>
#include <cmath>
#include <cstdint>
#include <iostream>
#include <numeric>
#include <random>
#include <stdexcept>
#include <vector>
using namespace std;
using I = int64_t;
struct V { I x,y,z; V operator-(V b)const{return{x-b.x,y-b.y,z-b.z};} };
I det(V a,V b,V c){return a.x*(b.y*c.z-b.z*c.y)-a.y*(b.x*c.z-b.z*c.x)+a.z*(b.x*c.y-b.y*c.x);}
struct P { vector<V> v; vector<uint64_t> mask; V lo,hi; };
bool overlap(const P&a,const P&b){for(size_t i=0;i<a.mask.size();i++)if(a.mask[i]&b.mask[i])return true;return false;}
I cr(I x,I y,I u,I v){return x*v-y*u;}
uint64_t projection_retries=0,near_endpoint_crossings=0;
int crossing(const vector<V>&a,const vector<V>&b,int q=101){
 int initial_q=q;
 for(;;q++){
  I n=I(q)*q+1; int sum=0; bool generic=true;
  for(size_t i=0;i<a.size();i++)for(size_t j=0;j<b.size();j++){
   V p=a[i],r=a[(i+1)%a.size()]-p,s=b[j],t=b[(j+1)%b.size()]-s;
   I px=p.x+q*p.z,py=p.y+n*p.z,sx=s.x+q*s.z,sy=s.y+n*s.z;
   I rx=r.x+q*r.z,ry=r.y+n*r.z,tx=t.x+q*t.z,ty=t.y+n*t.z;
   if(max(px,px+rx)<min(sx,sx+tx)||max(sx,sx+tx)<min(px,px+rx)||max(py,py+ry)<min(sy,sy+ty)||max(sy,sy+ty)<min(py,py+ry))continue;
   I dx=sx-px,dy=sy-py,d=cr(rx,ry,tx,ty),u=cr(dx,dy,tx,ty),v=cr(dx,dy,rx,ry);
   if(!d){if(!cr(dx,dy,rx,ry))generic=false;continue;}
   if(d<0){d=-d;u=-u;v=-v;}
   if(u<0||u>d||v<0||v>d)continue;
   if(!u||u==d||!v||v==d){generic=false;continue;}
   if(q>=1001&&min({u,d-u,v,d-v})*10000<d)near_endpoint_crossings++;
   I depth=(p.z-s.z)*d+u*r.z-v*t.z;
   if(!depth)throw runtime_error("intersecting cores");
   sum+=(cr(rx,ry,tx,ty)>0?1:-1)*(depth>0?1:-1);
  }
  if(generic){projection_retries+=q-initial_q;if(sum%2)throw runtime_error("odd crossing sum");return sum/2;}
  if(q>10000)throw runtime_error("projection retry exhausted");
 }
}
// Independent oriented intersections with an integral-scaled rational cone fan.
// The fan may immerse/self-intersect: it is an oriented 2-chain with boundary A.
int surface(const vector<V>&a,const vector<V>&b,int trial=0){
 for(;;trial++){
  const I scale=997; V apex={(101+37LL*trial)%991,(137+53LL*trial*trial)%983,(173+97LL*trial*trial*trial)%977};
  auto scaled=[&](V p){return V{scale*p.x,scale*p.y,scale*p.z};};
  int count=0; bool generic=true;
  for(size_t i=0;i<a.size();i++)for(size_t j=0;j<b.size();j++){
   V u=scaled(a[i])-apex,v=scaled(a[(i+1)%a.size()])-apex;
   V start=scaled(b[j]),delta=scaled(b[(j+1)%b.size()])-start,minus={-delta.x,-delta.y,-delta.z},rhs=start-apex;
   I d=det(u,v,minus),s=det(rhs,v,minus),t=det(u,rhs,minus),w=det(u,v,rhs),original=d;
   if(!d){
    if(!w){
     V edge=scaled(a[(i+1)%a.size()])-scaled(a[i]),offset=start-scaled(a[i]);
     bool collinear=offset.y*edge.z==offset.z*edge.y&&offset.z*edge.x==offset.x*edge.z&&offset.x*edge.y==offset.y*edge.x;
     // A disjoint segment on the same infinite boundary line never meets
     // this triangle; coplanarity alone is not a projection failure.
     if(!collinear)generic=false;
    }continue;
   }
   if(d<0){d=-d;s=-s;t=-t;w=-w;}
   if(s<0||t<0||s+t>d||w<0||w>d)continue;
   if(!s||!t||s+t==d||!w||w==d){generic=false;continue;}
   count+=(original<0?1:-1);
  }
  if(generic)return count;
  if(trial>1000)throw runtime_error("fan retry exhausted");
 }
}
int relation(const P&a,const P&b){
 if(overlap(a,b))return -1;
 if(a.hi.x<=b.lo.x||b.hi.x<=a.lo.x||a.hi.y<=b.lo.y||b.hi.y<=a.lo.y||a.hi.z<=b.lo.z||b.hi.z<=a.lo.z)return 0;
 return abs(crossing(a.v,b.v));
}
using Bits=vector<uint64_t>;
struct Search {
 int n; vector<vector<P>> p; int want[6][6]{}; vector<vector<int8_t>> rel[6];
 vector<Bits> good[6][6],free[6][6];
 uint64_t solutions=0,nodes=0; vector<vector<int>> samples; vector<int> chosen;
 int bad_a=-1,bad_b=-1;
 Search(vector<vector<P>> poses):n(poses.size()),p(move(poses)),chosen(n,-1){
  for(int i=0;i<n;i++)rel[i].resize(n);
  for(int i=0;i<n;i++)for(int j=i+1;j<n;j++){
   want[i][j]=want[j][i]=(j==i+1||(i==0&&j==5)||(i==2&&j==5));
   rel[i][j].resize(p[i].size()*p[j].size());
   good[i][j].assign(p[i].size(),Bits((p[j].size()+63)/64));free[i][j]=good[i][j];
   good[j][i].assign(p[j].size(),Bits((p[i].size()+63)/64));free[j][i]=good[j][i];
   for(size_t a=0;a<p[i].size();a++)for(size_t b=0;b<p[j].size();b++){
    int r=relation(p[i][a],p[j][b]);rel[i][j][a*p[j].size()+b]=r;
    if(r>=0){free[i][j][a][b/64]|=1ULL<<(b%64);free[j][i][b][a/64]|=1ULL<<(a%64);}
    if(r==want[i][j]){good[i][j][a][b/64]|=1ULL<<(b%64);good[j][i][b][a/64]|=1ULL<<(a%64);}
   }
  }
 }
 int get(int i,int a,int j,int b){if(i>j){swap(i,j);swap(a,b);}return rel[i][j][a*p[j].size()+b];}
 bool ok(int i,int a,int j,int b){return get(i,a,j,b)==want[i][j];}
 void dfs(vector<Bits> options,int remaining){
  nodes++;
  if(!remaining){solutions++;if(samples.size()<100)samples.push_back(chosen);return;}
  if(bad_a==-2&&__builtin_popcount(unsigned(remaining))==1){int i=__builtin_ctz(unsigned(remaining));for(auto w:options[i])solutions+=__builtin_popcountll(w);return;}
  int next=-1,best=2147483647;
  for(int i=0;i<n;i++)if(remaining>>i&1){int count=0;for(auto w:options[i])count+=__builtin_popcountll(w);if(!count)return;if(count<best){best=count;next=i;}}
  for(size_t word=0;word<options[next].size();word++)for(uint64_t w=options[next][word];w;w&=w-1){
   int a=word*64+__builtin_ctzll(w);chosen[next]=a;auto more=options;bool possible=true;
   for(int j=0;j<n;j++)if(j!=next&&(remaining>>j&1)){
    bool any=false;bool bad=(next==bad_a&&j==bad_b)||(next==bad_b&&j==bad_a);
    for(size_t k=0;k<more[j].size();k++){
     uint64_t allowed=bad_a==-2?free[next][j][a][k]:good[next][j][a][k];if(bad)allowed=free[next][j][a][k]&~allowed;
     more[j][k]&=allowed;any|=more[j][k]!=0;
    }if(!any){possible=false;break;}
   }
   if(possible)dfs(move(more),remaining&~(1<<next));
  }
 }
 void run(int a=-1,int b=-1){
  solutions=nodes=0;samples.clear();bad_a=a;bad_b=b;
  vector<Bits> options(n);for(int i=0;i<n;i++){options[i].assign((p[i].size()+63)/64,~0ULL);if(p[i].size()%64)options[i].back()=(1ULL<<(p[i].size()%64))-1;}
  dfs(move(options),(1<<n)-1);
 }
 void print_samples(){cout<<"[";for(size_t i=0;i<samples.size();i++){if(i)cout<<",";cout<<"[";for(int j=0;j<n;j++){if(j)cout<<",";cout<<samples[i][j];}cout<<"]";}cout<<"]";}
};
vector<vector<P>> read_poses(){
 int n,nx,ny,nz;cin>>n>>nx>>ny>>nz;
 if(n!=6)throw runtime_error("expected one frame and five rings");
 vector<vector<P>> p(n);
 for(auto& opts:p){int count;cin>>count;opts.resize(count);for(auto& a:opts){int k;cin>>k;a.v.resize(k);a.mask.assign((nx*ny*nz+63)/64,0);a.lo={100000,100000,100000};a.hi={-100000,-100000,-100000};for(auto&v:a.v){cin>>v.x>>v.y>>v.z;int bit=v.x+nx*(v.y+ny*v.z);a.mask.at(bit/64)|=1ULL<<(bit%64);a.lo={min(v.x,a.lo.x),min(v.y,a.lo.y),min(v.z,a.lo.z)};a.hi={max(v.x,a.hi.x),max(v.y,a.hi.y),max(v.z,a.hi.z)};}}}
 if(!cin)throw runtime_error("incomplete input");
 return p;
}
int main(int argc,char**argv){
 try{
 string mode=argc>1?argv[1]:"screen";auto poses=read_poses();
 if(mode=="pairs"){
  mt19937 rng(710319);int count=100000;int retries=0,linked=0,gauss_count=0,gauss_linked=0,gauss_zero=0;double max_integral_error=0;vector<array<I,8>> checks;
  for(int i=0;i<count;i++){
   // Select random poses, including translated and near-degenerate pairs.
   int u=rng()%poses.size(),v=rng()%poses.size(),ai=rng()%poses[u].size(),bi=rng()%poses[v].size();const P&pa=poses[u][ai];P pb=poses[v][bi];
   // Include negative translations, coplanar and projection-endpoint cases.
   V shift={I(int(rng()%17)-8),I(int(rng()%17)-8),I(int(rng()%17)-8)};
   for(auto& x:pb.v){x.x+=shift.x;x.y+=shift.y;x.z+=shift.z;}
   bool intersect=false;for(auto x:pa.v)for(auto y:pb.v)intersect|=(x.x==y.x&&x.y==y.y&&x.z==y.z);
   if(intersect){i--;retries++;continue;}
   int x=crossing(pa.v,pb.v,i%5==0?1:(i%5==1?1001:101)),y=surface(pa.v,pb.v);
   linked+=x!=0;
   if(i<1000||(x!=0&&linked<=100))checks.push_back({u,ai,v,bi,shift.x,shift.y,shift.z,x});
   if(x!=y){cerr<<"disagreement "<<i<<" "<<x<<" "<<y<<"\n";return 2;}
   // Independent midpoint Gauss quadrature, 16 subdivisions per unit segment.
   if((x!=0&&gauss_linked<100)||(x==0&&gauss_zero<100)){
    gauss_count++;gauss_linked+=x!=0;gauss_zero+=x==0;
    long double integral=0;const int sub=16;
    for(size_t ai=0;ai<pa.v.size();ai++)for(size_t bi=0;bi<pb.v.size();bi++){
     V a0=pa.v[ai],b0=pb.v[bi],da=pa.v[(ai+1)%pa.v.size()]-a0,db=pb.v[(bi+1)%pb.v.size()]-b0;
     V crossv={da.y*db.z-da.z*db.y,da.z*db.x-da.x*db.z,da.x*db.y-da.y*db.x};
     for(int sa=0;sa<sub;sa++)for(int sb=0;sb<sub;sb++){
      long double dx=a0.x-b0.x+(sa+.5L)/sub*da.x-(sb+.5L)/sub*db.x,dy=a0.y-b0.y+(sa+.5L)/sub*da.y-(sb+.5L)/sub*db.y,dz=a0.z-b0.z+(sa+.5L)/sub*da.z-(sb+.5L)/sub*db.z;
      long double r=sqrtl(dx*dx+dy*dy+dz*dz);integral+=(crossv.x*dx+crossv.y*dy+crossv.z*dz)/(r*r*r*sub*sub);
     }
    }
    double err=abs(double(integral/(4*acosl(-1.L)))-x);max_integral_error=max(max_integral_error,err);if(err>.01)throw runtime_error("Gauss sanity mismatch");
   }
  }
  cout<<"{\"exact_pairs\":"<<count<<",\"nonzero_pairs\":"<<linked<<",\"adversarial_projection_pairs\":20000,\"disagreements\":0,\"rejected_intersections\":"<<retries<<",\"projection_retries\":"<<projection_retries<<",\"gauss_pairs\":"<<gauss_count<<",\"gauss_linked_pairs\":"<<gauss_linked<<",\"gauss_max_error\":"<<max_integral_error<<",\"near_degenerate_projection_pairs\":20000,\"near_endpoint_crossings\":"<<near_endpoint_crossings<<",\"verifier_samples\":[";for(size_t i=0;i<checks.size();i++){if(i)cout<<",";cout<<"[";for(int j=0;j<8;j++){if(j)cout<<",";cout<<checks[i][j];}cout<<"]";}cout<<"]}\n";return 0;
 }
 Search s(move(poses));s.run();cout<<"{\"complete\":true,\"solutions\":"<<s.solutions<<",\"nodes\":"<<s.nodes<<",\"samples\":";s.print_samples();
 if(mode=="full"){
  cout<<",\"drop_violations\":[";
  for(int i=0,k=0;i<s.n;i++)for(int j=i+1;j<s.n;j++,k++){s.run(i,j);if(k)cout<<",";cout<<"{\"pair\":["<<i<<","<<j<<"],\"count\":"<<s.solutions<<",\"nodes\":"<<s.nodes<<",\"witness\":";if(s.samples.empty())cout<<"null";else{auto all=s.samples;s.samples={all.front()};s.print_samples();s.samples=move(all);}cout<<"}";}
  cout<<"]";
  mt19937 rng(710319);array<int,6> state{};int successes=0;int pack=0;
  auto score=[&](const array<int,6>&st){int bad=0;for(int i=0;i<s.n;i++)for(int j=i+1;j<s.n;j++){int r=s.get(i,st[i],j,st[j]);bad+=r<0?4:(r!=s.want[i][j]);}return bad;};
  for(int trial=0;trial<10000;trial++){
   vector<int> order={1,2,3,4,5};if(trial%2)shuffle(order.begin(),order.end(),rng);
   vector<int> placed={0};state[0]=0;bool failed=false;
   for(int i:order){vector<int> options;for(size_t a=0;a<s.p[i].size();a++){bool ok=true;for(int j:placed)ok&=s.ok(i,a,j,state[j]);if(ok)options.push_back(a);}if(options.empty()){failed=true;break;}state[i]=options[rng()%options.size()];placed.push_back(i);}
   successes+=!failed;
  }
  cout<<",\"sequential_trials\":10000,\"sequential_successes\":"<<successes;
  successes=0;
  for(int trial=0;trial<1000;trial++){
   for(int i=0;i<s.n;i++)state[i]=rng()%s.p[i].size();
   for(int sweep=0;sweep<50;sweep++){
    vector<int> order={1,2,3,4,5};shuffle(order.begin(),order.end(),rng);bool changed=false;
    for(int i:order){int best=1000;vector<int> choices;for(size_t a=0;a<s.p[i].size();a++){int bad=0;for(int j=0;j<s.n;j++)if(i!=j){int r=s.get(i,a,j,state[j]);bad+=r<0?4:(r!=s.want[i][j]);}if(bad<best){best=bad;choices.clear();}if(bad==best)choices.push_back(a);}int old=state[i];state[i]=choices[rng()%choices.size()];changed|=old!=state[i];}
    if(score(state)==0||!changed)break;
   }
   successes+=score(state)==0;
  }
  cout<<",\"descent_restarts\":1000,\"descent_sweeps\":50,\"descent_successes\":"<<successes;
  for(int trial=0;trial<100000;trial++){for(int i=0;i<s.n;i++)state[i]=rng()%s.p[i].size();bool ok=true;for(int i=0;i<s.n;i++)for(int j=i+1;j<s.n;j++)ok&=s.get(i,state[i],j,state[j])>=0;pack+=ok;}
  cout<<",\"packing_trials\":100000,\"packing_successes\":"<<pack;
  // An exact lower bound: count a disjoint subspace of the full pose product.
  // Only A is restricted to a reproducible random 64-pose subset; all other
  // variables retain every pose. Last-variable popcounts are exact.
  vector<Bits> options(s.n);for(int i=0;i<s.n;i++){options[i].assign((s.p[i].size()+63)/64,~0ULL);if(s.p[i].size()%64)options[i].back()=(1ULL<<(s.p[i].size()%64))-1;}
  vector<int> prefix(s.p[1].size());iota(prefix.begin(),prefix.end(),0);shuffle(prefix.begin(),prefix.end(),rng);
  fill(options[1].begin(),options[1].end(),0);for(int k=0;k<min(64,int(prefix.size()));k++)options[1][prefix[k]/64]|=1ULL<<(prefix[k]%64);
  s.bad_a=-2;s.bad_b=-1;s.solutions=s.nodes=0;s.samples.clear();s.dfs(move(options),(1<<s.n)-1);
  cout<<",\"packing_certified_lower_bound\":"<<s.solutions<<",\"packing_subset_nodes\":"<<s.nodes<<",\"packing_subset_A_poses\":64";
 }
 cout<<"}\n";
 }catch(exception&e){cerr<<e.what()<<"\n";return 1;}
}
