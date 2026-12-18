//! Local stdin harness. Library callers pass a parsed Value with unique JSON keys.
use serde_json::{Value,json};
use std::io::{self,Read};

fn run()->Result<Value,String>{
    let mut data=Vec::new();
    io::stdin().take(1_048_577).read_to_end(&mut data).map_err(|e|e.to_string())?;
    if data.len()>1_048_576 {return Err("request too large".into());}
    // Deserialize the typed envelope directly. Reject duplicate object keys before
    // serde_json::Value can silently collapse them to the last entry.
    surface_layers::from_bytes(&data)
}
fn main(){
    match run(){
        Ok(data)=>println!("{}",json!({"ok":true,"data":data})),
        Err(error)=>{println!("{}",json!({"ok":false,"error":error})); std::process::exit(1);}
    }
}
