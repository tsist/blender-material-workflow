//! Offline UV and pixel operations. No Blender or project package dependencies.
use serde::Deserialize;
use serde_json::{Value, json};
use sha2::{Digest,Sha256};
use std::{env, fs::{self,File},io::BufReader,path::Path};

type R<T> = Result<T,Box<dyn std::error::Error>>;
type Point = [f64;2];
type Tri = [Point;3];

#[derive(Deserialize)]
struct Geometry {
    uv: Vec<Point>,
    triangles: Vec<[usize;3]>,
}
fn orient(a:Point,b:Point,c:Point)->f64 {
    (b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0])
}
// Both triangles are CCW. Shared vertices/edges are allowed.
fn separated(a:Tri,b:Tri)->bool {
    (0..3).any(|i| b.iter().all(|&p|orient(a[i],a[(i+1)%3],p)<=1e-12))
}
fn chart(g:Geometry)->R<Value>{
    if g.triangles.is_empty() || g.triangles.len()>8192 {return Err("TRIANGLE_BUDGET".into())}
    let mut all = Vec::new();
    let mut area = 0.;
    for (i,idx) in g.triangles.into_iter().enumerate(){
        if idx.iter().any(|&x|x>=g.uv.len()){return Err("BAD_LOOP".into())}
        let t=idx.map(|k|g.uv[k]);
        if !t.iter().flatten().all(|x|(0.0..=1.0).contains(x)){
            return Err(format!("UDIM_OR_OUTSIDE_1001 triangle={i}").into())
        }
        let a=orient(t[0],t[1],t[2]);
        if a<0.0{return Err(format!("MIRRORED_UV triangle={i} signed_area={}",a/2.).into())}
        if a<=1e-12{return Err(format!("DEGENERATE_UV triangle={i}").into())}
        for (j,&s) in all.iter().enumerate() {
            if !separated(t,s) && !separated(s,t){
                return Err(format!("OVERLAP triangles={j},{i}").into())
            }
        }
        area+=a/2.;
        all.push(t);
    }
    Ok(json!({"triangles":all.len(),"positive":all.len(),"area_1001":area}))
}

fn srgb(x:f64)->f64 {
    if x<=0.0031308 {12.92*x} else {1.055*x.powf(1./2.4)-0.055}
}
fn linear(x:f64)->f64 {
    if x<=0.04045 {x/12.92} else {((x+0.055)/1.055).powf(2.4)}
}
// Cycles' tangent transform can leave a slightly non-unit vector, especially
// near a zero X/Y crossing. Preserve the direction, never clip each component.
fn unit(sample:[f64;3])->R<([f64;3],f64)> {
    let v=sample.map(|x|2.*x-1.);
    let length=v.iter().map(|x|x*x).sum::<f64>().sqrt();
    if !length.is_finite() || (length-1.).abs()>0.005 {
        return Err(format!("BAD_NORMAL_LENGTH {length}").into())
    }
    Ok((v.map(|x|0.5+0.5*x/length),length))
}
fn format(key:&str)->R<(usize,png::ColorType)>{
    match key {
        "base_color"|"normal"=>Ok((3,png::ColorType::Rgb)),
        "roughness"|"metallic"|"ao"=>Ok((1,png::ColorType::Grayscale)),
        _=>Err("BAD_CHANNEL".into())
    }
}
fn encode(dst:&Path,key:&str,n:usize,pixels:&[u8])->R<()> {
    let (_,color)=format(key)?;
    let mut enc=png::Encoder::new(File::create_new(dst)?,n as u32,n as u32);
    enc.set_color(color);
    enc.set_depth(png::BitDepth::Sixteen);
    if key=="base_color"{enc.set_source_srgb(png::SrgbRenderingIntent::Perceptual)}
    let mut w=enc.write_header()?;
    w.write_image_data(pixels)?;
    w.finish()?;
    Ok(())
}
fn decode(src:&Path,key:&str,n:usize)->R<Vec<u8>>{
    let (ch,color)=format(key)?;
    let mut rd=png::Decoder::new(BufReader::new(File::open(src)?)).read_info()?;
    let inf=rd.info();
    if inf.width!=n as u32 || inf.height!=n as u32 || inf.bit_depth!=png::BitDepth::Sixteen ||
       inf.color_type!=color || inf.srgb.is_some()!=(key=="base_color") ||
       inf.animation_control.is_some(){
        return Err(format!("PNG_FORMAT {key}").into())
    }
    let mut bytes=vec![0u8;2*n*n*ch];
    let info=rd.next_frame(&mut bytes)?;
    if info.buffer_size()!=bytes.len(){return Err("PNG_LENGTH".into())}
    rd.finish()?;
    Ok(bytes)
}
fn pack(raw:&Path,dst:&Path,key:&str,n:usize)->R<Value>{
    let (ch,_)=format(key)?;
    // Blender's RGBA f32 buffer starts at lower left. PNG scanlines start at top.
    if fs::metadata(raw)?.len() != (16*n*n) as u64 {return Err("RAW_LENGTH".into())}
    let raw=fs::read(raw)?;
    let mut pixels=Vec::with_capacity(n*n*2*ch);
    let mut peak=0f64;
    let mut unit_peak=0f64;
    let mut raw_peak=0f64;
    let mut length_error=0f64;
    let mut excursion=0usize;
    let mut lo=vec![1f64;ch];
    let mut hi=vec![0f64;ch];
    for row in (0..n).rev(){
        for x in 0..n {
            let input:[f64;3]=std::array::from_fn(|c| {
                let k=(row*n+x)*16+c*4;
                f32::from_le_bytes([raw[k],raw[k+1],raw[k+2],raw[k+3]]) as f64
            });
            let sample=if key=="normal" {
                let (s,length)=unit(input).map_err(|e|format!("{e} x={x} y={row}"))?;
                length_error=length_error.max((length-1.).abs());
                s
            } else {input};
            for c in 0..ch {
                let v=sample[c];
                if !(0.0..=1.0).contains(&input[c]) {excursion+=1}
                unit_peak=unit_peak.max((input[c]-v).abs());
                if !(-0.000001..=1.000001).contains(&v){
                    return Err(format!("OUT_OF_RANGE {key} x={x} y={row} value={v}").into())
                }
                lo[c]=lo[c].min(v);
                hi[c]=hi[c].max(v);
                let encoded=if key=="base_color"{srgb(v)}else{v};
                let code=(65535.*encoded.clamp(0.,1.)).round() as u16;
                let q=code as f64/65535.;
                let decoded=if key=="base_color"{linear(q)}else{q};
                peak=peak.max((v-decoded).abs());
                raw_peak=raw_peak.max((input[c]-decoded).abs());
                pixels.extend(code.to_be_bytes());
            }
        }
    }
    encode(dst,key,n,&pixels)?;
    if decode(dst,key,n)?!=pixels {return Err("PNG_ROUNDTRIP".into())}
    let b=fs::read(dst)?;
    let mut marks=Vec::new();
    if key=="normal" {
        for (x,y) in [(n/4,n/4),(3*n/4,n/4),(n/4,3*n/4),(3*n/4,3*n/4)] {
            let i=((n-1-y)*n+x)*ch*2;
            let codes:Vec<_>=pixels[i..i+6].chunks_exact(2)
                .map(|p|u16::from_be_bytes([p[0],p[1]])).collect();
            marks.push(json!({"x":x,"y":y,"rgb16":codes}));
        }
    }
    Ok(json!({"sha256":format!("{:x}",Sha256::digest(&b)), "bytes":b.len(),
        "direction_marks":marks,
        "scanline_sha256":format!("{:x}",Sha256::digest(&pixels)), "range_including_margin":[lo,hi],
        "normalization_max_abs":unit_peak,"input_length_max_error":length_error,
        "raw_components_outside_01":excursion,"raw_to_png_max_abs":raw_peak,
        "quantization_max_abs":peak}))
}
fn run()->R<Value>{
    let a:Vec<_>=env::args().collect();
    if a.len()==3 && a[1]=="chart" {return chart(serde_json::from_slice(&fs::read(&a[2])?)?)}
    if a.len()!=6 {return Err("chart geometry | pack/verify/flip channel size source destination".into())}
    let (key,n,src,dst)=(&a[2],a[3].parse::<usize>()?,Path::new(&a[4]),Path::new(&a[5]));
    if !(64..=2048).contains(&n){return Err("BAD_SIZE".into())}
    match a[1].as_str(){
        "pack"=>pack(src,dst,key,n),
        "flip" if key=="normal"=>{
            let mut b=decode(src,key,n)?;
            for pixel in b.chunks_exact_mut(6){pixel[2]^=255;pixel[3]^=255;}
            encode(dst,key,n,&b)?;
            Ok(json!(true))
        }
        "verify"=>{
            let bytes=decode(src,key,n)?;
            let digest=format!("{:x}",Sha256::digest(&bytes));
            if digest!=a[5]{return Err(format!("SCANLINE_SHA {key}").into())}
            Ok(json!(true))
        }
        _=>Err("BAD_ACTION".into())
    }
}
fn main(){
    match run(){
        Ok(v)=>println!("{v}"),
        Err(e)=>{eprintln!("{e}");std::process::exit(1)}
    }
}
#[cfg(test)]
mod tests{
    use super::*;
    fn square(other:[usize;3])->R<Value>{
        chart(Geometry{uv:vec![[0.,0.],[1.,0.],[1.,1.],[0.,1.]],triangles:vec![[0,1,2],other]})
    }
    #[test] fn shared_edge(){assert_eq!(square([0,2,3]).unwrap()["area_1001"],1.)}
    #[test] fn overlap(){assert!(square([0,1,3]).unwrap_err().to_string().starts_with("OVERLAP"))}
    #[test] fn mirror(){assert!(square([0,3,2]).unwrap_err().to_string().starts_with("MIRRORED"))}
    #[test] fn degenerate(){assert!(square([0,0,2]).is_err())}
    #[test] fn transfer(){for k in 0..65536{let v=k as f64/65535.;assert!((v-linear(srgb(v))).abs()<1e-7)}}
    #[test] fn normal(){
        assert!(unit([0.5;3]).is_err());
        assert!(unit([0.5,0.5,1.1]).is_err());
        let (s,_)=unit([0.5029661,0.5002629,1.0000012]).unwrap();
        assert!(s[2]<1. && s[2]>0.9999);
    }
}
