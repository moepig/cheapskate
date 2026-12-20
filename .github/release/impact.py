"""Compare the modules selected for the shipped targets at two commits."""

import json
import os
import re
import subprocess
import tarfile
import tempfile
from pathlib import Path

TARGETS = [('./cmd/reconciler', ['linux'], 'lambda.norpc'), ('./cmd/webconsole', ['linux'], ''), ('./cmd/cheapskate-cli', ['linux', 'darwin', 'windows'], '')]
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


def selected(root, declared):
    if not TARGETS:
        return declared
    modules = {}
    for command, systems, tags in TARGETS:
        for system in systems:
            for arch in ("amd64", "arm64"):
                env = dict(os.environ, GOOS=system, GOARCH=arch, CGO_ENABLED="0", GOWORK="off")
                lines = subprocess.check_output([
                    "go", "list", "-mod=readonly", "-deps", "-tags=" + tags,
                    "-f", "{{if .Module}}{{if .Module.Version}}{{.Module.Path}} {{.Module.Version}}{{end}}{{end}}",
                    command], cwd=root, env=env, text=True)
                for line in lines.splitlines():
                    if line:
                        name, version = line.split()
                        modules[command, system, arch, name] = version
    return modules


def snapshot(sha):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        with subprocess.Popen(["git", "archive", sha], stdout=subprocess.PIPE) as proc:
            with tarfile.open(fileobj=proc.stdout, mode="r|") as archive:
                archive.extractall(root, filter="data")
            if proc.wait():
                raise RuntimeError("Cannot read Git tree")
        manifest = json.loads(subprocess.check_output(
            ["go", "mod", "edit", "-json"], cwd=root, env=dict(os.environ, GOWORK="off")))
        deps = manifest.pop("Require") or []
        declared = {d["Path"]: d["Version"] for d in deps}
        manifest["direct"] = sorted(d["Path"] for d in deps if not d.get("Indirect"))
        sdk = (manifest.pop("Go"), manifest.pop("Toolchain", "").removeprefix("go"))
        images = [(root / file).read_text() for file in DOCKERFILES]
        return manifest, sdk, selected(root, declared), images


def compare(base, sha, files):
    before, old_sdk, old, old_images = snapshot(base)
    after, sdk, new, images = snapshot(sha)
    if before != after or old.keys() != new.keys():
        return "manual", "Module set or build directives changed"
    for a, b in zip(old_sdk, sdk):
        if a != b and not compatible(a, b, sdk=True):
            return "manual", "Go version requires review"
    for key, version in new.items():
        if old[key] != version and not compatible(old[key], version):
            return "manual", "Incompatible or unknown module update"
    for a, b in zip(old_images, images):
        digest = r"(?m)^(FROM \S+@sha256:)[a-f0-9]{64}(?=\s|$)"
        if re.sub(digest, r"\1", a) != re.sub(digest, r"\1", b):
            return "manual", "Dockerfile changed beyond pinned image digests"
    if old != new or old_sdk != sdk or old_images != images:
        return "candidate", "Distribution dependencies changed"
    return "skipped", "Distribution dependencies unchanged"
