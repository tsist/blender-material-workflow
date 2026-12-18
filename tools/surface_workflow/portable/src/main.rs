//! Only the RGB samples cross this boundary. No filesystem or source metadata input in the encoder.
use png::{BitDepth, ColorType, Decoder, Encoder, SrgbRenderingIntent};
use std::io::{self, Cursor, Read, Write};
type Result<T> = std::result::Result<T, Box<dyn std::error::Error>>;
const N: u32 = 320;
const MAX: u64 = 2 << 20;

fn decode(bytes: &[u8]) -> Result<Vec<u8>> {
    let mut decoder = Decoder::new(Cursor::new(bytes));
    decoder.set_ignore_text_chunk(true);
    decoder.set_ignore_iccp_chunk(true);
    let mut r = decoder.read_info()?;
    let i = r.info();
    if (i.width, i.height, i.color_type, i.bit_depth) != (N, N, ColorType::Rgb, BitDepth::Eight)
        || i.animation_control.is_some() || i.trns.is_some() || i.interlaced {
        return Err("expected a single opaque 320x320 RGB8 preview".into());
    }
    let mut data = vec![0; (N*N*3) as usize];
    if r.next_frame(&mut data)?.buffer_size() != data.len() { return Err("short frame".into()); }
    r.finish()?;
    Ok(data)
}

fn encode(rgb: &[u8]) -> Result<Vec<u8>> {
    let mut bytes = Vec::new();
    let mut encoder = Encoder::new(&mut bytes, N, N);
    encoder.set_color(ColorType::Rgb);
    encoder.set_depth(BitDepth::Eight);
    encoder.set_source_srgb(SrgbRenderingIntent::Perceptual);
    let mut w = encoder.write_header()?;
    w.write_image_data(rgb)?;
    w.finish()?;
    Ok(bytes)
}

fn main() -> Result<()> {
    let mut src = Vec::new();
    if io::stdin().take(MAX+1).read_to_end(&mut src)? as u64 > MAX { return Err("limit".into()); }
    let rgb = decode(&src)?;
    let out = encode(&rgb)?;
    if decode(&out)? != rgb { return Err("different RGB samples".into()); }
    io::stdout().write_all(&out)?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn round_trip() {
        let rgb: Vec<u8> = (0..N*N*3).map(|i| i as u8).collect();
        assert_eq!(decode(&encode(&rgb).unwrap()).unwrap(), rgb);
    }
    #[test]
    fn invalid() {
        assert!(decode(b"not a PNG").is_err());
        assert!(encode(&[0; 3]).is_err());
    }
}
