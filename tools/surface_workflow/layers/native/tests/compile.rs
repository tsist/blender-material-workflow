use serde_json::{Value, json};
use surface_layers::{execute, from_bytes};

const SMALL: &str = include_str!("../../minimal.json");

fn request() -> Value {
    serde_json::from_str(SMALL).unwrap()
}

fn over(id: &str) -> Value {
    json!({
        "kind":"roughness", "id":id, "enabled":true, "strength":0.0,
        "inputs":[
            {"channel":"coverage", "port":format!("{id}.coverage"),
             "source":{"kind":"checker", "scale":4, "low":0.0, "high":1.0}},
            {"channel":"roughness", "port":format!("{id}.roughness"),
             "source":{"kind":"constant", "value":0.0}}
        ]
    })
}

#[test]
fn library_and_stdin_share_normalization() {
    let result = execute(&request()).unwrap();
    assert_eq!(from_bytes(SMALL.as_bytes()).unwrap(), result);
    assert_eq!(result["recipe"]["outputs"]["roughness"], "base");
    assert_eq!(result["recipe"]["sampling"]["origin"], "bottom_left");
    assert_eq!(result["recipe"]["sha256"], "09ef69244fbaba6b87528f4ce2e330f95828a1b4733cd0282916adbc78f265fc");
    assert_eq!(result["recipe"]["consumers"]["base.roughness"], json!(["roughness"]));
}

#[test]
fn only_stack_order_is_semantic() {
    let mut r = request();
    r["recipe"]["layers"].as_array_mut().unwrap().extend([over("dust"), over("wear")]);
    let plan = execute(&r).unwrap();
    assert_eq!(plan["recipe"]["steps"][2]["below"]["roughness"], "dust");
    assert_eq!(plan["recipe"]["spec"]["layers"][2]["strength"], 0.0);
    r["recipe"]["layers"][1]["inputs"].as_array_mut().unwrap().reverse();
    assert_eq!(execute(&r).unwrap(), plan);
    r["recipe"]["layers"].as_array_mut().unwrap().swap(1, 2);
    let moved = execute(&r).unwrap();
    assert_eq!(moved["recipe"]["steps"][2]["below"]["roughness"], "wear");
    assert_ne!(moved["recipe"]["sha256"], plan["recipe"]["sha256"]);
    assert_eq!(moved["recipe"]["consumers"], plan["recipe"]["consumers"]);
}

#[test]
fn disabled_is_not_deleted() {
    let mut r = request();
    let mut l = over("m");
    l["enabled"] = json!(false);
    r["recipe"]["layers"].as_array_mut().unwrap().push(l);
    let plan = execute(&r).unwrap();
    assert_eq!(plan["recipe"]["spec"]["layers"][1]["enabled"], false);
    assert_eq!(plan["recipe"]["steps"][1]["mask"], "m.coverage");
    r["recipe"]["layers"][0]["enabled"] = json!(false);
    assert!(execute(&r).is_err());
}

#[test]
fn optional_scalar_writers_keep_their_own_mask_and_require_a_base() {
    let mut r = request();
    let mut coat = over("coat");
    coat["kind"] = json!("over");
    for ch in ["alpha", "transmission", "coat_weight", "coat_roughness"] {
        let input = |id: &str| json!({"channel":ch, "port":format!("{id}.{ch}"),
                                     "source":{"kind":"constant","value":0.75}});
        r["recipe"]["layers"][0]["inputs"].as_array_mut().unwrap().push(input("base"));
        coat["inputs"].as_array_mut().unwrap().push(input("coat"));
    }
    r["recipe"]["layers"].as_array_mut().unwrap().push(coat);
    let plan = execute(&r).unwrap();
    assert_eq!(plan["recipe"]["consumers"]["coat.coverage"],
               json!(["roughness","alpha","transmission","coat_weight","coat_roughness"]));
    assert_eq!(plan["recipe"]["outputs"]["alpha"], "coat");
    assert_eq!(plan["recipe"]["steps"][1]["below"]["alpha"], "base");
    r["recipe"]["layers"][0]["inputs"].as_array_mut().unwrap().pop();
    assert!(execute(&r).unwrap_err().contains("base must supply coat_roughness"));
}

#[test]
fn sheen_is_typed_masked_and_optional() {
    let mut r=request();
    let mut pile=over("pile");
    pile["kind"]=json!("over");
    pile["inputs"].as_array_mut().unwrap().pop();
    for (channel, value) in [("sheen_weight",json!(0.0)),("sheen_roughness",json!(0.5)),
                              ("sheen_tint",json!([1.0,0.2,0.0]))] {
        let input=|id:&str| json!({"channel":channel,"port":format!("{id}.{channel}"),
                                     "source":{"kind":"constant","value":value}});
        r["recipe"]["layers"][0]["inputs"].as_array_mut().unwrap().push(input("base"));
        pile["inputs"].as_array_mut().unwrap().push(input("pile"));
    }
    r["recipe"]["layers"].as_array_mut().unwrap().push(pile);
    let plan=execute(&r).unwrap();
    assert_eq!(plan["recipe"]["consumers"]["pile.coverage"],
               json!(["sheen_weight","sheen_roughness","sheen_tint"]));
    assert_eq!(plan["recipe"]["steps"][1]["below"]["sheen_tint"],"base");
    for (i,bad) in [(1,json!([0,1,0])),(1,json!(1.001)),(2,json!(-0.1)),(2,json!(false)),
                    (3,json!(1)),(3,json!([1,1])),(3,json!([0,1.1,0])),(3,json!([0,0,0,1]))] {
        let mut invalid=r.clone();
        invalid["recipe"]["layers"][1]["inputs"][i]["source"]["value"]=bad;
        assert!(execute(&invalid).is_err());
    }
    r["recipe"]["layers"][0]["inputs"].as_array_mut().unwrap().pop();
    assert!(execute(&r).unwrap_err().contains("base must supply sheen_tint"));
}

#[test]
fn isolated_tint_does_not_add_a_weight_or_change_the_base() {
    let mut r=request();
    r["recipe"]["layers"][0]["inputs"].as_array_mut().unwrap().push(
        json!({"channel":"sheen_tint","port":"base.sheen_tint",
               "source":{"kind":"checker","scale":4,"low":[0,0,0],"high":[1,0.4,0.8]}}));
    let plan=execute(&r).unwrap();
    assert_eq!(plan["recipe"]["outputs"],json!({"base_color":"base","roughness":"base",
                                                 "metallic":"base","sheen_tint":"base"}));
}

#[test]
fn ior_cannot_be_an_implicit_unit_scalar() {
    let mut r = request();
    let inputs = r["recipe"]["layers"][0]["inputs"].as_array_mut().unwrap();
    inputs.push(json!({"channel":"ior","port":"base.ior","source":{"kind":"constant","value":0.5}}));
    assert!(execute(&r).unwrap_err().contains("base.ior"));
    for enc in [Value::Null, json!("raw"), json!("srgb")] {
        r["recipe"]["layers"][0]["inputs"][3]["source"] =
            json!({"kind":"image","image":"i","component":"R","encoding":enc});
        assert!(execute(&r).unwrap_err().contains("ior_x3_plus_1"));
    }
}

#[test]
fn source_domain_and_type_are_strict() {
    for v in [json!(-0.001), json!(1.01), json!(true), json!([0,1,0]), json!("0")] {
        let mut r = request();
        r["recipe"]["layers"][0]["inputs"][1]["source"]["value"] = v;
        assert!(execute(&r).is_err());
    }
    let mut r = request();
    r["recipe"]["layers"][0]["inputs"][0]["source"] =
        json!({"kind":"checker","low":[0,0,0],"high":[1,0,0],"scale":2});
    assert!(execute(&r).is_ok());
    r["recipe"]["layers"][0]["inputs"][0]["source"]["scale"] = json!(0);
    assert!(execute(&r).is_err());
}

#[test]
fn reject_ambiguous_requests_and_unsafe_unbound_data() {
    let dupe = SMALL.replace("\"paths\": {}", "\"paths\":{\"a\":\"x\",\"a\":\"y\"}");
    assert!(from_bytes(dupe.as_bytes()).unwrap_err().contains("duplicate path"));
    let dupe = SMALL.replace("\"revision\": 1", "\"revision\": 1, \"revision\": 2");
    assert!(from_bytes(dupe.as_bytes()).unwrap_err().contains("duplicate field"));
    let mut r = request();
    r["recipe"]["unbound"] = json!([{"file":"depth.exr","label":"depth",
        "missing":["projection","units"],"allow_material_height":false}]);
    assert_eq!(execute(&r).unwrap()["recipe"]["spec"]["unbound"], r["recipe"]["unbound"]);
    r["recipe"]["unbound"][0]["file"] = json!("../depth.exr");
    assert!(execute(&r).is_err());
}

#[test]
fn reject_reused_anchors_and_unknown_schema() {
    let mut r = request();
    r["recipe"]["layers"].as_array_mut().unwrap().extend([over("a"), over("b")]);
    r["recipe"]["layers"][2]["inputs"][1]["port"] = json!("a.roughness");
    assert!(execute(&r).unwrap_err().contains("duplicate"));
    let mut r = request();
    r["recipe"]["schema"] = json!("surface.layers.v2");
    assert!(execute(&r).is_err());
}
