//! Authoring data is separate from the derived 8-bit coverage. A zero public
//! strength never flattens the author raster. No attempt to infer freehand history.
use crate::model::{Record, hash, id, is_sha};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::collections::BTreeSet;

#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Raster {
    pub width: usize,
    pub height: usize,
    pub source_sha256: String,
    pub base_hex: String,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Point {
    pub x: usize,
    pub y: usize,
    pub value: u8,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Event {
    pub id: String,
    pub op: String,
    #[serde(default)]
    pub points: Vec<Point>,
    #[serde(default)]
    pub target: String,
    #[serde(default)]
    pub payload: Value,
}

fn hex(bytes: &[u8]) -> String {
    const CHARS: &[u8] = b"0123456789abcdef";
    let mut s = String::with_capacity(bytes.len()*2);
    for &b in bytes {
        s.push(CHARS[(b >> 4) as usize] as char);
        s.push(CHARS[(b & 15) as usize] as char);
    }
    s
}

pub fn evaluate(r: &Record) -> Result<Value, &'static str> {
    let source = &r.raster;
    let (w,h) = (source.width, source.height);
    if !(1..=4096).contains(&w) || !(1..=4096).contains(&h) || w*h > 4_194_304
        || !is_sha(&source.source_sha256) || source.base_hex.len() != w*h*2
        || !source.base_hex.is_ascii() || r.events.len() > 32768 {
        return Err("INVALID_RASTER");
    }
    let covers = source.base_hex.as_bytes().chunks_exact(2).map(|pair| {
        let nibble = |v:u8| (v as char).to_digit(16).ok_or("INVALID_RASTER");
        Ok((nibble(pair[0])? * 16 + nibble(pair[1])?) as u8)
    }).collect::<Result<Vec<_>,&str>>()?;
    let mut seen = BTreeSet::new();
    let mut active: Vec<&Event> = vec![];
    let mut redo: Vec<&Event> = vec![];
    for event in &r.events {
        if !id(&event.id) || !seen.insert(&event.id) {
            return Err("DUPLICATE_EVENT");
        }
        match event.op.as_str() {
            "add" | "erase" if event.target.is_empty() && !event.points.is_empty() => {
                let mut coords = BTreeSet::new();
                for p in &event.points {
                    if p.x >= w || p.y >= h || !coords.insert((p.x,p.y)) {
                        return Err("INVALID_TEXEL");
                    }
                }
                active.push(event);
                redo.clear();
            }
            "undo" | "redo" if event.points.is_empty() => {
                let (from, to) = if event.op == "undo" {(&mut active, &mut redo)} else {(&mut redo, &mut active)};
                let previous = from.pop().ok_or("HISTORY_MISMATCH")?;
                if previous.id != event.target {
                    return Err("HISTORY_MISMATCH");
                }
                to.push(previous);
            }
            _ => return Err("INVALID_EVENT"),
        }
    }
    let mut added = vec![0u8;w*h];
    let mut erased = vec![0u8;w*h];
    for stroke in &active {
        let plane = if stroke.op == "add" {&mut added} else {&mut erased};
        for point in &stroke.points {
            plane[point.y*w + point.x] = point.value;
        }
    }
    let gain = match r.mask.local.items.get("coverage_scale") {
        None => 1.0,
        Some(g) if g.unit == "ratio" && g.semantic == "coverage_scale" =>
            g.value.as_f64().ok_or("INVALID_GAIN")?,
        _ => return Err("INVALID_GAIN"),
    };
    let actual: Vec<u8> = (0..w*h).map(|i| {
        let weighted = (covers[i] as f64 * gain).max(added[i] as f64);
        (weighted * (255-erased[i]) as f64 / 255.0).round() as u8
    }).collect();
    Ok(json!({"coverage_hex":hex(&actual),"coverage_sha256":hash(&actual),
        "base_sha256":hash(&covers),"add_sha256":hash(&added),"erase_sha256":hash(&erased),
        "active":active.iter().map(|event| &event.id).collect::<Vec<_>>()}))
}
