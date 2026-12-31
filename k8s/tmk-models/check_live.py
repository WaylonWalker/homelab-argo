"""Read-only public release identity check; no cluster credentials or POST.

A ready backend must return its verified manifest_sha256 from the existing
/readyz JSON before this tool certifies the exact release. The initial
deployment does not include that field, so asset-only matches remain PARTIAL.
"""
import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

HOST = "https://models.ticklemykeys.com"
ROOT_DOCUMENT_SHA = {"670842148a1dc38a1b91d4745c0617c4bf695db0": "cac4153ee20d723a6e083248d409ef0dd84986fa9b2e5e1ddca1eb09d29995be", "9e0840a2fe14521b477f12525034ffd04d0a9021": "cac4153ee20d723a6e083248d409ef0dd84986fa9b2e5e1ddca1eb09d29995be", "c88675a6e4d935478c9cac63cddc3b720043a7db": "cac4153ee20d723a6e083248d409ef0dd84986fa9b2e5e1ddca1eb09d29995be", "4ebebd51a4ea5e0d379cac8fe16937982cd76a7b": "f71de4bb7bb0cc10a56af0123a5f20c54c2c3156a35837c983b4104f25ef1bd7", "5e833b15385e3718264eb9cb92cb834ca9668bc7": "f71de4bb7bb0cc10a56af0123a5f20c54c2c3156a35837c983b4104f25ef1bd7"}
ASSETS = {
    "/": "frontend/index.html",
    "/app.js": "frontend/app.js",
    "/styles.css": "frontend/styles.css",
    "/42block-top-squooshed.webp": "frontend/42block-top-squooshed.webp",
}

def fetch(path):
    # No redirects and no state-modifying methods. Bound response sizes.
    raw = subprocess.check_output(["curl","--max-time","20","--max-filesize","5242880",
                                   "-sS","-w","\n%{http_code}",HOST+path],timeout=25)
    data,status=raw.rsplit(b"\n",1)
    if status != b"200":
        raise ValueError(f"{path} returned HTTP {status.decode()}")
    return data

def verify(raw, get=fetch):
    spec=json.loads(raw)
    expected=hashlib.sha256(raw).hexdigest()
    ready=json.loads(get("/readyz"))
    if ready.get("status")!="ready":
        raise ValueError("Live readiness gate has not passed")
    if ready.get("manifest_sha256") not in (None,expected):
        raise ValueError("Live backend reports a different release")
    if json.loads(get("/healthz")).get("status")!="ok":
        raise ValueError("Live health check failed")
    assets=dict(ASSETS)
    if "frontend/preview3d.mjs" in spec["files"]:
        assets["/preview3d.mjs"]="frontend/preview3d.mjs"
    for route,rel in assets.items():
        expected_asset = ROOT_DOCUMENT_SHA.get(spec["commit"],spec["files"][rel]) if route=="/" else spec["files"][rel]
        if hashlib.sha256(get(route)).hexdigest()!=expected_asset:
            raise ValueError("Live asset digest mismatch: "+route)
    if not ready.get("manifest_sha256"):
        return False, f"PARTIAL: ready and reviewed assets match {expected}; backend identity field absent"
    return True, f"LIVE_RELEASE_OK commit={spec['commit']} manifest_sha256={expected}"

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("manifest",type=Path)
    a=p.parse_args()
    try:
        ok,message=verify(a.manifest.read_bytes())
        print(message)
        return 0 if ok else 2
    except (ValueError,KeyError,OSError,subprocess.CalledProcessError,subprocess.TimeoutExpired) as exc:
        print("LIVE_RELEASE_HOLD:",exc,file=sys.stderr)
        return 1

if __name__=="__main__":
    sys.exit(main())
