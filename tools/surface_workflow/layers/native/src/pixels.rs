use super::{Image,Recipe,Res,hash,require};
use serde_json::{json,Value};
use std::{fs,io::{Cursor,Read},path::Path};

// Untagged artwork uses its explicit recipe role. Check the original chunks:
// the decoder can synthesize a gamma from sRGB and hide a conflicting tag.
fn sheen_profile(bytes:&[u8], color:bool)->Res<()> {
    let mut data=bytes.get(8..).ok_or("short PNG")?;
    let mut seen=std::collections::BTreeSet::new();
    let gamma=if color {45455u32} else {100000u32};
    while data.len()>=12 {
        let len=u32::from_be_bytes(data[..4].try_into().unwrap()) as usize;
        let tag=&data[4..8];
        let payload=data.get(8..8+len).ok_or("invalid PNG chunk length")?;
        data=data.get(12+len..).ok_or("short chunk")?;
        let ok=match tag {
            b"sRGB"=>color && len==1 && payload[0]<=3,
            b"gAMA"=>payload==gamma.to_be_bytes(),
            b"cHRM"=>color && payload==[31270u32,32900,64000,33000,30000,60000,15000,6000]
                .map(u32::to_be_bytes).as_flattened(),
            b"iCCP"|b"cICP"|b"mDCV"|b"cLLI"=>false,
            b"IEND"=>return Ok(()),
            _=>continue,
        };
        require(ok && seen.insert(tag),"conflicting sheen PNG color profile")?;
    }
    Err("missing IEND".into())
}

pub(super) fn verify(im:&Image,path:&str,recipe:&Recipe)->Res<Value>{
    let p=Path::new(path);
    #[cfg(target_os = "linux")]
    let local = p.is_absolute() && !path.starts_with("//")
        && p.components().all(|x| !matches!(x, std::path::Component::ParentDir))
        && fs::canonicalize(p).is_ok_and(|resolved| resolved == p);
    #[cfg(not(target_os = "linux"))]
    let local = p.is_absolute() && !path.starts_with([ '/', '\\' ]) && !path[2..].contains(':');
    require(local
        && p.extension().is_some_and(|s|s.eq_ignore_ascii_case("png"))
        && !recipe.unbound.iter().any(|u|p.file_name().is_some_and(|s|s.to_string_lossy().to_lowercase()==u.file.to_lowercase())),
        "expected frozen local PNG, not an unresolved resource")?;
    let meta=fs::symlink_metadata(p).map_err(|e|e.to_string())?;
    require(meta.is_file() && meta.len()<=64*1024*1024,"regular file <=64 MiB required")?;
    let mut bytes=Vec::with_capacity(meta.len() as usize);
    fs::File::open(p).and_then(|f|f.take(meta.len()+1).read_to_end(&mut bytes)).map_err(|e|e.to_string())?;
    require(bytes.len()==meta.len() as usize && hash(&bytes)==im.sha256,"input SHA-256 mismatch")?;
    if recipe.layers.iter().any(|l| l.inputs.iter().any(|p|p.channel.starts_with("sheen_"))
        && l.inputs.iter().any(|p| (p.channel.starts_with("sheen_") || matches!(p.channel.as_str(),"coverage"|"exposure"))
            && im.bindings.iter().any(|b|b.port==p.port))) {
        sheen_profile(&bytes,im.role=="sRGB")?;
    }
    let mut decoder=png::Decoder::new(Cursor::new(bytes));
    decoder.set_limits(png::Limits{bytes:160*1024*1024});
    let mut reader=decoder.read_info().map_err(|e|e.to_string())?;
    let info=reader.info();
    let n=info.color_type.samples();
    let [w,h]=im.size_px;
    let k=usize::from(im.bits/8);
    let scalar=im.bindings.iter().all(|b|b.component=="R");
    require([info.width,info.height]==im.size_px && im.bits==info.bit_depth as u8 &&
        info.color_type!=png::ColorType::Indexed && (scalar||n>=3) && !info.interlaced &&
        info.trns.is_none() && info.animation_control.is_none(),"PNG dimensions, layout or bit depth mismatch")?;
    let mut buf=vec![0;reader.output_buffer_size().ok_or("decoded size overflow")?];
    let frame=reader.next_frame(&mut buf).map_err(|e|e.to_string())?;
    reader.finish().map_err(|e|e.to_string())?;
    let pixels=&buf[..frame.buffer_size()];
    let code=|b:&[u8]|if k==1 {u16::from(b[0])} else {u16::from_be_bytes([b[0],b[1]])};
    let at=|x:u32,y:u32|{
        let start=((h-1-y)*w+x) as usize*n*k;
        pixels[start..start+n*k].chunks_exact(k).map(code).collect::<Vec<_>>()
    };
    for probe in &im.landmarks {
        require(probe.x<w && probe.y<h && probe.codes==at(probe.x,probe.y),
            format!("registration landmark mismatch at ({},{})",probe.x,probe.y))?;
    }
    let final_mask=recipe.layers.iter().any(|l|l.kind=="final_weight" && l.inputs.iter().any(|p|
        p.channel=="coverage" && im.bindings.iter().any(|b|b.port==p.port)));
    if final_mask && n>=3 {
        require(pixels.chunks_exact(n*k).all(|p|code(p)==code(&p[k..]) && code(p)==code(&p[2*k..])),
            "final weight must be grayscale")?;
    }
    if im.bindings.iter().any(|b|b.port.ends_with(".normal")){
        // A positive tangent z keeps convex blends on the same hemisphere.
        require(positive_z(pixels,n,k),
            "unsupported tangent normal (zero or negative Z)")?;
    }
    Ok(json!({"decoded_sha256":hash(pixels),"components":n,"bottom_left":at(0,0),
        "top_right":at(w-1,h-1),"landmarks_checked":im.landmarks.len(),
        "registration_evidence":if im.landmarks.is_empty(){"declared_and_hash_pinned_only"}else{"declared_with_spot_checks"},
        "grayscale_final_weight":final_mask}))
}

fn positive_z(pixels: &[u8], components: usize, bytes: usize) -> bool {
    // PNG stores 16-bit samples big-endian. Skip alpha on RGBA input.
    pixels.chunks_exact(components * bytes).all(|p| match bytes {
        1 => p[2] > 128,
        2 => u16::from_be_bytes([p[4],p[5]]) > 32768,
        _ => false,
    })
}

#[cfg(test)]
mod tests {
    use super::positive_z;
    #[test]
    fn sheen_png_color_and_data_are_distinct() {
        let mut data=Vec::new();
        let mut enc=png::Encoder::new(&mut data,1,1);
        enc.set_color(png::ColorType::Rgb);
        enc.set_depth(png::BitDepth::Sixteen);
        enc.set_source_srgb(png::SrgbRenderingIntent::Perceptual);
        let mut w=enc.write_header().unwrap();
        w.write_image_data(&[0,1,0,2,0,3]).unwrap();
        w.finish().unwrap();
        assert!(super::sheen_profile(&data,true).is_ok());
        assert!(super::sheen_profile(&data,false).is_err());
        assert!(super::sheen_profile(&data[..data.len()-1],true).is_err());
    }

    #[test]
    fn normal_blue_uses_sample_stride_and_full_precision() {
        assert!(positive_z(&[0,0,129,0],4,1));
        assert!(!positive_z(&[0,0,255,0,0,128],3,1));
        assert!(positive_z(&[0,0,0,0,128,1,0,0],4,2));
        assert!(!positive_z(&[0,0,0,0,255,255,0,0,255,255,128,0],3,2));
        assert!(!positive_z(&[0,0,255,255,127,255,255,255],4,2));
    }
}
