//! Test bridge. One UTF-8 request on stdin, one result on stdout.
use std::io::{self, Read};

fn run() -> Result<(), String> {
    let mut data = Vec::new();
    io::stdin().take(32 * 1024 * 1024 + 1).read_to_end(&mut data).map_err(|e| e.to_string())?;
    if data.len() > 32 * 1024 * 1024 {
        return Err("request too large".into());
    }
    let input = serde_json::from_slice(&data).map_err(|e| e.to_string())?;
    let result = surface_lineage::execute(&input)?;
    serde_json::to_writer(io::stdout().lock(), &result).map_err(|e| e.to_string())
}

fn main() {
    if let Err(err) = run() {
        eprintln!("{err}");
        std::process::exit(2);
    }
}
