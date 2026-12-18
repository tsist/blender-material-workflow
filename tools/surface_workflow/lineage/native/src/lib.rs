//! Deterministic, file-free authoring transactions.
mod model;
mod paint;
mod merge;

use model::*;
use paint::{Event, Raster};
use merge::{Upgrade, merge};
use serde::Deserialize;
use serde_json::{Value, json};

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Install {
    base: Snapshot,
    #[serde(default)]
    mode: Mode,
}

impl From<Install> for Site {
    fn from(i: Install) -> Self {
        Self {mode:i.mode, local:i.base.definition.clone(), base:i.base, pins:Map::new()}
    }
}

#[derive(Deserialize)]
#[serde(tag="op",rename_all="snake_case",deny_unknown_fields)]
enum Request {
    Snapshot { definition: Definition },
    Bind {
        instance_id: String,
        material: Install,
        mask: Install,
        binding: Binding,
        raster: Raster,
        #[serde(default)]
        payload: Map<Value>,
    },
    Inspect { record: Record },
    Apply {
        record: Record,
        expected_sha256: String,
        #[serde(default)]
        edits: Vec<Edit>,
        #[serde(default)]
        upgrades: Map<Upgrade>,
    },
    Fork {
        record: Record,
        expected_sha256: String,
        instance_id: String,
        #[serde(default)]
        material_mode: Mode,
        #[serde(default)]
        mask_mode: Mode,
    },
}

#[derive(Deserialize)]
#[serde(tag="op",rename_all="snake_case",deny_unknown_fields)]
enum Edit {
    Pin { site:String, id:String, value:Value, origin:String },
    Release { site:String, id:String },
    Order { site:String, order:Vec<String> },
    Layer { layer:Layer },
    Stroke { event:Event },
    Rebind { binding:Binding, verified:Map<String> },
}

fn site<'a>(r:&'a mut Record, key:&str) -> Result<&'a mut Site,String> {
    match key {
        "material" => Ok(&mut r.material),
        "mask" => Ok(&mut r.mask),
        _ => Err("invalid site".into()),
    }
}

fn edit(r:&mut Record, action:Edit, issues:&mut Issues) -> Result<(),String> {
    match action {
        Edit::Pin {site:s,id:key,value,origin} => {
            let t = site(r,&s)?;
            if let Some(i) = t.local.items.get_mut(&key) {
                i.value = value;
                t.pins.insert(key,origin);
            } else {
                issue(issues,&key,"UNKNOWN_FIELD");
            }
        }
        Edit::Release {site:s,id:key} => {
            let t = site(r,&s)?;
            if let Some(i) = t.local.items.get_mut(&key) {
                i.value.clone_from(&t.base.definition.items[&key].value);
                t.pins.remove(&key);
            } else {
                issue(issues,&key,"UNKNOWN_FIELD");
            }
        }
        Edit::Order {site:s,order} => site(r,&s)?.local.order = order,
        Edit::Layer {layer} => r.layers.push(layer),
        Edit::Stroke {event} => r.events.push(event),
        Edit::Rebind {binding,verified} => {
            // The geometry adapter supplies per-item correspondence proof digests.
            let mut required = vec!["raster".to_string()];
            required.extend(r.events.iter().filter(|e| !e.points.is_empty()).map(|e| format!("stroke.{}",e.id)));
            required.extend(r.layers.iter().map(|l| format!("layer.{}",l.id)));
            required.extend(r.payload.keys().map(|k| format!("payload.{k}")));
            if binding.mask_site != r.binding.mask_site {
                issue(issues,&binding.mask_site,"SITE_CHANGED");
            }
            for key in &required {
                if !verified.get(key).is_some_and(|s| is_sha(s)) {
                    issues.push(json!({"at":key,"reason":"REBIND_REQUIRED","retain":true}));
                }
            }
            if verified.keys().any(|k| !required.contains(k)) {
                issue(issues,"binding","UNEXPECTED_PROOF");
            }
            if !issues.is_empty() { return Ok(()); }
            r.rebindings.push(Rebinding {from:r.binding.clone(),to:binding.clone(),verified});
            r.binding = binding;
        }
    }
    Ok(())
}

fn blocked(issues: Issues) -> Value {
    json!({"state":"blocked","can_apply":false,"issues":issues})
}

fn guard(r:&Record, expected:&str) -> Issues {
    let mut issues = vec![];
    if digest(r) != expected {
        issue(&mut issues,"record","STALE_RECORD");
    } else {
        check_record(r,&mut issues);
        if let Err(code) = paint::evaluate(r) {
            issue(&mut issues,"raster",code);
        }
    }
    issues
}

/// Err is malformed protocol. Business conflicts have no output record or raster.
pub fn execute(input: &Value) -> Result<Value,String> {
    if input["schema"] != "surface.lineage.v1" {
        return Err("expected surface.lineage.v1".into());
    }
    let mut body = input.clone();
    body.as_object_mut().unwrap().remove("schema");
    let request: Request = serde_json::from_value(body).map_err(|e| e.to_string())?;
    let mut issues = vec![];
    let mut changes = vec![];
    let mut previous = None;
    let record = match request {
        Request::Snapshot {definition} => {
            validate(&definition,&definition.kind,&mut issues);
            if !issues.is_empty() { return Ok(blocked(issues)); }
            return Ok(json!({"state":"ready","snapshot":Snapshot {sha256:digest(&definition),definition}}));
        }
        Request::Bind {instance_id,material,mask,binding,raster,payload} => Record {
            schema:"surface.lineage.record.v1".into(),instance_id,
            material:material.into(),mask:mask.into(),binding,raster,payload,
            layers:vec![],events:vec![],rebindings:vec![],
        },
        Request::Inspect {record} => {
            previous = Some(digest(&record));
            record
        }
        Request::Fork {mut record,expected_sha256,instance_id,material_mode,mask_mode} => {
            issues = guard(&record,&expected_sha256);
            if record.instance_id == instance_id { issue(&mut issues,"instance_id","DUPLICATE_INSTANCE"); }
            if !issues.is_empty() { return Ok(blocked(issues)); }
            changes.push(json!({"action":"fork","parent":record.instance_id}));
            previous = Some(expected_sha256);
            record.instance_id = instance_id;
            record.material.mode = material_mode;
            record.mask.mode = mask_mode;
            record
        }
        Request::Apply {mut record,expected_sha256,edits,upgrades} => {
            issues = guard(&record,&expected_sha256);
            if !issues.is_empty() { return Ok(blocked(issues)); }
            previous = Some(expected_sha256);
            for action in edits {
                edit(&mut record,action,&mut issues)?;
            }
            check_record(&record,&mut issues);
            if !issues.is_empty() { return Ok(blocked(issues)); }
            for (name,update) in upgrades {
                merge(site(&mut record,&name)?,update,&name,&mut issues,&mut changes);
            }
            record
        }
    };
    let material = check_record(&record,&mut issues);
    if !issues.is_empty() { return Ok(blocked(issues)); }
    let paint = match paint::evaluate(&record) {
        Ok(v) => v,
        Err(code) => {
            issue(&mut issues,"raster",code);
            return Ok(blocked(issues));
        }
    };
    let sha = digest(&record);
    Ok(json!({"state":"ready","can_apply":true,"record_sha256":sha,
        "parent_sha256":previous,"changed":previous.as_ref()!=Some(&sha),
        "record":record,"changes":changes,"effective":{
            "material":material,"mask":record.mask.local,"paint":paint
        }}))
}
