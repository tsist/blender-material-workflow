//! Scalar, top-down PNG storage; user coordinates count pixel centres from bottom left.
use crate::{Result, intake, recipe, sha};
use png::{BitDepth, ColorType};
use serde::Deserialize;
use serde_json::{Value, json};
use std::{collections::BTreeSet, fs::OpenOptions, io::{Cursor, Write}};

type Point = [i64; 2];

#[derive(Deserialize)]
#[serde(rename_all = "lowercase")]
enum Mode { Add, Subtract }

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Stroke {
    id: String,
    mode: Mode,
    points: Vec<Point>,
    radius: i64,
    amount: u16,
    #[serde(default)]
    feather: i64,
}

struct Plane {
    size: Point,
    depth: BitDepth,
    raw: Vec<u8>,
}

fn decode(item: &Value) -> Result<Plane> {
    recipe::local(item["path"].as_str().ok_or("missing mask path")?, "png")?;
    let bytes = intake::bounded_png(item)?;
    let mut reader = png::Decoder::new(Cursor::new(bytes)).read_info().map_err(|e|e.to_string())?;
    let i = reader.info();
    let size = [i.width as i64, i.height as i64];
    let depth = i.bit_depth;
    if size.iter().any(|v| !(1..=4096).contains(v)) || i.color_type != ColorType::Grayscale
        || !matches!(depth, BitDepth::Eight | BitDepth::Sixteen) || i.trns.is_some()
        || i.interlaced || i.animation_control.is_some() {
        return Err("expected static grayscale 8/16-bit PNG <=4096, no alpha or interlace".into());
    }
    let mut raw = vec![0; reader.output_buffer_size().ok_or("oversized PNG")?];
    reader.next_frame(&mut raw).map_err(|e|e.to_string())?;
    reader.finish().map_err(|e|e.to_string())?;
    Ok(Plane {size, depth, raw})
}

fn encode(plane: &Plane) -> Result<Vec<u8>> {
    let mut png = Vec::new();
    let [w,h] = plane.size;
    let mut enc = png::Encoder::new(&mut png, w as u32, h as u32);
    enc.set_color(ColorType::Grayscale);
    enc.set_depth(plane.depth);
    let mut writer = enc.write_header().map_err(|e|e.to_string())?;
    writer.write_image_data(&plane.raw).map_err(|e|e.to_string())?;
    writer.finish().map_err(|e|e.to_string())?;
    Ok(png)
}

// Exact squared distance to a closed line segment, as a rational number.
// All coordinates are validated as 0..4095 before any arithmetic.
fn distance([x,y]:Point, [a,b]:Point, [c,d]:Point) -> (i64,i64) {
    let (dx,dy) = (c-a,d-b);
    let length2 = dx*dx + dy*dy;
    let dot = (x-a)*dx + (y-b)*dy;
    if dot <= 0 { return ((x-a).pow(2)+(y-b).pow(2),1); }
    if dot >= length2 { return ((x-c).pow(2)+(y-d).pow(2),1); }
    (((x-a)*dy-(y-b)*dx).pow(2), length2)
}

fn dose(s: &Stroke, p: Point, a: Point, b: Point) -> u16 {
    let (n,d) = distance(p,a,b);
    if n > s.radius.pow(2)*d {return 0}
    if s.feather == 0 {return s.amount}
    // Floor sqrt at 1/256 pixel, with a single rounded integer blend.
    let dst = ((n as u128 * 65536 / d as u128).isqrt()) as i64;
    let span = s.feather*256;
    let weight = (s.radius*256 - dst).min(span);
    ((s.amount as i64 * weight + span/2)/span) as u16
}

fn codes(raw: &[u8], depth: BitDepth) -> Vec<u16> {
    if depth == BitDepth::Eight {return raw.iter().map(|&c|c as u16).collect()}
    raw.chunks_exact(2).map(|p| u16::from_be_bytes([p[0],p[1]])).collect()
}

fn paint(plane:&mut Plane, locked:&[bool], strokes:&[Stroke], undo:&[String]) -> Result<Value> {
    let [w,h] = plane.size;
    let mut pixels = codes(&plane.raw,plane.depth);
    let max = if plane.depth == BitDepth::Eight {255} else {65535};
    let mut skip = BTreeSet::new();
    let mut seen = BTreeSet::new();
    if !(1..=256).contains(&strokes.len()) || undo.iter().any(|id| !skip.insert(id)) {
        return Err("expected 1..256 strokes and unique undo ids".into())
    }
    let mut history = vec![];
    let mut budget = 128_000_000_i64;
    let mut coverage = vec![0u16; pixels.len()];
    let mut touched: Vec<u32> = Vec::new();
    for s in strokes {
        if !seen.insert(&s.id) || !(1..=48).contains(&s.id.len()) ||
            !s.id.bytes().all(|b|b.is_ascii_alphanumeric() || b"_-.".contains(&b)) ||
            !(1..=4096).contains(&s.radius) || !(0..=s.radius).contains(&s.feather) ||
            !(1..=max).contains(&s.amount) || !(1..=4096).contains(&s.points.len()) ||
            s.points.iter().any(|&[x,y]| !(0..w).contains(&x) || !(0..h).contains(&y)) {
            return Err("invalid stroke id, amount, radius, feather or points".into())
        }
        let disabled = skip.remove(&s.id);
        let (mut changed, mut blocked) = (0,0);
        // Max coverage over all capsules in one stroke. Duplicate vertices,
        // corners and self-intersections must never receive a double dose.
        for j in 0..s.points.len().saturating_sub(1).max(1) {
            let a = s.points[j];
            let b = s.points[(j+1).min(s.points.len()-1)];
            let span = |k:usize, limit:i64| ((a[k].min(b[k])-s.radius).max(0),
                                            (a[k].max(b[k])+s.radius).min(limit-1));
            let (x0,x1) = span(0,w);
            let (y0,y1) = span(1,h);
            budget -= (x1-x0+1)*(y1-y0+1);
            if budget < 0 {return Err("stroke work budget exceeded".into())}
            if disabled {continue}
            for y in y0..=y1 {
                for x in x0..=x1 {
                    let i = ((h-1-y)*w+x) as usize;
                    let amount = dose(s,[x,y],a,b);
                    if amount > coverage[i] {
                        if coverage[i] == 0 {touched.push(i as u32)}
                        coverage[i] = amount;
                    }
                }
            }
        }
        for index in touched.drain(..) {
            let i = index as usize;
            let amount = std::mem::take(&mut coverage[i]);
            if locked[i] {blocked += 1; continue}
            let before = pixels[i];
            pixels[i] = match s.mode {
                Mode::Add => before.saturating_add(amount).min(max),
                Mode::Subtract => before.saturating_sub(amount),
            };
            if pixels[i] != before {changed += 1}
        }
        history.push(json!({"id":s.id,"undone":disabled,"changed":changed,"blocked":blocked}));
    }
    if !skip.is_empty() {return Err("unknown undo id".into())}
    let source = sha(&plane.raw);
    let (mut raised, mut lowered) = (0,0);
    let step = plane.depth as usize / 8;
    for (i,p) in plane.raw.chunks_exact_mut(step).enumerate() {
        let old = if step == 1 {p[0] as u16} else {u16::from_be_bytes([p[0],p[1]])};
        if old == pixels[i] {continue}
        if locked[i] {return Err("protected pixel changed".into())}
        if old < pixels[i] {raised += 1} else {lowered += 1}
        p.copy_from_slice(&pixels[i].to_be_bytes()[2-step..]);
    }
    Ok(json!({"size_px":[w,h],"bits":plane.depth as u8,"history":history,
        "protected":locked.iter().filter(|f|**f).count(),"violations":0,
        "changed":raised+lowered,"raised":raised,"lowered":lowered,
        "before_pixels_sha256":source,"pixels_sha256":sha(&plane.raw)}))
}

pub fn run(input:&Value) -> Result<Value> {
    let body = &input["body"];
    let mut plane = decode(&body["source"])?;
    let locked = if let Some(item) = body.get("protect") {
        let mask = decode(item)?;
        if mask.size != plane.size || mask.raw.iter().all(|&c| c==0) {
            return Err("expected nonempty same-grid protection".into())
        }
        mask.raw.chunks_exact(mask.depth as usize/8).map(|p|p.iter().any(|&c| c!=0)).collect()
    } else {vec![false; (plane.size[0]*plane.size[1]) as usize]};
    let strokes:Vec<Stroke> = serde_json::from_value(body["strokes"].clone()).map_err(|e|e.to_string())?;
    let undo:Vec<String> = serde_json::from_value(body["undo"].clone()).map_err(|e|e.to_string())?;
    let mut report = paint(&mut plane,&locked,&strokes,&undo)?;
    let bytes = if report["changed"] == 0 {intake::bounded_png(&body["source"])?} else {encode(&plane)?};
    report["sha256"] = json!(sha(&bytes));
    if let Some(path) = input.get("output") {
        let p = path.as_str().ok_or("expected output path")?;
        recipe::local(p, "png")?;
        let mut file = OpenOptions::new().create_new(true).write(true).open(p).map_err(|e|e.to_string())?;
        file.write_all(&bytes).and_then(|_|file.sync_all()).map_err(|e|e.to_string())?;
    }
    Ok(report)
}

#[cfg(test)]
mod tests {
    use super::*;
    fn stroke() -> Stroke {
        Stroke {id:"one".into(),mode:Mode::Add,points:vec![[0,0],[4,0],[0,0]],radius:1,amount:60,feather:0}
    }
    #[test]
    fn origin_capsules_guard_and_undo() {
        let mut plane = Plane {size:[5,3],depth:BitDepth::Eight,raw:vec![10;15]};
        let mut locked = vec![false;15];
        locked[12] = true;
        let report = paint(&mut plane,&locked,&[stroke()],&[]).unwrap();
        assert_eq!(report["raised"],9);
        assert_eq!(report["history"][0]["blocked"],1);
        assert_eq!(&plane.raw[..5], &[10;5]);
        assert_eq!(&plane.raw[10..], &[70,70,10,70,70]);
        paint(&mut plane,&locked,&[stroke()],&["one".into()]).unwrap();
        assert_eq!(&plane.raw[10..], &[70,70,10,70,70]);
        assert!(paint(&mut plane,&locked,&[stroke()],&["missing".into()]).is_err());
    }
    #[test]
    fn soft_round_16bit_rounding_and_clamping() {
        let mut plane = Plane {size:[3,1],depth:BitDepth::Sixteen,raw:vec![0,10,0,200,0,250]};
        let s = Stroke {mode:Mode::Subtract,amount:101,feather:2,radius:2,points:vec![[0,0]],..stroke()};
        paint(&mut plane,&[false;3],&[s],&[]).unwrap();
        assert_eq!(&plane.raw, &[0,0,0,149,0,250]);
    }
}
