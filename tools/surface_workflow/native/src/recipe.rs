use crate::{Result, intake, sha};
use serde::Deserialize;
use serde_json::{Value,json};
use std::{collections::HashSet,path::Path};

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Request {
    schema:String,
    branch:String,
    generation:u64,
    source:String,
    expected_sha256:String,
    object:String,
    slot:u16,
    expected_material:Value,
    edit:Edit,
}

#[derive(Deserialize)]
#[serde(tag="op",rename_all="snake_case",deny_unknown_fields)]
pub(crate) enum Edit {
    Build {intake:String,name:String,strength:f64},
    Clone {source_object:String, source_slot:u16, name:String},
    SetStrength {strength:f64},
    PatchMask {points:Vec<Point>},
    Adopt {strength:f64},
    Compose {name:String, layers:Value, grip:Option<Value>, target_roughness:Option<f64>, modes:Option<Value>},
    Revise {name:String, expected_record:String, edits:Option<Value>, upgrades:Option<Value>},
    Retouch {name:String, expected_record:String, expected_instance:String, change:Change},
}

#[derive(Deserialize)]
#[serde(tag="op",rename_all="snake_case",deny_unknown_fields)]
pub(crate) enum Change {
    Strength {layer:String, value:f64},
    Enabled {layer:String, value:bool},
    ReplaceImage {image:String, expected_sha256:String, path:String, sha256:String},
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct Point {x:u32,y:u32,value:f64}

pub(crate) fn ratio(x:f64) -> Result<()> {
    if (0.0..=1.0).contains(&x) {Ok(())} else {Err("value outside [0,1]".into())}
}

pub(crate) fn label(s:&str) -> Result<()> {
    if s.trim().is_empty() || s.len()>63 || s.contains('\0') {Err("invalid Blender name".into())}
    else {Ok(())}
}

pub(crate) fn local(s:&str, ext:&str) -> Result<()> {
    let p = Path::new(s);
    #[cfg(target_os = "linux")]
    let invalid_root = s.starts_with("//") || s.contains(['\\', '\0'])
        || p.components().any(|c| c == std::path::Component::ParentDir);
    #[cfg(not(target_os = "linux"))]
    let invalid_root = s.starts_with(['\\','/']) || s.chars().skip(2).any(|x|x==':');
    if !p.is_absolute() || !p.extension().is_some_and(|v|v.eq_ignore_ascii_case(ext)) || invalid_root {
        return Err(format!("expected absolute local {ext} path"));
    }
    Ok(())
}

pub(crate) fn validate(raw:&Value, schema:&str) -> Result<Edit> {
    let r:Request = serde_json::from_value(raw.clone()).map_err(|e|e.to_string())?;
    if r.schema!=schema || r.branch.is_empty() || r.branch.len()>64
        || !r.branch.bytes().all(|c| c.is_ascii_lowercase() || c.is_ascii_digit() || c==b'-' || c==b'_')
        || r.expected_sha256.len()!=64 || !r.expected_sha256.bytes().all(|c|c.is_ascii_hexdigit() && !c.is_ascii_uppercase())
        || r.generation>i64::MAX as u64 || r.slot>32766 {
        return Err("invalid schema, branch, generation, slot or source digest".into());
    }
    local(&r.source,"blend")?;
    label(&r.object)?;
    let empty = matches!(r.edit, Edit::Build{..}|Edit::Clone{..}|Edit::Compose{..});
    if empty != r.expected_material.is_null() {return Err("creation requires empty slot, updates require a named material".into())}
    if !empty {label(r.expected_material.as_str().ok_or("material name required")?)?}
    if let Edit::Clone{source_object,source_slot,..}=&r.edit {
        if source_object==&r.object && *source_slot==r.slot {return Err("self copy".into())}
    }
    Ok(r.edit)
}

pub fn prepare(raw:Value, spec:Value) -> Result<Value> {
    let edit=validate(&raw,"surface.request.v1")?;
    let mut binding = Value::Null;
    match edit {
        Edit::Compose{..}|Edit::Revise{..}|Edit::Retouch{..}=>return Err("expected surface.request.v2".into()),
        Edit::Build{intake,name,strength} => {
            label(&name)?;
            ratio(strength)?;
            local(&intake,"json")?;
            binding=intake::bind(Path::new(&intake), &spec)?;
        },
        Edit::Clone{source_object,name,..} => {
            label(&name)?;
            label(&source_object)?;
        },
        Edit::Adopt{strength}|Edit::SetStrength{strength} => ratio(strength)?,
        Edit::PatchMask{points} => {
            if !(1..=4096).contains(&points.len()) {return Err("expected 1..4096 points".into())}
            let mut xy=HashSet::new();
            for p in points {
                ratio(p.value)?;
                if !xy.insert((p.x,p.y)) {return Err("duplicate texel".into())}
            }
        }
    }
    let id=sha(&serde_json::to_vec(&(&raw,&binding,"surface.plan.v1")).unwrap());
    Ok(json!({"id":id,"binding":binding}))
}

pub fn compare(input:&Value) -> Result<Value> {
    let plan=&input["plan"];
    let edit=&plan["request"]["edit"];
    let after=&input["after"];
    let target=&after["target"];
    let a=&target["surface"];
    let before=&plan["observation"];
    let b=&before["target"]["surface"];
    if after!=&input["written"] || a["issues"]!=json!([]) || a["strength_changed"]!=false
        || a["routes"].as_array().map(Vec::len)!=Some(14) || a["images"].as_object().map(|v|v.len())!=Some(10)
        || before["others"]!=after["others"] || before["target"]["geometry"]!=target["geometry"] {
        return Err("cold read, routes, isolation, geometry or metadata mismatch".into());
    }
    let op=edit["op"].as_str().ok_or("missing edit")?;
    if matches!(op,"build"|"clone") {
        if a["instance_id"]!=input["instance_id"] || target["material"]!=edit["name"] {
            return Err("wrong new instance".into());
        }
    } else if a["instance_id"]!=b["instance_id"] || a["structure_sha256"]!=b["structure_sha256"]
        || target["material"]!=before["target"]["material"] {
        return Err("edit changed instance or structure".into());
    }
    if let Some(v)=edit["strength"].as_f64() {
        if (a["strength"].as_f64().ok_or("missing strength")?-v).abs()>1e-6 {
            return Err("unexpected public strength".into());
        }
    }
    match op {
        "build" => {
            for (id,s) in plan["binding"]["files"].as_object().ok_or("missing bindings")? {
                if &a["images"][id]["sha256"]!=s {return Err(format!("packed bytes differ: {id}"))}
            }
        },
        "clone" => {
            for k in ["structure_sha256","pixels_sha256","strength"] {
                if a[k]!=before["clone_source"][k] {return Err(format!("copy changed {k}"))}
            }
        },
        "patch_mask" => {
            if !plan["expected_mask"].is_string() || after["mask_rgba"]!=plan["expected_mask"] {
                return Err("mask differs outside requested RGB changes".into())
            }
            for (key,img) in b["images"].as_object().ok_or("missing images")? {
                if key!="gM" && &a["images"][key]!=img {return Err(format!("patch changed {key}"))}
            }
            if a["strength"]!=b["strength"] {return Err("patch changed strength".into())}
        },
        "adopt"|"set_strength" if a["pixels_sha256"]==b["pixels_sha256"] => (),
        _=>return Err("unexpected pixel change".into()),
    }
    Ok(json!({"independent_reopen":true,"instance":a["instance_id"],"routes":14,
         "protected_instances":after["others"].as_object().map(|m|m.len()),"pixels_sha256":a["pixels_sha256"],
         "strength":a["strength"],"revision":a["revision"]}))
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn bounded() {
        assert!(ratio(0.).is_ok() && ratio(1.).is_ok() && ratio(-0.1).is_err());
        assert!(ratio(f64::NAN).is_err() && label("\0").is_err());
    }
    #[test]
    fn edits_are_closed() {
        for v in [json!({"op":"set_strength","strength":0,"typo":1}),
            json!({"op":"patch_mask","points":[{"x":-1,"y":0,"value":0}]}),
            json!({"op":"exec","script":"..."})] {
            assert!(serde_json::from_value::<Edit>(v).is_err());
        }
    }
    #[test]
    fn missing_receipts_are_not_success() {assert!(compare(&json!({})).is_err())}
}
