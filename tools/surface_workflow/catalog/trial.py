"""Run from the workspace with python -B. Only new directories under the catalog audit are accepted."""
from pathlib import Path
from copy import deepcopy
import argparse
import json
import os
import shutil
import subprocess
import sys
import time
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from surface_workflow import catalog
from surface_workflow.catalog import PROJECT, AUDIT, ASSET, LIBRARY, POLICY
from surface_workflow.jobs import Failure, digest, read, write, require, sha

B2 = PROJECT/"runtime/audit/material-b2-integration-20261217/release02"
HEAD = "05d9ce61a7758fd96a1afdf88ac64c2bd4b2f738600f173d38036f1b6f3c7b55"


def environment(root):
    env = {k:v for k,v in os.environ.items() if not k.startswith(("BLENDER_", "PYTHON"))}
    for k,d in (("TEMP","temp"), ("TMP","temp"), ("TMPDIR","temp"), ("LOCALAPPDATA","local"),
                ("APPDATA","roaming"), ("BLENDER_USER_RESOURCES","."), ("BLENDER_USER_CONFIG","config"),
                ("BLENDER_USER_CACHE","cache"), ("BLENDER_USER_EXTENSIONS","extensions"),
                ("BLENDER_USER_SCRIPTS","scripts"), ("BLENDER_USER_DATAFILES","datafiles")):
        (root/d).mkdir(parents=True,exist_ok=True)
        env[k] = str(root/d)
    env.update(PYTHONDONTWRITEBYTECODE="1", PYTHONPYCACHEPREFIX=str(root/"pycache"),
               OMP_NUM_THREADS="2",OPENBLAS_NUM_THREADS="1")
    return env


def checked(row):
    require(Path(row["file"]).is_file() and sha(row["file"]) == row["sha256"], "candidate changed")
    return row


class Trial:
    def __init__(self, out):
        require(out.parent == AUDIT and out.resolve() == out and not out.exists(), "new trial directory required")
        out.mkdir()
        self.root = out
        self.jobs = out/"jobs"
        self.jobs.mkdir()
        self.logs = out/"logs"
        self.logs.mkdir()
        self.env = environment(out/"env")
        self.timings = []
        self.b2 = catalog.accepted(B2, HEAD)
        discover = self.cli("discover", "discover", "--product", "asset-library", "--actions", "--limit", "100")
        require(any(i["action_id"]=="asset.use_individual" for i in discover["actions"]["items"]),
                "missing asset CLI")
        self.blender = discover["selected_blender"]["file"]
        self.cli("discover-surface","discover","--product","surface","--actions")
        self.orig = self.b2["head"]
        self.request = self.b2["request"]
        self.library = out/"library"
        self.profile = out/"profile"
        self.pkg = out/"bundle"
        self.rejections = {}

    def run(self, label, args, env, cwd):
        t = time.perf_counter()
        proc = subprocess.run(args,cwd=cwd,env=env,capture_output=True,timeout=240,
                              creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        seconds = round(time.perf_counter()-t,3)
        self.timings.append(dict(label=label,seconds=seconds,exit=proc.returncode))
        with (self.logs/(label+".log")).open("xb") as f:
            f.write(proc.stdout+b"\n"+proc.stderr)
        print(label,proc.returncode,seconds,flush=True)
        return proc

    def cli(self,label,*argv,negative=False):
        proc = self.run(label,[shutil.which("pwsh"),"-NoProfile","-File",str(PROJECT/"blenderctl.ps1"),
                               "--jobs-dir",self.jobs,"--timeout","150",*argv], self.env, PROJECT)
        result = json.loads(proc.stdout.decode("utf-8-sig"))
        write(self.logs/(label+".json"),result)
        require(result["ok"] == (proc.returncode==0) and result["ok"]!=negative,
                str(result.get("error") or "expected rejection"))
        if negative:
            self.rejections[label] = result["error"]
            return result["error"]
        return result["data"]

    def host(self,label,mode,src=None,output=None,negative=None,**args):
        folder = self.profile if mode == "master" else self.root/"host"/label
        folder.mkdir(parents=True, exist_ok=False)
        if src:
            checked(src)
            args.update(source=src["file"],sha256=src["sha256"])
        if output:
            args.update(out=str(output))
        path = folder/"job.json"
        write(path,dict(mode=mode,directory=str(folder),**args))
        proc = self.run(label,[self.blender,"--background","--factory-startup","--disable-autoexec",
                              "--offline-mode","--threads","2","--python-exit-code","9",
                              "--python",str(catalog.HERE/"host.py"),"--",str(path)],environment(folder),folder)
        if negative:
            require(proc.returncode==9 and negative.encode() in proc.stdout+proc.stderr and
                    not (folder/"result.json").exists() and not (output and output.exists()),
                    "expected rejection "+negative)
            self.rejections[label]=negative
            return
        require(proc.returncode==0,(proc.stdout+proc.stderr).decode("utf8","replace")[-850:])
        result = read(folder/"result.json")
        require(result["version"]=="5.3.0" and result["build"]=="02f0899d78e3","unexpected Blender host")
        if mode in ("read","edit","single","append","render","fault"):
            require(not result["surface_imported"],"native process imported plugin")
        if src:
            checked(src)
        if output:
            require(checked(result["candidate"])["file"] == str(output),"wrong output")
        return result

    def prepare(self):
        source = dict(file=self.orig["candidate"], sha256=self.orig["sha256"])
        original = self.cli("source","surface","inspect",source["file"],"--expected-sha256",source["sha256"],
                            "--object",self.request["object"],"--slot","0")
        require(original["target"]["surface"] == self.b2["written"]["surface"],"cold source mismatch")
        self.pin = catalog.pack(self.root/"original-package", self.b2)
        shutil.copytree(self.root/"original-package",self.pkg)
        self.library.mkdir()
        copy = self.root/"work-copy.blend"
        shutil.copyfile(source["file"],copy)
        self.master = self.host("master","master",dict(file=str(copy),sha256=source["sha256"]),
                                self.library/ASSET,object=self.request["object"],
                                provenance=self.b2["source"],written=self.b2["written"])
        self.ident = dict(master=self.master["master"],baseline=self.master["row"])
        self.host("source-master","verify-master",self.master["candidate"],**self.ident)
        fixture = self.host("fixture","fixture",output=self.root/"clean.blend",
                            geometry=self.request["source"],geometry_sha256=self.request["expected_sha256"])
        self.scene,self.clean=fixture["scene"],fixture["candidate"]
        write(self.root/"source.json",dict(provenance=self.b2["source"],master=self.master,
                                          package_sha256=self.pin,fixture=fixture))
        self.origin = self.find("find-A")

    def find(self,label):
        lookup = self.cli(label,"asset","find-assets","--name",LIBRARY,"--type","Material",
                          "--profile",self.profile,"--native","--blend",ASSET)
        return catalog.placement(lookup,self.library,self.profile,self.master["candidate"]["sha256"],
                                 self.request["edit"]["name"])

    def use(self,label,source,obj,descriptor=None,negative=False):
        lookup = self.origin if descriptor is None else descriptor
        param = self.logs/(label+".params.json")
        target = dict(scene=self.scene,object=obj,slot=0,expected_material=None)
        write(param,dict(file=source["file"],expected_sha256=source["sha256"],
                         target=target,profile=str(self.profile),**lookup))
        out = self.root/(label+".blend")
        placed = self.cli(label,"asset","use-asset","--params",param,"--output",out,negative=negative)
        checked(source)
        if negative:
            require(not out.exists(), "negative use wrote a candidate")
            return placed
        require(placed["runtime"]["pid"]!=placed["independent_reopen"]["pid"] and
                placed["placement"]["object"]==obj and placed["target"]==target and placed["source"]==source and
                placed["asset"]==lookup["asset"] and placed["existing_content_preserved"] and
                placed["placement"]["material"]==self.request["edit"]["name"] and
                placed["candidate"]["file"]==str(out) and not placed["resources"],"placement evidence mismatch")
        checked(placed["candidate"])
        return placed

    def compose(self,label,src,obj,edit,old=None,negative=False):
        checked(src)
        req = dict(schema="surface.request.v2", branch=label, generation=0, object=obj, slot=0,
                   expected_material=old, source=src["file"],expected_sha256=src["sha256"],edit=edit)
        path = self.logs/(label+".request.json")
        write(path,req)
        result=self.cli(label,"surface","run","--request-id",label,"--request",path,negative=negative)
        checked(src)
        if negative:
            require(not list((self.jobs/"surface/requests"/("id-"+label)).glob("*/candidate.blend")),
                    "negative case wrote a candidate")
            return result
        receipt=result["receipt"]
        require(result["phase"]=="verified" and receipt["report"]["independent_reopen"] and
                receipt["report"]["instance"]==receipt["permit"]["instance_id"] and
                result["receipt_sha256"]==digest(receipt), "unverified compose")
        return checked(dict(file=receipt["candidate"],sha256=receipt["candidate_sha256"])),receipt


    def route(self, kind):
        native = kind == "native"
        doc = self.master["master"] if native else read(self.pkg/"manifest.json")
        source_hash = self.master["candidate"]["sha256"] if native else self.pin
        definition = dict(id=doc["id"],revision=doc["revision"],route=kind,sha256=source_hash,
                          source=doc["source"],use=POLICY,redistribute=False)
        require(doc["source"] == self.b2["source"], "wrong accepted source")
        context = dict(objects="",definition=definition)
        src = self.clean
        rows, stages, drift = {}, [], ""
        for name in "ABC":
            label = kind+"-"+name.lower()
            material = "Paint."+name
            placement_sha = None
            if native:
                if name != "A":
                    require(self.find("find-"+name)==self.origin, "library source changed")
                    check = self.host(label+"-guard","check",src,drift=drift,**context)
                    require(check["rows"] == rows, "changed before reuse")
                placement = self.use("place-"+name,src,name)
                require(placement["reuse"] == (name!="A"),"unexpected reuse")
                placement_sha = digest(placement)
                released = self.host(label+"-release","release",placement["candidate"],
                                    self.root/(label+"-ready.blend"),object=name,origin=self.origin,
                                    material=material,anchor=context.get("anchor"),**self.ident)
                src, edit = released["candidate"], released["edit"]
                context.update(origin=self.origin,anchor=released["anchor"],**self.ident)
                rows["S"] = released["anchor"]
            else:
                target = catalog.inputs(self.request["edit"],name,0,material)
                write(self.logs/(label+".target.json"),target)
                edit = catalog.resolve(self.pkg,self.pin,target)
            built, receipt = self.compose(label,src,name,edit)
            context["objects"] += name
            stamped = self.stamp(label,built,receipt,context,name,placement_sha)
            current = stamped["rows"]
            require(all(current[k] == v for k,v in rows.items()), "prior instance changed")
            for field in ("graph","roughness","target","pixels","packed","recipe","first"):
                require(current[name][field] == self.master["row"][field], "wrong source "+field)
            src,rows = stamped["candidate"],current
            stages.append(dict(step=label,source=source_hash,placement_sha256=placement_sha,
                               candidate=src,rows=rows,receipt_sha256=digest(receipt)))
            if name in "BC":
                changed = "A" if name=="B" else "B"
                step = kind+"-edit-"+changed
                modified = self.host(step,"edit",src,self.root/(step+".blend"),modify=changed,
                                     roughness=.65 if changed=="A" else .27,
                                     note="local native edit "+changed,**context)
                require(modified["before"]==rows,"wrong edit baseline")
                src,rows = modified["candidate"],modified["rows"]
                drift += changed
                cold = self.host(step+"-cold","read",src,**context)
                require(cold["rows"]==rows and cold["pid"]!=modified["pid"], "edit lost on cold read")
                stages.append(dict(step=step,candidate=src,rows=rows))
        checked(self.master["candidate"])
        result = dict(context=context,stages=stages,rows=rows,candidate=src,receipt=receipt)
        write(self.root/(kind+".json"),result)
        return result

    def stamp(self,label,built,receipt,context,name,placement_sha,parent=None):
        report=receipt["report"]
        stamped=self.host(label+"-stamp","stamp",built,self.root/(label+".blend"),object=name,
                          instance=report["instance"],record_sha256=report["family"]["record_sha256"],
                          receipt_sha256=digest(receipt),placement_sha256=placement_sha,parent=parent,**context)
        cold=self.host(label+"-cold","read",stamped["candidate"],**context)
        require(cold["pid"] != stamped["pid"] and cold["rows"] == stamped["rows"], "cold stamp mismatch")
        return stamped

    def offline(self,kind,route):
        src,rows,context = route["candidate"],route["rows"],route["context"]
        context = dict(context, absent=[str(self.library), str(self.pkg),str(self.root/"original-package"),
                                        str(self.root/"work-copy.blend")])
        cold = self.host(kind+"-offline","read",src,**context)
        require(cold["rows"] == rows,"missing or changed data without catalog")
        check=self.host(kind+"-reconnect","check",src,drift="AB",**context)
        require(check["rows"] == rows,"post-edit source mismatch")
        label=kind+"-revise"
        revision=route["receipt"]["report"]["family"]["record_sha256"]
        edit=dict(op="revise",name="Revised.C",expected_record=revision,
                  edits=[dict(op="pin",site="material",id="roughness",value=.09,origin="user")])
        built,receipt=self.compose(label,src,"C",edit,"Paint.C")
        require(receipt["report"]["family"]["roughness"]==.09,"revise failed")
        stamp=self.stamp(label,built,receipt,context,"C",rows["C"]["trace"]["placement_sha256"],
                         parent=rows["C"])
        new=stamp["rows"]
        require(all(new[k]==r for k,r in rows.items() if k!="C") and
                abs(new["C"]["target"]-.09)<1e-6 and new["C"]["graph"]!=rows["C"]["graph"] and
                new["C"]["instance"]!=rows["C"]["instance"] and new["C"]["pixels"]==rows["C"]["pixels"],
                "revision changed unrelated contents")
        preview=self.host(kind+"-render","render",stamp["candidate"],
                          image=str(self.root/(kind+".png")),**context)
        require(preview["row"]==new["C"],"wrong rendered material")
        only=self.host(kind+"-append","append",stamp["candidate"],self.root/(kind+"-only.blend"),
                       material="Revised.C",absent=context["absent"])
        cold=self.host(kind+"-single","single",only["candidate"],absent=context["absent"])
        private=cold["row"]["packed_path"]
        require(cold["row"]==dict(new["C"],path=cold["row"]["path"],packed_path=private) and
                private!=new["C"]["packed_path"] and cold["row"]["path"].replace(chr(92),"/")==private,
                "material-only append lost data or reused writable path")
        return dict(candidate=stamp["candidate"],rows=new,only=only["candidate"],receipt=receipt,
                    preview=preview["render"])

    def reject(self,label,func,expected):
        try:
            func()
        except Failure as e:
            require(expected in str(e),label+": "+str(e))
            self.rejections[label]=str(e)
            return
        raise AssertionError(label+" unexpectedly passed")

    def negatives(self,routes):
        manifest = read(self.pkg/"manifest.json")
        recipe = read(self.pkg/"recipe.json")
        valid = catalog.inputs(self.request["edit"],"A",0,"Bad")
        bad = deepcopy(valid)
        del bad["bindings"]["contact"]
        self.reject("unlicensed",lambda: catalog.resolve(self.pkg,self.pin,valid,"redistribute"),"license")
        self.reject("missing-role",lambda: catalog.resolve(self.pkg,self.pin,bad),"missing or aliased")
        self.reject("wrong-head",lambda: catalog.accepted(B2,"0"*64),"digest mismatch")
        self.reject("wrong-manifest",lambda: catalog.resolve(self.pkg,"0"*64,valid),"manifest digest")
        bad = deepcopy(valid)
        bad["bindings"]["guard"] = "Missing.Guard"
        error=self.compose("no-guard",self.clean,"A",catalog.resolve(self.pkg,self.pin,bad),negative=True)
        require("guard" in error["message"],"missing attribute was not diagnosed")
        # Same basename, valid altered contents. The independently frozen manifest must win.
        for label,why in (("replacement","recipe digest"),("missing-file","missing file"),
                          ("traversal","path or revision")):
            folder=self.root/label
            folder.mkdir()
            doc=deepcopy(manifest)
            if label=="traversal":
                doc["recipe"]["path"]="../recipe.json"
            if label!="missing-file":
                write(folder/"recipe.json",dict(recipe,strength=.25) if label=="replacement" else recipe)
            key=write(folder/"manifest.json",doc)
            self.reject(label,lambda: catalog.resolve(folder,key,valid),why)

        # The real asset resolver must reject a same-path, different .blend even when its asset is valid.
        old = self.root/"frozen-library"
        self.library.rename(old)
        self.library.mkdir()
        try:
            altered=self.library/ASSET
            # Change only the valid copy's compression. Keep its native mark and actual material intact.
            self.host("repacked","repack",dict(file=str(old/ASSET),sha256=self.master["candidate"]["sha256"]),
                      altered,**self.ident)
            require(sha(altered)!=self.master["candidate"]["sha256"],"unchanged negative fixture")
            self.reject("stale-lookup",lambda:self.find("replacement-lookup"),"wrong native material")
            error=self.use("replacement-source",self.clean,"A",negative=True)
            require(error["code"]=="CONFLICT","stale source identity not rejected")
        finally:
            self.library.rename(self.root/"replacement-library")
            old.rename(self.library)
        require(self.find("restored-lookup")==self.origin,"restored library mismatch")
        native=routes["native"]
        context=native["context"]
        for fault,err in (("duplicate","duplicate source anchor"),("changed","anchor changed")):
            sample=self.host(fault,"fault",native["candidate"],self.root/(fault+".blend"),fault=fault,**context)
            self.host(fault+"-guard","check",sample["candidate"],negative=err,drift="AB",**context)
        self.host("missing-guard","check",routes["bundle"]["candidate"],negative="missing or duplicate source",
                  drift="AB",**context)
        wrong=deepcopy(context)
        wrong["origin"]["asset"]["datablock"]="Other"
        self.host("foreign-origin","check",native["candidate"],negative="changed or occupied anchor",
                  drift="AB",**wrong)
        for route,prior in routes.items():
            label=route+"-unresolved"
            edit=dict(op="revise",name="Unsafe.A",expected_record="0"*64,edits=[
                dict(op="pin",site="material",id="roughness",value=.7,origin="user")])
            err=self.compose(label,prior["candidate"],"A",edit,old="Paint.A",negative=True)
            require("unresolved native edits" in err["message"],"drift was not blocked")
            checked(prior["candidate"])
        write(self.root/"negatives.json",self.rejections)

    def complete(self):
        routes = {k:self.route(k) for k in ("native","bundle")}
        self.negatives(routes)
        self.host("master-after","verify-master",self.master["candidate"],**self.ident)
        require(self.b2==catalog.accepted(B2,HEAD),"B2 changed")
        detached=self.root/"disconnected"
        detached.mkdir()
        inputs = (self.library,self.pkg,self.root/"original-package",self.root/"work-copy.blend")
        for folder in inputs:
            folder.rename(detached/folder.name)
        require(not self.library.exists() and not self.pkg.exists(),"catalog still attached")
        result={k:self.offline(k,r) for k,r in routes.items()}
        require(sha(detached/"library"/ASSET)==self.master["candidate"]["sha256"] and
                sha(detached/"bundle/manifest.json")==self.pin,"master changed")
        for folder in inputs:
            (detached/folder.name).rename(folder)
        require(self.find("find-after")==self.origin and self.b2==catalog.accepted(B2,HEAD),
                "final library check failed")
        write(self.root/"passed.json",dict(source=self.b2["source"],results=result,checks=self.rejections,
                                           timings=self.timings))
        print("VERIFIED", self.root, flush=True)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run",default="trial-"+uuid.uuid4().hex[:10])
    options=parser.parse_args()
    trial=Trial(AUDIT/options.run)
    trial.prepare()
    trial.complete()


if __name__=="__main__":
    main()
