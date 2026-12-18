use std::io::{self, Read};
use serde_json::json;
fn main() {
    let mut bytes=Vec::new();
    let result=io::stdin().take(32*1024*1024+1).read_to_end(&mut bytes)
        .map_err(|e|e.to_string())
        .and_then(|n| if n>32*1024*1024 {Err("size limit".into())}
                       else {serde_json::from_slice(&bytes).map_err(|e|e.to_string())})
        .and_then(surface_rebind::execute)
        .unwrap_or_else(|why|json!({"state":"blocked","reason":why}));
    println!("{result}");
}
