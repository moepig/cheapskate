"""Build OCI archives without registry credentials. Publish only the verified digests."""

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from plan import history, require, run

IMAGES = [('reconciler', 'build/Dockerfile.reconciler', 'cheapskate-reconciler'), ('webconsole', 'build/Dockerfile.webconsole', 'cheapskate-webconsole')]
ARCHES = ("amd64", "arm64")


def build(version, sha):
    metadata = json.loads(Path("dist/metadata.json").read_text())
    require(metadata["tag"] == version and metadata["commit"] == sha, "GoReleaser metadata mismatch")
    artifacts = json.loads(Path("dist/artifacts.json").read_text())
    for component, dockerfile, image in IMAGES:
        with tempfile.TemporaryDirectory() as ctx:
            for arch in ARCHES:
                binary, = [a for a in artifacts if a["type"] == "Binary" and
                           a["extra"]["ID"] == component and a["goos"] == "linux" and a["goarch"] == arch]
                target = Path(ctx, "linux", arch)
                target.mkdir(parents=True)
                shutil.copy(binary["path"], target)
            subprocess.run([
                "docker", "buildx", "build", "--platform=linux/amd64,linux/arm64",
                "--provenance=false", "--sbom=false", "-f", dockerfile,
                "--build-arg", "SOURCE_DATE_EPOCH=" + run("git", "show", "-s", "--format=%ct", sha),
                "--label", "org.opencontainers.image.revision=" + sha,
                "--label", "org.opencontainers.image.version=" + version[1:],
                "--label", "org.opencontainers.image.source=https://github.com/" + os.environ["GITHUB_REPOSITORY"],
                "--label", "org.opencontainers.image.title=" + image,
                "--output", f"type=oci,dest=dist/{component}.tar,rewrite-timestamp=true", ctx
            ], check=True)
    print(verified(version, sha))


def digest(ref):
    raw = subprocess.check_output(["skopeo", "inspect", "--raw", ref])
    platforms = [m["platform"] for m in json.loads(raw)["manifests"]]
    require(sorted((p["os"], p["architecture"]) for p in platforms) ==
            [("linux", arch) for arch in ARCHES], "Unexpected image platforms")
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def verified(version, sha):
    images = {}
    for component, _, name in IMAGES:
        source = "oci-archive:dist/" + component + ".tar"
        for arch in ARCHES:
            config = json.loads(run("skopeo", "--override-arch", arch, "inspect", "--config", source))
            labels = config["config"]["Labels"]
            require(config["architecture"] == arch and config["os"] == "linux" and
                    labels["org.opencontainers.image.revision"] == sha and
                    labels["org.opencontainers.image.version"] == version[1:], "Image metadata mismatch")
        image = "ghcr.io/" + os.environ["GITHUB_REPOSITORY_OWNER"].lower() + "/" + name
        images[image] = source, digest(source)
    return images


def notes(images, version):
    return "".join(f"\n\n{image}:{version[1:]} (linux/amd64, linux/arm64) {value}"
                   for image, (_, value) in images.items())


def require_unpublished(images, version):
    for image in images:
        tags = json.loads(run("skopeo", "list-tags", "docker://" + image))["Tags"]
        require(version[1:] not in tags, "Versioned image already exists: " + image)


def push(images, version):
    require_unpublished(images, version)
    for image, (source, expected) in images.items():
        ref = "docker://" + image + ":" + version[1:]
        run("skopeo", "copy", "--all", "--preserve-digests", source, ref)
        require(digest(ref) == expected, "Versioned image digest mismatch: " + image)


def latest(images, version):
    releases, newest = history()
    if version != newest:
        return
    require(notes(images, version) in releases[version]["body"].replace("\r\n", "\n"),
            "Published digests do not match the build")
    for image, (_, expected) in images.items():
        ref = "docker://" + image
        require(digest(ref + ":" + version[1:]) == expected, "Versioned image changed")
        run("skopeo", "copy", "--all", "--preserve-digests", ref + "@" + expected, ref + ":latest")
        require(digest(ref + ":latest") == expected, "Failed to update latest")


if __name__ == "__main__":
    build(os.environ["VERSION"], os.environ["GITHUB_SHA"])
