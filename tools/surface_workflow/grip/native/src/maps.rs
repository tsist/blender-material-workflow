use crate::{Result, hash, ensure};
use serde::Deserialize;
use serde_json::{Value, json};
use std::{collections::{BTreeMap,BTreeSet}, fs, io::{Cursor,Read,Write}, path::{Path,PathBuf}};

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Texture {pub path:String, pub sha256:String}

fn local(name:&str)->Result<&Path> {
    let p=Path::new(name);
    #[cfg(target_os = "linux")]
    let local_root = !name.starts_with("//") && !name.contains(['\\', '\0']);
    #[cfg(not(target_os = "linux"))]
    let local_root = !name.starts_with(['\\','/']) && !name.contains('\0')
        && !name.get(2..).unwrap_or("").contains(':');
    ensure(p.is_absolute() && local_root && p.extension().is_some_and(|e|e.eq_ignore_ascii_case("png"))
           && !p.components().any(|c|c==std::path::Component::ParentDir),
           "expected an approved absolute local PNG path")?;
    Ok(p)
}
fn err(e:impl std::fmt::Display)->String {e.to_string()}

// Keep the parent open across validation and use. The Linux implementation
// walks each component without following links; /proc/self/fd anchors ordinary
// safe std::fs operations to that directory. No fallback on missing procfs.
struct Entry {
    path: PathBuf,
    #[cfg(target_os = "linux")]
    _parent: fs::File,
}
impl Entry {
    fn direct(path: &Path) -> Result<Self> {
        #[cfg(target_os = "linux")]
        {
            use std::os::{fd::AsRawFd, unix::fs::OpenOptionsExt};
            let flags = libc::O_DIRECTORY | libc::O_NOFOLLOW | libc::O_NONBLOCK;
            let mut dir = fs::File::open("/").map_err(err)?;
            for part in path.parent().ok_or("missing parent")?.components() {
                match part {
                    std::path::Component::RootDir => continue,
                    std::path::Component::Normal(name) => {
                        let child = PathBuf::from(format!("/proc/self/fd/{}",dir.as_raw_fd())).join(name);
                        dir = fs::OpenOptions::new().read(true).custom_flags(flags).open(child).map_err(err)?;
                    }
                    _ => return Err("indirect local path".into()),
                }
            }
            let leaf=PathBuf::from(format!("/proc/self/fd/{}",dir.as_raw_fd()))
                .join(path.file_name().ok_or("invalid filename")?);
            Ok(Self{path:leaf, _parent:dir})
        }
        #[cfg(not(target_os = "linux"))]
        { Ok(Self{path:path.to_owned()}) }
    }
    fn read(&self) -> Result<fs::File> {
        let mut options=fs::OpenOptions::new();
        options.read(true);
        #[cfg(target_os="linux")]
        {
            use std::os::unix::fs::OpenOptionsExt;
            options.custom_flags(libc::O_NOFOLLOW|libc::O_NONBLOCK);
        }
        #[cfg(not(target_os="linux"))]
        ensure(fs::symlink_metadata(&self.path).map_err(err)?.is_file(),"expected regular coverage PNG")?;
        let file=options.open(&self.path).map_err(err)?;
        ensure(file.metadata().map_err(err)?.is_file(),"expected regular coverage PNG")?;
        Ok(file)
    }
}

impl Texture {
    pub fn read(&self,[w,h]:[usize;2])->Result<Vec<u8>> {
        let path=local(&self.path)?;
        let mut data=vec![];
        Entry::direct(path)?.read()?.take((64<<20)+1).read_to_end(&mut data).map_err(err)?;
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
        let mut destinations=Vec::new();
        for (key,dest) in paths {
            ensure(self.pixels.contains_key(key.as_str()),"unknown or unavailable output map")?;
            let p=local(dest)?;
            let entry=Entry::direct(p)?;
            let dir=entry.path.parent().ok_or("missing output folder")?.canonicalize().map_err(err)?;
            let full=dir.join(p.file_name().ok_or("invalid output name")?);
            let absent=match fs::symlink_metadata(&entry.path) {
                Ok(_) => false,
                Err(e) if e.kind()==std::io::ErrorKind::NotFound => true,
                Err(e) => return Err(err(e)),
            };
            ensure(unique.insert(full.to_string_lossy().to_lowercase()) && absent,
                "duplicate or existing export path")?;
            destinations.push((key,dest,entry));
        }
        for (key,dest,entry) in destinations {
            let png=encode(&self.pixels[key.as_str()],self.size)?;
            let mut file=fs::File::create_new(&entry.path).map_err(err)?;
            file.write_all(&png).map_err(err)?; file.sync_all().map_err(err)?;
            report[key]["path"]=json!(dest); report[key]["sha256"]=json!(hash(&png));
        }
        Ok(())
    }
}

#[cfg(all(test,target_os="linux"))]
mod linux_tests {
    use super::*;
    use std::os::unix::fs::symlink;

    #[test]
    fn new_png_export_roundtrip_and_no_clobber() {
        let nonce=std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).unwrap().as_nanos();
        let dir=std::env::temp_dir().canonicalize().unwrap().join(format!("surface-grip-{}-{nonce}",std::process::id()));
        fs::create_dir(&dir).unwrap();
        let file=dir.join("coverage.png");
        let key="coverage".to_owned();
        let maps=Maps{size:[2,2],pixels:BTreeMap::from([("coverage",vec![0,47,187,255])])};
        let paths=BTreeMap::from([(key.clone(),file.to_str().unwrap().to_owned())]);
        let mut report=maps.report();
        maps.export(&paths,&mut report).unwrap();
        let bytes=fs::read(&file).unwrap();
        let image=Texture{path:paths[&key].clone(),sha256:hash(&bytes)};
        assert_eq!(image.read(maps.size).unwrap(),maps.pixels["coverage"]);
        assert_eq!(report[&key]["sha256"],hash(&bytes));
        assert!(maps.export(&paths,&mut report).is_err());
        assert_eq!(fs::read(&file).unwrap(),bytes);
        let alias=dir.join("alias");
        symlink(&dir,&alias).unwrap();
        let alt=BTreeMap::from([(key,alias.join("new.png").to_str().unwrap().to_owned())]);
        assert!(maps.export(&alt,&mut report).is_err());
        assert!(!dir.join("new.png").exists());
        fs::remove_file(alias).unwrap();
        fs::remove_file(file).unwrap();
        fs::remove_dir(dir).unwrap();
    }
}
