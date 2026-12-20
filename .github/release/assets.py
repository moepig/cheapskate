"""Check the complete asset set before creating a tag and again after transfer."""

import hashlib
import json
import os
import shutil
import tarfile
import zipfile
from pathlib import Path

BINARY = "cheapskate-cli"


def expected(version):
    suffixes = {'linux': '.tar.gz', 'darwin': '.tar.gz', 'windows': '.zip'}
    return {f"{BINARY}_{version}_{system}_{arch}{ext}" for system, ext in suffixes.items()
            for arch in ("amd64", "arm64")}


def sha256(path):
    with path.open("rb") as stream:
        return "sha256:" + hashlib.file_digest(stream, "sha256").hexdigest()


def verify(directory, version):
    names = expected(version.removeprefix("v"))
    manifest = directory / "checksums.txt"
    hashes = {}
    for line in manifest.read_text().splitlines():
        digest, name = line.split("  ")
        if name not in names or name in hashes:
            raise ValueError("Unexpected or duplicate asset")
        path = directory / name
        if not path.is_file() or not path.stat().st_size or sha256(path) != "sha256:" + digest:
            raise ValueError("Asset checksum mismatch: " + name)
        if name.endswith(".zip"):
            with zipfile.ZipFile(path) as archive:
                if archive.testzip() or BINARY + ".exe" not in archive.namelist():
                    raise ValueError("Invalid ZIP file")
        elif name.endswith(".tar.gz"):
            with tarfile.open(path) as archive:
                if not archive.getmember(BINARY).size:
                    raise ValueError("Empty archive binary")
        hashes[name] = "sha256:" + digest
    if hashes.keys() != names:
        raise ValueError("Missing release assets")
    hashes[manifest.name] = sha256(manifest)
    return hashes


if __name__ == "__main__":
    output = Path("distribution")
    output.mkdir()
    version = os.environ["VERSION"]
    metadata = json.loads(Path("dist/metadata.json").read_text())
    if metadata["tag"] != version or metadata["commit"] != os.environ["SHA"]:
        raise ValueError("Unexpected build revision or version")
    for artifact in json.loads(Path("dist/artifacts.json").read_text()):
        if artifact["name"] in expected(version[1:]) | {"checksums.txt"}:
            shutil.copyfile(artifact["path"], output / artifact["name"])
    verify(output, version)
