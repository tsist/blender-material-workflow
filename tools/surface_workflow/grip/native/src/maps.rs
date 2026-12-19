use crate::{Result, hash, ensure};
use serde::Deserialize;
use serde_json::{Value, json};
use std::{collections::{BTreeMap,BTreeSet}, fs, io::{Cursor,Read,Write}, path::Path};

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Texture {pub path:String, pub sha256:String}

fn local(name:&str)->Result<&Path> {
    let p=Path::new(name);
    #[cfg(target_os = "linux")]
    let local_root = !name.starts_with("//") && !name.contains(['\\', '\0'])
        && fs::canonicalize(p).is_ok_and(|resolved| resolved == p);
    #[cfg(not(target_os = "linux"))]
    let local_root = !name.starts_with(['\\','/']) && !name.contains('\0')
        && !name.get(2..).unwrap_or("").contains(':');
    ensure(p.is_absolute() && local_root && p.extension().is_some_and(|e|e.eq_ignore_ascii_case("png"))
           && !p.components().any(|c|c==std::path::Component::ParentDir),
           "expected an approved absolute local PNG path")?;
    Ok(p)
}
fn err(e:impl std::fmt::Display)->String {e.to_string()}

impl Texture {
    pub fn read(&self,[w,h]:[usize;2])->Result<Vec<u8>> {
        let path=local(&self.path)?;
        let mut data=vec![];
        ensure(fs::symlink_metadata(path).map_err(err)?.is_file(),"expected regular coverage PNG")?;
        fs::File::open(path).map_err(err)?.take((64<<20)+1).read_to_end(&mut data).map_err(err)?;
        ensure(data.len()<=64<<20 && hash(&data)==self.sha256,"coverage file changed")?;
        let mut r=png::Decoder::new(Cursor::new(data)).read_info().map_err(err)?;
        let m=r.info();
        ensure(m.width as usize==w && m.height as usize==h && m.bit_depth==png::BitDepth::Eight
               && !m.interlaced && m.animation_control.is_none() && m.color_type!=png::ColorType::Indexed
               && m.trns.is_none(),"expected same-size plain R8 data PNG")?;
        let channels=m.color_type.samples();
        let mut buf=vec![0;r.output_buffer_size().ok_or("PNG limit")?];
        r.next_frame(&mut buf).map_err(err)?; r.finish().map_err(err)?;
        Ok(buf.chunks_exact(w*channels).rev().flat_map(|line|line.iter().step_by(channels).copied()).collect())
    }
}
fn encode(v:&[u8],[w,h]:[usize;2])->Result<Vec<u8>> {
    let mut out=vec![];
    let mut enc=png::Encoder::new(&mut out,w as u32,h as u32);
    enc.set_color(png::ColorType::Grayscale); enc.set_depth(png::BitDepth::Eight);
    let mut wr=enc.write_header().map_err(err)?;
    let bytes:Vec<u8>=v.chunks_exact(w).rev().flatten().copied().collect();
    wr.write_image_data(&bytes).map_err(err)?;
    wr.finish().map_err(err)?;
    Ok(out)
}

pub fn quantize(x:f64)->u8 {(x.clamp(0.,1.)*255.).round() as u8}
pub struct Maps {
    pub size:[usize;2],
    pub pixels:BTreeMap<&'static str,Vec<u8>>,
}

// Each worker borrows a disjoint range of all output channels.
// The absolute index keeps coverage and probe coordinates independent of strip boundaries.
pub struct Strip<'a> {
    pub range: std::ops::Range<usize>,
    pixels: BTreeMap<&'static str, &'a mut [u8]>,
    pub sample: Option<Value>,
}
impl Strip<'_> {
    pub fn set(&mut self,k:&'static str,i:usize,x:f64) {
        self.pixels.get_mut(k).unwrap()[i-self.range.start]=quantize(x);
        if let Some(v)=self.sample.as_mut() {v[k]=json!(x);}
    }
}
impl Maps {
    pub fn new(size:[usize;2],names:&[&'static str])->Self {
        Self{size,pixels:names.iter().map(|&k|(k,vec![0;size[0]*size[1]])).collect()}
    }
    pub fn strips(&mut self, workers: usize) -> Vec<Strip<'_>> {
        let len = self.size[0] * self.size[1];
        let width = len.div_ceil(workers);
        let mut strips: Vec<_> = (0..len).step_by(width).map(|start| Strip {
            range: start..(start + width).min(len),
            pixels: BTreeMap::new(),
            sample: None,
        }).collect();
        for (&key, channel) in &mut self.pixels {
            for (part, slice) in strips.iter_mut().zip(channel.chunks_mut(width)) {
                part.pixels.insert(key, slice);
            }
        }
        strips
    }
    pub fn report(&self)->Value {
        let mut summary=json!({});
        for (name,v) in &self.pixels {
            summary[name]=json!({"raw_sha256":hash(v),"nonzero":v.iter().filter(|&&x|x!=0).count(),
                "sum_u8":v.iter().map(|&q|q as u64).sum::<u64>(),"max":v.iter().max()});
        }
        summary
    }
    pub fn export(&self,paths:&BTreeMap<String,String>,report:&mut Value)->Result<()> {
        // All destinations are prechecked. The scheduler owns the private staging directory
        // and commits a result only after the entire call and verification succeed.
        let mut unique=BTreeSet::new();
        for (key,dest) in paths {
            ensure(self.pixels.contains_key(key.as_str()),"unknown or unavailable output map")?;
            let p=local(dest)?;
            let dir=p.parent().ok_or("missing output folder")?.canonicalize().map_err(err)?;
            let full=dir.join(p.file_name().ok_or("invalid output name")?);
            ensure(unique.insert(full.to_string_lossy().to_lowercase()) && !p.try_exists().map_err(err)?,
                "duplicate or existing export path")?;
        }
        for (key,dest) in paths {
            let png=encode(&self.pixels[key.as_str()],self.size)?;
            let mut file=fs::File::create_new(dest).map_err(err)?;
            file.write_all(&png).map_err(err)?; file.sync_all().map_err(err)?;
            report[key]["path"]=json!(dest); report[key]["sha256"]=json!(hash(&png));
        }
        Ok(())
    }
}
