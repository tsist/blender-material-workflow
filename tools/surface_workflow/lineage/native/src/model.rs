use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use sha2::{Digest, Sha256};
use std::collections::{BTreeMap, BTreeSet};
use crate::paint::{Event, Raster};

pub type Map<T> = BTreeMap<String, T>;
pub type Issues = Vec<Value>;

pub fn hash(data: &[u8]) -> String {
    format!("{:x}", Sha256::digest(data))
}

pub fn digest(t: &impl Serialize) -> String {
    // All keys are ordered strings, all values are data (no untagged executable paths).
    hash(&serde_json::to_vec(t).expect("serializable JSON data"))
}

pub fn is_sha(s: &str) -> bool {
    s.len() == 64 && s.bytes().all(|c| c.is_ascii_hexdigit() && !c.is_ascii_uppercase())
}

pub fn id(s: &str) -> bool {
    !s.is_empty() && s.len() <= 160 && s.bytes().all(|c| c.is_ascii_alphanumeric() || b"_-.".contains(&c))
}

pub fn issue(errors: &mut Issues, at: &str, code: &str) {
    errors.push(json!({"at":at,"reason":code}));
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct Item {
    pub kind: String,
    pub semantic: String,
    pub unit: String,
    pub value: Value,
    #[serde(default)]
    pub name: String,
    #[serde(default)]
    pub depends: Vec<String>,
}

impl Item {
    pub fn compatible(&self, other: &Self) -> bool {
        self.kind == other.kind && self.semantic == other.semantic && self.unit == other.unit
            && std::mem::discriminant(&self.value) == std::mem::discriminant(&other.value)
    }

    fn valid(&self) -> bool {
        let value_ok = match self.unit.as_str() {
            "ratio" => self.value.as_f64().is_some_and(|v| (0.0..=1.0).contains(&v)),
            "mm" | "m" => self.value.as_f64().is_some_and(|v| v >= 0.0),
            "bool" => self.value.is_boolean(),
            // Stable ID payloads for other adapters. They own interpretation.
            _ => !self.value.is_null(),
        };
        id(&self.kind) && id(&self.semantic) && id(&self.unit) && value_ok
            && self.depends.iter().all(|v| id(v))
            && self.depends.iter().collect::<BTreeSet<_>>().len() == self.depends.len()
    }
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct Port {
    pub kind: String,
    pub semantic: String,
    pub unit: String,
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct Definition {
    pub kind: String,
    pub id: String,
    pub revision: u64,
    pub name: String,
    pub items: Map<Item>,
    pub order: Vec<String>,
    #[serde(default)]
    pub inputs: Map<Port>,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Snapshot {
    pub definition: Definition,
    pub sha256: String,
}

#[derive(Clone, Default, Debug, PartialEq, Serialize, Deserialize)]
#[serde(rename_all="snake_case")]
pub enum Mode {
    #[default]
    Independent,
    Linked,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Site {
    pub mode: Mode,
    pub base: Snapshot,
    pub local: Definition,
    pub pins: Map<String>,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Link {
    pub id: String,
    pub kind: String,
    pub semantic: String,
    pub unit: String,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Binding {
    pub target: String,
    pub mapping_sha256: String,
    pub mask_site: String,
    pub inputs: Map<Link>,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Layer {
    pub id: String,
    pub after: String,
    pub item: Item,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Record {
    pub schema: String,
    pub instance_id: String,
    pub material: Site,
    pub mask: Site,
    pub binding: Binding,
    pub layers: Vec<Layer>,
    pub raster: Raster,
    pub events: Vec<Event>,
    pub payload: Map<Value>,
    pub rebindings: Vec<Rebinding>,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Rebinding {
    pub from: Binding,
    pub to: Binding,
    pub verified: Map<String>,
}

// Check the actual ordering *and* the graph. A forward reference is not
// necessarily a cycle. Kahn's traversal has bounded stack depth.
pub fn graph(kind: &str, order: &[String], items: &Map<Item>, errors: &mut Issues) {
    let index: BTreeMap<_,_> = order.iter().enumerate().map(|(i,k)| (k,i)).collect();
    if order.len() != items.len() || index.len() != items.len()
        || items.keys().any(|k| !index.contains_key(k)) {
        issue(errors, kind, "ORDER_MEMBERSHIP");
        return;
    }
    let mut indegree = vec![0usize; order.len()];
    let mut edges = vec![vec![]; order.len()];
    for (key, item) in items {
        let at = format!("{kind}.{key}");
        if !id(key) || !item.valid() {
            issue(errors, &at, "INVALID_FIELD");
        }
        let pos = index[key];
        for dep in &item.depends {
            if let Some(&src) = index.get(dep) {
                edges[src].push(pos);
                indegree[pos] += 1;
                if src >= pos {
                    issue(errors, &at, "DEPENDENCY_ORDER");
                }
            } else {
                errors.push(json!({"at":at,"reason":"ANCHOR_MISSING","id":dep}));
            }
        }
    }
    let mut roots: Vec<_> = (0..order.len()).filter(|&i| indegree[i]==0).collect();
    while let Some(i) = roots.pop() {
        for &target in &edges[i] {
            indegree[target] -= 1;
            if indegree[target] == 0 {
                roots.push(target);
            }
        }
    }
    if indegree.iter().any(|&n| n != 0) {
        issue(errors, kind, "DEPENDENCY_CYCLE");
    }
}

pub fn validate(def: &Definition, kind: &str, errors: &mut Issues) {
    if !matches!(kind, "material" | "mask") || def.kind != kind || !id(&def.id)
        || def.name.trim().is_empty() || def.revision == 0 || def.items.is_empty()
        || def.items.len() > 2048 || def.inputs.len() > 256
        || (kind == "material" && !def.inputs.is_empty()) {
        issue(errors, kind, "INVALID_DEFINITION");
        return;
    }
    for (k,v) in &def.inputs {
        if !id(k) || !id(&v.kind) || !id(&v.unit) || !id(&v.semantic) {
            issue(errors, k, "INVALID_PORT");
        }
    }
    graph(kind, &def.order, &def.items, errors);
}

pub fn check_snapshot(s: &Snapshot, kind: &str, errors: &mut Issues) {
    if s.sha256 != digest(&s.definition) {
        issue(errors, kind, "SOURCE_CONTENT_CHANGED");
    }
    validate(&s.definition, kind, errors);
}

fn validate_site(site: &Site, kind: &str, errors: &mut Issues) {
    check_snapshot(&site.base, kind, errors);
    let old = &site.base.definition;
    let local = &site.local;
    validate(local, kind, errors);
    if local.id != old.id || local.revision != old.revision || old.inputs != local.inputs
        || local.items.keys().ne(old.items.keys()) || local.name != old.name {
        issue(errors, kind, "LOCAL_IDENTITY_CHANGED");
    }
    for (key, item) in &local.items {
        if let Some(base) = old.items.get(key) {
            if !base.compatible(item) || base.name != item.name || base.depends != item.depends {
                issue(errors, &format!("{kind}.{key}"), "LOCAL_CONTRACT_CHANGED");
            }
        }
    }
    for (key,origin) in &site.pins {
        if !local.items.contains_key(key) || !id(origin) {
            issue(errors, key, "INVALID_PIN");
        }
    }
}

pub fn check_record(r: &Record, errors: &mut Issues) -> Definition {
    if r.schema != "surface.lineage.record.v1" || !id(&r.instance_id)
        || !id(&r.binding.target) || !is_sha(&r.binding.mapping_sha256)
        || r.payload.keys().any(|key| !id(key)) || r.layers.len() > 256 {
        issue(errors, "record", "INVALID_RECORD");
    }
    validate_site(&r.material, "material", errors);
    validate_site(&r.mask, "mask", errors);
    let mut full = r.material.local.clone();
    let mask = &r.mask.local;
    let b = &r.binding;
    let mut inserted = BTreeSet::new();
    for layer in &r.layers {
        let Some(pos) = full.order.iter().position(|k| k == &layer.after) else {
            issue(errors, &layer.id, "INSERTION_ANCHOR_MISSING");
            continue;
        };
        if full.items.contains_key(&layer.id) || !inserted.insert(&layer.after)
            || layer.item.kind != "layer" || !id(&layer.id) {
            issue(errors, &layer.id, "PRIVATE_LAYER_COLLISION");
            continue;
        }
        full.order.insert(pos+1, layer.id.clone());
        full.items.insert(layer.id.clone(), layer.item.clone());
    }
    if !r.layers.is_empty() {
        graph("expanded", &full.order, &full.items, errors);
    }
    let pos = |k: &str| full.order.iter().position(|key| key == k);
    match r.material.local.items.get(&b.mask_site) {
        Some(port) if port.kind == "mask_port" && port.semantic == mask.id && port.unit == "ratio" => (),
        _ => issue(errors, &b.mask_site, "MASK_INTERFACE_CHANGED"),
    }
    for (key, spec) in &mask.inputs {
        let at = format!("mask.inputs.{key}");
        let Some(link) = b.inputs.get(key) else {
            issue(errors, &at, if spec.kind == "anchor" {"ANCHOR_MISSING"} else {"INPUT_MISSING"});
            continue;
        };
        if !id(&link.id) || link.kind != spec.kind || link.semantic != spec.semantic || link.unit != spec.unit {
            issue(errors, &at, "INPUT_TYPE_CHANGED");
        }
        if spec.kind == "anchor" {
            match full.items.get(&link.id) {
                None => issue(errors, &at, "ANCHOR_MISSING"),
                Some(i) if i.kind != "anchor" || i.semantic != spec.semantic || i.unit != spec.unit =>
                    issue(errors, &at, "ANCHOR_CHANGED"),
                Some(_) if pos(&link.id) >= pos(&b.mask_site) => issue(errors, &at, "DEPENDENCY_ORDER"),
                _ => (),
            }
        }
    }
    for key in b.inputs.keys() {
        if !mask.inputs.contains_key(key) {
            issue(errors, key, "PORT_REMOVED");
        }
    }
    full
}
