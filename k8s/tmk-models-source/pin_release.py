"""Two-phase TMK Models source pinning and promotion (no cluster writes).

stage: build an immutable manifest from exact Git objects (preferred) or a
connector-verified local runtime plus upstream Git blob SHA proof, and edit
only the source-stage Job+manifest.

promote: confirm the expected manifest is present in fetched origin/main,
then edit only runtime Deployment+PreSync Job pins. Argo PreSync guards stage
availability and candidate behavior before switching the current Deployment.
"""
import argparse
import hashlib
import json
import re
import subprocess
from pathlib import Path
from publish import ALLOWED, COMMIT, MAX_FILE, MAX_TOTAL, SHA256, load_spec

ROOT = Path(__file__).resolve().parent.parent
PREFIX = "tools/tmk-models"
MOUNT = "/mnt/main/walkershare/waylon/tmk-models-runtime/"
JOB_RE = re.compile(r"(?m)^(  name: tmk-models-stage-)([0-9a-f]{12})$")
COMMIT_RE = re.compile(r"(?m)^(            - name: TMK_MODELS_RELEASE_COMMIT\n              value: )([0-9a-f]{40})$")
HASH_RE = re.compile(r"(?m)^(            - name: TMK_MODELS_MANIFEST_SHA256\n              value: )([0-9a-f]{64})$")
MOUNT_RE = re.compile(r"(?m)^(            path: "+re.escape(MOUNT)+r")([0-9a-f]{40})$")

def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args], timeout=60)

def blob_sha(data):
    return hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()

def exact_git_files(repo, commit):
    if git(repo, "rev-parse", "--verify", commit+"^{commit}").decode().strip() != commit:
        raise ValueError("Source commit is not available as exact local Git object")
    result = {}
    for rel in sorted(ALLOWED):
        path = PREFIX + "/" + rel
        listing = git(repo, "ls-tree", "-z", commit, "--", path)
        if listing.count(b"\0") != 1:
            raise ValueError("Missing source path: " + rel)
        info, found = listing[:-1].split(b"\t", 1)
        mode, typ, obj = info.split()
        if mode not in (b"100644", b"100755") or typ != b"blob" or found.decode() != path:
            raise ValueError("Not a regular Git blob: " + rel)
        if int(git(repo, "cat-file", "-s", obj.decode())) > MAX_FILE:
            raise ValueError("Oversized Git blob: " + rel)
        data = git(repo, "cat-file", "blob", obj.decode())
        if blob_sha(data) != obj.decode():
            raise ValueError("Git blob identity mismatch: " + rel)
        result[rel] = data
    return result

def proof_files(source, commit, proof):
    if proof.get("commit") != commit or set(proof.get("blobs", {})) != ALLOWED:
        raise ValueError("Exact upstream commit and full upstream Git blob SHA proof required")
    result = {}
    for rel in sorted(ALLOWED):
        p = source / rel
        if p.is_symlink() or not p.is_file() or p.stat().st_size > MAX_FILE:
            raise ValueError("Unsafe/missing runtime file: " + rel)
        data = p.read_bytes()
        if blob_sha(data) != proof["blobs"][rel]:
            raise ValueError("Upstream Git blob SHA mismatch: " + rel)
        result[rel] = data
    return result

def manifest(commit, files):
    if not COMMIT.fullmatch(commit) or set(files) != ALLOWED:
        raise ValueError("Exact commit and complete runtime allowlist required")
    if any(len(data) > MAX_FILE for data in files.values()) or sum(map(len, files.values())) > MAX_TOTAL:
        raise ValueError("Runtime byte ceiling exceeded")
    spec = {"commit": commit, "prefix": PREFIX, "files": {k:hashlib.sha256(v).hexdigest() for k,v in sorted(files.items())}}
    raw = (json.dumps(spec, sort_keys=True, separators=(",", ":")) + "\n").encode()
    load_spec(raw)
    return raw

def replace_once(text, pattern, value):
    updated,n = pattern.subn(lambda m:m.group(1)+value, text)
    if n!=1:
        raise ValueError("Missing or ambiguous pin: "+pattern.pattern)
    return updated

def stage(root, raw):
    old = load_spec((root/"tmk-models-source/release.json").read_bytes(),allow_subset=True)
    new = load_spec(raw)
    job = root/"tmk-models-source/job.yaml"
    text=job.read_text()
    match=JOB_RE.search(text)
    if not match or match.group(2)!=old["commit"][:12]:
        raise ValueError("Existing source Job and manifest disagree")
    if old["commit"]!=new["commit"] and old["commit"][:12]==new["commit"][:12]:
        raise ValueError("Source Job name collision; review explicit new Job name")
    if old["commit"]==new["commit"] and (root/"tmk-models-source/release.json").read_bytes()!=raw:
        raise ValueError("Immutable release manifest for same commit cannot be changed")
    job_text=replace_once(text,JOB_RE,new["commit"][:12])
    job.write_text(job_text)
    (root/"tmk-models-source/release.json").write_bytes(raw)
    return hashlib.sha256(raw).hexdigest()

def current_pin(text):
    values=[]
    for pattern in (COMMIT_RE,HASH_RE,MOUNT_RE):
        matches=pattern.findall(text)
        if len(matches)!=1: raise ValueError("Missing/ambiguous runtime pin")
        values.append(matches[0][1])
    if values[0]!=values[2]: raise ValueError("Runtime commit/mount mismatch")
    return values[:2]

def promote(root, expected_sha, expected_current_commit, *, check_main=True):
    release=root/"tmk-models-source/release.json"
    raw=release.read_bytes()
    new=load_spec(raw)
    digest=hashlib.sha256(raw).hexdigest()
    if not SHA256.fullmatch(expected_sha) or expected_sha!=digest:
        raise ValueError("Explicit expected staged manifest SHA mismatch")
    if check_main:
        repo=root.parent
        prefix=str(root.relative_to(repo))
        if git(repo,"show","origin/main:"+prefix+"/tmk-models-source/release.json")!=raw:
            raise ValueError("Stage manifest is not merged in fetched origin/main")
        for name in ("job.yaml","allowlist.json","publish.py","kustomization.yaml"):
            local=(root/"tmk-models-source"/name).read_bytes()
            if git(repo,"show","origin/main:"+prefix+"/tmk-models-source/"+name)!=local:
                raise ValueError("Stage Job input is not merged in fetched origin/main: "+name)
    pending=[]
    for name in ("deployment.yaml","preflight.yaml"):
        path=root/"tmk-models"/name
        text=path.read_text()
        old,old_sha=current_pin(text)
        if old!=expected_current_commit:
            raise ValueError("Current runtime pin differs from explicit expected current release")
        pending.append((path,replace_once(replace_once(replace_once(text,COMMIT_RE,new["commit"]),HASH_RE,digest),MOUNT_RE,new["commit"])))
    if current_pin((root/"tmk-models/deployment.yaml").read_text())!=current_pin((root/"tmk-models/preflight.yaml").read_text()):
        raise ValueError("Live and preflight pins disagree before promotion")
    for path,text in pending:
        path.write_text(text)
    return new["commit"],digest

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    sub=ap.add_subparsers(dest="command",required=True)
    st=sub.add_parser("stage")
    st.add_argument("commit")
    sel=st.add_mutually_exclusive_group(required=True)
    sel.add_argument("--source-repo",type=Path,help="Local private source Git checkout (reads exact commit objects)")
    sel.add_argument("--verified-runtime-dir",type=Path,help="Connector-verified exact runtime directory")
    st.add_argument("--upstream-blob-proof",type=Path,help="Trusted upstream readback JSON: commit and blobs {rel:Git SHA1}")
    pr=sub.add_parser("promote")
    pr.add_argument("--manifest-sha256",required=True)
    pr.add_argument("--current-commit",required=True)
    a=ap.parse_args()
    try:
        if a.command=="stage":
            if not COMMIT.fullmatch(a.commit): raise ValueError("Expected exact 40-character source commit")
            if a.source_repo:
                if a.upstream_blob_proof: raise ValueError("Git-object mode needs no separate proof")
                files=exact_git_files(a.source_repo,a.commit)
            else:
                if not a.upstream_blob_proof: raise ValueError("Runtime directory mode requires trusted upstream Git blob proof")
                files=proof_files(a.verified_runtime_dir,a.commit,json.loads(a.upstream_blob_proof.read_text()))
            digest=stage(ROOT,manifest(a.commit,files))
            print(f"STAGE_PIN commit={a.commit} manifest_sha256={digest}; stage Job+manifest only")
        else:
            commit,digest=promote(ROOT,a.manifest_sha256,a.current_commit)
            print(f"PROMOTION_PIN commit={commit} manifest_sha256={digest}; runtime Deployment+PreSync only")
    except (ValueError,subprocess.CalledProcessError,FileNotFoundError) as exc:
        ap.error(str(exc))

if __name__=="__main__":
    main()
