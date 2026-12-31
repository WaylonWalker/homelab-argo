"""Pin source deployment from the separately verified exact runtime checkout.

Use only after confirming that the source is reachable at the given Git SHA
and the local bytes are identical to the corresponding upstream Git blobs.
This script does not fetch, push, merge or contact a cluster.
"""
import argparse
import hashlib
import json
from pathlib import Path
from publish import ALLOWED, COMMIT, MAX_FILE, MAX_TOTAL, load_spec

def main():
    p = argparse.ArgumentParser()
    p.add_argument("commit")
    p.add_argument("source", type=Path, help="Local directory containing backend/ and frontend/")
    args = p.parse_args()
    if not COMMIT.fullmatch(args.commit):
        p.error("Expected exact 40-character reviewed commit SHA")

    root = Path(__file__).resolve().parent
    spec = {"commit": args.commit, "prefix": "tools/tmk-models", "files": {}}
    total = 0
    for rel in sorted(ALLOWED):
        f = args.source / rel
        if f.is_symlink() or not f.is_file() or f.stat().st_size > MAX_FILE:
            p.error("Missing/unsafe runtime file: " + rel)
        raw = f.read_bytes()
        total += len(raw)
        spec["files"][rel] = hashlib.sha256(raw).hexdigest()
    if total > MAX_TOTAL:
        p.error("Runtime bundle exceeds total size bound")
    raw = (json.dumps(spec, sort_keys=True, separators=(",", ":")) + "\n").encode()
    load_spec(raw)
    digest = hashlib.sha256(raw).hexdigest()

    job = root / "job.yaml"
    text = job.read_text()
    needle = "name: tmk-models-stage-unverified"
    if needle not in text:
        p.error("Job already pinned; intentionally reset for a new release")
    job_text = text.replace(needle, "name: tmk-models-stage-" + args.commit[:12])
    deploy = root.parent / "tmk-models" / "deployment.yaml"
    text = deploy.read_text()
    replacements = {
        "name: TMK_MODELS_RELEASE_COMMIT\n              value: UNVERIFIED_DO_NOT_MERGE":
            "name: TMK_MODELS_RELEASE_COMMIT\n              value: " + args.commit,
        "name: TMK_MODELS_MANIFEST_SHA256\n              value: UNVERIFIED_DO_NOT_MERGE":
            "name: TMK_MODELS_MANIFEST_SHA256\n              value: " + digest,
        "path: /mnt/main/walkershare/waylon/tmk-models-runtime/UNVERIFIED_DO_NOT_MERGE":
            "path: /mnt/main/walkershare/waylon/tmk-models-runtime/" + args.commit,
    }
    for needle, repl in replacements.items():
        if text.count(needle) != 1:
            p.error("Deployment placeholder absent/ambiguous")
        text = text.replace(needle, repl)
    job.write_text(job_text)
    deploy.write_text(text)
    (root / "release.json").write_bytes(raw)
    print(f"PINNED commit={args.commit} manifest_sha256={digest} files={len(spec['files'])} bytes={total}")

if __name__ == "__main__":
    main()
