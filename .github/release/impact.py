"""Compare go.mod versions and pinned Dockerfile digests."""

import json
import os
import re
import subprocess

DOCKERFILES = ['build/Dockerfile.reconciler', 'build/Dockerfile.webconsole']


def test_file(path):
    return path.endswith("_test.go") or path.startswith(("test/", "tests/"))


def dependency_file(path):
    return path in {"go.mod", "go.sum", *DOCKERFILES}


def compatible(old, new, sdk=False):
    def version(value):
        if re.fullmatch(r"v?\d+\.\d+\.\d+", value):
            return tuple(map(int, value.removeprefix("v").split(".")))

    a, b = version(old), version(new)
    return bool(a and b and a < b and a[0] == b[0] and
                (a[1] == b[1] or (a[0] > 0 and not sdk)))


def snapshot(sha):
    mod = subprocess.check_output(["git", "show", sha + ":go.mod"])
    manifest = json.loads(subprocess.check_output(
        ["go", "mod", "edit", "-json", "/dev/stdin"], input=mod, env=dict(os.environ, GOWORK="off")))
    deps = manifest.pop("Require") or []
    manifest["direct"] = sorted(d["Path"] for d in deps if not d.get("Indirect"))
    sdk = (manifest.pop("Go"), manifest.pop("Toolchain", "").removeprefix("go"))
    return manifest, sdk, {d["Path"]: d["Version"] for d in deps}


def compare(base, sha, files):
    before, old_sdk, old = snapshot(base)
    after, sdk, new = snapshot(sha)
    if before != after or old.keys() != new.keys():
        return "manual", "Module set or build directives changed"
    for a, b in zip(old_sdk, sdk):
        if a != b and not compatible(a, b, sdk=True):
            return "manual", "Go version requires review"
    for key, version in new.items():
        if old[key] != version and not compatible(old[key], version):
            return "manual", "Incompatible or unknown module update"
    dockerfiles = set(files).intersection(DOCKERFILES)
    for path in dockerfiles:
        digest = r"(?m)^(FROM \S+@sha256:)[a-f0-9]{64}(?=\s|$)"
        before, after = (subprocess.check_output(["git", "show", ref + ":" + path], text=True)
                         for ref in (base, sha))
        if re.sub(digest, r"\1", before) != re.sub(digest, r"\1", after):
            return "manual", "Dockerfile changed beyond pinned image digests"
    if old != new or old_sdk != sdk or dockerfiles:
        return "candidate", "Compatible dependency update"
    return "skipped", "Dependency versions unchanged"
