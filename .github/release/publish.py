"""Publish a new release. An unfinished publication requires manual recovery."""

import hashlib
import json
import os
import tarfile
import zipfile
from pathlib import Path

import images
from plan import output, require, run, stable, target


def verify_files(version):
    names = [f"cheapskate-cli_{version}_{system}_{arch}.tar.gz"
             for system in ("linux", "darwin") for arch in ("amd64", "arm64")]
    for name in names:
        with tarfile.open(Path("dist", name)) as archive:
            require(archive.getmember("cheapskate-cli").size, "Empty archive binary")
    for arch in ("amd64", "arm64"):
        name = f"cheapskate-cli_{version}_windows_{arch}.zip"
        with zipfile.ZipFile(Path("dist", name)) as archive:
            require(not archive.testzip() and "cheapskate-cli.exe" in archive.namelist(), "Invalid ZIP file")
        names.append(name)
    hashes = {}
    for name in names + ["checksums.txt"]:
        path = Path("dist", name)
        require(path.is_file() and path.stat().st_size, "Missing or empty file: " + name)
        with path.open("rb") as stream:
            hashes[name] = "sha256:" + hashlib.file_digest(stream, "sha256").hexdigest()
    expected = sorted(f"{hashes[name].removeprefix('sha256:')}  {name}" for name in names)
    require(sorted(Path("dist/checksums.txt").read_text().splitlines()) == expected, "Invalid checksums")
    return hashes


def verify_tag(version, sha):
    actual = run("gh", "api", "repos/{owner}/{repo}/commits/refs/tags/" + version, "--jq", ".sha")
    require(actual == sha, "Tag target changed")


def verify_draft(version, sha, notes, hashes):
    draft = json.loads(run("gh", "release", "view", version, "--json", "isDraft,targetCommitish,body,assets"))
    require(draft["isDraft"] and draft["targetCommitish"] == sha and
            draft["body"].replace("\r\n", "\n").startswith(notes) and
            {a["name"]: a["digest"] for a in draft["assets"]} == hashes,
            "Draft or uploaded assets differ from the verified build")


def publish(mode, tag, sha, version, previous):
    require(mode != "check" and version, "Invalid release request")
    require(target(mode, tag, sha) == (previous, version), "Release history changed during build")
    if mode == "weekly":
        main = run("gh", "api", "repos/{owner}/{repo}/git/ref/heads/main", "--jq", ".object.sha")
        if main != sha:
            return output(decision="skipped", reason="main advanced during the build", url="")

    hashes = verify_files(version[1:])
    builds = images.verified(version, sha)
    images.require_unpublished(builds, version)
    notes = "Source commit: " + sha + images.notes(builds, version)
    if mode != "tag":
        run("gh", "api", "repos/{owner}/{repo}/git/refs", "-f", "ref=refs/tags/" + version, "-f", "sha=" + sha)
    verify_tag(version, sha)

    newest = bool(stable(version) and (not previous or stable(version) > stable(previous)))
    flags = ["--notes-start-tag", previous] if previous and newest else []
    if not stable(version):
        flags.append("--prerelease")
    run("gh", "release", "create", version, "--draft", "--verify-tag", "--target", sha,
        "--title", version, "--generate-notes", "--notes", notes, *flags,
        *(str(Path("dist") / name) for name in hashes))

    verify_draft(version, sha, notes, hashes)
    images.push(builds, version)
    verify_draft(version, sha, notes, hashes)
    verify_tag(version, sha)
    run("gh", "release", "edit", version, "--draft=false", "--latest=" + str(newest).lower())
    release = json.loads(run("gh", "release", "view", version, "--json", "isDraft,isPrerelease,url"))
    require(not release["isDraft"] and release["isPrerelease"] == (not stable(version)), "Publication failed")
    if newest:
        images.latest(builds, version)
    output(decision="published", reason="Published verified release", url=release["url"])


if __name__ == "__main__":
    publish(*(os.environ[key] for key in ("MODE", "TAG", "GITHUB_SHA", "VERSION", "PREVIOUS")))
