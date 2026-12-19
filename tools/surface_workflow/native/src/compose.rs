//! Combined recipe requests bind the exact host, slot and all external bytes.
use crate::{Result, intake, recipe::{self, Change, Edit}, sha};
use serde_json::{json, Value};
use std::{fmt::Write, io::Cursor};

fn hex(s:&str, len:usize) -> bool {
    s.len()==len && s.bytes().all(|b|b.is_ascii_hexdigit() && !b.is_ascii_uppercase())
}

fn stable_id(s:&str) -> Result<()> {
    if !(1..=48).contains(&s.len()) || !s.as_bytes()[0].is_ascii_alphanumeric() ||
       !s.bytes().all(|b|b.is_ascii_alphanumeric() || b"_-.".contains(&b)) {
        return Err("invalid stable layer or image id".into())
    }
    Ok(())
}

pub fn prepare(raw:&Value) -> Result<Value> {
    match recipe::validate(raw, "surface.request.v2")? {
        Edit::Compose{name, layers, grip, target_roughness, modes} => {
            recipe::label(&name)?;
            if layers["op"]!="layers.prepare" || !layers["recipe"].is_object() {
                return Err("expected layers.prepare input".into())
            }
            for path in layers["paths"].as_object().ok_or("image paths required")?.values() {
                recipe::local(path.as_str().ok_or("invalid PNG path")?, "png")?;
            }
            if let Some(spec)=grip {
                if !spec.is_object() || spec["uv"]!=layers["recipe"]["uv"] ||
                   ["exports","coverage_png","instance","prior","rebind"].iter().any(|k|spec.get(k).is_some()) {
                    return Err("compose requires same UV, local coverage attributes and fresh target".into())
                }
                recipe::ratio(target_roughness.ok_or("target_roughness required")?)?;
                if modes.as_ref().is_some_and(|m| !m.is_object()) {return Err("invalid modes".into())}
            } else if modes.is_some() || target_roughness.is_some() {
                return Err("mask parameters without grip".into())
            }
        }
        Edit::Revise{name, expected_record, edits, upgrades} => {
            recipe::label(&name)?;
            if expected_record.len()!=64 || !expected_record.bytes().all(|b|b.is_ascii_hexdigit()) ||
               edits.as_ref().is_some_and(|v| !v.is_array()) ||
               upgrades.as_ref().is_some_and(|v| !v.is_object()) {
                return Err("expected current record hash, edits array and upgrades object".into())
            }
        }
        Edit::Retouch{name,expected_record,expected_instance,change} => {
            recipe::label(&name)?;
            if !hex(&expected_record,64) || !hex(&expected_instance,32) {
                return Err("expected author SHA-256 and layer instance id".into())
            }
            match change {
                Change::Strength{layer,value} => {stable_id(&layer)?; recipe::ratio(value)?;}
                Change::Enabled{layer,value:_} => stable_id(&layer)?,
                Change::ReplaceImage{image,expected_sha256,path,sha256} => {
                    stable_id(&image)?;
                    recipe::local(&path,"png")?;
                    if !hex(&expected_sha256,64) || !hex(&sha256,64) || expected_sha256==sha256 {
                        return Err("expected distinct old and replacement image SHA-256".into())
                    }
                    intake::bounded_png(&raw["edit"]["change"])?;
                }
            }
        }
        _=>return Err("expected compose, revise or retouch".into()),
    }
    let id=sha(&serde_json::to_vec(&("surface.plan.v2",raw)).unwrap());
    Ok(json!({"id":id,"binding":null}))
}

// Raster storage in lineage uses bottom-up R8, while PNG uses top-down rows.
pub fn raster(image:&Value) -> Result<Value> {
    let bytes=intake::bounded_png(image)?;
    let mut r=png::Decoder::new(Cursor::new(bytes)).read_info().map_err(|e|e.to_string())?;
    let i=r.info();
    let (w,h)=(i.width as usize,i.height as usize);
    if w>4096 || h>4096 || w*h>4194304 || i.bit_depth!=png::BitDepth::Eight ||
       i.color_type!=png::ColorType::Grayscale {return Err("expected bounded R8 raster".into())}
    let mut data=vec![0;w*h];
    r.next_frame(&mut data).map_err(|e|e.to_string())?;
    r.finish().map_err(|e|e.to_string())?;
    let mut hex=String::with_capacity(2*w*h);
    for b in data.chunks_exact(w).rev().flatten() {write!(hex,"{b:02x}").unwrap()}
    Ok(json!({"width":w,"height":h,"source_sha256":image["sha256"],"base_hex":hex}))
}

// Reapply exactly one authorized delta to the *old* raw recipe. Do not trust a
// writer and reader agreeing on the same accidentally changed second field.
fn check_retouch(request:&Value, plan:&Value, after:&Value) -> Result<()> {
    let old=&plan["prior"];
    let edit=&request["edit"];
    let surface=&after["surface"];
    let geo=&after["geometry"];
    if old["author_sha256"]!=edit["expected_record"] || old["instance_id"]!=edit["expected_instance"] ||
       old["material"]!=request["expected_material"] || old["instance_id"]==surface["instance_id"] ||
       geo["object"]!=request["object"] || geo["slot"]!=request["slot"] || geo["link"]!="DATA" ||
       old["geometry"]!=*geo || !old["scene_sha256"].is_string() || old["scene_sha256"]!=after["scene_sha256"] ||
       !after["author_sha256"].is_string() || surface["author_sha256"]!=after["author_sha256"] ||
       after["author_sha256"]==old["author_sha256"] || surface["geometry_checked"]!=true ||
       !after["family"].is_null() || !surface["face_gate"].is_null() || !surface["local_origin"].is_null() {
        return Err("retouch identity, geometry, other assignments or UV changed".into())
    }
    let mut expected=old["base"].clone();
    let rev=expected["revision"].as_u64().filter(|v|*v<u32::MAX as u64).ok_or("bad prior revision")?;
    expected["revision"]=json!(rev+1);
    let mut delta=edit["change"].clone();
    let change:Change=serde_json::from_value(delta.clone()).map_err(|e|e.to_string())?;
    match change {
        Change::ReplaceImage{image,expected_sha256,sha256,..} => {
            let row=expected["images"].as_array_mut().and_then(|rows|rows.iter_mut().find(|r|r["id"]==image))
                .ok_or("unknown image")?;
            if row["sha256"]!=expected_sha256 || expected_sha256==sha256 {return Err("wrong old image".into())}
            row["sha256"]=json!(sha256);
            delta.as_object_mut().unwrap().remove("path");
        }
        Change::Strength{ref layer,..}|Change::Enabled{ref layer,..} => {
            let row=expected["layers"].as_array_mut().and_then(|rows|rows.iter_mut().find(|r|r["id"]==*layer))
                .ok_or("unknown layer")?;
            if row["kind"]!="over" && row["kind"]!="roughness" {return Err("not an ordinary layer".into())}
            match change {
                Change::Strength{value,..} => {
                    if row["enabled"]!=true || row["strength"].as_f64().map(|v|v as f32)==Some(value as f32) {
                        return Err("ineffective strength".into())
                    }
                    row["strength"]=delta["value"].clone();
                }
                Change::Enabled{value,..} => {
                    if row["enabled"]==value {return Err("unchanged layer gate".into())}
                    row["enabled"]=json!(value);
                }
                _=>unreachable!(),
            }
        }
    }
    let parent=json!({"author_sha256":old["author_sha256"],"instance_id":old["instance_id"],
                      "material":old["material"],"source_sha256":request["expected_sha256"],"change":delta});
    if expected!=after["retouch_base"] || surface["parent"]!=parent ||
       surface["images"].as_object().map(|m|m.len())!=expected["images"].as_array().map(Vec::len) {
        return Err("unauthorized retouch delta or parent".into())
    }
    for row in expected["images"].as_array().ok_or("missing images")? {
        let image=&surface["images"][row["id"].as_str().ok_or("missing image id")?];
        if image["sha256"]!=row["sha256"] || image["size"]!=row["size_px"] ||
           image["bits"]!=row["bits"] || image["colorspace"]!=row["role"] || image["packed"]!=true {
            return Err("retouched image bytes or interpretation differ".into())
        }
    }
    for row in expected["layers"].as_array().ok_or("missing layers")?.iter().skip(1) {
        let id=row["id"].as_str().ok_or("missing layer id")?;
        let gate=if row["enabled"]==true {1.0} else {0.0};
        if surface["observed"]["weights"][id]["gate"].as_f64()!=Some(gate) ||
           (row["kind"]!="final_weight" && surface["controls"][id].as_f64().map(|x|x as f32)
                !=row["strength"].as_f64().map(|x|x as f32)) {
            return Err(format!("cold layer gate or strength differs: {id}"))
        }
    }
    Ok(())
}

pub fn compare(input:&Value) -> Result<Value> {
    let a=&input["after"];
    let plan=&input["plan"]["observation"];
    let s=&a["surface"];
    if a!=&input["written"] || a["others"]!=plan["others"] || a["geometry"]!=plan["geometry"] ||
       a["material"]!=input["plan"]["request"]["edit"]["name"] || s["instance_id"]!=input["instance_id"] ||
       s["issues"]!=json!([]) || s["changes"]!=json!({}) || s["recipe_sha256"]!=plan["recipe_sha256"] ||
       s["routes"]!=plan["routes"] || s["face_gate"]!=plan["gate"] || a["family"]!=plan["family"] ||
       s["local_origin"]!=plan["local_origin"] ||
       a["source_digest"]!=plan["source_digest"] || a["weight"]!=plan["weight"] {
        return Err("cold graph, target, origin, gate or linked state differs".into())
    }
    for (id,hash) in plan["files"].as_object().ok_or("missing plan files")? {
        if &s["images"][id]["sha256"]!=hash {return Err(format!("packed source differs: {id}"))}
    }
    let mut report = json!({"instance":s["instance_id"],"independent_reopen":true,"routes":s["routes"],
              "pixels_sha256":s["pixels_sha256"],"order":s["order"],"weight":a["weight"],
              "family":a["family"],"protected_instances":a["others"].as_object().map(|o|o.len())});
    if let Some(origin) = s.get("local_origin") {
        report["local_origin"] = origin.clone();
    }
    let request=&input["plan"]["request"];
    if request["edit"]["op"]=="retouch" {
        check_retouch(request,plan,a)?;
        report["parent"]=s["parent"].clone();
        report["author_sha256"]=a["author_sha256"].clone();
        report["revision"]=a["retouch_base"]["revision"].clone();
    }
    Ok(report)
}

#[cfg(test)]
mod tests {
    use super::*;
    fn req(change:Value)->Value {
        json!({"schema":"surface.request.v2","branch":"proof","generation":0,
            "source":if cfg!(target_os="linux") {"/tmp/copy.blend"} else {"F:/copy.blend"},"expected_sha256":"a".repeat(64),
            "object":"Dial","slot":0,"expected_material":"Surface Dial",
            "edit":{"op":"retouch","name":"New","expected_record":"b".repeat(64),
                    "expected_instance":"c".repeat(32),"change":change}})
    }
    #[test]
    fn retouch_closed_and_typed() {
        assert!(prepare(&req(json!({"op":"enabled","layer":"paint","value":false}))).is_ok());
        assert!(prepare(&req(json!({"op":"strength","layer":"paint","value":0}))).is_ok());
        for change in [
            json!({"op":"enabled","layer":"paint","value":0}),
            json!({"op":"strength","layer":"paint","value":true}),
            json!({"op":"strength","layer":"paint","value":1.01}),
            json!({"op":"strength","layer":"paint","value":0,"uv":"Other"}),
            json!({"op":"strength","layer":"../paint","value":0}),
            json!({"op":"replace_image","image":"base","path":"F:/new.png","sha256":"a".repeat(64)}),
            json!({"op":"replace_image","image":"base","path":"//files/x.png",
                "sha256":"a".repeat(64),"expected_sha256":"b".repeat(64)}),
        ] {assert!(prepare(&req(change)).is_err())}
    }
    #[test]
    fn retouch_requires_current_identity_and_v2() {
        let mut r=req(json!({"op":"enabled","layer":"paint","value":false}));
        for (k,v) in [("expected_record",json!("X".repeat(64))),("expected_instance",json!(null))] {
            let mut bad=r.clone();
            bad["edit"][k]=v;
            assert!(prepare(&bad).is_err());
        }
        r["schema"]=json!("surface.request.v1");
        assert!(recipe::prepare(r,Value::Null).is_err())
    }
}
