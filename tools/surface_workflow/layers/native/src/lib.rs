//! Ordered, typed layers. All image access is read-only. The host owns file authorization.
use serde::{Deserialize,Serialize,Deserializer};
use serde_json::{Value,json};
use sha2::{Sha256,Digest};
use std::collections::{BTreeMap as Map, BTreeSet as Set};
mod pixels;
type Res<T> = Result<T,String>;

fn hash(data:&[u8])->String {format!("{:x}",Sha256::digest(data))}
fn valid(id:&str)->bool {
    (1..=48).contains(&id.len()) && id.as_bytes()[0].is_ascii_alphanumeric()
    && id.bytes().all(|c|c.is_ascii_alphanumeric() || b"_-.".contains(&c))
}
fn require(ok:bool,msg:impl Into<String>)->Res<()> {
    if ok {Ok(())} else {Err(msg.into())}
}
fn local_name(s:&str)->bool {
    !s.trim().is_empty() && s.len()<=63 && !s.contains(['/', '\\',':','\0']) && !s.chars().any(char::is_control)
}

// The CLI rejects duplicate path keys, in addition to duplicate struct fields.
fn paths<'de,D:Deserializer<'de>>(d:D)->Result<Map<String,String>,D::Error>{
    struct Unique;
    impl<'de> serde::de::Visitor<'de> for Unique {
        type Value=Map<String,String>;
        fn expecting(&self,f:&mut std::fmt::Formatter)->std::fmt::Result{f.write_str("unique image paths")}
        fn visit_map<A:serde::de::MapAccess<'de>>(self,mut a:A)->Result<Self::Value,A::Error>{
            let mut out=Map::new();
            while let Some((k,v))=a.next_entry()?{
                if out.insert(k,v).is_some(){return Err(serde::de::Error::custom("duplicate path key"))}
            }
            Ok(out)
        }
    }
    d.deserialize_map(Unique)
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Request {
    op:String, recipe:Recipe, #[serde(deserialize_with="paths")] paths:Map<String,String>
}
#[derive(Deserialize,Serialize)]
#[serde(deny_unknown_fields)]
struct Recipe {
    schema:String, id:String, revision:u32, uv:String, registration:String,
    layers:Vec<Layer>,images:Vec<Image>,unbound:Vec<Unbound>,
    #[serde(skip_serializing_if="Option::is_none")] normal:Option<Normal>,
    #[serde(skip_serializing_if="Option::is_none")] height:Option<Height>,
}
#[derive(Deserialize,Serialize)]
#[serde(deny_unknown_fields)]
struct Normal {space:String,green:String,basis_uv:String,triangulation:String}
#[derive(Deserialize,Serialize)]
#[serde(deny_unknown_fields)]
struct Height {zero:f64,metres_per_unit:f64,mode:String}
#[derive(Deserialize,Serialize)]
#[serde(deny_unknown_fields)]
struct Unbound {file:String,label:String,missing:Vec<String>,allow_material_height:bool}
#[derive(Deserialize,Serialize)]
#[serde(deny_unknown_fields)]
struct Image {
    id:String,role:String,bits:u8,size_px:[u32;2],uv:String,registration:String,sha256:String,
    bindings:Vec<Binding>,
    #[serde(default)] landmarks:Vec<Landmark>
}
#[derive(Deserialize,Serialize)]
#[serde(deny_unknown_fields)]
struct Binding {port:String,component:String}
#[derive(Deserialize,Serialize)]
#[serde(deny_unknown_fields)]
struct Landmark {x:u32,y:u32,codes:Vec<u16>}
#[derive(Deserialize,Serialize)]
#[serde(deny_unknown_fields)]
struct Layer {
    id:String,kind:String,enabled:bool,strength:f64,inputs:Vec<Port>
}
#[derive(Deserialize,Serialize)]
#[serde(deny_unknown_fields)]
struct Port {port:String,channel:String,source:Source}
#[derive(Deserialize,Serialize)]
#[serde(tag="kind",rename_all="snake_case",deny_unknown_fields)]
enum Source {
    Image{
        image:String,component:String,
        #[serde(skip_serializing_if="Option::is_none")]
        encoding:Option<String>,
    },
    Constant{value:Param},
    Checker{scale:f64,low:Param,high:Param},
}
#[derive(Deserialize,Serialize)]
#[serde(untagged)]
enum Param { Color([f64;3]), Scalar(f64) }
fn color_channel(ch:&str)->bool {matches!(ch,"base_color"|"sheen_tint")}
impl Param {
    fn check(&self, channel:&str)->bool{
        match self {
            Self::Color(v)=>color_channel(channel)&&v.iter().all(|x|(0.0..=1.0).contains(x)),
            Self::Scalar(v)=>!color_channel(channel) && (0.0..=1.0).contains(v)
        }
    }
}
// Preserve the v1 write order and hashes when the optional channels are absent.
const OUTPUTS:&[&str]=&["base_color","roughness","metallic","ao","normal",
    "alpha","transmission","ior","coat_weight","coat_roughness",
    "sheen_weight","sheen_roughness","sheen_tint"];
// Demand an independent source declaration and a matching input for every image port.
// Compile each writer against only the preceding writer of the same channel.
fn compile(s:&Recipe)->Res<Value>{
    require(s.schema=="surface.layers.v1" && valid(&s.id) && s.revision>0, "invalid schema, id or revision")?;
    require(local_name(&s.uv) && valid(&s.registration),"missing UV or registration")?;
    require((1..=32).contains(&s.layers.len()) && s.images.len()<=64 && s.unbound.len()<=64,"layer/resource budget")?;
    let mut unresolved=Set::new();
    for u in &s.unbound {
        require(!u.allow_material_height && local_name(&u.file) && local_name(&u.label)
            && !u.missing.is_empty() && u.missing.iter().all(|s|local_name(s))
            && unresolved.insert(u.file.to_lowercase()),"invalid or duplicate unbound resource")?;
    }
    let mut images=Map::new();
    let mut bindings=Map::new();
    let mut total=0u64;
    for im in &s.images {
        let id=&im.id;
        require(valid(id) && images.insert(id,im).is_none(),format!("duplicate or invalid image: {id}"))?;
        require(im.registration==s.registration && im.uv==s.uv,format!("UV/registration mismatch: {id}"))?;
        require(matches!(im.bits,8|16) && im.size_px.iter().all(|v|(1..=4096).contains(v))
            && im.sha256.len()==64 && im.sha256.bytes().all(|c|c.is_ascii_hexdigit()&&!c.is_ascii_uppercase())
            && !im.bindings.is_empty() && im.landmarks.len()<=64,format!("invalid dimensions, bits, digest or bindings: {id}"))?;
        total+=u64::from(im.size_px[0])*u64::from(im.size_px[1]);
        for b in &im.bindings {
            require(bindings.insert(&b.port,(id,&b.component)).is_none(),format!("multiple sources for {}",b.port))?;
        }
    }
    require(total<=80*1024*1024,"decoded pixel budget exceeded")?;
    let mut ids=Set::new();
    let mut ports=Set::new();
    let mut need_normal=false;
    let mut height_count=0;
    let mut steps=vec![];
    let mut consumers=Map::new();
    let mut previous=Map::<&str,&str>::new();
    for (index,l) in s.layers.iter().enumerate(){
        let id=&l.id;
        let base=index==0;
        let weight_only=l.kind=="final_weight";
        require(valid(id) && ids.insert(id),format!("duplicate or invalid layer: {id}"))?;
        require((0.0..=1.).contains(&l.strength) && if base {l.kind=="base"&&l.enabled&&l.strength==1.}
            else {matches!(l.kind.as_str(),"over"|"roughness"|"final_weight") && (!weight_only || l.strength==1.)},
            format!("invalid base/order/type/strength: {id}"))?;
        let mut signals=Map::<&str,&str>::new();
        for p in &l.inputs {
            let ch=p.channel.as_str();
            let port=&p.port;
            require((OUTPUTS.contains(&ch)||matches!(ch,"height"|"coverage"|"exposure"))
                && port.strip_suffix(&format!(".{ch}")).is_some_and(valid)
                && ports.insert(port) && signals.insert(ch,port).is_none(),
                format!("duplicate/invalid port or channel: {id}/{port}"))?;
            need_normal|=ch=="normal";
            height_count+=usize::from(ch=="height");
            let mask=matches!(ch,"exposure"|"coverage");
            let mut ok=!matches!(ch,"normal"|"height"|"ior") && !(weight_only&&mask);
            match &p.source {
                Source::Constant{value}=>ok &= value.check(ch),
                Source::Checker{scale,low,high}=>ok &= (0.001..=10000.).contains(scale) && low.check(ch)&&high.check(ch),
                Source::Image{image,component,encoding}=>{
                    require(encoding.as_deref()==(ch=="ior").then_some("ior_x3_plus_1"),
                        format!("encoding ior_x3_plus_1 required only for IOR images: {id}/{port}"))?;
                    let im=images.get(image).ok_or_else(||format!("missing image {image} for {port}"))?;
                    let rgb=color_channel(ch)||ch=="normal";
                    let expected=if color_channel(ch) {"sRGB"} else {"Non-Color"};
                    ok=im.role==expected && bindings.remove(port)==Some((image,component))
                        && if rgb {component=="RGB"}
                        else if weight_only&&mask {component=="R"}
                        else {matches!(component.as_str(),"R"|"G"|"B")};
                }
            }
            require(ok,format!("source type, component, role or declaration conflict: {id}/{port}"))?;
        }
        let has=|c:&str|signals.contains_key(c);
        let mask=signals.get("coverage").or_else(||signals.get("exposure"));
        require(!(has("coverage")&&has("exposure")),format!("ambiguous mask: {id}"))?;
        if base {
            require(mask.is_none() && has("base_color") && has("roughness") && has("metallic"),
                "base requires color, roughness, metallic and no mask")?;
        } else if matches!(l.kind.as_str(),"roughness"|"final_weight"){
            require(has("roughness")&&has("coverage")&&signals.len()==2,format!("roughness and coverage only: {id}"))?;
        }
        require(!has("height")||has("normal"),format!("height requires same-layer normal: {id}"))?;
        let writes:Vec<_>=OUTPUTS.iter().copied().filter(|c|has(c)).collect();
        require(!writes.is_empty(),format!("no channel: {id}"))?;
        let mut below=Map::new();
        for &ch in &writes {
            if let Some(last)=previous.insert(ch,id){below.insert(ch,last);}
            else if !base {return Err(format!("base must supply {ch} before {id}"))}
        }
        for (&ch,&port) in &signals {
            let ends=match ch {
                "coverage"|"exposure"=>writes.clone(),
                "height"=>vec!["normal"],
                _=>vec![ch],
            };
            consumers.insert(port,ends);
        }
        steps.push(json!({"id":id,"writes":writes,"below":below,"mask":mask,"signals":signals}));
    }
    require(bindings.is_empty(),format!("missing bound inputs: {:?}",bindings.keys().collect::<Vec<_>>()))?;
    require(match &s.normal {
        Some(n)=>need_normal && n.space=="tangent"&& n.basis_uv==s.uv&& n.green=="+Y"&& n.triangulation=="observed",
        None=>!need_normal
    },"normal requires observed triangulation, tangent +Y and matching basis UV")?;
    require(match &s.height {
        Some(h)=>height_count==1 && (0.0..=1.).contains(&h.zero) && (1e-8..=1.).contains(&h.metres_per_unit)
            && h.mode=="bump_once",
        None=>height_count==0
    },"height requires exactly one bump, zero and metres_per_unit")?;
    Ok(json!({"schema":"surface.layers.compiled.v1","spec":s,"steps":steps,"consumers":consumers,
        "outputs":previous,"sampling":{"uv":s.uv,"registration":s.registration,"tile":1001,
            "filter":"linear","extension":"extend","origin":"bottom_left","ao":"separate"}}))
}

#[cfg(test)]
mod rgb_tests {
    use super::*;

    #[test]
    fn ior_encoding_is_explicit_and_only_on_the_ior_image_source() {
        let mut sample: Value = serde_json::from_str(include_str!("../../minimal.json")).unwrap();
        let r = &mut sample["recipe"];
        r["images"] = json!([{"id":"packed","role":"Non-Color","bits":16,"size_px":[1,1],
            "uv":"CoatingUV","registration":"tile-b.r2","sha256":"a".repeat(64),
            "bindings":[{"port":"base.ior","component":"R"},{"port":"base.alpha","component":"G"}]}]);
        for (channel, component) in [("ior","R"), ("alpha","G")] {
            r["layers"][0]["inputs"].as_array_mut().unwrap().push(json!({
                "port":format!("base.{channel}"),"channel":channel,
                "source":{"kind":"image","image":"packed","component":component}}));
        }
        let plan = |s: &Value| compile(&serde_json::from_value(s.clone()).unwrap());
        assert!(plan(r).unwrap_err().contains("ior_x3_plus_1"));
        r["layers"][0]["inputs"][3]["source"]["encoding"] = json!("ior_x3_plus_1");
        let result = plan(r).unwrap();
        assert_eq!(result["outputs"]["ior"], "base");
        assert!(result["spec"]["layers"][0]["inputs"][4]["source"].get("encoding").is_none());
        r["layers"][0]["inputs"][4]["source"]["encoding"] = json!("ior_x3_plus_1");
        assert!(plan(r).unwrap_err().contains("base.alpha"));
    }

    #[test]
    fn rgb_accepts_8_and_16_bit_samples_with_their_declared_role() {
        let mut sample: Value = serde_json::from_str(include_str!("../../minimal.json")).unwrap();
        let r = &mut sample["recipe"];
        r["normal"] = json!({"space":"tangent", "basis_uv":"CoatingUV",
                             "green":"+Y", "triangulation":"observed"});
        for (i, (channel, role)) in [("base_color", "sRGB"), ("normal", "Non-Color")].iter().enumerate() {
            let port = format!("base.{channel}");
            let id = format!("rgb{i}");
            r["images"].as_array_mut().unwrap().push(json!({"id":id, "role":role, "bits":16,
                "size_px":[1,1], "uv":"CoatingUV", "registration":"tile-b.r2",
                "sha256":"a".repeat(64), "bindings":[{"port":port,"component":"RGB"}]}));
            let input = json!({"port":port,"channel":channel,
                               "source":{"kind":"image","image":id,"component":"RGB"}});
            let inputs = r["layers"][0]["inputs"].as_array_mut().unwrap();
            if i == 0 { inputs[0] = input; } else { inputs.push(input); }
        }
        let valid = |s: &Value| compile(&serde_json::from_value(s.clone()).unwrap()).is_ok();
        assert!(valid(r));
        r["images"][0]["bits"] = json!(8);
        assert!(valid(r));
        r["images"][1]["bits"] = json!(12);
        assert!(!valid(r));
        r["images"][1]["bits"] = json!(8);
        assert!(valid(r));
        r["images"][1]["role"] = json!("sRGB");
        assert!(!valid(r));
    }
}

// Avoid JSON formatter differences for e.g. 1e-5 vs 0.00001 on the Python boundary.
fn canonical(v:&Value)->Value{
    match v{
        Value::Object(o)=>Value::Object(o.iter().map(|(k,v)|(k.clone(),canonical(v))).collect::<Map<_,_>>().into_iter().collect()),
        Value::Array(a)=>Value::Array(a.iter().map(canonical).collect()),
        Value::Number(n)=>json!(["#f64",format!("{:016x}",n.as_f64().unwrap().to_bits())]),
        _=>v.clone()
    }
}
fn prepare(mut r:Request)->Res<Value>{
    require(r.op=="layers.prepare","expected layers.prepare")?;
    let s=&mut r.recipe;
    // Only layer order carries meaning. Keep identities independent of display/file order.
    s.images.sort_by(|a,b|a.id.cmp(&b.id));
    for i in &mut s.images {i.bindings.sort_by(|a,b|a.port.cmp(&b.port));}
    for l in &mut s.layers {l.inputs.sort_by(|a,b|a.channel.cmp(&b.channel));}
    let mut plan=compile(s)?;
    let mut evidence=Map::new();
    let mut files=Map::new();
    for i in &s.images {
        let path=r.paths.get(&i.id).ok_or_else(||format!("missing frozen path: {}",i.id))?;
        let proof=pixels::verify(i,path,s).map_err(|e|format!("{}: {e}",i.id))?;
        files.insert(&i.id,&i.sha256);
        evidence.insert(&i.id,proof);
    }
    require(r.paths.len()==files.len(),"extra path(s) not referenced by recipe")?;
    let sha=hash(&serde_json::to_vec(&canonical(&plan)).map_err(|e|e.to_string())?);
    plan["sha256"]=json!(sha);
    Ok(json!({"recipe":plan,"paths":r.paths,"files":files,"evidence":evidence}))
}
/// Input is one strict request. The caller must reject duplicate JSON keys at parse time.
pub fn execute(input:&serde_json::Value)->Result<serde_json::Value,String>{
    prepare(serde_json::from_value(input.clone()).map_err(|e|e.to_string())?)
}
pub fn from_bytes(input:&[u8])->Res<Value>{
    prepare(serde_json::from_slice(input).map_err(|e|e.to_string())?)
}
