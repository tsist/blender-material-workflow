use serde_json::{Value, json};
use surface_lineage::execute;

fn run(mut req: Value) -> Value {
    req["schema"] = json!("surface.lineage.v1");
    execute(&req).unwrap()
}

fn snap(d: Value) -> Value {
    let result = run(json!({"op":"snapshot","definition":d}));
    assert_eq!(result["state"],"ready","{result}");
    result["snapshot"].clone()
}

fn def(kind: &str, rev: u32) -> Value {
    let mut d = json!({"kind":kind, "id":kind, "name":"同名", "revision":rev});
    if kind == "material" {
        d["items"] = json!({
            "paint":{"kind":"layer","unit":"mm","semantic":"grain","value":0.6},
            "guard":{"kind":"anchor","unit":"bool","semantic":"excluded","value":false,"name":"保护"},
            "site":{"kind":"mask_port","unit":"ratio","semantic":"mask","value":1}
        });
        d["order"] = json!(["paint","guard","site"]);
    } else {
        d["inputs"] = json!({"guard":{"kind":"anchor","unit":"bool","semantic":"excluded"},
                              "contact":{"kind":"selection","semantic":"contact","unit":"bool"}});
        d["items"] = json!({
            "strength":{"kind":"parameter","unit":"ratio","semantic":"strength","value":1},
            "falloff":{"kind":"parameter","unit":"mm","semantic":"falloff","value":3}
        });
        d["order"] = json!(["strength","falloff"]);
    }
    d
}

fn bind() -> Value {
    json!({"op":"bind","instance_id":"B",
       "material":{"base":snap(def("material",1)),"mode":"linked"},
       "mask":{"base":snap(def("mask",1)),"mode":"linked"},
       "binding":{"mask_site":"site","target":"B0","mapping_sha256":"a".repeat(64),"inputs":{
          "guard":{"id":"guard","kind":"anchor","unit":"bool","semantic":"excluded"},
          "contact":{"id":"B.inner","kind":"selection","semantic":"contact","unit":"bool"}}},
       "raster":{"width":3,"height":1,"source_sha256":"b".repeat(64),"base_hex":"0080ff"},
       "payload":{"layers":{"custom":[0,1],"extra":"preserved"}}})
}

fn cmd(r:&Value) -> Value {
    assert_eq!(r["state"],"ready","{r}");
    json!({"op":"apply","record":r["record"],"expected_sha256":r["record_sha256"]})
}

fn upstream(req:&mut Value, d:Value) {
    let key = d["kind"].as_str().unwrap().to_string();
    req["upgrades"][&key] = json!({"from_sha256":req["record"][&key]["base"]["sha256"],"to":snap(d)});
}

fn fail(v:&Value, reason:&str) {
    assert_eq!(v["state"],"blocked","{v}");
    assert!(v.get("record").is_none() && v.get("effective").is_none());
    assert!(v["issues"].as_array().unwrap().iter().any(|i| i["reason"]==reason),"{reason}: {v}");
}

fn fix(r:&Value) -> Value {
    let mut q = cmd(r);
    q["edits"] = json!([
        {"op":"pin","site":"mask","id":"strength","value":0,"origin":"artist"},
        {"op":"layer","layer":{"id":"private","after":"paint","item":{
            "kind":"layer","unit":"payload","semantic":"patch","value":{"id":"opaque"}}}},
        {"op":"stroke","event":{"id":"u","op":"add","points":[{"x":0,"y":0,"value":200}]}},
        {"op":"stroke","event":{"id":"e","op":"erase","points":[{"x":2,"y":0,"value":255}]}}
    ]);
    run(q)
}

#[test]
fn default_independent_and_all_four_from_clean() {
    let mut default = bind();
    for k in ["material","mask"] { default[k].as_object_mut().unwrap().remove("mode"); }
    let mut material = def("material",2);
    material["items"]["paint"]["value"] = json!(0.5);
    let mut mask = def("mask",2);
    mask["items"]["falloff"]["value"] = json!(4);
    for m in ["independent","linked"] {
        for g in ["independent","linked"] {
            let mut b = bind();
            b["mask"]["mode"] = json!(g);
            b["material"]["mode"] = json!(m);
            if m == "independent" && g == m { assert_eq!(run(default.clone()),run(b.clone())); }
            let base = fix(&run(b));
            let mut q = cmd(&base);
            for (mode,d) in [(m,&material),(g,&mask)] {
                if mode == "linked" { upstream(&mut q,d.clone()); }
                else {
                    let mut bad = q.clone();
                    upstream(&mut bad,d.clone());
                    fail(&run(bad),"INDEPENDENT");
                }
            }
            let out = run(q);
            let r = &out["record"];
            assert_eq!(r["mask"]["local"]["items"]["strength"]["value"],0);
            assert_eq!(r["mask"]["pins"]["strength"],"artist");
            assert_eq!(r["mask"]["local"]["revision"],if g=="linked" {2} else {1});
            assert_eq!(r["material"]["local"]["revision"],if m=="linked" {2} else {1});
            assert_eq!(r["payload"],base["record"]["payload"]);
            assert_eq!(out["effective"]["material"]["order"][1],"private");
            assert_eq!(out["effective"]["paint"]["coverage_hex"],"c88000");
            assert_eq!(run(cmd(&out))["changed"],false);
        }
    }
}

#[test]
fn both_change_same_value_preserves_pin_and_can_conflict_again() {
    let mut q = cmd(&fix(&run(bind())));
    let mut d = def("mask",2);
    d["items"]["strength"]["value"] = json!(0.0);
    upstream(&mut q,d);
    let out = run(q);
    assert_eq!(out["record"]["mask"]["pins"]["strength"],"artist");
    let mut q = cmd(&out);
    upstream(&mut q,def("mask",3));
    fail(&run(q),"FIELD_CONFLICT");
}

#[test]
fn explicit_equal_default_is_not_inheritance() {
    let mut q = cmd(&run(bind()));
    q["edits"] = json!([{"op":"pin","site":"mask","id":"strength","value":1,"origin":"native"}]);
    let mut d = def("mask",2);
    d["items"]["strength"]["value"] = json!(0.8);
    upstream(&mut q,d);
    fail(&run(q),"FIELD_CONFLICT");
}

#[test]
fn atomic_conflict_and_explicit_bound_resolution() {
    let mut q = cmd(&fix(&run(bind())));
    let mut d = def("mask",2);
    d["items"]["strength"]["value"] = json!(0.8);
    upstream(&mut q,d);
    upstream(&mut q,def("material",2));
    let out = run(q.clone());
    fail(&out,"FIELD_CONFLICT");
    let problem = &out["issues"][0];
    assert_eq!(problem["base"],1);
    assert_eq!(problem["local"],0);
    assert_eq!(problem["incoming"],0.8);
    for action in ["local","incoming"] {
        q["upgrades"]["mask"]["resolutions"]["strength"] =
            json!({"take":action,"conflict_sha256":problem["conflict_sha256"]});
        let resolved = run(q.clone());
        assert_eq!(resolved["record"]["material"]["local"]["revision"],2);
        assert_eq!(resolved["record"]["mask"]["local"]["items"]["strength"]["value"],
            if action=="local" {json!(0)} else {json!(0.8)});
    }
    q["upgrades"]["mask"]["resolutions"]["strength"]["conflict_sha256"] = json!("f".repeat(64));
    fail(&run(q),"FIELD_CONFLICT");
}

#[test]
fn identity_versions_and_stale_results() {
    let out = run(bind());
    let mut q = cmd(&out);
    let mut mask = def("mask",2);
    mask["id"] = json!("other");
    upstream(&mut q,mask);
    fail(&run(q.clone()),"SOURCE_ID_CHANGED");
    let mut mask = def("mask",1);
    mask["items"]["falloff"]["value"] = json!(7);
    upstream(&mut q,mask);
    fail(&run(q.clone()),"SOURCE_CONTENT_CHANGED");
    upstream(&mut q,def("mask",2));
    q["upgrades"]["mask"]["to"]["definition"]["items"]["strength"]["value"] = json!(0);
    fail(&run(q.clone()),"SOURCE_CONTENT_CHANGED");
    upstream(&mut q,def("mask",2));
    q["upgrades"]["mask"]["from_sha256"] = json!("0".repeat(64));
    fail(&run(q.clone()),"STALE_BASE");
    q["expected_sha256"] = fix(&out)["record_sha256"].clone();
    fail(&run(q),"STALE_RECORD");
}

#[test]
fn missing_required_inputs_report_together() {
    let mut b = bind();
    b["binding"]["inputs"] = json!({});
    let out = run(b);
    fail(&out,"INPUT_MISSING");
    fail(&out,"ANCHOR_MISSING");
}

#[test]
fn conflicting_units_semantics_and_removed_anchors() {
    let mut q = cmd(&fix(&run(bind())));
    for (field,replacement,reason) in [("unit","m","UNIT_CHANGED"),("kind","asset","SEMANTIC_CHANGED"),
                                      ("semantic","speed","SEMANTIC_CHANGED")] {
        let mut d = def("mask",2);
        d["items"]["falloff"][field] = json!(replacement);
        upstream(&mut q,d);
        fail(&run(q.clone()),reason);
    }
    let mut d = def("material",2);
    let removed = d["items"].as_object_mut().unwrap().remove("guard").unwrap();
    d["items"]["new"] = removed;
    d["order"][1] = json!("new");
    upstream(&mut q,d);
    let out = run(q.clone());
    fail(&out,"ID_REPLACED");
    fail(&out,"ANCHOR_MISSING");
    fail(&out,"SEMANTIC_CHANGED");
    let mut d = def("material",2);
    d["items"].as_object_mut().unwrap().remove("paint");
    d["order"] = json!(["guard","site"]);
    upstream(&mut q,d);
    fail(&run(q),"INSERTION_ANCHOR_MISSING");
}

#[test]
fn valid_reorder_reanchors_private_layer_broken_order_rejected() {
    let mut q = cmd(&fix(&run(bind())));
    let mut d = def("material",2);
    d["order"] = json!(["guard","paint","site"]);
    upstream(&mut q,d.clone());
    assert_eq!(run(q.clone())["effective"]["material"]["order"],json!(["guard","paint","private","site"]));
    q["edits"] = json!([{"op":"order","site":"material","order":["guard","site","paint"]}]);
    fail(&run(q.clone()),"ORDER_CONFLICT");
    q["edits"] = json!([]);
    d["order"] = json!(["site","guard","paint"]);
    upstream(&mut q,d);
    fail(&run(q),"DEPENDENCY_ORDER");
}

#[test]
fn cycle_versus_forward_reference() {
    let mut d = def("mask",1);
    d["items"]["strength"]["depends"] = json!(["falloff"]);
    let forward = run(json!({"op":"snapshot","definition":d}));
    fail(&forward,"DEPENDENCY_ORDER");
    assert_eq!(forward["issues"].as_array().unwrap().len(),1);
    d["items"]["falloff"]["depends"] = json!(["strength"]);
    fail(&run(json!({"op":"snapshot","definition":d})),"DEPENDENCY_CYCLE");
}

#[test]
fn stroke_order_undo_redo_and_mapping_proof() {
    let new = fix(&run(bind()));
    let mut q = cmd(&new);
    q["edits"] = json!([{"op":"stroke","event":{"id":"back","op":"undo","target":"e"}}]);
    let undo = run(q);
    assert_eq!(undo["effective"]["paint"]["coverage_hex"],"c880ff");
    let mut q = cmd(&undo);
    q["edits"] = json!([{"op":"stroke","event":{"id":"again","op":"redo","target":"e"}},
        {"op":"stroke","event":{"id":"next","op":"add","points":[{"x":0,"y":0,"value":0}]}}]);
    let redo = run(q);
    assert_eq!(redo["effective"]["paint"]["coverage_hex"],"008000");
    let mut q = cmd(&redo);
    let mut b = new["record"]["binding"].clone();
    b["target"] = json!("B1");
    q["edits"] = json!([{"op":"rebind","binding":b,"verified":{}}]);
    let out = run(q.clone());
    fail(&out,"REBIND_REQUIRED");
    assert_eq!(out["issues"].as_array().unwrap().len(),6);
    for problem in out["issues"].as_array().unwrap() {
        q["edits"][0]["verified"][problem["at"].as_str().unwrap()] = json!("d".repeat(64));
    }
    let rebound = run(q);
    assert_eq!(rebound["record"]["events"],redo["record"]["events"]);
    assert_eq!(rebound["record"]["raster"],redo["record"]["raster"]);
    assert_eq!(rebound["record"]["binding"]["target"],"B1");
}

#[test]
fn invalid_or_unknown_data_fails_closed() {
    let mut b = bind();
    b["schema"] = json!("surface.lineage.v1");
    b["run"] = json!("ignored?");
    assert!(execute(&b).is_err());
    b.as_object_mut().unwrap().remove("run");
    b["schema"] = json!("surface.lineage.v2");
    assert!(execute(&b).is_err());
    b["raster"]["base_hex"] = json!("xx12aa");
    fail(&run(b),"INVALID_RASTER");
    let mut q = cmd(&fix(&run(bind())));
    q["edits"] = json!([{"op":"stroke","event":{"id":"u","op":"undo","target":"u"}}]);
    fail(&run(q.clone()),"DUPLICATE_EVENT");
    q["edits"][0]["event"]["id"] = json!("wrong");
    fail(&run(q),"HISTORY_MISMATCH");
}
