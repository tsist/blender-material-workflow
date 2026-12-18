use serde_json::json;
use std::io::{self, Read};

fn main() {
    const LIMIT: u64 = 64 << 20;
    let mut data = Vec::new();
    let reply = io::stdin().take(LIMIT+1).read_to_end(&mut data)
        .map_err(|e| e.to_string()).and_then(|n| {
            if n > LIMIT as usize { return Err("64 MiB input limit".into()); }
            let v = serde_json::from_slice(&data).map_err(|e| e.to_string())?;
            surface_grip::execute(&v)
        });
    match reply {
        Ok(v) => println!("{}", json!({"ok":true,"data":v})),
        Err(e) => { println!("{}", json!({"ok":false,"error":e})); std::process::exit(1); }
    }
}
