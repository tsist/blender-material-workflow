//! One bounded request per process. No Blender ABI or writable project state.
use serde_json::{Value, json};
use sha2::{Digest, Sha256};
use std::{io::{self, Read}, time::Instant};

mod intake;
mod recipe;
mod compose;
mod revision;
mod strokes;
mod procedural;
mod tile_author;
type Result<T> = std::result::Result<T, String>;

fn sha(bytes: &[u8]) -> String {
    format!("{:x}", Sha256::digest(bytes))
}

fn dispatch(input: Value) -> Result<Value> {
    match input["op"].as_str() {
        Some("describe") => Ok(json!({"abi":1,"version":env!("CARGO_PKG_VERSION"),
            "tile_author":1,"preset":"mask.grip.coverage.v1","routes":intake::routes()})),
        Some("prepare") if input["request"]["schema"]=="surface.request.v2" =>
            compose::prepare(&input["request"]),
        Some("prepare") => recipe::prepare(input["request"].clone(), input["intake"].clone()),
        Some("layers") => surface_layers::execute(&input["body"]),
        Some("grip") => surface_grip::execute(&input["body"]),
        Some("lineage") => surface_lineage::execute(&input["body"]),
        Some("raster") => compose::raster(&input["image"]),
        Some("procedural") => procedural::compile(input["body"].clone()),
        Some("strokes") => strokes::run(&input),
        Some("revision") => revision::run(&input),
        Some("tile-author") => tile_author::run(&input["body"]),
        Some("freeze") => intake::freeze(&input["binding"]),
        Some("mask") => intake::mask(&input),
        Some("evidence") => intake::evidence(&input["images"]),
        Some("compare") if input["plan"]["request"]["schema"]=="surface.request.v2" =>
            compose::compare(&input),
        Some("compare") => recipe::compare(&input),
        _ => Err("unknown native operation".into()),
    }
}

fn main() {
    let now = Instant::now();
    let mut bytes = Vec::new();
    let result = io::stdin().take(32 * 1024 * 1024 + 1).read_to_end(&mut bytes)
        .map_err(|e|e.to_string())
        .and_then(|n| if n > 32*1024*1024 {Err("protocol limit".into())}
            else {serde_json::from_slice(&bytes).map_err(|e|e.to_string())})
        .and_then(dispatch);
    let mut reply = match result {
        Ok(data) => json!({"ok":true,"data":data}),
        Err(error) => json!({"ok":false,"error":error}),
    };
    reply["elapsed_us"] = json!(now.elapsed().as_micros());
    println!("{reply}");
}
