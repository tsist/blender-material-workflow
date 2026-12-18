use crate::model::*;
use serde::Deserialize;
use serde_json::{Value, json};

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Upgrade {
    pub from_sha256: String,
    pub to: Snapshot,
    #[serde(default)]
    pub resolutions: Map<Choice>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Choice {
    pub conflict_sha256: String,
    pub take: String,
}

// 0 and 0.0 are equivalent in a numeric field. Do not round large opaque
// integer identities through a double, or consider false equivalent to zero.
fn same(a: &Value, b: &Value) -> bool {
    a == b || match (a.as_f64(), b.as_f64()) {
        (Some(x), Some(y)) => x == y && x.abs() < 9007199254740992.0,
        _ => false,
    }
}

pub fn merge(site: &mut Site, update: Upgrade, kind: &str, issues: &mut Issues, log: &mut Issues) {
    let Upgrade {from_sha256,to,mut resolutions} = update;
    let base = &site.base.definition;
    let local = &site.local;
    let next = &to.definition;
    check_snapshot(&to, kind, issues);
    if site.mode != Mode::Linked {
        issue(issues, kind, "INDEPENDENT");
        return;
    }
    if from_sha256 != site.base.sha256 {
        issue(issues, kind, "STALE_BASE");
        return;
    }
    if base.id != next.id {
        issue(issues, kind, "SOURCE_ID_CHANGED");
        return;
    }
    if next.revision <= base.revision {
        if next.revision == base.revision && to.sha256 != site.base.sha256 {
            issue(issues, kind, "SOURCE_CONTENT_CHANGED");
        } else if next.revision != base.revision || !resolutions.is_empty() {
            issue(issues, kind, "STALE_REVISION");
        }
        return;
    }
    if base.inputs != next.inputs {
        issue(issues, kind, "INTERFACE_CHANGED");
    }
    let mut merged = next.clone();
    if local.order != base.order {
        if next.order != base.order && next.order != local.order {
            issues.push(json!({"reason":"ORDER_CONFLICT","at":kind,
                "base":base.order,"local":local.order,"incoming":next.order}));
        } else {
            merged.order.clone_from(&local.order);
        }
    }
    if next.order != base.order {
        log.push(json!({"at":kind,"action":"order","from":base.order,"to":next.order}));
    }
    for (key,old) in &base.items {
        let own = &local.items[key]; // record validation requires identical stable identities
        let at = format!("{kind}.{key}");
        let held = site.pins.contains_key(key) || !same(&old.value, &own.value);
        let Some(new) = next.items.get(key) else {
            let replaced = !old.name.is_empty() && next.items.iter().any(|(k,item)|
                !base.items.contains_key(k) && old.name == item.name);
            if replaced || held || old.kind == "mask_port" {
                issues.push(json!({"at":at,"reason": if replaced {"ID_REPLACED"} else {"LOCAL_FIELD_REMOVED"},
                    "base":old,"local":own,"incoming":null}));
            } else {
                log.push(json!({"at":at,"action":"remove"}));
            }
            continue;
        };
        if !old.compatible(new) || (held && old.depends != new.depends) {
            issues.push(json!({"at":at,"reason":if old.unit != new.unit {"UNIT_CHANGED"} else {"SEMANTIC_CHANGED"},
                "base":old,"local":own,"incoming":new}));
            continue;
        }
        if held && !same(&old.value,&new.value) && !same(&own.value,&new.value) {
            let mut conflict = json!({"at":at, "reason":"FIELD_CONFLICT", "base":old.value,
                "local":own.value,"incoming":new.value,"pin":site.pins.get(key),
                "from":site.base.sha256, "to":to.sha256, "choices":["local","incoming"]});
            let token = digest(&conflict);
            conflict["conflict_sha256"] = json!(token);
            match resolutions.remove(key) {
                Some(choice) if choice.conflict_sha256 == token && choice.take == "incoming" => {
                    site.pins.remove(key);
                    log.push(json!({"at":at,"action":"resolved_incoming","token":token}));
                    continue;
                }
                Some(choice) if choice.conflict_sha256 == token && choice.take == "local" => {
                    log.push(json!({"at":at,"action":"resolved_local","token":token}));
                }
                _ => {
                    issues.push(conflict);
                    continue;
                }
            }
        }
        if held {
            site.pins.entry(key.clone()).or_insert_with(|| "local".into());
            merged.items.get_mut(key).unwrap().value.clone_from(&own.value);
            log.push(json!({"at":at,"action":if same(&own.value,&new.value) {"equal_pinned"} else {"keep_local"},
                "origin":site.pins[key]}));
        } else if old != new {
            log.push(json!({"at":at,"action":"upstream"}));
        }
    }
    for key in next.items.keys().filter(|key| !base.items.contains_key(*key)) {
        log.push(json!({"at":format!("{kind}.{key}"),"action":"insert"}));
    }
    if !resolutions.is_empty() {
        issue(issues,kind,"UNMATCHED_RESOLUTION");
    }
    site.base = to;
    site.local = merged;
}
