//! Procedural declarations extend the existing typed layer compiler. They are
//! never accepted by layers.prepare or a v2 compose/retouch request.
use crate::Result;
use serde::Deserialize;
use serde_json::{Value,json};
use sha2::{Digest,Sha256};
use std::collections::{BTreeMap,BTreeSet};

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Field { id:String, period_mm:f64, seed:u32, detail:f64, roughness:f64, contrast:f64 }
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Noise {kind:String, field:String, low:Value, high:Value}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Correction {id:String, anchor:String, amount:f64}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Mask {
    layer:String, up:[f64;3], start:f64, end:f64,
    field:Option<String>, #[serde(default)] variation:f64,
    region:Option<String>, guard:Option<String>, corrections:Vec<Correction>
}
fn check(ok:bool,msg:&str)->Result<()> {if ok {Ok(())} else {Err(msg.to_owned())}}
fn unit(x:f64)->bool{(0.0..=1.0).contains(&x)}
fn signal(v:&Value,color:bool)->bool{
    if color {v.as_array().is_some_and(|a|a.len()==3&&a.iter().all(|n|signal(n,false)))}
    else {v.as_f64().is_some_and(unit)}
}
fn id(s:&str)->bool {
    (1..=40).contains(&s.len()) && s.as_bytes()[0].is_ascii_alphanumeric()
    && s.bytes().all(|b|b.is_ascii_alphanumeric()||b"_-.".contains(&b))
}
fn name(s:&str)->bool {
    !s.is_empty() && s.trim()==s && s.len()<=63 && !s.starts_with('.') && !s.chars().any(char::is_control)
}
fn offset(seed:u32)->[f64;3]{
    // A bounded 3D offset keeps fractional precision independent of seed magnitude.
    let d=Sha256::digest(seed.to_le_bytes());
    std::array::from_fn(|i|f64::from(u16::from_le_bytes([d[2*i],d[2*i+1]]))/1024.-32.)
}
fn take<T:serde::de::DeserializeOwned>(v:&mut Value,key:&str)->Result<T>{
    serde_json::from_value(v.as_object_mut().and_then(|o|o.remove(key))
        .ok_or_else(||format!("missing {key}"))?).map_err(|e|format!("{key}: {e}"))
}
pub fn compile(mut body:Value)->Result<Value>{
    check(body.as_object().is_some_and(|o|o.len()==2&&o.contains_key("paths"))&&
        body["recipe"]["schema"]=="surface.procedural.recipe.v1","expected procedural recipe and paths")?;
    let spec=&mut body["recipe"];
    let fields:Vec<Field>=take(spec,"fields")?;
    let masks:Vec<Mask>=take(spec,"masks")?;
    check(fields.len()<=32&&masks.len()<=31&&(!fields.is_empty()||!masks.is_empty()),"procedural budget or empty program")?;
    let mut offsets=BTreeMap::new();
    for f in &fields {
        check(id(&f.id)&&(0.001..=100000.).contains(&f.period_mm)&&(0.0..=12.0).contains(&f.detail)
              &&unit(f.roughness)&&(0.01..=32.).contains(&f.contrast)
              &&offsets.insert(f.id.clone(),offset(f.seed)).is_none(),"invalid or duplicate noise field")?;
    }
    let mut used=BTreeSet::new();
    let mut ports=BTreeMap::new();
    let uv=spec.get("uv").ok_or("explicit uv (null or name) required")?.clone();
    if uv.is_null(){
        check(spec["images"]==json!([])&&spec.get("normal").is_none()&&spec.get("height").is_none(),
              "images and tangent inputs require a named UV")?;
        // Local symbol only during type checking. Strip the entire sampler from
        // the result. No mapping symbol reaches the host, record or scene.
        spec["uv"]=json!("_typecheck_only");
    }
    spec["schema"]=json!("surface.layers.v1");
    let mut targets=BTreeSet::new();
    for layer in spec["layers"].as_array_mut().ok_or("layers array required")? {
        if matches!(layer["kind"].as_str(),Some("over"|"roughness")){
            targets.insert(layer["id"].as_str().ok_or("layer id")?.to_owned());
        }
        for p in layer["inputs"].as_array_mut().ok_or("expected inputs")? {
            let s=&p["source"];
            if s["kind"]!="noise" {
                check(!uv.is_null()||s["kind"]=="constant","UV-layer source requires a named UV")?;
                continue;
            }
            let n:Noise=serde_json::from_value(s.clone()).map_err(|e|e.to_string())?;
            let ch=p["channel"].as_str().ok_or("missing noise channel")?;
            let port=p["port"].as_str().ok_or("missing noise port")?;
            check(n.kind=="noise"&&offsets.contains_key(&n.field)
                &&matches!(ch,"base_color"|"roughness"|"metallic"|"coverage"|"exposure"|"coat_weight"|"coat_roughness"|"sheen_weight"|"sheen_roughness"|"sheen_tint")
                &&signal(&n.low,matches!(ch,"base_color"|"sheen_tint"))&&signal(&n.high,matches!(ch,"base_color"|"sheen_tint")),"invalid typed noise input")?;
            used.insert(n.field);
            ports.insert(port.to_owned(),s.clone());
            p["source"]=json!({"kind":"constant","value":n.low});
        }
    }
    let mut gated=BTreeSet::new();
    for m in masks {
        check(targets.contains(&m.layer)&&gated.insert(m.layer)
            &&(m.up.iter().map(|x|x*x).sum::<f64>()-1.).abs()<=1e-5
            &&m.start>=-1.&&m.end<=1.&&m.end-m.start>=0.0001
            &&unit(m.variation)&&m.field.is_some()==(m.variation>0.)
            &&m.corrections.len()<=32,"invalid orientation mask, layer or variation")?;
        if let Some(f)=m.field{
            check(offsets.contains_key(&f),"missing noise for mask")?;
            used.insert(f);
        }
        let mut names=BTreeSet::new();
        let mut ids=BTreeSet::new();
        for a in [m.guard,m.region].into_iter().flatten(){
            check(name(&a)&&names.insert(a),"invalid guard/region")?;
        }
        for c in m.corrections {
            check(id(&c.id)&&ids.insert(c.id)&&name(&c.anchor)&&names.insert(c.anchor)
                &&unit(c.amount.abs()),"invalid or duplicate correction or anchor")?;
        }
    }
    check(used.len()==fields.len(),"unused noise field")?;
    body["op"]=json!("layers.prepare");
    let mut out=surface_layers::execute(&body)?;
    let mut graph=out["recipe"].take();
    // The adapter replaces only the typed constant pins listed in ports.
    graph.as_object_mut().unwrap().remove("sha256");
    graph["schema"]=json!("surface.procedural.graph.v1");
    if uv.is_null(){
        graph["spec"]["uv"]=Value::Null;
        graph["sampling"]=Value::Null;
    }
    Ok(json!({"graph":graph,"offsets":offsets,"ports":ports,"evidence":out["evidence"]}))
}

#[cfg(test)]
mod tests{
 use super::*;
 fn sample()->Value{
    let mut b:Value=serde_json::from_str(include_str!("../../layers/minimal.json")).unwrap();
    b.as_object_mut().unwrap().remove("op");
    let r=&mut b["recipe"];
    r["schema"]=json!("surface.procedural.recipe.v1");
    r["uv"]=Value::Null;
    r["fields"]=json!([{"id":"powder","seed":72,"period_mm":0.4,"detail":2,"roughness":0.5,"contrast":2}]);
    r["masks"]=json!([]);
    r["layers"][0]["inputs"][1]["source"]=json!({"kind":"noise","field":"powder","low":0.1,"high":0.7});
    b
 }
 #[test] fn object_only(){
    let b=sample();
    let out=compile(b.clone()).unwrap();
    assert!(out["graph"]["sampling"].is_null()&&out["graph"]["spec"]["uv"].is_null());
    assert_eq!(out["ports"]["base.roughness"]["field"],"powder");
    assert_eq!(out,compile(b).unwrap());
    assert_ne!(offset(72),offset(73));
 }
 #[test] fn reject(){
    for (key,val) in [("/recipe/fields/0/period_mm",json!(0)),("/recipe/fields/0/seed",json!(-1)),
     ("/recipe/layers/0/inputs/1/source/high",json!([0.1,0.1,0.1])),
     ("/recipe/layers/0/inputs/1/source",json!({"kind":"checker","scale":1,"low":0,"high":1})),
     ("/recipe/images",json!([{}])),("/recipe/schema",json!("surface.layers.v1"))]{
        let mut b=sample();
        *b.pointer_mut(key).unwrap()=val;
        assert!(compile(b).is_err(),"{key}");
    }
    assert!(surface_layers::execute(&sample()).is_err());
 }
}
