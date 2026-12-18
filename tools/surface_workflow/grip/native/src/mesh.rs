//! Millimetres in world space. Opposite corner k indexes edge (k+1,k+2).
use crate::{Result, ensure, hash};
use serde::Deserialize;
use std::collections::BTreeMap;

pub type V = [f64; 3];
pub type Uv = [f64; 2];
pub fn sub(a:V,b:V)->V {std::array::from_fn(|i|a[i]-b[i])}
pub fn add(a:V,b:V)->V {std::array::from_fn(|i|a[i]+b[i])}
pub fn mul(a:V,s:f64)->V {a.map(|x| x*s)}
pub fn dot(a:V,b:V)->f64 {a[0]*b[0]+a[1]*b[1]+a[2]*b[2]}
pub fn cross(a:V,b:V)->V {
    [a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]]
}
pub fn len(a:V)->f64 {dot(a,a).sqrt()}
pub fn unit(a:V)->V {mul(a,1./len(a))}
fn orient(a:Uv,b:Uv,p:Uv)->f64 {(b[0]-a[0])*(p[1]-a[1])-(b[1]-a[1])*(p[0]-a[0])}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Geometry {pub vertices:Vec<V>, pub triangles:Vec<Face>}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Face {pub face:u32, pub v:[usize;3], pub uv:[Uv;3]}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Other {pub object:String, pub vertices:Vec<V>, pub triangles:Vec<[usize;3]>}

#[derive(Clone,Copy)]
pub struct Facet {pub p:[V;3], pub n:V}
impl Facet {
    pub fn new(vertices:&[V],ids:[usize;3])->Result<Self> {
        ensure(ids.iter().all(|i|*i<vertices.len()),"bad vertex index")?;
        let p=ids.map(|i|vertices[i]);
        ensure(p.iter().flatten().all(|x|x.abs()<=1e9),"world position out of range")?;
        let n=cross(sub(p[1],p[0]),sub(p[2],p[0]));
        ensure(len(n)>1e-10,"zero area world triangle")?;
        Ok(Self{p,n:unit(n)})
    }
    pub fn edge(&self,k:usize)->[V;2] {[self.p[(k+1)%3],self.p[(k+2)%3]]}
    pub fn position(&self,b:V)->V {
        add(mul(self.p[0],b[0]),add(mul(self.p[1],b[1]),mul(self.p[2],b[2])))
    }
    fn hit(&self,o:V,d:V,max:f64)->bool {
        let den=dot(self.n,d);
        if den.abs()<1e-10 {return false}
        let t=dot(sub(self.p[0],o),self.n)/den;
        if t<=1e-6 || t>=max {return false}
        let p=add(o,mul(d,t));
        (0..3).all(|k|{
            let [a,b]=self.edge(k);
            dot(cross(sub(b,a),sub(p,a)),self.n)>=-1e-9
        })
    }
}

pub struct Tri {
    pub surface:Facet, pub next:[Option<usize>;3], pub uv:[Uv;3], pub area:f64,
    pub face:u32, pub grad:[V;3],
}
impl Tri {
    pub fn bary(&self,uv:Uv)->V {
        std::array::from_fn(|k|orient(self.uv[(k+1)%3],self.uv[(k+2)%3],uv)/self.area)
    }
    // A shared diagonal belongs to exactly one triangle for either UV winding.
    fn covers(&self,uv:Uv)->bool {
        self.bary(uv).iter().enumerate().all(|(k,&b)|{
            if b.abs()>1e-10 {return b>0.}
            let mut a=self.uv[(k+1)%3];
            let mut c=self.uv[(k+2)%3];
            if self.area<0. {std::mem::swap(&mut a,&mut c)}
            c[1]>a[1] || (c[1]==a[1] && c[0]<a[0])
        })
    }
}
pub struct Mesh {
    pub tris:Vec<Tri>, pub owners:Vec<u32>,
    pub pitch:[f64;2], pub ownership:String, pub unsampled:Vec<u32>,
}
pub const VOID:u32=u32::MAX;
impl Mesh {
    pub fn new(g:&Geometry,size:[usize;2])->Result<Self> {
        let [w,h]=size;
        ensure((1..=4096).contains(&w) && (1..=4096).contains(&h) && w*h<=4194304,"pixel budget 4 Mi")?;
        ensure((1..=150000).contains(&g.triangles.len()) && g.vertices.len()<=300000,"geometry budget")?;
        let mut tris:Vec<Tri>=Vec::new();
        let mut edges:BTreeMap<(usize,usize),(usize,usize,usize)>=BTreeMap::new();
        let mut pitch=[f64::MAX,0f64];
        let mut owners=vec![VOID;w*h];
        let mut faces=BTreeMap::new();
        let mut work=0u64;
        for (i,f) in g.triangles.iter().enumerate() {
            let s=Facet::new(&g.vertices,f.v)?;
            let uv=f.uv;
            let area=orient(uv[0],uv[1],uv[2]);
            ensure(area.abs()>1e-15 && uv.iter().flatten().all(|v|(0.0..=1.0).contains(v)),
                   "degenerate or outside tile 1001 UV")?;
            let sq_mm=len(cross(sub(s.p[1],s.p[0]),sub(s.p[2],s.p[0])));
            let step=(sq_mm/(area.abs()*(w*h) as f64)).sqrt();
            pitch=[pitch[0].min(step),pitch[1].max(step)];
            let mut t=Tri{surface:s,uv,area,next:[None;3],face:f.face,grad:[[0.;3];3]};
            for k in 0..3 {
                let [a,b]=s.edge(k);
                t.grad[k]=mul(cross(s.n,sub(b,a)),1./sq_mm);
                let u=f.v[(k+1)%3]; let v=f.v[(k+2)%3];
                let pair=(u.min(v),u.max(v));
                if let Some(&(j,l,start))=edges.get(&pair) {
                    let old:&mut Tri=&mut tris[j];
                    ensure(start==v && old.next[l].is_none(),"non-manifold or inconsistent winding")?;
                    t.next[k]=Some(j);
                    old.next[l]=Some(i);
                } else {edges.insert(pair,(i,k,u));}
            }
            let bounds=|k:usize,n:usize|{
                let x=uv.map(|p|p[k]*n as f64);
                x.into_iter().fold(f64::MAX,f64::min).floor() as usize..
                    x.into_iter().fold(0.,f64::max).ceil() as usize
            };
            let (xs,ys)=(bounds(0,w),bounds(1,h));
            work+=(xs.len()*ys.len()) as u64;
            ensure(work<=250_000_000,"excessive UV overlap budget")?;
            let count=faces.entry(f.face).or_insert(0usize);
            for y in ys {
                for x in xs.clone() {
                    if !t.covers(center(x,y,size)) {continue}
                    let o=&mut owners[y*w+x];
                    ensure(*o==VOID,"UV overlap at sample center")?;
                    *o=i as u32;
                    *count+=1;
                }
            }
            tris.push(t);
        }
        let unsampled=faces.iter().filter_map(|(i,c)|(*c==0).then_some(*i)).collect();
        let ownership=hash(&owners.iter().flat_map(|n|n.to_le_bytes()).collect::<Vec<_>>());
        Ok(Self{tris,owners,pitch,ownership,unsampled})
    }
}
pub fn center(x:usize,y:usize,size:[usize;2])->Uv {
    [(x as f64+0.5)/size[0] as f64,(y as f64+0.5)/size[1] as f64]
}

// Shared binary AABB partition for local edge queries and finite two-sided rays.
#[derive(Clone)]
struct Node {lo:V, hi:V, left:usize, right:usize, start:usize, end:usize}
pub struct Tree<T> {nodes:Vec<Node>, pub entries:Vec<T>}
pub trait Points {fn points(&self)->&[V];}
impl Points for Facet {fn points(&self)->&[V] {&self.p}}
pub struct Segment(pub [V;2],pub f64);
impl Points for Segment {fn points(&self)->&[V] {&self.0}}
impl<T:Points> Tree<T> {
    pub fn new(entries:Vec<T>)->Self {
        let mut obj=Self{entries,nodes:vec![]};
        if !obj.entries.is_empty() {obj.build(0,obj.entries.len());}
        obj
    }
    fn build(&mut self,start:usize,end:usize)->usize {
        let (mut lo,mut hi)=([f64::MAX;3],[f64::MIN;3]);
        for elem in &self.entries[start..end] {
            for p in elem.points() {
                for i in 0..3 {lo[i]=lo[i].min(p[i]); hi[i]=hi[i].max(p[i]);}
            }
        }
        let root=self.nodes.len();
        self.nodes.push(Node{lo,hi,left:0,right:0,start,end});
        if end-start>8 {
            let axis=(0..3).max_by(|&i,&j|(hi[i]-lo[i]).total_cmp(&(hi[j]-lo[j]))).unwrap();
            let mid=(start+end)/2;
            let key=|v:&T| v.points().iter().map(|p|p[axis]).sum::<f64>();
            self.entries[start..end].select_nth_unstable_by(mid-start,|a,b|key(a).total_cmp(&key(b)));
            self.nodes[root].left=self.build(start,mid);
            self.nodes[root].right=self.build(mid,end);
        }
        root
    }
}
impl Tree<Facet> {
    pub fn ray(&self,o:V,d:V,max:f64)->bool {
        !self.nodes.is_empty() && self.any(0,o,d,max)
    }
    fn any(&self,i:usize,o:V,d:V,max:f64)->bool {
        let n=&self.nodes[i];
        let (mut low,mut high)=(0f64,max);
        for k in 0..3 {
            if d[k].abs()<1e-14 {
                if o[k]<n.lo[k]-1e-8 || o[k]>n.hi[k]+1e-8 {return false}
            } else {
                let a=(n.lo[k]-1e-8-o[k])/d[k]; let b=(n.hi[k]+1e-8-o[k])/d[k];
                low=low.max(a.min(b)); high=high.min(a.max(b));
                if low>high {return false}
            }
        }
        if n.left==0 {self.entries[n.start..n.end].iter().any(|f|f.hit(o,d,max))}
        else {self.any(n.left,o,d,max) || self.any(n.right,o,d,max)}
    }
}
impl Tree<Segment> {
    // Strength at the ridge fades linearly with metric distance.
    pub fn influence(&self,p:V,r:f64)->f64 {
        if r==0. || self.nodes.is_empty() {0.} else {self.near(0,p,r)}
    }
    fn near(&self,i:usize,p:V,r:f64)->f64 {
        let n=&self.nodes[i];
        if (0..3).any(|j|p[j]<n.lo[j]-r || p[j]>n.hi[j]+r) {return 0.}
        if n.left!=0 {return self.near(n.left,p,r).max(self.near(n.right,p,r))}
        self.entries[n.start..n.end].iter().map(|Segment([a,b],power)|{
            let ab=sub(*b,*a); let ap=sub(p,*a);
            let t=(dot(ap,ab)/dot(ab,ab)).clamp(0.,1.);
            power*(1.-len(sub(ap,mul(ab,t)))/r).max(0.)
        }).fold(0.,f64::max)
    }
}

// Keep disconnected sheets independent even when they nearly touch in world space.
pub struct Contours {island:Vec<usize>, trees:Vec<Tree<Segment>>}
impl Contours {
    pub fn new(m:&Mesh,inside:impl Fn(usize)->bool,edge:impl Fn(usize,usize,Option<usize>)->f64)->Self {
        let mut island=vec![usize::MAX;m.tris.len()];
        let mut trees=vec![];
        for i in 0..m.tris.len() {
            if !inside(i) || island[i]!=usize::MAX {continue}
            island[i]=trees.len();
            let mut pending=vec![i]; let mut segments=vec![];
            while let Some(j)=pending.pop() {
                let t=&m.tris[j];
                for (k,&other) in t.next.iter().enumerate() {
                    let power=edge(j,k,other);
                    if power>0. {segments.push(Segment(t.surface.edge(k),power))}
                    if let Some(a)=other.filter(|&a|inside(a) && island[a]==usize::MAX) {
                        island[a]=trees.len(); pending.push(a);
                    }
                }
            }
            trees.push(Tree::new(segments));
        }
        Self{island,trees}
    }
    pub fn influence(&self,i:usize,p:V,r:f64)->f64 {
        self.trees.get(self.island[i]).map_or(0.,|t|t.influence(p,r))
    }
}
