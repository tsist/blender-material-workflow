use crate::mesh::*;
use crate::{Result, ensure, Fields, flag, value};
use serde::Deserialize;
use std::collections::BTreeSet;

#[derive(Default,Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Effects {
    pub projection:Option<Projection>, pub seam:Option<Seam>,
    pub drain:Option<Drain>, pub chip:Option<Chip>,
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Projection {pub object:String,pub cage_mm:f64}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Seam {pub width_mm:f64,pub ao:Option<Ao>}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Ao {pub neighbours:Vec<String>,pub radius_mm:f64}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Drain {
    pub length_mm:f64,pub amount:f64,pub peak:f64,pub threshold:f64,pub jitter:f64,
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Chip {pub width_mm:f64,pub bare:bool,pub lift:bool,pub rust:bool}

fn facets(o:&Other)->Result<Vec<Facet>> {
    ensure(!o.object.is_empty() && (1..=150000).contains(&o.triangles.len())
           && o.vertices.len()<=300000,"invalid projection mesh")?;
    o.triangles.iter().map(|&t|Facet::new(&o.vertices,t)).collect()
}

impl Effects {
    pub fn validate(&self,target:&str,primary:Option<&Other>,secondary:&[Other],g:V)->Result<()> {
        let distance=|x:f64|x>1e-4 && x<=1e6;
        if let Some(p)=&self.projection {
            ensure(distance(p.cage_mm) && p.object!=target
                   && primary.is_some_and(|m|m.object==p.object),"wrong or missing primary group/cage")?;
        } else {ensure(primary.is_none(),"unexpected primary reference")?;}
        if let Some(s)=&self.seam {ensure(distance(s.width_mm),"invalid seam radius")?}
        if let Some(ao)=self.seam.as_ref().and_then(|s|s.ao.as_ref()) {
            let expected:BTreeSet<_>=ao.neighbours.iter().map(String::as_str).collect();
            let actual:BTreeSet<_>=secondary.iter().map(|n|n.object.as_str()).collect();
            ensure(distance(ao.radius_mm) && expected.len()==ao.neighbours.len()
                   && actual.len()==secondary.len() && actual==expected && !actual.contains(target)
                   && secondary.len()<=32 && secondary.iter().map(|o|o.triangles.len()).sum::<usize>()<=300000
                   && !primary.is_some_and(|o|actual.contains(o.object.as_str())),
                   "missing or wrong AO group/radius")?;
        } else if self.seam.is_none() {ensure(secondary.is_empty(),"unexpected AO neighbours")?;}
        if let Some(d)=&self.drain {
            ensure(distance(d.length_mm) && len(g)>1e-8 && len(g)<1e6
                   && (0.0..=1.0).contains(&d.amount) && (0.0..=1.0).contains(&d.peak)
                   && (0.0..=0.35).contains(&d.jitter) && (0.0..1.0).contains(&d.threshold),
                   "invalid gravity or drain controls")?;
        }
        if let Some(c)=&self.chip {ensure(distance(c.width_mm),"invalid lift radius")?}
        Ok(())
    }
}

pub struct Signals {
    pub boundary:Contours,pub crease:Option<Contours>,pub chip:Option<Contours>,
    pub primary:Option<Tree<Facet>>,secondary:Option<Tree<Facet>>,own:Option<Tree<Facet>>,
}
impl Signals {
    pub fn new(m:&Mesh,f:&Fields,e:&Effects,primary:Option<&Other>,secondary:&[Other])->Result<Self> {
        let contact=|i|flag(f,"contact",i);
        let boundary=Contours::new(m,contact,|_,_,j|if j.is_some_and(contact) {0.} else {1.});
        let crease=e.seam.as_ref().map(|_|Contours::new(m,|i|flag(f,"seam",i),|i,k,j|{
            let Some(j)=j else {return 0.};
            let a=m.tris[i].surface; let b=m.tris[j].surface;
            let [u,v]=a.edge(k);
            // For outward winding a neighbour inside the positive half-space is concave.
            let signed=dot(unit(sub(v,u)),cross(a.n,b.n));
            if signed < -1e-6 {(-signed).atan2(dot(a.n,b.n)).min(std::f64::consts::FRAC_PI_2)
                              /std::f64::consts::FRAC_PI_2} else {0.}
        }));
        let chip=e.chip.as_ref().map(|_|{
            let intact=|i|flag(f,"impact",i) && !flag(f,"guard",i) && value(f,"exposure",i)<=1e-6;
            Contours::new(m,intact,|_,_,j|{
                if j.is_some_and(|a|flag(f,"impact",a) && !flag(f,"guard",a)
                                    && value(f,"exposure",a)>=1.-1e-6) {1.} else {0.}
            })
        });
        let primary=primary.map(facets).transpose()?.map(Tree::new);
        let use_ao=e.seam.as_ref().is_some_and(|s|s.ao.is_some());
        let own=use_ao.then(||Tree::new(m.tris.iter().map(|t|t.surface).collect()));
        let mut extra=vec![];
        if use_ao {for o in secondary {extra.extend(facets(o)?)}}
        Ok(Self{boundary,crease,chip,primary,secondary:use_ao.then(||Tree::new(extra)),own})
    }

    pub fn primary_hit(&self,p:V,n:V,cage:f64)->bool {
        self.primary.as_ref().is_some_and(|tree|tree.ray(add(p,mul(n,cage)),mul(n,-1.),2.*cage))
    }

    // Fixed cosine disk quadrature, all rays are evaluated from the sampled world position.
    // Self and neighbour hits are counted separately; the union drives dust.
    pub fn ao(&self,p:V,t:&Tri,radius:f64)->[f64;3] {
        let n=t.surface.n;
        let axis=if n[2].abs()<0.95 {[0.,0.,1.]} else {[0.,1.,0.]};
        let u=unit(cross(axis,n)); let v=cross(n,u);
        let o=add(p,mul(n,(radius*1e-5).min(1e-3)));
        let mut counts=[0usize;3];
        const N:usize=24;
        for j in 0..N {
            let r=((j as f64+0.5)/N as f64).sqrt();
            let (s,c)=(j as f64*2.399963229728653).sin_cos();
            let d=add(add(mul(u,r*c),mul(v,r*s)),mul(n,(1.-r*r).sqrt()));
            let a=self.own.as_ref().unwrap().ray(o,d,radius);
            let b=self.secondary.as_ref().unwrap().ray(o,d,radius);
            counts[0]+=(a || b) as usize;
            counts[1]+=a as usize; counts[2]+=b as usize;
        }
        counts.map(|x|x as f64/N as f64)
    }
}

// Trace the characteristic uphill. Each edge crossing is by mesh identity, never UV proximity.
// A discontinuity of the downhill field at a ridge cannot transport across that ridge.
pub fn flow(m:&Mesh,f:&Fields,d:&Drain,g:V,mut i:usize,mut p:V)->Result<[f64;5]> {
    let up=mul(unit(g),-1.);
    let mut distance=0.;
    let mut initial=[0.;3];
    let mut last=None;
    // Integrate perturbations on fixed gravity-height bands, independent of tessellation.
    // Holding a launch-point phase all the way to each edge creates cracks in wide triangles.
    let band=(d.length_mm/256.).max(2.);
    for step_id in 0..1024 {
        let t=&m.tris[i];
        if flag(f,"guard",i) {return Ok([0.;5])}
        let tangent=sub(up,mul(t.surface.n,dot(up,t.surface.n)));
        let slope=len(tangent);
        if slope<1e-6 {return Ok([0.;5])}
        let height=dot(p,up);
        let level=((height+1e-6)/band).floor();
        let phase=if d.jitter>0. {((level+0.5)*band*0.075).sin()} else {0.};
        let along=unit(add(tangent,mul(cross(t.surface.n,tangent),phase*d.jitter)));
        if step_id==0 {initial=mul(along,-1.);}
        if flag(f,"source",i) {
            let propagation=(1.-distance/d.length_mm).clamp(0.,1.);
            let streak=(propagation*d.amount).min(d.peak);
            let visible=if streak>=d.threshold {streak} else {0.};
            return Ok([propagation,visible,initial[0],initial[1],initial[2]])
        }
        let mut best=f64::MAX; let mut next=None;
        for k in 0..3 {
            let deriv=dot(t.grad[k],along);
            if deriv>=-1e-12 {continue}
            let step=-dot(t.grad[k],sub(p,t.surface.edge(k)[0]))/deriv;
            if step < -1e-7 || step>=best {continue}
            best=step.max(0.); next=t.next[k];
        }
        if d.jitter>0. {
            let advance=((level+1.)*band-height)/dot(up,along);
            if advance<best-1e-8 {
                distance+=advance;
                if distance>d.length_mm {return Ok([0.;5])}
                p=add(p,mul(along,advance));
                last=None;
                continue
            }
        }
        let Some(j)=next else {return Ok([0.;5])};
        if last==Some(j) || best+distance>d.length_mm {return Ok([0.;5])}
        p=add(p,mul(along,best)); distance+=best;
        last=Some(i); i=j;
    }
    Err("drain traversal limit or degenerate edge cycle".into())
}
