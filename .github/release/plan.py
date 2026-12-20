"""Plan releases from a fresh full checkout and the repository's GitHub Releases."""

import json
import os
import re
import subprocess
from pathlib import Path

import impact


def run(*args, **options):
    return subprocess.check_output(args, text=True, **options).strip()


def api(path, method="GET", **data):
    args = ["gh", "api", "repos/" + os.environ["GITHUB_REPOSITORY"] + "/" + path]
    if method == "GET":
        return json.loads(run(*args))
    return json.loads(run(*args, "-X", method, "--input", "-", input=json.dumps(data)))


def pages(path):
    endpoint = "repos/" + os.environ["GITHUB_REPOSITORY"] + "/" + path + "?per_page=100"
    return [row for page in json.loads(run("gh", "api", "--paginate", "--slurp", endpoint))
            for row in page]


def output(**values):
    with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as f:
        for key, value in values.items():
            if "\n" in value or "\r" in value:
                raise ValueError("Invalid workflow output")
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
    parts = list(stable(previous))
    i = {"major": 0, "minor": 1, "patch": 2, "check": 2, "weekly": 2}[mode]
    parts[i] += 1
    return "v" + ".".join(map(str, parts[:i+1] + [0] * (2-i)))


def commit(ref):
    return run("git", "rev-parse", "--verify", ref + "^{commit}")


def ancestor(base, head):
    return subprocess.run(["git", "merge-base", "--is-ancestor", base, head]).returncode == 0


def history():
    releases = {}
    for release in pages("releases"):
        tag = release["tag_name"]
        require(tag not in releases, "Duplicate GitHub Release for " + tag)
        releases[tag] = release
    previous = max((tag for tag, r in releases.items()
                    if stable(tag) and not r["draft"] and not r["prerelease"]),
                   key=stable, default="")
    tags = set(run("git", "tag", "--list", "v*").splitlines())
    if previous:
        require(previous in tags, "Missing stable tag " + previous)
    pending = {t for t in tags if stable(t) and (not previous or stable(t) > stable(previous))}
    pending.update(t for t, r in releases.items() if r["draft"])
    return releases, previous, pending, tags


def dependency_source(base, sha, files):
    commits = run("git", "log", "--first-parent", "--format=%H", base + ".." + sha, "--", *files)
    for oid in commits.splitlines():
        prs = [pr for pr in pages("commits/" + oid + "/pulls")
               if pr["merged_at"] and pr["base"]["ref"] == "main"]
        # A direct push has no associated PR. Its entire diff gets the same checks.
        if any(pr["user"]["login"] not in {"renovate[bot]", "dependabot[bot]"} for pr in prs):
            return False
    return True


def plan(mode, tag, sha):
    require(re.fullmatch("[a-f0-9]{40}", sha) and commit("HEAD") == sha, "Checkout mismatch")
    require(ancestor(sha, "refs/remotes/origin/main"), "Target is outside main")
    releases, previous, pending, tags = history()

    def result(decision, reason, version=""):
        return dict(previous=previous, decision=decision, reason=reason, version=version)

    if mode == "tag":
        require(valid_tag(tag) and tag in tags and commit("refs/tags/" + tag) == sha,
                "Invalid version tag or target")
        if tag in releases and not releases[tag]["draft"]:
            return result("skipped", "Tag already published")
        require(not pending - {tag}, "Recover unfinished releases first: " + str(pending))
        return result("candidate", "New version tag on main", tag)

    require(mode in {"check", "weekly", "major", "minor", "patch"} and not tag, "Invalid mode")
    if not previous:
        return result("manual", "Publish the first stable release with a tested tag")
    base = commit("refs/tags/" + previous)
    require(ancestor(base, sha), previous + " is not an ancestor of the requested commit")
    version = bump(previous, mode)
    if pending:
        require(pending == {version} and version in tags and commit("refs/tags/" + version) == sha,
                "Recover unfinished releases first: " + str(pending))
    if base == sha:
        return result("skipped", "Stable release already exists at this commit")
    if mode in {"patch", "minor", "major"}:
        return result("candidate", "Requested " + mode + " release", version)

    changed = run("git", "diff", "--no-renames", "--name-only", "-z", base, sha).split("\0")
    files = [p for p in changed if p and not (
        p.startswith((".github/", "docs/")) or p in {"renovate.json", "README.md", "CHANGELOG.md"}
        or impact.test_file(p))]
    if not files:
        return result("skipped", "No distribution changes")
    if not all(impact.dependency_file(p) for p in files):
        return result("manual", "Source, build settings or unclassified files changed")
    if not dependency_source(base, sha, files):
        return result("manual", "Dependency changes include a non-automation pull request")
    decision, reason = impact.compare(base, sha, files)
    return result(decision, reason, version if decision == "candidate" else "")


if __name__ == "__main__":
    output(**plan(os.environ["MODE"], os.environ["TAG"], os.environ["SHA"]))
