"""Source-only release-gate tests with local synthetic and optional actual runtime."""
import hashlib
import ast
import importlib.util
import json
import os
import pathlib
import shutil
import socket
import subprocess
import sys
import tempfile
import unittest
import yaml
from unittest.mock import patch

HERE = pathlib.Path(__file__).resolve().parent
SOURCE = HERE.parent/"tmk-models-source"
sys.path.insert(0,str(SOURCE))
import pin_release as pin
import publish
import check_live

# Synthetic test server: only loopback health, catalogue, profiles and checked files.
FIXTURE_SERVER = b'''import http.server, json, os, pathlib
root=pathlib.Path(__file__).parent
receipt=root/"editorial/receipt.json"
rows=[]; artifacts={}
if receipt.is_file():
 for item in json.loads(receipt.read_bytes())["items"]:
  row={k:item[k] for k in ("id","family","source_url","media_url","sha256")}
  row.update(url="/api/v1/artifacts/"+item["sha256"],mime="image/webp",size_bytes=item["bytes"],visibility="public-editorial")
  rows.append(row); artifacts[row["url"]]=root/"editorial"/item["filename"]
class Handler(http.server.BaseHTTPRequestHandler):
 def do_GET(self):
  mime="application/json"
  if self.path=="/readyz": data=b'{"status":"ready"}'
  elif self.path=="/healthz": data=b'{"status":"ok"}'
  elif self.path=="/api/v1/catalog": data=json.dumps({"parts":[{"id":"fixture"}],"release":False,"demo":True,"editorial_images":rows}).encode()
  elif self.path=="/api/v1/profiles": data=b'{"profiles":[{"ready_for_print":false}]}'
  elif self.path in artifacts: data=artifacts[self.path].read_bytes(); mime="image/webp"
  else:
   data=(pathlib.Path(os.environ["TMK_MODELS_WEB_DIR"])/(self.path.strip("/") or "index.html")).read_bytes()
  self.send_response(200);self.send_header("Content-Type",mime);self.end_headers();self.wfile.write(data)
http.server.HTTPServer((os.environ["TMK_MODELS_BIND"],int(os.environ["TMK_MODELS_PORT"])),Handler).serve_forever()
'''

def fixture():
    # Generate synthetic metadata for whatever explicitly approved editorial paths
    # the current release has, never read or embed a real editorial asset.
    files={path:path.encode() for path in publish.ALLOWED}
    files["backend/server.py"]=FIXTURE_SERVER
    items=[]
    for path,data in sorted(files.items()):
        if path.startswith("backend/editorial/") and path.endswith(".webp"):
            filename=pathlib.PurePosixPath(path).name
            items.append({"id":filename.removesuffix(".webp"),"family":"fixture-family",
                          "source_url":"https://example.invalid/source","media_url":"https://example.invalid/media",
                          "filename":filename,"sha256":hashlib.sha256(data).hexdigest(),"bytes":len(data),
                          "status":"verified","content_type":"image/webp","http_status":200,
                          "magic":"RIFF WEBP","decoder":"synthetic-fixture"})
    if items:
        receipt="backend/editorial/receipt.json"
        if receipt not in files: raise AssertionError("Fixture needs approved receipt path")
        files[receipt]=json.dumps({"items":items,"verified_count":len(items),"verified_total_bytes":sum(x["bytes"] for x in items)}).encode()
    return files

def obj(path):
    return yaml.safe_load(path.read_text())

def template(o):
    return o["spec"]["template"]["spec"]

class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=pathlib.Path(self.temp.name)
        self.files=fixture()
        self.next_commit="a"*40
        self.raw=pin.manifest(self.next_commit,self.files)
        self.digest=hashlib.sha256(self.raw).hexdigest()
        self.old=publish.load_spec((SOURCE/"release.json").read_bytes())["commit"]

    def tearDown(self):
        self.temp.cleanup()

    def gitops_copy(self):
        p=self.root/"repo/k8s"
        for directory in (HERE,SOURCE):
            shutil.copytree(directory,p/directory.name,ignore=shutil.ignore_patterns("__pycache__"))
        return p

    def snapshot(self,p):
        return {str(x.relative_to(p)):x.read_bytes() for x in p.rglob("*") if x.is_file()}

    def test_stage_and_promote_are_disjoint(self):
        root=self.gitops_copy()
        old=self.snapshot(root)
        self.assertEqual(pin.stage(root,self.raw),self.digest)
        staged=self.snapshot(root)
        self.assertEqual({p for p in old if old[p]!=staged[p]},
                         {"tmk-models-source/job.yaml","tmk-models-source/release.json"})
        self.assertEqual(pin.promote(root,self.digest,self.old,check_main=False),(self.next_commit,self.digest))
        promoted=self.snapshot(root)
        self.assertEqual({p for p in staged if staged[p]!=promoted[p]},
                         {"tmk-models/deployment.yaml","tmk-models/preflight.yaml"})
        for path in ("tmk-models/pvc.yaml","tmk-models/service.yaml","tmk-models/ingress.yaml",
                     "tmk-models/networkpolicy.yaml","tmk-models-source/release.json"):
            self.assertEqual(staged[path],promoted[path])
        for path in ("deployment.yaml","preflight.yaml"):
            self.assertEqual(pin.current_pin((root/"tmk-models"/path).read_text()),[self.next_commit,self.digest])

    def test_unmerged_stage_and_wrong_digest_fail_without_writes(self):
        root=self.gitops_copy()
        repo=root.parent
        def git(*args):
            return subprocess.check_output(["git","-C",str(repo),*args],stderr=subprocess.DEVNULL)
        git("init","-q")
        git("add",".")
        git("-c","user.name=Fixture","-c","user.email=fixture@example.invalid","commit","-qm","baseline")
        git("update-ref","refs/remotes/origin/main","HEAD")
        pin.stage(root,self.raw)
        staged=self.snapshot(root)
        with self.assertRaisesRegex(ValueError,"not merged"):
            pin.promote(root,self.digest,self.old)
        self.assertEqual(staged,self.snapshot(root))
        with self.assertRaisesRegex(ValueError,"manifest SHA mismatch"):
            pin.promote(root,"b"*64,self.old,check_main=False)
        self.assertEqual(staged,self.snapshot(root))
        git("add",".")
        git("-c","user.name=Fixture","-c","user.email=fixture@example.invalid","commit","-qm","stage")
        git("update-ref","refs/remotes/origin/main","HEAD")
        pin.promote(root,self.digest,self.old)
        self.assertEqual(pin.current_pin((root/"tmk-models/deployment.yaml").read_text())[0],self.next_commit)

    def test_proof_file_tampering_fails(self):
        src=self.root/"source";src.mkdir()
        for rel,data in self.files.items():
            path=src/rel;path.parent.mkdir(exist_ok=True,parents=True);path.write_bytes(data)
        proof={"commit":self.next_commit,"blobs":{k:pin.blob_sha(v) for k,v in self.files.items()}}
        self.assertEqual(pin.proof_files(src,self.next_commit,proof),self.files)
        (src/"frontend/app.js").write_bytes(b"wrong")
        with self.assertRaisesRegex(ValueError,"Git blob SHA mismatch"):
            pin.proof_files(src,self.next_commit,proof)

    def test_explicit_additive_editorial_allowlist(self):
        root=self.gitops_copy()
        extra={"backend/editorial/receipt.json":b"{}", "backend/editorial/study.webp":b"webp-fixture"}
        expanded=publish.ALLOWED | set(extra)
        with patch.object(publish,"ALLOWED",expanded), patch.object(pin,"ALLOWED",expanded):
            raw=pin.manifest(self.next_commit,{**self.files,**extra})
            # The old release is still the exact previous approved subset.
            pin.stage(root,raw)
            staged_raw=(root/"tmk-models-source/release.json").read_bytes()
            self.assertEqual(set(publish.load_spec(staged_raw)["files"]),expanded)
            with self.assertRaisesRegex(ValueError,"allowlist"):
                pin.manifest(self.next_commit,self.files)
            with self.assertRaisesRegex(ValueError,"allowlist"):
                pin.manifest(self.next_commit,{**self.files,**extra,"backend/editorial/unreviewed.webp":b"extra"})
            runtime=self.root/"approved-runtime";runtime.mkdir()
            dst=publish.publish(raw,{**self.files,**extra},runtime)
            self.assertEqual((dst/"backend/editorial/study.webp").read_bytes(),extra["backend/editorial/study.webp"])
            (dst/"backend/editorial/unreviewed.webp").write_bytes(b"extra")
            with self.assertRaisesRegex(ValueError,"Unexpected files"):
                publish.verify(dst,raw,publish.load_spec(raw))

    def test_editorial_preflight_contract(self):
        c=template(obj(HERE/"preflight.yaml"))["containers"][0]
        tree=ast.parse(c["command"][2])
        helper=next(node for node in tree.body if isinstance(node,ast.FunctionDef) and node.name=="verify_editorial")
        h=ast.Module(body=[helper], type_ignores=[])
        rel="backend/editorial/study.webp"
        image=self.root/rel;image.parent.mkdir(parents=True);image.write_bytes(b"fixture-webp")
        digest=hashlib.sha256(image.read_bytes()).hexdigest()
        url="/api/v1/artifacts/"+digest
        row={"id":"study","family":"family-a","source_url":"https://example.invalid/source",
             "media_url":"https://example.invalid/media","sha256":digest,"url":url,
             "mime":"image/webp","size_bytes":image.stat().st_size,"visibility":"public-editorial"}
        receipt_rel="backend/editorial/receipt.json"
        item={k:row[k] for k in ("id","family","source_url","media_url","sha256")}
        item.update(filename="study.webp",bytes=image.stat().st_size,status="verified",
                    content_type="image/webp",http_status=200,magic="RIFF WEBP",decoder="fixture-decoder")
        receipt={"verified_count":1,"verified_total_bytes":image.stat().st_size,"items":[item]}
        receipt_bytes=json.dumps(receipt).encode()
        (self.root/receipt_rel).write_bytes(receipt_bytes)
        response={url:(image.read_bytes(),"image/webp")}
        ns={"spec":{"files":{rel:digest,receipt_rel:hashlib.sha256(receipt_bytes).hexdigest()}},
            "root":self.root,"hashlib":hashlib,"json":json,
            "response_bytes":lambda path,size:response[path]}
        exec(compile(h,"<preflight-editorial>","exec"),ns)
        check=ns["verify_editorial"]
        check({"editorial_images":[row]})
        for rows in ([],[row,row],[{**row,"sha256":"b"*64}],[{**row,"url":"https://external.invalid/file"}],[{**row,"size_bytes":1}],[{**row,"mime":"image/jpeg"}],[{**row,"visibility":"private"}],[{**row,"family":"wrong"}],[{**row,"source_url":"https://external.invalid/changed"}]):
            with self.subTest(rows=rows),self.assertRaises(RuntimeError):
                check({"editorial_images":rows})
        response[url]=(image.read_bytes(),"image/jpeg")
        with self.assertRaisesRegex(RuntimeError,"Editorial response"):
            check({"editorial_images":[row]})
        response[url]=(b"bad","image/webp")
        with self.assertRaisesRegex(RuntimeError,"Editorial response"):
            check({"editorial_images":[row]})

    def test_live_verifier_requires_actual_backend_identity(self):
        data={route:self.files[rel] for route,rel in check_live.ASSETS.items()}
        if "frontend/preview3d.mjs" in self.files:
            data["/preview3d.mjs"]=self.files["frontend/preview3d.mjs"]
        data["/healthz"]=b'{"status":"ok"}'
        data["/readyz"]=json.dumps({"status":"ready","manifest_sha256":self.digest}).encode()
        self.assertTrue(check_live.verify(self.raw,data.__getitem__)[0])
        data["/readyz"]=b'{"status":"ready"}'
        self.assertFalse(check_live.verify(self.raw,data.__getitem__)[0])
        data["/readyz"]=json.dumps({"status":"ready","manifest_sha256":"b"*64}).encode()
        with self.assertRaisesRegex(ValueError,"different release"):
            check_live.verify(self.raw,data.__getitem__)
        data["/readyz"]=json.dumps({"status":"ready","manifest_sha256":self.digest}).encode()
        data["/app.js"]=b"old bytes"
        with self.assertRaisesRegex(ValueError,"asset digest mismatch"):
            check_live.verify(self.raw,data.__getitem__)

    def test_glb_response_contract(self):
        # Tiny structural fixture; no real model bytes or CAD needed.
        import struct
        command=template(obj(HERE/"preflight.yaml"))["containers"][0]["command"][2]
        tree=ast.parse(command)
        f=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=="verify_glb_payload")
        ns={"hashlib":hashlib,"json":json}
        exec(compile(ast.Module(body=[f],type_ignores=[]),"<glb-preflight>","exec"),ns)
        def fixture_bytes(external=False):
            a={"count":3,"componentType":5126,"type":"VEC3","min":[0,0,0],"max":[1,1,1]}
            doc={"accessors":[a],"buffers":[{"byteLength":36,**({"uri":"unexpected"} if external else {})}]}
            raw=json.dumps(doc).encode();raw+=b" "*((-len(raw))%4)
            positions=struct.pack("<9f",0,0,0,1,0,0,0,1,1)
            return struct.pack("<4sII",b"glTF",2,28+len(raw)+len(positions))+struct.pack("<I4s",len(raw),b"JSON")+raw+struct.pack("<I4s",len(positions),b"BIN\x00")+positions
        b=fixture_bytes()
        row={"size_bytes":len(b),"sha256":hashlib.sha256(b).hexdigest(),"triangles":1,"bounds_m":[[0,0,0],[1,1,1]]}
        ns["response_bytes"]=lambda *args:(b,"model/gltf-binary")
        ns["verify_glb_payload"](row,"/exact")
        for badrow in ({**row,"sha256":"0"*64},{**row,"bounds_m":[[0,0,0],[2,2,2]]}):
            with self.assertRaises(RuntimeError):
                ns["verify_glb_payload"](badrow,"/exact")
        ns["response_bytes"]=lambda *args:(b,"application/octet-stream")
        with self.assertRaises(RuntimeError):
            ns["verify_glb_payload"](row,"/exact")
        ext=fixture_bytes(True); ns["response_bytes"]=lambda *args:(ext,"model/gltf-binary")
        with self.assertRaises(RuntimeError):
            ns["verify_glb_payload"]({**row,"size_bytes":len(ext),"sha256":hashlib.sha256(ext).hexdigest()},"/exact")

    def test_hook_contract(self):
        pre=obj(HERE/"preflight.yaml")
        iso=obj(HERE/"preflight-isolation.yaml")
        dep=obj(HERE/"deployment.yaml")
        service=obj(HERE/"service.yaml")
        pvc=obj(HERE/"pvc.yaml")
        hook="argocd.argoproj.io/hook"
        wave="argocd.argoproj.io/sync-wave"
        self.assertEqual(pre["metadata"]["annotations"][hook],"PreSync")
        self.assertEqual(iso["metadata"]["annotations"][hook],"PreSync")
        self.assertLess(int(iso["metadata"]["annotations"][wave]),int(pre["metadata"]["annotations"][wave]))
        self.assertEqual(iso["spec"]["ingress"],[])
        self.assertEqual(iso["spec"]["egress"],[])
        self.assertEqual(iso["spec"]["podSelector"]["matchLabels"],pre["spec"]["template"]["metadata"]["labels"])
        self.assertNotEqual(service["spec"]["selector"],pre["spec"]["template"]["metadata"]["labels"])
        self.assertEqual(dep["spec"]["strategy"]["type"],"Recreate")
        self.assertEqual(pvc["spec"]["accessModes"],["ReadWriteOnce"])
        self.assertEqual(pvc["metadata"]["annotations"]["argocd.argoproj.io/sync-options"],"Prune=false,Delete=false")
        job=template(pre)
        self.assertFalse(job["automountServiceAccountToken"])
        self.assertTrue(job["securityContext"]["runAsNonRoot"])
        self.assertTrue(job["containers"][0]["securityContext"]["readOnlyRootFilesystem"])
        self.assertTrue(job["containers"][0]["volumeMounts"][0]["readOnly"])
        self.assertEqual(job["volumes"][0]["hostPath"]["type"],"Directory")
        self.assertFalse(any("persistentVolumeClaim" in v or "secret" in v for v in job["volumes"]))
        self.assertEqual(pin.current_pin((HERE/"deployment.yaml").read_text()),pin.current_pin((HERE/"preflight.yaml").read_text()))
        self.assertEqual(job["containers"][0]["command"][2].split("import subprocess, time, urllib.request",1)[0],
                         template(dep)["containers"][0]["command"][2].split("os.execv(sys.executable",1)[0])

    def test_preflight_success_and_fail_closed(self):
        old_state=self.root/"old-live-cache";old_state.mkdir()
        sentinel=old_state/"keep.sqlite";sentinel.write_bytes(b"old live state must remain")
        runtime=self.root/"runtime";runtime.mkdir()
        # Legacy synthetic fixture is deliberately not the new document contract.
        # The new contract is exercised separately using the exact actual runtime.
        files={k:v for k,v in self.files.items() if not k.startswith(("backend/revision-renders/","backend/native-previews/","backend/diagnostic-preview/"))}
        with patch.object(publish,"ALLOWED",set(files)), patch.object(pin,"ALLOWED",set(files)):
            self.raw=pin.manifest(self.next_commit,files)
            self.digest=hashlib.sha256(self.raw).hexdigest()
            bundle=publish.publish(self.raw,files,runtime)
        c=template(obj(HERE/"preflight.yaml"))["containers"][0]
        with socket.socket() as sock:
            sock.bind(("127.0.0.1",0));port=sock.getsockname()[1]
        def run(path):
            code=c["command"][2].replace("/app/backend/server.py",str(path/"backend/server.py")).replace('pathlib.Path("/app")','pathlib.Path('+repr(str(path))+')').replace('TMK_MODELS_WEB_DIR="/app/frontend"', 'TMK_MODELS_WEB_DIR='+repr(str(path/"frontend"))).replace('TMK_MODELS_DATA_DIR="/preflight-data"', 'TMK_MODELS_DATA_DIR='+repr(str(self.root/"fresh-state"))).replace('"8080"',repr(str(port))).replace("127.0.0.1:8080","127.0.0.1:"+str(port))
            env={**os.environ,"TMK_MODELS_RELEASE_COMMIT":self.next_commit,"TMK_MODELS_MANIFEST_SHA256":self.digest}
            return subprocess.run([sys.executable,"-c",code],env=env,capture_output=True,timeout=60)
        ok=run(bundle)
        self.assertEqual(ok.returncode,0,ok.stderr)
        self.assertIn(b"PREFLIGHT_OK",ok.stdout)
        missing=run(runtime/"not-staged")
        self.assertNotEqual(missing.returncode,0)
        self.assertNotIn(b"PREFLIGHT_OK",missing.stdout)
        (bundle/"frontend/app.js").write_bytes(b"tampered")
        bad=run(bundle)
        self.assertNotEqual(bad.returncode,0)
        self.assertIn(b"release file SHA mismatch",bad.stderr)
        self.assertEqual(sentinel.read_bytes(),b"old live state must remain")

if __name__=="__main__":
    unittest.main()
