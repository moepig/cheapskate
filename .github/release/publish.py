"""Recheck release state after the read-only build. Never replace an existing asset."""

import os
from pathlib import Path

from plan import ancestor, api, bump, commit, history, output, require, run, stable, valid_tag
import assets
import images


def verify_tag(version, sha):
    obj = api("git/ref/tags/" + version)["object"]
    while obj["type"] == "tag":
        obj = api("git/tags/" + obj["sha"])["object"]
    require(obj["type"] == "commit" and obj["sha"] == sha, "Tag target changed")


def draft_for(version, sha, previous, notes):
    data = dict(tag_name=version, target_commitish=sha)
    if previous and stable(version) and stable(version) > stable(previous):
        data["previous_tag_name"] = previous
    body = api("releases/generate-notes", "POST", **data)["body"]
    return api("releases", "POST", tag_name=version, target_commitish=sha, name=version,
               draft=True, prerelease=not stable(version), body=body + "\n\n" + notes)


def verify_uploads(release, hashes):
    existing = {asset["name"]: asset["digest"] for asset in release["assets"]}
    for name, digest in existing.items():
        require(name in hashes and hashes[name] == digest, "Unexpected or mismatched asset: " + name)
    return hashes.keys() - existing.keys()


def publish(mode, tag, sha, version, previous):
    require(valid_tag(version) and commit("HEAD") == sha and ancestor(sha, "origin/main"),
            "Invalid release target")
    require((mode == "tag" and version == tag) or
            (mode in ("weekly", "major", "minor", "patch") and previous and
             version == bump(previous, mode) and ancestor("refs/tags/" + previous, sha)),
            "Invalid release request")
    releases, latest, pending, tags = history()
    release = releases.get(version)
    if version in tags:
        verify_tag(version, sha)
    else:
        require(mode != "tag" and not release, "Expected tag is missing")
    if release and not release["draft"]:
        return output(decision="skipped", reason="Version already published", url="")
    require(latest == previous and not pending - {version}, "Release history changed during build")
    if mode == "weekly" and api("git/ref/heads/main")["object"]["sha"] != sha:
        return output(decision="skipped", reason="main advanced during the build", url="")

    notes = "Source commit: " + sha
    hashes = {}
    hashes = assets.verify(Path("distribution"), version)
    builds = images.verified(version, sha)
    notes += images.notes(builds, version)
    if version not in tags:
        api("git/refs", "POST", ref="refs/tags/" + version, sha=sha)
        verify_tag(version, sha)

    if release:
        require(release["target_commitish"] == sha and release["body"].endswith(notes),
                "Draft does not match the verified build")
    else:
        release = draft_for(version, sha, previous, notes)
    missing = verify_uploads(release, hashes)
    path = "releases/" + str(release["id"])
    if missing:
        run("gh", "release", "upload", version, *(str(Path("distribution") / f) for f in sorted(missing)))
    images.push(builds, version)
    current = api(path)
    require(current["draft"] and current["tag_name"] == version and
            current["body"].endswith(notes) and not verify_uploads(current, hashes),
            "Draft changed or upload incomplete")
    verify_tag(version, sha)
    make_latest = stable(version) and (not previous or stable(version) > stable(previous))
    published = api(path, "PATCH", draft=False, prerelease=not stable(version),
                    make_latest="true" if make_latest else "false")
    require(not published["draft"] and published["tag_name"] == version, "Publication failed")
    output(decision="published", reason="Published verified release", url=published["html_url"])


if __name__ == "__main__":
    publish(*(os.environ[key] for key in ("MODE", "TAG", "SHA", "VERSION", "PREVIOUS")))
