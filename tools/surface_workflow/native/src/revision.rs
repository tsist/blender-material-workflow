//! Exact comparison of registered, same-grid PNG maps in two handoffs.
use crate::{intake, Result};
use png::{BitDepth,ColorType};
use serde_json::{json, Value};
use std::io::Cursor;

fn decode(item: &Value, n: usize, mask: bool) -> Result<(usize,Vec<u8>)> {
    let bytes=intake::bounded_png(item)?;
    let mut decoder=png::Decoder::new(Cursor::new(bytes));
    decoder.set_limits(png::Limits{bytes:64*1024*1024});
    let mut reader=decoder.read_info().map_err(|e|e.to_string())?;
    let info=reader.info();
    let width=match (mask,info.color_type,info.bit_depth) {
        (true,ColorType::Grayscale,BitDepth::Eight)=>1,
        (_,ColorType::Grayscale,BitDepth::Sixteen)=>2,
        (false,ColorType::Rgb,BitDepth::Sixteen)=>6,
        _=>return Err("expected gray protection or 16-bit exchange map".into())
    };
    if info.width as usize != n || info.height as usize != n || info.interlaced ||
        info.trns.is_some() || info.animation_control.is_some() ||
        reader.output_buffer_size()!=Some(n*n*width) {
        return Err("wrong image dimensions, alpha, interlace or animation".into())
    }
    let mut raw=vec![0u8;n*n*width];
    reader.next_frame(&mut raw).map_err(|e|e.to_string())?;
    reader.finish().map_err(|e|e.to_string())?;
    Ok((width,raw))
}

fn compare(n:usize, stride:usize, a:&[u8], b:&[u8], mask:Option<(usize,&[u8])>) -> Value {
    let (mut changed,mut protected,mut violations,mut peak)=(0usize,0usize,0usize,0u16);
    let (mut first,mut first_violation)=(None,None);
    for (i,(p,q)) in a.chunks_exact(stride).zip(b.chunks_exact(stride)).enumerate() {
        let locked=mask.is_some_and(|(k,m)|m[i*k..(i+1)*k].iter().any(|&v|v!=0));
        protected+=usize::from(locked);
        if p==q {continue}
        for (x,y) in p.chunks_exact(2).zip(q.chunks_exact(2)) {
            peak=peak.max(u16::from_be_bytes([x[0],x[1]]).abs_diff(u16::from_be_bytes([y[0],y[1]])));
        }
        let xy=[i%n,n-1-i/n];
        changed+=1;
        first.get_or_insert(xy);
        if locked {
            violations+=1;
            first_violation.get_or_insert(xy);
        }
    }
    json!({"changed":changed,"protected":protected,"violations":violations,
           "peak_code_delta":peak,"first_change_xy":first,"first_violation_xy":first_violation})
}

pub fn run(request:&Value)->Result<Value> {
    let n=request["resolution"].as_u64().filter(|v|(64..=2048).contains(v)).ok_or("invalid map resolution")? as usize;
    let (stride,a)=decode(&request["before"],n,false)?;
    let (other,b)=decode(&request["after"],n,false)?;
    if stride!=other {return Err("incompatible image channels".into())}
    let mask=if request["protect"].is_null(){None}else{Some(decode(&request["protect"],n,true)?)};
    let info=compare(n,stride,&a,&b,mask.as_ref().map(|(n,m)|(*n,m.as_slice())));
    if mask.is_some() && info["protected"]==0 {return Err("empty protection mask".into())}
    Ok(info)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn origin_is_lower_left_and_mask_is_conservative() {
        let mut b=[0u8;8];
        b[2]=1;
        b[7]=7;
        let result=compare(2,2,&[0;8],&b,Some((2,&[0,0,0,0,0,0,0,1])));
        assert_eq!(result["changed"],2);
        assert_eq!(result["protected"],1);
        assert_eq!(result["violations"],1);
        assert_eq!(result["first_change_xy"],json!([1,1]));
        assert_eq!(result["first_violation_xy"],json!([1,0]));
        assert_eq!(result["peak_code_delta"],256);
    }
    #[test]
    fn counts_pixels_not_components() {
        let rgb=compare(1,6,&[0;6],&[255;6],Some((1,&[0])));
        assert_eq!(rgb["changed"],1);
        assert_eq!(rgb["violations"],0);
        assert_eq!(rgb["peak_code_delta"],65535);
    }
}
