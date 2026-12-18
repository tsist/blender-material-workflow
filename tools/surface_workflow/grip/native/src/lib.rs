//! surface.grip.v1. No global state, no mutation of the definition or previous snapshots.
use serde::Deserialize;
use serde_json::{json,Value};
use sha2::{Digest,Sha256};
use std::collections::{BTreeMap,BTreeSet};

mod mesh;
mod signals;
mod maps;
use mesh::*;
use signals::*;
use maps::*;

type Result<T>=std::result::Result<T,String>;
fn ensure(ok:bool,err:&str)->Result<()> {if ok {Ok(())} else {Err(err.to_string())}}
fn hash(b:&[u8])->String {format!("{:x}",Sha256::digest(b))}
fn digest(v:&Value)->String {hash(&serde_json::to_vec(v).expect("json value"))}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Field {name:String, domain:String, values:Vec<V>}
type Fields=BTreeMap<String,Field>;
fn value(f:&Fields,k:&str,i:usize)->f64 {f.get(k).map_or(0.,|a|a.values[i][0])}
fn flag(f:&Fields,k:&str,i:usize)->bool {value(f,k,i)==1.}
fn field(f:&Fields,k:&str,i:usize,b:V)->f64 {
    // Difference form preserves constants exactly, including the 127.5/255 rounding tie.
    f.get(k).map_or(0.,|a|{
        let v=a.values[i];
        (v[0]+b[1]*(v[1]-v[0])+b[2]*(v[2]-v[0])).clamp(0.,1.)
    })
}
fn one()->f64 {1.}
fn three()->f64 {3.}
fn yes()->bool {true}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Parameters {
    #[serde(default="one")] strength:f64, #[serde(default="three")] falloff:f64,
    #[serde(default="yes")] enabled:bool,
}
impl Default for Parameters {fn default()->Self {Self{strength:1.,falloff:3.,enabled:true}}}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Target {
    object:String,mesh:String,slot:usize,scene:String,uv:String,mm_per_unit:f64,
    slot_link:String, #[serde(rename="material")] _material:Option<String>, #[serde(rename="frame")] _frame:i32,
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Anchor {
    id:String,object:String,slot:usize,attribute:String,order:i32,
    #[serde(default)] depends_on:Vec<String>,
}
fn mode()->String {"independent".into()}
fn site()->String {"grip.mask".into()}
fn preset()->String {"mask.grip@1".into()}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Request {
    schema:String, target:Target, size:[usize;2], geometry:Geometry,
    #[serde(default)] fields:Fields, #[serde(default)] bindings:BTreeMap<String,String>,
    coverage_png:Option<Texture>, anchor:Option<String>, #[serde(default)] anchors:Vec<Anchor>,
    #[serde(default)] parameters:Parameters, #[serde(default)] effects:Effects,
    primary:Option<Other>, #[serde(default)] secondary:Vec<Other>, gravity_world:Option<V>,
    #[serde(default="preset")] preset:String, #[serde(default="site")] site:String,
    #[serde(default="mode")] mode:String, instance:Option<String>,
    prior:Option<Value>, rebind:Option<Value>,
    #[serde(default)] probes:Vec<[usize;2]>, #[serde(default)] exports:BTreeMap<String,String>,
}
fn issue(k:&str,msg:&str)->Value {json!({"at":k,"reason":msg})}
fn blocked(issues:Vec<Value>,prior:&Option<Value>)->Value {
    json!({"state":"blocked","can_run":false,"writes":0,"issues":issues,"retain":prior})
}

impl Request {
    fn preflight(&self)->Result<Vec<Value>> {
        let t=&self.target; let p=&self.parameters;
        ensure(self.schema=="surface.grip.v1" && self.preset==preset() &&
               matches!(self.mode.as_str(),"independent"|"linked") && !self.site.trim().is_empty()
               && !self.instance.as_ref().is_some_and(|id|id.trim().is_empty()),"unknown schema/preset/mode/identity")?;
        ensure([&t.object,&t.mesh,&t.uv,&t.scene].iter().all(|v|!v.trim().is_empty())
               && matches!(t.slot_link.as_str(),"DATA"|"OBJECT") && t.mm_per_unit>0.
               && (0.0..=1.0).contains(&p.strength) && (0.0..=20.0).contains(&p.falloff),
               "invalid binding/scale/strength/falloff")?;
        ensure(self.probes.len()<=2048 && self.probes.iter().all(|[x,y]|*x<self.size[0] && *y<self.size[1]),
               "probe outside tile or excessive probes")?;
        ensure(self.coverage_png.is_none() || !self.bindings.contains_key("coverage"),"ambiguous coverage")?;
        let f=&self.fields;
        let mut issues=vec![];
        let mut required=vec!["contact","guard"];
        if self.coverage_png.is_none() {required.push("coverage")}
        if self.effects.seam.is_some() {required.push("seam")}
        if self.effects.drain.is_some() {required.push("source")}
        if let Some(c)=&self.effects.chip {
            required.extend(["impact","exposure"]); if c.rust {required.push("wet")}
        }
        for key in self.bindings.keys() {
            ensure(matches!(key.as_str(),"contact"|"guard"|"coverage"|"add"|"erase"|"source"|"seam"|
                            "impact"|"exposure"|"wet"),"unrecognized field role")?;
            if !required.contains(&key.as_str()) {required.push(key)}
        }
        for k in required {
            if !f.contains_key(k) {
                issues.push(issue(k,if k=="guard" {"ANCHOR_MISSING"} else {"INPUT_MISSING"}));
            }
        }
        for (k,a) in f {
            let continuous=matches!(k.as_str(),"add"|"erase"|"coverage");
            let binary=!continuous && !matches!(k.as_str(),"wet"|"exposure");
            ensure(self.bindings.get(k)==Some(&a.name) && !a.name.trim().is_empty() &&
                   (a.domain=="FACE" || continuous && matches!(a.domain.as_str(),"POINT"|"CORNER"))
                   && a.values.len()==self.geometry.triangles.len(),"field name, domain or triangle count mismatch")?;
            let mut seen=BTreeMap::new();
            for (index,s) in a.values.iter().enumerate() {
                ensure(s.iter().all(|x|(0.0..=1.0).contains(x) && (!binary || *x==0. || *x==1.)),
                       "expected [0,1] data and exact binary exclusions")?;
                if a.domain=="FACE" {
                    ensure(s[0]==s[1] && s[1]==s[2] &&
                           seen.insert(self.geometry.triangles[index].face,s[0]).is_none_or(|old|old==s[0]),
                           "nonconstant face field")?;
                }
            }
            if matches!(k.as_str(),"contact"|"seam"|"source") && !a.values.iter().any(|v|v[0]==1.) {
                issues.push(issue(k,"EMPTY_DOMAIN"))
            }
        }
        let mut by_id=BTreeMap::new();
        for a in &self.anchors {
            ensure(!a.id.trim().is_empty() && a.id!=self.site && by_id.insert(&a.id,a).is_none(),
                "duplicate anchor or self feedback")?;
            ensure(a.object==t.object && a.slot==t.slot && a.order<0,"anchor must be upstream on this target")?;
        }
        for a in &self.anchors {
            for dep in &a.depends_on {
                ensure(by_id.get(dep).is_some_and(|b|b.order<a.order),"anchor missing, out of order or cyclic")?;
            }
        }
        if let Some(guard)=f.get("guard") {
            if !self.anchor.as_ref().and_then(|id|by_id.get(id)).is_some_and(|a|a.attribute==guard.name) {
                issues.push(issue("guard","ANCHOR_MISSING"))
            }
        }
        self.effects.validate(&t.object,self.primary.as_ref(),&self.secondary,self.gravity_world.unwrap_or_default())?;
        Ok(issues)
    }
}

#[derive(Default)]
struct Stats {
    probes: Vec<Value>,
    misses: usize,
    protected_violations: usize,
    hidden_strokes: usize,
}

fn weight(contact:bool,guard:bool,seed:f64,add:f64,erase:f64,strength:f64)->f64 {
    if !contact || guard {0.} else {(strength*seed.max(add)*(1.-erase)).clamp(0.,1.)}
}

/// Malformed/unsafe requests return Err. Only state=ready is eligible for staging.
/// Blocked results may carry diagnostic statistics, never a written map.
pub fn execute(input:&Value)->std::result::Result<Value,String> {
    let r:Request=serde_json::from_value(input.clone()).map_err(|e|format!("surface.grip.v1: {e}"))?;
    let mut issues=r.preflight()?;
    if !issues.is_empty() {return Ok(blocked(issues,&r.prior))}
    let m=Mesh::new(&r.geometry,r.size)?;
    if !m.unsampled.is_empty() {
        let mut result=blocked(vec![issue("uv","FACE_WITHOUT_TEXEL")],&r.prior);
        result["faces"]=json!(m.unsampled);
        return Ok(result)
    }
    let p=&r.parameters;
    let f=&r.fields;
    let e=&r.effects;
    let t=&r.target;
    let g=r.gravity_world.unwrap_or_default();
    let source=r.coverage_png.as_ref().map(|a|a.read(r.size)).transpose()?;
    let definition:Value=serde_json::from_str(include_str!("../grip.json")).map_err(|e|e.to_string())?;
    let identity=json!([t.scene,t.object,t.slot,r.site]);
    let instance=r.instance.clone().unwrap_or_else(||digest(&identity));
    let geometry_sha=digest(&input["geometry"]);
    let mapping=digest(&json!([identity,t.mesh,t.uv,t.mm_per_unit,r.size,geometry_sha]));
    let mut intent=input.clone();
    for key in ["probes","exports"] {intent.as_object_mut().unwrap().remove(key);}
    intent["mode"]=json!(r.mode);
    intent["preset"]=json!(r.preset);
    intent["site"]=json!(r.site);
    intent["instance"]=json!(instance);
    if let Some(tex)=&r.coverage_png {intent["coverage_png"]=json!({"sha256":tex.sha256})}
    let sig=Signals::new(&m,f,e,r.primary.as_ref(),&r.secondary)?;
    let mut names=vec!["domain","contact","guard","allowed","coverage","inner","baseline","add","erase","weight"];
    if e.projection.is_some() {names.push("hit")}
    if let Some(s)=&e.seam {
        names.extend(["seam_zone","concavity"]);
        if s.ao.is_some() {names.extend(["ao_valid","ao","self_occlusion","neighbour_occlusion","seam"])}
        else {issues.push(issue("seam.v1.ao","INPUT_MISSING"))}
    }
    if e.drain.is_some() {names.extend(["source","propagation","drain","flow_x","flow_y","flow_z"])}
    if e.chip.is_some() {names.extend(["bare","lift","rust"])}
    let mut maps=Maps::new(r.size,&names);
    let points:BTreeSet<_>=r.probes.iter().map(|[x,y]|y*r.size[0]+x).collect();
    let [w,h]=r.size;
    // Bound scheduling overhead on previews. Keep the host responsive on large inputs.
    let workers = std::thread::available_parallelism().map_or(1, |n| n.get())
        .min(8).min((w*h).div_ceil(131_072));
    let render = |mut maps: Strip<'_>| -> Result<Stats> {
        let mut stats = Stats::default();
        for idx in maps.range.clone() {
            let owner = m.owners[idx];
            let (x,y)=(idx%w,idx/w);
            let sample=points.contains(&idx);
            if owner==VOID {
                if sample {stats.probes.push(json!({"xy":[x,y],"domain":false}))}
                continue
            }
            let i=owner as usize;
            let tri=&m.tris[i];
            let uv=center(x,y,r.size);
            let b=tri.bary(uv);
            let pos=tri.surface.position(b);
            let n=tri.surface.n;
            let c=flag(f,"contact",i);
            let guard=flag(f,"guard",i);
            let allowed=c && !guard;
            let coverage=source.as_ref().map_or_else(||field(f,"coverage",i,b),|s|s[idx] as f64/255.);
            let u=field(f,"add",i,b); let er=field(f,"erase",i,b);
            let inner=if c {1.-sig.boundary.influence(i,pos,p.falloff)} else {0.};
            let baseline=inner*coverage;
            let out=weight(c,guard,baseline,u,er,if p.enabled {p.strength} else {0.});
            if !allowed && out!=0. {stats.protected_violations+=1}
            if !allowed && (u>0. || er>0.) {stats.hidden_strokes+=1}
            if sample {maps.sample=Some(json!({}))}
            for (key,v) in [("domain",1.),("contact",bit(c)),("guard",bit(guard)),("allowed",bit(allowed)),
                 ("coverage",coverage),("inner",inner),("baseline",baseline),("add",u),("erase",er),("weight",out)] {
                maps.set(key,idx,v);
            }
            if let Some(pr)=&e.projection {
                let hit=sig.primary_hit(pos,n,pr.cage_mm);
                if !hit {stats.misses+=1}
                maps.set("hit",idx,bit(hit));
            }
            if let Some(seam)=&e.seam {
                let zone=flag(f,"seam",i);
                let curvature=sig.crease.as_ref().unwrap().influence(i,pos,seam.width_mm);
                maps.set("seam_zone",idx,bit(zone));
                maps.set("concavity",idx,curvature);
                if let Some(ao)=&seam.ao {
                    let [occ,own,other]=if zone {sig.ao(pos,tri,ao.radius_mm)} else {[0.;3]};
                    maps.set("ao_valid",idx,bit(zone));
                    maps.set("ao",idx,if zone {1.-occ} else {0.});
                    maps.set("self_occlusion",idx,own); maps.set("neighbour_occlusion",idx,other);
                    maps.set("seam",idx,if guard {0.} else {curvature*occ});
                }
            }
            if let Some(d)=&e.drain {
                let [prop,streak,dx,dy,dz]=flow(&m,f,d,g,i,pos)?;
                maps.set("source",idx,bit(flag(f,"source",i)));
                maps.set("propagation",idx,prop); maps.set("drain",idx,streak);
                for (key,x) in [("flow_x",dx),("flow_y",dy),("flow_z",dz)] {
                    maps.set(key,idx,if prop>0. {0.5+0.5*x} else {0.});
                }
            }
            if let Some(ch)=&e.chip {
                let exposed=if flag(f,"impact",i) && !guard {value(f,"exposure",i)} else {0.};
                let lift=sig.chip.as_ref().unwrap().influence(i,pos,ch.width_mm);
                maps.set("bare",idx,if ch.bare {exposed} else {0.});
                maps.set("lift",idx,if ch.lift {lift} else {0.});
                maps.set("rust",idx,if ch.rust {exposed*value(f,"wet",i)} else {0.});
            }
            if let Some(values)=maps.sample.take() {
                stats.probes.push(json!({"xy":[x,y],"domain":true,"face":tri.face,"triangle":i,"uv":uv,"bary":b,
                    "world_mm":pos,"normal":n,"values":values}));
            }
        }
        Ok(stats)
    };
    let mut strips = maps.strips(workers);
    let mut stats = Stats::default();
    if strips.len() == 1 {
        stats = render(strips.pop().unwrap())?;
    } else {
        std::thread::scope(|scope| -> Result<()> {
            let mut jobs = Vec::with_capacity(strips.len());
            for strip in strips {
                let run = &render;
                jobs.push(std::thread::Builder::new().spawn_scoped(scope, move || run(strip))
                    .map_err(|e| format!("cannot start grip worker: {e}"))?);
            }
            // Merge in pixel order so reports and first-error selection remain deterministic.
            for job in jobs {
                let part = job.join().map_err(|_| "grip worker failed")??;
                stats.probes.extend(part.probes);
                stats.misses += part.misses;
                stats.hidden_strokes += part.hidden_strokes;
                stats.protected_violations += part.protected_violations;
            }
            Ok(())
        })?;
    }
    let Stats { probes, misses, protected_violations, hidden_strokes } = stats;
    if misses>0 {issues.push(issue("projection","PRIMARY_MISS"))}
    let mut summary=maps.report();
    let mut local=json!({"instance":instance,"mapping":mapping,"site":r.site,"strokes":{}});
    for k in ["add","erase"] {
        if let Some(a)=f.get(k) {
            local["strokes"][k]=json!({"attribute":a.name,"field_sha256":digest(&input["fields"][k]),
                "raw_sha256":summary[k]["raw_sha256"]});
        }
    }
    let mut pending=vec![];
    if let Some(prior)=&r.prior {
        ensure(prior["instance"]==instance && prior["site"]==r.site &&
               prior["mapping"].as_str().is_some_and(|v|v.len()==64),"wrong prior site, instance or mapping")?;
        let old=prior["strokes"].as_object().ok_or("expected local stroke record")?;
        for (k,v) in old {
            ensure(matches!(k.as_str(),"add"|"erase") && v["raw_sha256"].is_string(),"invalid previous stroke")?;
            let now=&local["strokes"][k];
            if now.is_null() || (prior["mapping"]!=mapping && !r.rebind.as_ref().is_some_and(|check|{
                check["from"]==prior["mapping"] && check["to"]==mapping &&
                check["checked"][k]==json!([v["raw_sha256"],now["raw_sha256"]])
            })) {pending.push(k.clone())}
        }
        if !pending.is_empty() {issues.push(issue("local","UNBOUND_STROKE"))}
    } else {ensure(r.rebind.is_none(),"cannot rebind without a prior snapshot")?}
    let ready=issues.is_empty();
    if ready {maps.export(&r.exports,&mut summary)?}
    let mut result=json!({
        "schema":"surface.grip.result.v1","engine":env!("CARGO_PKG_VERSION"),
        "state":if ready {"ready"} else {"blocked"},"can_run":ready,"issues":issues,
        "writes":if ready {r.exports.len()} else {0},"pending":pending,
        "preset":definition,"preset_sha256":digest(&definition),"intent_sha256":digest(&intent),
        "local":local,"mode":r.mode,"parameters":{"strength":p.strength,"falloff":p.falloff,"enabled":p.enabled},
        "target":input["target"],"size":r.size,"maps":summary,"probes":probes,
        "source":{"bindings":r.bindings,"anchor":r.anchor,"field_sha256":digest(&input["fields"]),
                  "geometry_sha256":geometry_sha,"coverage_sha256":r.coverage_png.as_ref().map(|v|&v.sha256),
                  "primary_sha256":digest(&input["primary"]),"secondary_sha256":digest(&input["secondary"]),
                  "gravity_world":g,"effects":input["effects"]},
        "geometry":{"triangles":m.tris.len(),"ownership_sha256":m.ownership,"mm_per_texel_area_sqrt":m.pitch,
                    "primary_misses":misses,"hidden_stroke_texels":hidden_strokes,
                    "protected_violations":protected_violations}
    });
    if !ready {result["retain"]=json!(r.prior)}
    Ok(result)
}
fn bit(v:bool)->f64 {if v {1.} else {0.}}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn disjoint_strips_keep_absolute_pixel_order() {
        for count in [1, 2, 4, 7, 8] {
            let mut maps = Maps::new([17, 11], &["a", "b"]);
            std::thread::scope(|scope| {
                for mut strip in maps.strips(count) {
                    scope.spawn(move || {
                        for index in strip.range.clone() {
                            strip.set("a", index, index as f64 / 255.);
                            strip.set("b", index, (255 - index) as f64 / 255.);
                        }
                    });
                }
            });
            assert_eq!(maps.pixels["a"], (0..187).collect::<Vec<u8>>());
            assert_eq!(maps.pixels["b"], (69..=255).rev().collect::<Vec<u8>>());
        }
    }
    #[test] fn formula() {
        for (s,w) in [(0.,0.),(0.5,0.5),(1.,1.)] {
            assert_eq!(weight(true,false,1.,0.,0.,s),w);
            assert_eq!(weight(true,true,1.,1.,0.,s),0.);
            assert_eq!(weight(false,false,0.,1.,0.,s),0.);
        }
        assert_eq!(weight(true,false,0.5,0.,0.,0.5),0.25);
        assert_eq!(weight(true,false,0.25,1.,0.5,0.5),0.25);
        assert_eq!(quantize(0.5),128);
    }
    #[test] fn half_code_constant() {
        let mut fields=Fields::new();
        fields.insert("add".into(), Field{name:"ink".into(),domain:"FACE".into(),values:vec![[1.;3]]});
        let b=[0.15,0.4,0.44999999999999984];
        assert_eq!(quantize(field(&fields,"add",0,b)*0.5),128);
    }
    #[test] fn crossing_diagonal_and_metric() {
        let g:Geometry=serde_json::from_value(json!({"vertices":[[0,0,0],[10,0,0],[10,10,0],[0,10,0]],
            "triangles":[{"v":[0,1,2],"face":0,"uv":[[0,0],[1,0],[1,1]]},
                         {"v":[0,2,3],"face":0,"uv":[[0,0],[1,1],[0,1]]}]})).unwrap();
        let m=Mesh::new(&g,[10,10]).unwrap();
        assert!(!m.owners.contains(&VOID));
        let c=Contours::new(&m,|_|true,|_,_,j|bit(j.is_none()));
        assert_eq!(c.influence(0,[1.,5.,0.],2.),0.5);
        assert_eq!(c.influence(1,[5.,5.,0.],2.),0.);
    }
    #[test] fn finite_hit() {
        let t=Facet::new(&[[0.,0.,0.],[1.,0.,0.],[0.,1.,0.]],[0,1,2]).unwrap();
        let b=Tree::new(vec![t]);
        assert!(!b.ray([0.1,0.1,1.],[0.,0.,-1.],0.5));
        assert!(b.ray([0.1,0.1,1.],[0.,0.,-1.],2.));
        assert!(!b.ray([0.9,0.9,1.],[0.,0.,-1.],2.));
    }
}
