#!/usr/bin/env bash
# Install this checkout as the locked, non-editable package and confirm the installed code is
# exactly HEAD. Prints the commit and installed digest to record with a result. Exits 1 if they
# differ or the tree is dirty. PIN_ALLOW_DIRTY=1 skips the clean-tree check.
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
export PATH="$HOME/.local/bin:$PATH"
PKG=puzzlebench
# setuptools reuses build/, so a stale copy there would ship files the checkout no longer has.
rm -rf build "$PKG.egg-info"
uv sync -q --locked --python 3.12 --extra harbor --no-editable --reinstall-package puzzlebench
uv run --no-sync python -P - "$PKG" <<'PY'  # -P: import the installed copy, not ./$PKG
import hashlib, importlib, json, os, subprocess, sys
from pathlib import Path

pkg = sys.argv[1]
git = lambda *a: subprocess.run(["git", *a], capture_output=True, text=True, check=True).stdout

def digest(root, names):
    h = hashlib.sha256()
    for n in sorted(n for n in names if n.endswith((".py", ".cpp"))):
        h.update(n.encode() + b"\0" + hashlib.sha256((root / n).read_bytes()).digest())
    return h.hexdigest()

installed_root = Path(importlib.import_module(pkg).__file__).resolve().parent
installed = digest(installed_root, [str(p.relative_to(installed_root)) for p in installed_root.rglob("*")
                                    if p.is_file() and "__pycache__" not in p.parts])
tree = digest(Path(pkg), [n[len(pkg) + 1:] for n in git("ls-files", "-z", pkg, f":!{pkg}/tasks").split("\0") if n])
dirty = bool(git("status", "--porcelain").strip())
print(json.dumps({"commit": git("rev-parse", "HEAD").strip(), "installed_digest": installed,
                  "matches_tree": installed == tree, "dirty": dirty, "imported_from": str(installed_root)}))
if installed != tree:
    sys.exit("provenance_mismatch: installed package differs from the checkout; do not measure")
if dirty and not os.environ.get("PIN_ALLOW_DIRTY"):
    sys.exit("uncommitted changes: commit before measuring so the row's commit is real")
PY
