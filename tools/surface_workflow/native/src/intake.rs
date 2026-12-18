use crate::{Result, sha};
use serde_json::{Value, json};
use std::{collections::HashSet, fs, io::{Cursor, Read}, path::{Path, PathBuf}};

pub fn routes() -> Value {
    json!({
        "pC":{"RGB":"paint.base_color"}, "pN":{"RGB":"paint.normal"},
        "pO":{"R":"paint.ao","G":"paint.roughness","B":"paint.metallic"},
        "pH":{"R":"paint.height"}, "sC":{"RGB":"steel.base_color"},
        "sN":{"RGB":"steel.normal"},
        "sO":{"R":"steel.ao","G":"steel.roughness","B":"steel.metallic"},
        "chip":{"R":"chip.exposure"}, "gM":{"R":"grip.coverage"},
        "gR":{"R":"grip.roughness"}
    })
}

fn leaf(v: &Value) -> Result<&str> {
    let s = v.as_str().unwrap_or("");
    if s.is_empty() || s.ends_with([' ', '.']) || s.contains(['\\','/',':','\0']) {
        return Err("unsafe file component".into());
    }
    Ok(s)
}

fn read(path: &Path) -> Result<Vec<u8>> {
    let meta = fs::symlink_metadata(path).map_err(|e|e.to_string())?;
    if !meta.is_file() || meta.len() > 64*1024*1024 {
        return Err("expected local PNG <=64 MiB".into());
    }
    let mut bytes = Vec::with_capacity(meta.len() as usize);
    fs::File::open(path).and_then(|f| f.take(meta.len()+1).read_to_end(&mut bytes))
        .map_err(|e|e.to_string())?;
    if bytes.len() != meta.len() as usize {return Err("input changed during read".into())}
    Ok(bytes)
}

pub fn bind(path: &Path, spec: &Value) -> Result<Value> {
    let uv = spec["sampling"]["uv"].as_str().unwrap_or("");
    let size = &spec["sampling"]["size_px"];
    let dim = |i:usize| size[i].as_u64().unwrap_or(0);
    if spec["schema"] != "surface.intake.draft1" || uv.trim().is_empty() || uv.len()>63
        || uv.contains('\0') || size.as_array().map(Vec::len) != Some(2)
        || !(1..=4096).contains(&dim(0)) || !(1..=4096).contains(&dim(1))
        || spec["sampling"]["tile"] != 1001 || spec["sampling"]["filter"] != "linear"
        || spec["sampling"]["extension"] != "extend" || spec["normal"]["basis_uv"] != uv
        || spec["normal"]["space"] != "tangent" || spec["normal"]["green"] != "+Y"
        || spec["height"] != json!({"zero":0.5,"metres_per_unit":0.0004,"mode":"bump_once"})
        || spec["policy"] != json!({"required_routes":14,"ao":"separate",
            "duplicate_destination":"block","grip_initial_strength":0}) {
        return Err("incompatible mapping, dimensions, normal, height or policy".into());
    }
    let rows = spec["images"].as_array().ok_or("images required")?;
    if rows.len() != 10 {return Err("exactly ten input maps required".into())}
    let parent = path.parent().ok_or("intake parent")?;
    let root = parent.join(leaf(&spec["root"])?);
    if !root.is_dir() || root.canonicalize().map_err(|e|e.to_string())?.parent()
            != Some(parent.canonicalize().map_err(|e|e.to_string())?.as_path()) {
        return Err("image directory must be beside intake".into());
    }
    let mut files = json!({});
    let mut paths = json!({});
    let mut names = HashSet::new();
    for entry in spec["unbound"].as_array().ok_or("declare unbound list")? {
        if entry["allow_material_height"] != false || entry.get("routes").is_some() {
            return Err("unresolved depth cannot drive the material".into());
        }
        names.insert(leaf(&entry["file"])?.to_lowercase());
    }
    let expected = routes();
    for row in rows {
        let id = row["id"].as_str().ok_or("missing id")?;
        let file = leaf(&row["file"])?;
        let role = if matches!(id,"pC"|"sC") {"sRGB"} else {"Non-Color"};
        let bits = if id=="pH" {16} else {8};
        if expected.get(id).is_none() || files.get(id).is_some()
            || !names.insert(file.to_lowercase()) || !file.to_lowercase().ends_with(".png")
            || row["role"] != role || row["bits"] != bits || row["routes"] != expected[id]
            || row.as_object().map(|r|r.len()) != Some(5) {
            return Err(format!("duplicate or incompatible input: {id}"));
        }
        let p = root.join(file);
        files[id] = json!(sha(&read(&p).map_err(|e|format!("{id}: {e}"))?));
        paths[id] = json!(p);
    }
    Ok(json!({"files":files,"paths":paths,"spec":spec}))
}

fn decode(data: &[u8], id: &str, wh: &Value) -> Result<Value> {
    let mut reader = png::Decoder::new(Cursor::new(data)).read_info().map_err(|e|e.to_string())?;
    let info = reader.info();
    let channels = info.color_type.samples();
    if info.width != wh[0].as_u64().unwrap_or(0) as u32
        || info.height != wh[1].as_u64().unwrap_or(0) as u32
        || info.interlaced || info.animation_control.is_some() || info.trns.is_some()
        || info.bit_depth as u8 != if id=="pH" {16} else {8}
        || info.color_type == png::ColorType::Indexed
        || (channels < 3 && !matches!(id,"pH"|"gM"|"gR"|"chip")) {
        return Err("dimensions, channels, bit depth or encoding do not match".into());
    }
    let mut buf = vec![0;reader.output_buffer_size().ok_or("PNG size overflow")?];
    let frame = reader.next_frame(&mut buf).map_err(|e| e.to_string())?;
    reader.finish().map_err(|e|e.to_string())?;
    let mask = if matches!(id,"chip"|"gM") {
        let mut hist = [0u64;3];
        for p in buf[..frame.buffer_size()].chunks_exact(channels) {
            hist[match p[0] {0=>0,255=>2,_=>1}]+=1;
        }
        json!(hist)
    } else {Value::Null};
    Ok(json!({"decoded_sha256":sha(&buf[..frame.buffer_size()]),"channels":channels,
        "mask_zero_partial_full":mask}))
}

pub fn freeze(binding: &Value) -> Result<Value> {
    if binding.is_null() {return Ok(Value::Null)}
    let size = &binding["spec"]["sampling"]["size_px"];
    let mut stats = json!({});
    for (id, path) in binding["paths"].as_object().ok_or("expected binding")? {
        let data = read(&PathBuf::from(path.as_str().ok_or("missing file")?))?;
        if binding["files"][id] != sha(&data) {return Err(format!("input changed: {id}"))}
        stats[id] = decode(&data,id,size).map_err(|e|format!("{id}: {e}"))?;
    }
    Ok(stats)
}

pub(crate) fn bounded_png(item: &Value) -> Result<Vec<u8>> {
    let bytes = read(Path::new(item["path"].as_str().ok_or("missing image path")?))?;
    if item["sha256"]!=sha(&bytes) {return Err("image digest mismatch".into())}
    Ok(bytes)
}

pub fn evidence(images:&Value) -> Result<Value> {
    let rows=images.as_array().ok_or("observation images required")?;
    if !(1..=32).contains(&rows.len()) {return Err("unexpected image count".into())}
    let mut sizes=Vec::new();
    for item in rows {
        let data=bounded_png(item)?;
        let mut reader=png::Decoder::new(Cursor::new(data)).read_info().map_err(|e|e.to_string())?;
        let i=reader.info();
        if !(16..=4096).contains(&i.width) || !(16..=4096).contains(&i.height)
            || i.animation_control.is_some() {return Err("invalid review dimensions".into())}
        sizes.push([i.width,i.height]);
        let mut buf=vec![0; reader.output_buffer_size().ok_or("PNG too large")?];
        reader.next_frame(&mut buf).map_err(|e|e.to_string())?;
        reader.finish().map_err(|e|e.to_string())?;
    }
    Ok(json!(sizes))
}

// Derive the entire expected RGBA buffer independently of Blender's packer.
// PNG rows start at the top. Surface points and Blender's buffer start at the bottom.
pub fn mask(input:&Value) -> Result<Value> {
    let data=bounded_png(&input["file"])?;
    let mut reader=png::Decoder::new(Cursor::new(data)).read_info().map_err(|e|e.to_string())?;
    let i=reader.info();
    let (w,h,n)=(i.width as usize,i.height as usize,i.color_type.samples());
    if w>4096 || h>4096 || i.bit_depth!=png::BitDepth::Eight || i.color_type==png::ColorType::Indexed
        || i.trns.is_some() {return Err("expected plain 8-bit mask".into())}
    let mut buf=vec![0; reader.output_buffer_size().ok_or("mask too large")?];
    reader.next_frame(&mut buf).map_err(|e|e.to_string())?;
    reader.finish().map_err(|e|e.to_string())?;
    let mut rgba=Vec::with_capacity(w*h*4);
    for row in buf.chunks_exact(w*n).rev() {
        for p in row.chunks_exact(n) {
            match n {
                1=>rgba.extend_from_slice(&[p[0],p[0],p[0],255]),
                2=>rgba.extend_from_slice(&[p[0],p[0],p[0],p[1]]),
                3=>rgba.extend_from_slice(&[p[0],p[1],p[2],255]),
                _=>rgba.extend_from_slice(p)
            }
        }
    }
    for p in input["points"].as_array().ok_or("points required")? {
        let x=p["x"].as_u64().ok_or("x")? as usize;
        let y=p["y"].as_u64().ok_or("y")? as usize;
        let value=p["value"].as_f64().ok_or("value")?;
        if x>=w || y>=h || !(0.0..=1.0).contains(&value) {return Err("point out of range".into())}
        let start=(y*w+x)*4;
        rgba[start..start+3].fill((value*255.0+0.5) as u8);
    }
    Ok(json!(sha(&rgba)))
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn paths_and_routes() {
        for s in ["..","c:tmp","/a","..\\b","a."] {assert!(leaf(&json!(s)).is_err())}
        let r=routes();
        let names:HashSet<_>=r.as_object().unwrap().values()
            .flat_map(|v|v.as_object().unwrap().values()).collect();
        assert_eq!(names.len(),14);
    }
    #[test]
    fn bad_png() {assert!(decode(b"broken","pH",&json!([16,16])).is_err())}
}
