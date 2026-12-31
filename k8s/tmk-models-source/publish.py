"""Deploy only reviewed app blobs from exact Git commit to isolated runtime NAS."""
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path, PurePosixPath

REPO = "git@github.com:ticklemykeys/ticklemykeys.com.git"
RUNTIME = Path("/runtime")
SPEC = Path("/config/release.json")
# The reviewed MVP's explicit runtime file set; do not "copy all" from a private repo.
ALLOWED = {
    "backend/server.py", "backend/catalog-preview.json",
    "frontend/index.html", "frontend/app.js", "frontend/styles.css",
    "frontend/workshop-fonts.css", "frontend/workshop-grain.svg",
    "frontend/tmk-mark.png", "frontend/workshop-display.woff",
    "frontend/workshop-display-black.woff", "frontend/fraunces-OFL.txt",
    "frontend/jost-OFL.txt", "frontend/42block-top-squooshed.webp",
}
SHA256 = re.compile(r"[0-9a-f]{64}")
COMMIT = re.compile(r"[0-9a-f]{40}")
MAX_FILE = 5 * 1024 * 1024
MAX_TOTAL = 20 * 1024 * 1024

def digest(data):
    return hashlib.sha256(data).hexdigest()

def load_spec(raw):
    spec = json.loads(raw)
    if set(spec) != {"commit", "prefix", "files"} or not COMMIT.fullmatch(spec["commit"]):
        raise ValueError("A pinned 40-character commit is required")
    prefix = PurePosixPath(spec["prefix"])
    if prefix.is_absolute() or not prefix.parts or ".." in prefix.parts or str(prefix) != spec["prefix"]:
        raise ValueError("Invalid source prefix")
    if set(spec["files"]) != ALLOWED or not all(SHA256.fullmatch(v) for v in spec["files"].values()):
        raise ValueError("Exact complete allowlist and digests required")
    return spec

def regular(path):
    return stat.S_ISREG(path.lstat().st_mode)

def verify(stage, raw, spec):
    if stage.is_symlink() or not stage.is_dir():
        raise ValueError("Unsafe existing release directory")
    expected = ALLOWED | {"release.json"}
    actual = {str(p.relative_to(stage)) for p in stage.rglob("*") if not p.is_dir() or p.is_symlink()}
    if actual != expected:
        raise ValueError("Unexpected files in staged release")
    for path, checksum in spec["files"].items():
        p = stage / path
        if not regular(p) or p.stat().st_size > MAX_FILE or digest(p.read_bytes()) != checksum:
            raise ValueError("Release file digest mismatch: " + path)
    if not regular(stage / "release.json") or (stage / "release.json").read_bytes() != raw:
        raise ValueError("Release manifest mismatch")

def git(cwd, *args):
    # No shell, no untrusted option expansion.
    return subprocess.check_output(["git", "-C", str(cwd), *args], timeout=120)

def read_blobs(source, spec):
    git(source, "init", "-q")
    git(source, "remote", "add", "origin", REPO)
    git(source, "fetch", "--depth=1", "--no-tags", "origin", spec["commit"])
    got = git(source, "rev-parse", "FETCH_HEAD^{commit}").decode().strip()
    if got != spec["commit"]:
        raise ValueError("Fetched SHA differs from reviewed commit")
    files = {}
    for relative, expected in sorted(spec["files"].items()):
        path = spec["prefix"] + "/" + relative
        listing = git(source, "ls-tree", "-z", got, "--", path)
        # Only real regular Git blobs, not symlinks or submodules.
        if listing.count(b"\0") != 1:
            raise ValueError("Missing or ambiguous blob: " + relative)
        info, found = listing[:-1].split(b"\t", 1)
        mode, typ, obj = info.split()
        if mode not in (b"100644", b"100755") or typ != b"blob" or found.decode() != path:
            raise ValueError("Not a regular tracked blob: " + relative)
        size = int(git(source, "cat-file", "-s", obj.decode()))
        if size > MAX_FILE:
            raise ValueError("Blob exceeds per-file ceiling: " + relative)
        data = git(source, "cat-file", "blob", obj.decode())
        if len(data) != size or digest(data) != expected:
            raise ValueError("Reviewed blob digest mismatch: " + relative)
        files[relative] = data
    if sum(map(len, files.values())) > MAX_TOTAL:
        raise ValueError("Release exceeds byte ceiling")
    return files

def publish(raw, files, root):
    spec = load_spec(raw)
    target = root / spec["commit"]
    if target.exists() or target.is_symlink():
        verify(target, raw, spec)
        return target
    temporary = Path(tempfile.mkdtemp(prefix=".stage-", dir=root))
    try:
        temporary.chmod(0o755)
        for relative, data in files.items():
            if relative not in ALLOWED or digest(data) != spec["files"][relative]:
                raise ValueError("Payload does not match reviewed allowlist")
            p = temporary / relative
            p.parent.mkdir(parents=True, exist_ok=True)
            p.parent.chmod(0o755)
            p.write_bytes(data)
            p.chmod(0o644)
        (temporary / "release.json").write_bytes(raw)
        (temporary / "release.json").chmod(0o644)
        verify(temporary, raw, spec)
        # Same filesystem. Do not replace existing nonempty releases.
        try:
            os.rename(temporary, target)
        except FileExistsError:
            verify(target, raw, spec)
        verify(target, raw, spec)
        return target
    finally:
        if temporary.exists():
            shutil.rmtree(temporary)

def main():
    if sys.version_info < (3, 10):
        raise SystemExit("Python 3.10+ required")
    print("Python " + sys.version.split()[0], flush=True)
    raw = SPEC.read_bytes()
    spec = load_spec(raw)
    if not RUNTIME.is_dir() or RUNTIME.is_symlink():
        raise ValueError("Unsafe runtime mount")
    target = RUNTIME / spec["commit"]
    if target.exists() or target.is_symlink():
        verify(target, raw, spec)
    else:
        with tempfile.TemporaryDirectory(prefix="tmk-source-") as path:
            files = read_blobs(Path(path), spec)
            publish(raw, files, RUNTIME)
    print("STAGED commit=" + spec["commit"] + " manifest_sha256=" + digest(raw), flush=True)

if __name__ == "__main__":
    main()
