//! Exact pullback of authored triangle-corner corrections, independent of texel indexing.
//! Only orientation-preserving affine geometry and explicit whole-face/centroid fans.
//! The calling adapter authenticates the files, slot, layer, graph and corresponding chart.
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use sha2::{Digest, Sha256};
use std::collections::{BTreeMap as Map, BTreeSet as Set};

type Triple = [f64; 3];
type Result<T> = std::result::Result<T, String>;

fn check(ok: bool, error: &str) -> Result<()> {
    if ok { Ok(()) } else { Err(error.to_owned()) }
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Triangle {
    face: u32,
    v: [usize; 3],
    uv: [[f64; 2]; 3],
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Mesh {
    vertices: Vec<Triple>,
    triangles: Vec<Triangle>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Pair {
    // 0,1,2 name source corners in their original order. 3 means the barycentre.
    from: u32,
    to: u32,
    corners: [usize; 3],
}

#[derive(Deserialize, Serialize, Clone)]
#[serde(deny_unknown_fields)]
struct Sample {
    face: u32,
    values: Triple,
}

#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct Event {
    id: String,
    op: String,
    faces: Vec<Sample>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Request {
    schema: String,
    source: Mesh,
    target: Mesh,
    world_mm: [[f64; 4]; 3],
    uv: [[f64; 3]; 2],
    pairs: Vec<Pair>,
    events: Vec<Event>,
    original: Map<String, Vec<Triple>>,
}

fn sign(uv: [[f64; 2]; 3]) -> Result<i8> {
    let [a,b,c] = uv;
    let d = (b[0]-a[0])*(c[1]-a[1]) - (b[1]-a[1])*(c[0]-a[0]);
    check(d.abs()>1e-12, "degenerate UV")?;
    Ok(if d>0.0 {1} else {-1})
}

fn pull(v: Triple, index: usize) -> f64 {
    if index == 3 { v.iter().sum::<f64>() / 3.0 } else { v[index] }
}

fn index(mesh: &Mesh) -> Result<Map<u32, &Triangle>> {
    let mut ids = Map::new();
    check((1..=150000).contains(&mesh.triangles.len()), "triangle count")?;
    for t in &mesh.triangles {
        check(t.v.iter().all(|i| *i < mesh.vertices.len()) &&
              ids.insert(t.face,t).is_none(), "require distinct triangular polygons")?;
    }
    Ok(ids)
}

fn det(m: [[f64;4];3]) -> f64 {
    let [a,b,c]=m;
    a[0]*(b[1]*c[2]-b[2]*c[1]) - a[1]*(b[0]*c[2]-b[2]*c[0]) + a[2]*(b[0]*c[1]-b[1]*c[0])
}

fn validate(r: &Request) -> Result<Map<u32, Vec<&Pair>>> {
    let src = index(&r.source)?;
    let dst = index(&r.target)?;
    check(det(r.world_mm)>1e-10, "singular or reflected model")?;
    let [a,b] = r.uv;
    let d = a[0]*b[1] - b[0]*a[1];
    check(d.abs()>1e-10, "singular UV chart")?;
    let parity = if d<0.0 {-1} else {1};
    let mut mapped = Map::<u32, Vec<&Pair>>::new();
    let mut used = Set::new();
    // These two maps require identical vertex sharing along the pullback,
    // including a single new centroid per split parent. Coincident loose copies fail.
    let mut to = Map::new();
    let mut from = Map::new();
    for p in &r.pairs {
        let s = src.get(&p.from).ok_or("source face outside slot")?;
        let t = dst.get(&p.to).ok_or("target face outside slot")?;
        check(used.insert(t.face), "ambiguous target face")?;
        check(sign(s.uv)?*parity==sign(t.uv)?, "wrong UV handedness")?;
        let mut corners = p.corners;
        corners.sort();
        check(matches!(corners,[0,1,2]|[0,1,3]|[0,2,3]|[1,2,3]), "invalid corners")?;
        let mut seq = p.corners;
        if seq.contains(&3) {
            while seq[2]!=3 {seq.rotate_left(1)}
        }
        check((seq[0]+1)%3==seq[1], "reversed triangle")?;
        for (i,k) in p.corners.iter().copied().enumerate() {
            let anchor = if k<3 {(0,s.v[k])} else {(1,s.face as usize)};
            check(*to.entry(anchor).or_insert(t.v[i])==t.v[i] &&
                  *from.entry(t.v[i]).or_insert(anchor)==anchor, "broken vertex incidence")?;
            let xyz: Triple = std::array::from_fn(|j| pull(s.v.map(|v|r.source.vertices[v][j]),k));
            for (j,[x,y,z,w]) in r.world_mm.iter().enumerate() {
                let value=x*xyz[0]+y*xyz[1]+z*xyz[2]+w;
                check((value-r.target.vertices[t.v[i]][j]).abs()<=0.0001,"world anchor drift")?;
            }
            for (j,[u,v,w]) in r.uv.iter().enumerate() {
                let expected=u*pull(s.uv.map(|p|p[0]),k)+v*pull(s.uv.map(|p|p[1]),k)+w;
                check((expected-t.uv[i][j]).abs()<=2e-7,"UV anchor drift")?;
            }
        }
        mapped.entry(p.from).or_default().push(p);
    }
    check(mapped.len()==src.len() && used.len()==dst.len(),"incomplete correspondence")?;
    for children in mapped.values() {
        let mut shapes:Vec<_>=children.iter().map(|p| {
            let mut k=p.corners; k.sort(); k
        }).collect();
        shapes.sort();
        check(shapes==[[0,1,2]] || shapes==[[0,1,3],[0,2,3],[1,2,3]], "partial or overlapping fan")?;
    }
    Ok(mapped)
}

// A brush event replaces complete corner triples on one plane. No implicit undo,
// blending or fabricated history for a single flattened raster.
fn replay(mesh: &Mesh, events: &[Event]) -> Result<Map<String,Vec<Triple>>> {
    let mut ids=Set::new();
    let mut fields=Map::new();
    for op in ["add","erase"] {fields.insert(op.to_owned(),vec![[0.0;3];mesh.triangles.len()]);}
    let ids_by_face:Map<_,_>=mesh.triangles.iter().enumerate().map(|(i,t)|(t.face,i)).collect();
    for e in events {
        check(!e.id.trim().is_empty() && ids.insert(&e.id) && !e.faces.is_empty(),"invalid event")?;
        let plane = fields.get_mut(&e.op).ok_or("unknown plane")?;
        let mut seen=Set::new();
        for f in &e.faces {
            check(seen.insert(f.face) && f.values.iter().all(|x|(0.0..=1.0).contains(x)),
                  "duplicate face or invalid value")?;
            let i=*ids_by_face.get(&f.face).ok_or("stroke outside slot")?;
            plane[i]=f.values;
        }
    }
    Ok(fields)
}

pub fn execute(input: Value) -> Result<Value> {
    let r:Request=serde_json::from_value(input).map_err(|e|e.to_string())?;
    check(r.schema=="surface.rebind.corners.v1","unsupported request")?;
    let mapping=validate(&r)?;
    check(replay(&r.source,&r.events)?==r.original,"stroke history differs from original fields")?;
    let mut events=Vec::new();
    let mut proofs=Vec::new();
    for e in &r.events {
        let mut faces=Vec::new();
        for f in &e.faces {
            for p in &mapping[&f.face] {
                faces.push(Sample{face:p.to, values:p.corners.map(|k|pull(f.values,k) as f32 as f64)});
            }
        }
        let next=Event{id:e.id.clone(),op:e.op.clone(),faces};
        let bytes=serde_json::to_vec(&(e,&next)).map_err(|e|e.to_string())?;
        proofs.push(json!({"id":e.id,"from":e.faces.len(),"to":next.faces.len(),
                           "data_sha256":format!("{:x}",Sha256::digest(bytes))}));
        events.push(next);
    }
    let fields=replay(&r.target,&events)?;
    Ok(json!({"state":"ready","parents":mapping.len(),"children":r.pairs.len(),
              "events":events,"proofs":proofs,"fields":fields}))
}

#[cfg(test)]
mod tests {
    use super::*;
    fn example()->Value {
        json!({
            "schema":"surface.rebind.corners.v1",
            "source":{"vertices":[[0,0,0],[1,0,0],[0,1,0]],
                "triangles":[{"face":4,"v":[0,1,2],"uv":[[0,0],[1,0],[0,1]]}]},
            "target":{"vertices":[[0,0,0],[2,0,0],[0,1,0]],
                "triangles":[{"face":9,"v":[1,2,0],"uv":[[0,0],[1,1],[1,0]]}]},
            "world_mm":[[2,0,0,0],[0,1,0,0],[0,0,1,0]],"uv":[[-1,0,1],[0,1,0]],
            "pairs":[{"from":4,"to":9,"corners":[1,2,0]}],
            "events":[{"id":"a","op":"add","faces":[{"face":4,"values":[0,1,0]}]}],
            "original":{"add":[[0,1,0]],"erase":[[0,0,0]]}
        })
    }
    #[test] fn rotated() {
        assert_eq!(execute(example()).unwrap()["fields"]["add"],json!([[1.0,0.0,0.0]]))
    }
    #[test] fn negative() {
        for (path,value) in [("/pairs",json!([])),("/source/triangles/0/face",json!(5)),
            ("/target/triangles/0/uv/0/0",json!(0.25)),("/original/add/0/0",json!(0.1)),
            ("/uv/0",json!([1,0,0])),("/pairs/0/corners",json!([0,2,1])),
            ("/target/vertices/1/0",json!(2.01))] {
            let mut r=example(); *r.pointer_mut(path).unwrap()=value;
            assert!(execute(r).is_err(),"{path}");
        }
    }
}
