//! Offline data boundary for one supported profile. No Blender writes or filesystem IPC.
//! The caller supplies bytes, not paths. Never resolve paths supplied inside a package.
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::io::{self, Read};

type Result<T> = std::result::Result<T, String>;

const SCHEMA: &str = "surface.catalog.v1";
const INPUT: &str = "surface.catalog.blue-grip.v1";
const DEFINITION: &str = "workshop.blue-grip";
const POLICY: &str = "local-technical-trial-only";
const ROLES: [&str; 10] = ["add","contact","coverage","erase","exposure","guard","impact","seam","source","wet"];

fn check(ok: bool, why: &str) -> Result<()> {
    if ok { Ok(()) } else { Err(why.into()) }
}
fn sha(s:&str) -> String { format!("{:x}",Sha256::digest(s.as_bytes())) }
fn valid_hash(s:&str)->bool { s.len()==64 && s.bytes().all(|c| c.is_ascii_hexdigit() && !c.is_ascii_uppercase()) }
fn name(s:&str)->bool { !s.trim().is_empty() && s.len()<=63 && !s.chars().any(char::is_control) }
fn ratio(v:f64)->bool { (0.0..=1.0).contains(&v) }

#[derive(Deserialize,Serialize)]
#[serde(deny_unknown_fields)]
struct Source {
    generation:u64, branch:String, request:String,
    head_sha256:String, candidate_sha256:String, receipt_sha256:String, review_sha256:String,
}
#[derive(Deserialize,Serialize)]
#[serde(deny_unknown_fields)]
struct Recipe {
    schema:String, color:[f64;3], base_roughness:f64, metallic:f64,
    target_roughness:f64, strength:f64, falloff_mm:f64, size:[u32;2],
    chip_width_mm:f64, drain_amount:f64, drain_length_mm:f64, drain_peak:f64, drain_threshold:f64,
    cage_mm:f64, seam_width_mm:f64, ao_radius_mm:f64,
}
impl Recipe {
    fn validate(&self)->Result<()> {
        check(self.schema==INPUT && self.color.iter().copied().all(ratio) &&
              [self.base_roughness,self.metallic,self.target_roughness,self.strength,self.drain_amount,
               self.drain_peak,self.drain_threshold].into_iter().all(ratio) &&
              (0.0..=20.0).contains(&self.falloff_mm) &&
              [self.chip_width_mm,self.drain_length_mm,self.cage_mm,self.seam_width_mm,self.ao_radius_mm]
                 .into_iter().all(|v| v>0. && v<=10000.) &&
              self.size.iter().all(|v| (1..=2048).contains(v)), "invalid recipe")
    }
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Target {
    object:String, slot:u32, material:String, registration:String, uv:String,
    bindings:std::collections::BTreeMap<String,String>, reference:String, neighbour:String,
}
fn bind(r:Recipe,t: Target)->Result<Value>{
    r.validate()?;
    check([&t.object,&t.material,&t.uv,&t.registration,&t.reference,&t.neighbour].into_iter()
          .all(|s| name(s)) && t.object!=t.reference && t.object!=t.neighbour &&
          t.reference!=t.neighbour, "ambiguous target")?;
    check(t.bindings.keys().map(|s|s.as_str()).eq(ROLES) && t.bindings.values().all(|s|name(s)) &&
          t.bindings.values().collect::<std::collections::BTreeSet<_>>().len()==ROLES.len(), "missing or aliased input slot")?;
    let inputs = [("base_color",json!(r.color)),("roughness",json!(r.base_roughness)),("metallic",json!(r.metallic))]
        .map(|(channel,value)|json!({"port":format!("base.{channel}"),"channel":channel,"source":{"kind":"constant","value":value}}));
    let layer = json!({"id":"base","enabled":true,"kind":"base","strength":1,"inputs":inputs});
    let layers = json!({"op":"layers.prepare","paths":{},"recipe":{
      "id":"demo","schema":"surface.layers.v1","revision":1,"uv":t.uv,"registration":t.registration,
      "layers":[layer],"images":[],"unbound":[]}});
    let effects=json!({
      "chip":{"bare":true,"lift":true,"rust":true,"width_mm":r.chip_width_mm},
      "drain":{"amount":r.drain_amount,"length_mm":r.drain_length_mm,"peak":r.drain_peak,"threshold":r.drain_threshold,"jitter":0},
      "projection":{"cage_mm":r.cage_mm,"object":t.reference},
      "seam":{"ao":{"neighbours":[t.neighbour],"radius_mm":r.ao_radius_mm},"width_mm":r.seam_width_mm}
    });
    let grip=json!({"anchor":"coat.protected",
      "anchors":[{"attribute":t.bindings["guard"],"id":"coat.protected","object":t.object,"order":-1,"slot":t.slot}],
      "bindings":t.bindings,"effects":effects,"neighbours":[t.neighbour],"reference":t.reference,
      "parameters":{"strength":r.strength,"falloff":r.falloff_mm},"size":r.size,"uv":t.uv});
    Ok(json!({"op":"compose","name":t.material,"modes":{"material":"independent","mask":"independent"},
       "grip":grip,"layers":layers,"target_roughness":r.target_roughness}))
}

fn manifest(source:Source,recipe:&str)->Result<Value>{
    let r:Recipe=serde_json::from_str(recipe).map_err(|e|e.to_string())?;
    r.validate()?;
    check(source.generation>0 && name(&source.branch) && name(&source.request) &&
        [&source.head_sha256,&source.receipt_sha256,&source.review_sha256,&source.candidate_sha256]
         .into_iter().all(|s|valid_hash(s)), "invalid working source")?;
    Ok(json!({"schema":SCHEMA,"id":DEFINITION,"revision":1,"source":source,
        "license":{"status":"unconfirmed","use":POLICY,"redistribute":false,
                   "origin":"B2 local synthetic proof, no external image inputs"},
        "runtime":{"surface":"0.2.0","host":"5.3.0 02f0899d78e3","operation":"compose"},
        "recipe":{"path":"recipe.json","sha256":sha(recipe)},
        "interface":{"bindings":ROLES,"target":["object","slot","uv","material","registration","reference","neighbour"],
                     "layers":["base","grip"],"effects":["chip","drain","projection","seam"],
                     "missing":"reject-before-write","resource_policy":"regenerate-on-target"}}))
}
#[derive(Deserialize)]
#[serde(tag="op", deny_unknown_fields)]
enum Request {
    #[serde(rename="pack")]
    Pack {source:Source,recipe:String},
    #[serde(rename="resolve")]
    Resolve {manifest:String,expected_sha256:String,recipe:String,target:Target,purpose:String},
}
fn execute(req: Request)->Result<Value>{
    match req {
        Request::Pack{source,recipe}=>manifest(source,&recipe),
        Request::Resolve{manifest:raw,expected_sha256,recipe,target,purpose}=>{
            check(purpose==POLICY,"license does not authorize this purpose")?;
            check(sha(&raw)==expected_sha256,"manifest digest mismatch")?;
            let doc:Value=serde_json::from_str(&raw).map_err(|e|e.to_string())?;
            let source:Source=serde_json::from_value(doc["source"].clone()).map_err(|e|e.to_string())?;
            check(doc["recipe"]["sha256"]==sha(&recipe), "recipe digest mismatch")?;
            check(doc==manifest(source,&recipe)?, "manifest policy, profile, path or revision mismatch")?;
            bind(serde_json::from_str(&recipe).map_err(|e|e.to_string())?,target)
        }
    }
}
fn main(){
    let run=||->Result<Value>{
        let mut data=String::new();
        io::stdin().take(131073).read_to_string(&mut data).map_err(|e|e.to_string())?;
        check(data.len()<=131072,"input limit")?;
        execute(serde_json::from_str(&data).map_err(|e|e.to_string())?)
    };
    match run(){
        Ok(value)=>println!("{}",json!({"ok":true,"data":value})),
        Err(err)=>{println!("{}",json!({"ok":false,"error":err}));std::process::exit(2)}
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn bounds(){
        assert!(ratio(0.) && !ratio(-0.1) && !ratio(f64::NAN));
        assert!(valid_hash(&sha("test")) && !valid_hash(&"A".repeat(64)));
        assert!(!name(" \t") && !name("ab\0c"));
    }
    #[test]
    fn fixed_contract(){
        assert!(ROLES.is_sorted());
        assert!(serde_json::from_str::<Request>(r#"{"op":"pack","recipe":"{}","source":{},"write":"C:/test"}"#).is_err());
    }
}
