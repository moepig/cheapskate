# GitHub Actions

CI checks pull requests and pushes to main. Release decides whether to publish a version and runs the same tests on a release candidate.

## Entry point for other repositories

An external scheduler with Actions write access to cheapskate can dispatch [release.yml](../../../.github/workflows/release.yml) using workflow_dispatch on main. Release checks the commit selected at dispatch. The caller controls the schedule.

| Mode | Behavior |
| --- | --- |
| check | Compare the commit with the previous stable release and report the proposed version and reason. Skip release tests, builds and publication. |
| weekly | Test and publish a patch for compatible dependency-only updates. Skip publication if main advances before tagging. |

The caller tracks the run by ID. On success, download release-result-1 for the first attempt, replacing 1 with the attempt number on reruns. The artifact is retained for 14 days. Its result.json contains mode, sha, previous, version, decision, reason and url. A candidate is a preview. Only published confirms a release. A manual decision calls for review. For skipped, check reason.

## Calls within this repository

Release also accepts a manual dispatch from Actions and a push of a new version tag. See [Releases and dependency updates](release.md) for version selection and distribution targets.

```mermaid
flowchart TD
    change["PR or push to main"] --> ci["ci.yml"]
    ci --> tests["test.yml"]
    ci --> snapshot["release-snapshot"]
    event["Dispatch on main or new tag"] --> release["release.yml"]
    release --> plan["Plan the release"]
    plan -->|"preview or no candidate"| result["result.json"]
    plan -->|"candidate outside check mode"| tests
    tests -->|"release runs only, after all tests pass"| tag["Create or verify the tag"]
    tag --> publish["release-publish.yml"]
    publish --> ship["GoReleaser publishes images and CLI archives"]
    ship --> result
```

### CI and tests

[ci.yml](../../../.github/workflows/ci.yml) runs on pull_request and pushes to main. A new run on the same ref cancels the previous CI run. Both CI and Release call [test.yml](../../../.github/workflows/test.yml) via workflow_call.

| Required PR check | Coverage |
| --- | --- |
| test / lint | Python release tests and make lint, including CLI cross-compilation for macOS and Windows |
| test / unit | Unit tests via make unit |
| test / integration | Integration tests against an AWS emulator |
| test / image | Both Lambda images built and exercised through the Runtime Interface Emulator |
| test / goreleaser | GoReleaser configuration validation |
| release-snapshot | Trial build of all targets and both images for PRs affecting the release build |

The [tests](test.md) run on Ubuntu. The integration and image tests use the runner's Docker daemon without AWS credentials. When renaming jobs, update the required check names in branch protection as well.

### The release snapshot

The release-snapshot job belongs to ci.yml. It builds all targets and both images with GoReleaser's --snapshot flag only for PRs changing .goreleaser.yaml, build/, the root Dockerfile, go.mod or go.sum. It does not push images. The job still reports a result on pushes to main and other PRs by skipping just the build steps.

### Planning and publishing

The plan job in [release.yml](../../../.github/workflows/release.yml) validates the request and inspects tags, GitHub Releases, PRs and the full diff since the highest stable release. The [comparison](../../../.github/release/impact.py) covers requirements and toolchain versions in go.mod and pinned FROM digests in the release Dockerfiles. Compatible updates to indirect and test dependencies also qualify. A change to go.sum alone is skipped. Source changes and incompatible updates require review.

The planner ignores the root Dockerfile and compose.yaml used for local development. If only those files change, it skips publication. Otherwise, it evaluates the remaining changes.

For a candidate outside check mode, Release calls test.yml. When the tests pass, Release rechecks the history and tags the tested SHA or verifies the pushed tag. Both paths pass the tag to [release-publish.yml](../../../.github/workflows/release-publish.yml). GoReleaser builds and publishes the images and CLI archives from that tag.

## Token permissions and action pins

Tests run with read access. Creating a tag requires contents write access. The publish job uses contents and packages write access to publish to GHCR and GitHub Releases. Only the newest stable version advances latest.

External actions use version tags. [actions.lock](../../../.github/workflows/actions.lock) pins the corresponding commits. After changing a tag, run `gh actions-lock` and `gh actions-lock --verify`, then commit the workflow and lockfile together. Local workflows use relative paths and run from the same commit as their caller.
