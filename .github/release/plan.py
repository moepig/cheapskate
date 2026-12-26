"""Select a version from the release history and review dependency-only updates."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import impact


def run(*args):
    return subprocess.check_output(args, text=True).rstrip("\n")


def pages(path):
    endpoint = "repos/{owner}/{repo}/" + path + "?per_page=100"
    for page in json.loads(run("gh", "api", "--paginate", "--slurp", endpoint)):
        yield from page


def output(**values):
    with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as f:
        for key, value in values.items():
            require("\n" not in value and "\r" not in value, "Invalid workflow output")
            print(f"{key}={value}", file=f)
    print(json.dumps(values))


def require(ok, message):
    if not ok:
        raise ValueError(message)


def stable(tag):
    if re.fullmatch(r"v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)", tag):
        return tuple(map(int, tag[1:].split(".")))


def valid_tag(tag):
    base, _, suffix = tag.partition("-")
    return stable(tag) or (stable(base) and len(tag) <= 129 and all(
        re.fullmatch(r"[0-9A-Za-z-]+", s) and not re.fullmatch(r"0[0-9]+", s)
        for s in suffix.split(".")))


def bump(previous, mode):
    major, minor, patch = stable(previous)
    if mode == "major":
        return f"v{major + 1}.0.0"
    if mode == "minor":
        return f"v{major}.{minor + 1}.0"
    return f"v{major}.{minor}.{patch + 1}"


def commit(ref):
    return run("git", "rev-parse", "--verify", ref + "^{commit}")


def history():
    releases = {}
    for release in pages("releases"):
        tag = release["tag_name"]
        require(not release["draft"], "Finish the draft manually: " + tag)
        require(tag not in releases, "Duplicate GitHub Release: " + tag)
        releases[tag] = release
    previous = max((tag for tag, r in releases.items() if stable(tag) and not r["prerelease"]),
                   key=stable, default="")
    return releases, previous


def target(mode, tag, sha):
    """Check the same invariants before testing and immediately before writing."""
    require(commit("HEAD") == sha, "Checkout mismatch")
    subprocess.run(["git", "merge-base", "--is-ancestor", sha, "origin/main"], check=True)
    releases, previous = history()
    tags = set(run("git", "tag", "--list", "v*").splitlines())
    require(not previous or previous in tags, "Missing stable tag " + previous)
    for name in tags - {tag}:
        if stable(name) and (not previous or stable(name) > stable(previous)):
            raise ValueError("Finish the unpublished tag manually: " + name)
    if mode == "tag":
        require(valid_tag(tag) and tag in tags and commit("refs/tags/" + tag) == sha,
                "Invalid version tag or target")
        return previous, "" if tag in releases else tag
    require(mode in ("check", "weekly", "patch", "minor", "major") and not tag, "Invalid mode")
    if not previous:
        return "", ""
    base = commit("refs/tags/" + previous)
    subprocess.run(["git", "merge-base", "--is-ancestor", base, sha], check=True)
    version = bump(previous, mode)
    require(version not in releases, "Release already exists: " + version)
    return previous, "" if base == sha else version


def dependency_source(base, sha, files):
    commits = run("git", "log", "--first-parent", "--format=%H", base + ".." + sha, "--", *files)
    for oid in commits.splitlines():
        for pr in pages("commits/" + oid + "/pulls"):
            merged = pr["merged_at"] and pr["base"]["ref"] == "main"
            if merged and pr["user"]["login"] not in {"renovate[bot]", "dependabot[bot]"}:
                return False
    return True


def plan(mode, tag, sha):
    previous, version = target(mode, tag, sha)

    def result(decision, reason):
        return dict(previous=previous, decision=decision, reason=reason,
                    version=version if decision == "candidate" else "")

    if mode == "tag":
        if not version:
            return result("skipped", "Tag already published")
        return result("candidate", "New version tag on main")
    if not previous:
        return result("manual", "Publish the first stable release with a tested tag")
    if not version:
        return result("skipped", "Stable release already exists at this commit")
    if mode in ("patch", "minor", "major"):
        return result("candidate", "Requested " + mode + " release")

    base = "refs/tags/" + previous
    changed = run("git", "diff", "--no-renames", "--name-only", "-z", base, sha).split("\0")
    files = [p for p in changed if p and not (
        p.startswith((".github/", "docs/"))
        or p in {"renovate.json", "README.md", "CHANGELOG.md", "Dockerfile", "compose.yaml"}
        or impact.test_file(p))]
    if not files:
        return result("skipped", "No dependency or source changes")
    if not all(impact.dependency_file(p) for p in files):
        return result("manual", "Source, build settings or unclassified files changed")
    if not dependency_source(base, sha, files):
        return result("manual", "Dependency changes include a non-automation pull request")
    return result(*impact.compare(base, sha, files))


def verify(mode, tag, sha, previous, version):
    require(mode != "check" and version, "Invalid publication request")
    require(target(mode, tag, sha) == (previous, version), "Release history changed during testing")
    if mode == "weekly" and commit("origin/main") != sha:
        return dict(version="")
    latest = stable(version) and (not previous or stable(version) > stable(previous))
    return dict(version=version, latest="true" if latest else "false")


if __name__ == "__main__":
    request = os.environ["MODE"], os.environ["TAG"], os.environ["GITHUB_SHA"]
    if sys.argv[1:] == ["--verify"]:
        output(**verify(*request, os.environ["PREVIOUS"], os.environ["VERSION"]))
    else:
        output(**plan(*request))
