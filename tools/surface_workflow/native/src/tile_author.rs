//! Periodic tile authoring. All coordinates are decoded PNG pixels, starting at top left.
//! Readers keep native sample codes, including the low byte of 16-bit channels.
use crate::recipe;
use png::{BitDepth, ColorType};
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::{
    fs::{self, File, OpenOptions},
    io::{self, BufReader, Read, Seek, Write},
    path::{Component, Path},
};

type Checked<T> = Result<T, Box<dyn std::error::Error>>;
type Size = [usize; 2];
type Format = (ColorType, BitDepth);
const MASK: Format = (ColorType::Grayscale, BitDepth::Eight);
const MAX_BYTES: u64 = 160 << 20;

fn fields(v: &Value, names: &[&str]) -> Checked<()> {
    if !v.as_object().is_some_and(|m| m.len() == names.len() && names.iter().all(|k| m.contains_key(*k))) {
        return Err(format!("expected exactly {}", names.join(", ")).into());
    }
    Ok(())
}

fn local_png(v: &Value) -> Checked<&Path> {
    let name = v.as_str().ok_or("expected PNG path")?;
    recipe::local(name, "png")?;
    let path = Path::new(name);
    if path.components().any(|part| part == Component::ParentDir) {
        return Err("parent traversal is not allowed".into());
    }
    // Reject indirect paths (including Windows junctions) for all inputs and job outputs.
    for ancestor in path.ancestors().skip(1) {
        let meta = fs::symlink_metadata(ancestor)?;
        if !meta.is_dir() || indirect(&meta) {
            return Err("expected a direct local directory".into());
        }
    }
    Ok(path)
}

#[cfg(windows)]
fn indirect(meta: &fs::Metadata) -> bool {
    use std::os::windows::fs::MetadataExt;
    meta.file_attributes() & 0x400 != 0 // FILE_ATTRIBUTE_REPARSE_POINT
}

#[cfg(not(windows))]
fn indirect(meta: &fs::Metadata) -> bool {
    meta.is_symlink()
}

fn file_hash(file: &mut File) -> Checked<String> {
    let bytes = file.metadata()?.len();
    if bytes > MAX_BYTES {
        return Err("PNG exceeds 160 MiB".into());
    }
    file.rewind()?;
    let mut hash = Sha256::new();
    if io::copy(&mut file.take(bytes + 1), &mut hash)? != bytes {
        return Err("file changed during read".into());
    }
    file.rewind()?;
    Ok(format!("{:x}", hash.finalize()))
}

struct Image {
    reader: png::Reader<BufReader<File>>,
    fmt: Format,
    stride: usize,
}

impl Image {
    fn open(item: &Value, size: Size, expected: Option<Format>) -> Checked<Self> {
        fields(item, &["path", "sha256"])?;
        let path = local_png(&item["path"])?;
        let meta = fs::symlink_metadata(path)?;
        if !meta.is_file() || indirect(&meta) {
            return Err("expected a regular local PNG".into());
        }
        let mut opt = File::options();
        #[cfg(windows)] {
            use std::os::windows::fs::OpenOptionsExt;
            opt.share_mode(1); // deny writes and deletion through the decode
        }
        let mut file = opt.read(true).open(path)?;
        if item["sha256"] != file_hash(&mut file)? {
            return Err("tile image digest mismatch".into());
        }
        let mut dec = png::Decoder::new(BufReader::new(file));
        dec.set_limits(png::Limits { bytes: 2 << 20 });
        dec.set_ignore_text_chunk(true);
        dec.set_ignore_iccp_chunk(true);
        dec.ignore_checksums(false);
        // Check IHDR before the decoder allocates unfiltering rows.
        let h = dec.read_header_info()?;
        let fmt = (h.color_type, h.bit_depth);
        if [h.width as usize, h.height as usize] != size || h.interlaced
            || !matches!(fmt.0, ColorType::Grayscale | ColorType::Rgb)
            || !matches!(fmt.1, BitDepth::Eight | BitDepth::Sixteen)
            || expected.is_some_and(|f| f != fmt) {
            return Err("tile dimensions, bit depth or PNG type mismatch".into());
        }
        let reader = dec.read_info()?;
        let info = reader.info();
        if info.trns.is_some() || info.animation_control.is_some() || info.frame_control.is_some() {
            return Err("expected an opaque static tile".into());
        }
        let stride = fmt.0.samples() * (fmt.1 as usize / 8);
        Ok(Self { reader, fmt, stride })
    }

    fn row(&mut self) -> Checked<&[u8]> {
        Ok(self.reader.next_row()?.ok_or("short PNG")?.data())
    }

    fn finish(mut self) -> Checked<()> {
        if self.reader.next_row()?.is_some() {
            return Err("unexpected PNG rows".into());
        }
        self.reader.finish()?;
        Ok(())
    }
}

struct Mask {
    plane: Image,
    pixels: usize,
}

impl Mask {
    fn open(item: &Value, size: Size) -> Checked<Self> {
        Ok(Self { plane: Image::open(item, size, Some(MASK))?, pixels: 0 })
    }

    fn row(&mut self) -> Checked<&[u8]> {
        let row = self.plane.row()?;
        for v in row {
            match v {
                0 => {}
                255 => self.pixels += 1,
                _ => return Err("mask must contain only 0 and 255".into()),
            }
        }
        Ok(row)
    }

    fn finish(self, [w,h]: Size) -> Checked<usize> {
        self.plane.finish()?;
        if self.pixels == 0 || self.pixels == w*h {
            return Err("mask has an empty selection or an empty protected region".into());
        }
        Ok(self.pixels)
    }
}

fn mask(body: &Value, size @ [w,h]: Size) -> Checked<Value> {
    fields(body, &["op","size","mask","cell"])?;
    let cell: Option<[usize;4]> = serde_json::from_value(body["cell"].clone())?;
    let [x0,y0,cw,ch] = cell.unwrap_or([0,0,w,h]);
    if x0 >= w || y0 >= h || !(1..=w).contains(&cw) || !(1..=h).contains(&ch) {
        return Err("invalid periodic cell".into());
    }
    let mut mask = Mask::open(&body["mask"], size)?;
    let mut first = None;
    let mut edges = [0usize;4];
    for y in 0..h {
        for (x,&v) in mask.row()?.iter().enumerate() {
            if v == 0 { continue; }
            if (w+x-x0)%w >= cw || (h+y-y0)%h >= ch {
                return Err(format!("mask leaves periodic cell at [{x},{y}]").into());
            }
            first.get_or_insert([x,y]);
            edges[0] += usize::from(x == 0);
            edges[1] += usize::from(x == w-1);
            edges[2] += usize::from(y == 0);
            edges[3] += usize::from(y == h-1);
        }
    }
    let pixels = mask.finish(size)?;
    Ok(json!({"pixels":pixels,"first":first,"edges":edges}))
}

fn compare(body: &Value, size @ [w,h]: Size) -> Checked<Value> {
    // A positive/negative delta is a minimum change in that direction. Zero means exact.
    // These are observations supplied with the plan, never inferred from resulting pixels.
    let mut samples: Vec<(usize,usize,usize,i32)> = if let Some(points) = body.get("samples") {
        fields(body, &["op","size","before","after","allow","samples"])?;
        serde_json::from_value(points.clone())?
    } else {
        fields(body, &["op","size","before","after","allow"])?;
        Vec::new()
    };
    let mut a = Image::open(&body["before"], size, None)?;
    let mut b = Image::open(&body["after"], size, Some(a.fmt))?;
    if samples.len()>256 || samples.iter().any(|&(x,y,c,d)| x>=w || y>=h ||
            c>=a.fmt.0.samples() || !(-65535..=65535).contains(&d)) {
        return Err("invalid expected sample".into());
    }
    samples.sort_unstable_by_key(|p|p.1);
    let mut pending = samples.into_iter().peekable();
    let mut allow = if body["allow"].is_null() { None } else { Some(Mask::open(&body["allow"], size)?) };
    let (stride, depth) = (a.stride, a.fmt.1);
    let (mut changed, mut violations, mut peak) = (0usize, 0usize, 0u16);
    let (mut first, mut first_violation) = (None, None);
    for y in 0..h {
        let (p,q) = (a.row()?, b.row()?);
        let ok = allow.as_mut().map(Mask::row).transpose()?;
        while pending.peek().is_some_and(|s| s.1 == y) {
            let (x,_,c,expected) = pending.next().unwrap();
            let code = |row: &[u8]| -> i32 {
                if depth == BitDepth::Eight { return row[x*stride+c] as i32; }
                let i=x*stride+c*2;
                u16::from_be_bytes([row[i],row[i+1]]) as i32
            };
            let diff = code(q)-code(p);
            if !ok.is_some_and(|r| r[x]==255) || diff.signum()!=expected.signum() ||
                    diff.abs()<expected.abs() {
                return Err(format!("expected change {expected} at [{x},{y}] component {c}, observed {diff} or protected").into());
            }
        }
        if p == q { continue; }
        for (x,(src,dst)) in p.chunks_exact(stride).zip(q.chunks_exact(stride)).enumerate() {
            if src == dst { continue; }
            changed += 1;
            first.get_or_insert([x,y]);
            if !ok.is_some_and(|r| r[x] == 255) {
                violations += 1;
                first_violation.get_or_insert([x,y]);
            }
            if depth == BitDepth::Eight {
                for (&s,&d) in src.iter().zip(dst) {
                    peak = peak.max(s.abs_diff(d) as u16);
                }
            } else {
                for (s,d) in src.chunks_exact(2).zip(dst.chunks_exact(2)) {
                    peak = peak.max(u16::from_be_bytes([s[0],s[1]]).abs_diff(u16::from_be_bytes([d[0],d[1]])));
                }
            }
        }
    }
    a.finish()?;
    b.finish()?;
    if let Some(m) = allow { m.finish(size)?; }
    Ok(json!({"changed":changed,"violations":violations,"first":first,
        "first_violation":first_violation,"peak":peak}))
}

fn tint(code: u16, max: f64, gain: f64) -> u16 {
    if gain == 1.0 { return code; }
    let c = code as f64 / max;
    let linear = if c <= 0.04045 { c/12.92 } else { ((c+0.055)/1.055).powf(2.4) };
    let value = (linear*gain).min(1.0);
    let srgb = if value <= 0.0031308 { 12.92*value } else { 1.055*value.powf(1.0/2.4)-0.055 };
    (srgb*max).round() as u16
}

fn map_type(key: &str, fmt: Format) -> Checked<()> {
    let supported = match key {
        "base_color" | "normal" | "detail_normal" | "coat_normal" | "coat_normal_full" => fmt.0 == ColorType::Rgb,
        "microheight" => fmt == (ColorType::Grayscale, BitDepth::Sixteen),
        "displacement" => fmt.1 == BitDepth::Sixteen,
        "roughness" | "metallic" | "height" | "ao" | "mask" | "wear" | "anisotropy"
        | "anisotropic_rotation" | "coat_weight" | "coat_roughness" | "transmission" | "subsurface" => true,
        _ => false,
    };
    if !supported { return Err("unsupported tile map name or format".into()); }
    Ok(())
}

struct Layer {
    mask: Mask,
    image: Option<Image>,
    gain: [f64;3],
}

impl Layer {
    fn open(row: &Value, size: Size, fmt: Format, key: &str) -> Checked<Self> {
        let (image,gain) = if row.get("image").is_some() {
            fields(row, &["mask","image"])?;
            (Some(Image::open(&row["image"], size, Some(fmt))?), [1.;3])
        } else {
            fields(row, &["mask","gain"])?;
            let gain: [f64;3] = serde_json::from_value(row["gain"].clone())?;
            if key != "base_color" || !gain.iter().all(|v| (0.0..=4.0).contains(v)) {
                return Err("need base_color gain in [0,4]".into());
            }
            (None,gain)
        };
        Ok(Self {mask:Mask::open(&row["mask"],size)?, image, gain})
    }

    fn apply(&mut self, output: &mut [u8], stride: usize) -> Checked<()> {
        let mask = self.mask.row()?;
        let other = self.image.as_mut().map(Image::row).transpose()?;
        for (x,pixel) in output.chunks_exact_mut(stride).enumerate() {
            if mask[x] == 0 { continue; }
            if let Some(data) = other {
                pixel.copy_from_slice(&data[x*stride..(x+1)*stride]);
            } else if stride == 3 {
                for (v,g) in pixel.iter_mut().zip(self.gain) {
                    *v = tint(*v as u16, 255., g) as u8;
                }
            } else {
                for (v,g) in pixel.chunks_exact_mut(2).zip(self.gain) {
                    let mapped = tint(u16::from_be_bytes([v[0],v[1]]), 65535., g);
                    v.copy_from_slice(&mapped.to_be_bytes());
                }
            }
        }
        Ok(())
    }
}

fn compose(body: &Value, size @ [w,h]: Size) -> Checked<Value> {
    fields(body, &["op","size","key","base","layers","dest"])?;
    let key = body["key"].as_str().ok_or("missing map key")?;
    let rows = body["layers"].as_array().ok_or("expected tile layers")?;
    if !(1..=128).contains(&rows.len()) { return Err("expected 1-128 tile layers".into()); }
    let dest = local_png(&body["dest"])?;
    let mut base = Image::open(&body["base"],size,None)?;
    map_type(key, base.fmt)?;
    if dest.file_name().and_then(|v| v.to_str()) != Some(&format!("{key}.png")) || dest.try_exists()? {
        return Err("expected a new canonical tile filename".into());
    }
    let mut layers = rows.iter().map(|v| Layer::open(v,size,base.fmt,key)).collect::<Checked<Vec<_>>>()?;

    // Publish only after complete decode, validation and sync. Linking never replaces an existing file.
    let stage = dest.with_file_name(format!(".{key}-{}.part",std::process::id()));
    let mut file = OpenOptions::new().read(true).write(true).create_new(true).open(&stage)?;
    let result = (|| -> Checked<Value> {
        let mut enc = png::Encoder::new(&mut file, w as u32, h as u32);
        enc.set_color(base.fmt.0);
        enc.set_depth(base.fmt.1);
        enc.set_compression(png::Compression::Balanced);
        if key == "base_color" { enc.set_source_srgb(png::SrgbRenderingIntent::Perceptual); }
        let mut writer = enc.write_header()?;
        let mut stream = writer.stream_writer_with_size(65536)?;
        let mut row = vec![0u8; w * base.stride];
        for _ in 0..h {
            row.copy_from_slice(base.row()?);
            for layer in &mut layers { layer.apply(&mut row, base.stride)?; }
            stream.write_all(&row)?;
        }
        base.finish()?;
        for layer in layers {
            layer.mask.finish(size)?;
            if let Some(image) = layer.image { image.finish()?; }
        }
        stream.finish()?;
        writer.finish()?;
        file.sync_all()?;
        let hash = file_hash(&mut file)?;
        fs::hard_link(&stage, dest)?;
        Ok(json!({"sha256":hash}))
    })();
    drop(file);
    fs::remove_file(stage)?;
    result
}

pub fn run(body: &Value) -> crate::Result<Value> {
    let size: Size = serde_json::from_value(body["size"].clone()).map_err(|e| e.to_string())?;
    if !size.iter().all(|v| (64..=8192).contains(v)) || size[0]*size[1] > 8192*4096 {
        return Err("expected 64-8192 pixels per axis and at most 32 Mi texels".into());
    }
    match body["op"].as_str() {
        Some("mask") => mask(body, size),
        Some("compare") => compare(body, size),
        Some("compose") => compose(body, size),
        _ => return Err("unknown tile-author operation".into()),
    }.map_err(|e| e.to_string())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::path::PathBuf;
    use std::sync::atomic::{AtomicU32, Ordering};

    const SIZE: Size = [96,64];
    const N: usize = 96*64;
    const RGB: Format = (ColorType::Rgb, BitDepth::Eight);
    const RGB16: Format = (ColorType::Rgb, BitDepth::Sixteen);

    struct Case(PathBuf);

    impl Case {
        fn new() -> Self {
            static SEQ: AtomicU32 = AtomicU32::new(0);
            let name = format!("surface-test-{}-{}", std::process::id(), SEQ.fetch_add(1, Ordering::Relaxed));
            let dir = std::env::temp_dir().join(name);
            fs::create_dir(&dir).unwrap();
            Self(dir)
        }

        fn image(&self, name: &str, fmt: Format, samples: &[u8]) -> Value {
            let path = self.0.join(format!("{name}.png"));
            let mut png = png::Encoder::new(File::create_new(&path).unwrap(),96,64);
            png.set_color(fmt.0);
            png.set_depth(fmt.1);
            if name == "transparent" { png.set_trns(vec![0,0]); }
            if name == "animated" { png.set_animated(1,0).unwrap(); }
            let mut w = png.write_header().unwrap();
            w.write_image_data(samples).unwrap();
            w.finish().unwrap();
            json!({"path":path,"sha256":crate::sha(&fs::read(&path).unwrap())})
        }

        fn selection(&self, name: &str, indices: &[usize]) -> Value {
            let mut samples = vec![0;N];
            for &i in indices { samples[i] = 255; }
            self.image(name,MASK,&samples)
        }
    }

    impl Drop for Case {
        fn drop(&mut self) {
            for p in fs::read_dir(&self.0).unwrap() {
                fs::remove_file(p.unwrap().path()).unwrap();
            }
            fs::remove_dir(&self.0).unwrap();
        }
    }

    #[test]
    fn periodic_cell_wraps_both_axes_and_keeps_top_left_origin() {
        let d = Case::new();
        let m = d.selection("corners",&[0,95,1,96,N-1]);
        let mut req = json!({"op":"mask","size":SIZE,"mask":m,"cell":[95,63,3,3]});
        let result = run(&req).unwrap();
        assert_eq!(result,json!({"pixels":5,"first":[0,0],"edges":[2,2,3,1]}));
        req["cell"] = json!([0,0,3,3]);
        assert!(run(&req).unwrap_err().contains("[95,0]"));
        for cell in [json!([0,0,0,2]),json!([96,0,3,3]),json!([0,0,3,65]),json!([-1,0,1,1])] {
            req["cell"] = cell;
            assert!(run(&req).is_err());
        }
    }

    #[test]
    fn mask_rejects_unknown_fields_wrong_digest_invalid_data_and_dimensions() {
        let d = Case::new();
        let m = d.selection("one",&[0]);
        let mut req = json!({"op":"mask","size":SIZE,"mask":m,"cell":null});
        assert!(run(&req).is_ok());
        for size in [json!([63,64]),json!([64,96]),json!([8192,4097]),json!([8193,128]),json!([96,64.0])] {
            req["size"] = size;
            assert!(run(&req).is_err());
        }
        req["size"] = json!(SIZE);
        for image in [
            d.image("empty",MASK,&vec![0;N]),
            d.image("full",MASK,&vec![255;N]),
            d.image("mixed",MASK,&vec![128;N]),
            d.image("l16",(ColorType::Grayscale,BitDepth::Sixteen),&vec![0;2*N]),
            d.selection("transparent",&[2]),
            d.selection("animated",&[2]),
            d.image("rgba",(ColorType::Rgba,BitDepth::Eight),&vec![255;4*N]),
            json!({"path":m["path"],"sha256":"fake"}),
            json!({"path":m["path"],"sha256":m["sha256"],"unknown":true}),
        ] {
            req["mask"] = image;
            assert!(run(&req).is_err(),"{req}");
        }
        req["mask"] = m;
        req["extra"] = json!(true);
        assert!(run(&req).is_err());
    }

    #[test]
    fn comparison_preserves_low_byte_counts_pixels_and_handles_full_lock() {
        let d = Case::new();
        let mut pixels = vec![0;6*N];
        let before = d.image("before",RGB16,&pixels);
        let index = 3*96+19;
        pixels[6*index+1] = 1;
        pixels[6*index+5] = 1;
        let after = d.image("after",RGB16,&pixels);
        let mut req = json!({"op":"compare","size":SIZE,"before":before,"after":after,"allow":null});
        assert_eq!(run(&req).unwrap(),json!({"changed":1,"violations":1,"first":[19,3],
            "first_violation":[19,3],"peak":1}));
        req["allow"] = d.selection("permitted",&[index]);
        pixels[6*N-2..].copy_from_slice(&[255,255]);
        req["after"] = d.image("also",RGB16,&pixels);
        assert_eq!(run(&req).unwrap(),json!({"changed":2,"violations":1,"first":[19,3],
            "first_violation":[95,63],"peak":65535}));
        req["after"] = before;
        assert_eq!(run(&req).unwrap(),json!({"changed":0,"violations":0,"first":null,
            "first_violation":null,"peak":0}));
        req["after"] = d.image("rgb8",RGB,&vec![0;3*N]);
        assert!(run(&req).is_err());
    }

    #[test]
    fn samples_require_change_at_the_promised_place_in_the_right_direction() {
        let d=Case::new();
        let mut data=vec![0;N*6];
        data[3]=8;
        let before=d.image("sample-before",RGB16,&data);
        data[3]=3;
        let after=d.image("sample-after",RGB16,&data);
        let mut req=json!({"op":"compare","before":before,"after":after,"size":SIZE,
                         "allow":d.selection("region",&[0,96]),"samples":[[0,1,2,0],[0,0,1,-5]]});
        assert!(run(&req).is_ok());
        for p in [[0,0,1,0],[0,0,1,5],[0,0,1,-6],[0,0,2,-1],[0,1,1,-1],[1,0,1,0],[96,0,0,0],[0,0,3,0]] {
            req["samples"]=json!([p]);
            assert!(run(&req).is_err());
        }
    }

    #[test]
    fn srgb_and_binary_overlays_respect_order_and_black_values() {
        let d = Case::new();
        let base = d.image("base",RGB,&[128,10,63].repeat(N));
        let paint = d.selection("paint",&[0,1]);
        let overlay = d.selection("overlay",&[1,3]);
        let black = d.image("black",RGB,&vec![0;3*N]);
        let dst = d.0.join("base_color.png");
        let req = json!({"op":"compose","key":"base_color","size":SIZE,"dest":dst,"base":base,
            "layers":[{"mask":paint,"gain":[1.06,1.0,0.94]},{"mask":overlay,"image":black}]});
        let hash = run(&req).unwrap();
        assert_eq!(hash["sha256"],crate::sha(&fs::read(&dst).unwrap()));
        let mut output = Image::open(&json!({"path":dst,"sha256":hash["sha256"]}),SIZE,Some(RGB)).unwrap();
        assert_eq!(&output.row().unwrap()[..12],&[131,10,61,0,0,0,128,10,63,0,0,0]);
        assert_eq!(tint(5,255.,2.),10);
        assert_eq!(tint(32941,65535.,0.94),32011);
        assert_eq!(tint(65535,65535.,4.),65535);
        assert!(run(&req).is_err()); // no overwrite
        assert_eq!(hash["sha256"],crate::sha(&fs::read(&dst).unwrap()));
    }

    #[test]
    fn reject_malformed_layer_and_invalid_destination_without_publish() {
        let d = Case::new();
        let m = d.selection("one",&[0]);
        let base = d.image("base",RGB,&vec![80;3*N]);
        let dst = d.0.join("base_color.png");
        let mut req = json!({"op":"compose","key":"base_color","size":SIZE,"dest":dst,"base":base});
        for layers in [
            json!([]),
            json!([{"mask":m,"gain":[1,1,4.01]}]),
            json!([{"mask":m,"image":base,"gain":[1,1,1]}]),
            json!([{"mask":m,"image":m}]),
            json!([{"mask":d.image("zero",MASK,&vec![0;N]),"image":base}]),
        ] {
            req["layers"] = layers;
            assert!(run(&req).is_err());
            assert!(!dst.exists());
        }
        req["layers"] = json!([{"mask":m,"image":base}]);
        req["dest"] = json!(d.0.join("another.png"));
        assert!(run(&req).is_err());
        req["dest"] = json!(d.0.join("..").join("base_color.png"));
        assert!(run(&req).is_err());
        assert_eq!(fs::read_dir(&d.0).unwrap().count(),3);
    }
}
