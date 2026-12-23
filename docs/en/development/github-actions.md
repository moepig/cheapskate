# GitHub Actions

CI checks pull requests and pushes to main. Release decides whether to publish a version and runs the same tests on a release candidate.

## Entry point for other repositories

An external scheduler with Actions write access to cheapskate can dispatch [release.yml](../../../.github/workflows/release.yml) using workflow_dispatch on main. Release checks the commit selected at dispatch. The caller controls the schedule.

| Mode | Behavior |
| --- | --- |
| check | Compare the commit with the previous stable release and report the proposed version and reason. Skip release tests, builds and publication. |
| weekly | Apply the same rules. Test and publish a patch for compatible updates that affect the distribution. Skip publication if main advances during the build. |

The caller tracks the run by ID. On success, download release-result-1 for the first attempt, replacing 1 with the attempt number on reruns. The artifact is retained for 14 days. Its result.json contains mode, sha, previous, version, decision, reason and url. A candidate is a preview. Only published confirms a release. A manual decision calls for review. For skipped, check reason.

## Calls within this repository

Release also accepts a manual dispatch from Actions and a push of a new version tag. See [Releases and dependency updates](release.md) for version selection and distribution targets.

```mermaid
flowchart TD
    change["PR or push to main"] --> ci["ci.yml"]
    ci --> tests["test.yml"]
    ci --> snapshot["release-snapshot"]
    event["Dispatch on main or new tag"] --> release["release.yml"]
    release --> plan["plan.yml"]
    plan -->|"preview or no candidate"| result["result.json"]
    plan -->|"candidate outside check mode"| tests
    tests -->|"release runs only, after all tests pass"| build["Build CLI archives and images"]
    build --> ship["Publish GitHub Release and GHCR images"]
    ship --> result
```

### CI and tests

[ci.yml](../../../.github/workflows/ci.yml) runs on pull_request and pushes to main. A new run on the same ref cancels the previous CI run. Both CI and Release call [test.yml](../../../.github/workflows/test.yml) via workflow_call.

| Required PR check | Coverage |
| --- | --- |
| test / lint | make lint, including CLI cross-compilation for macOS and Windows |
| test / unit | Unit tests via make unit |
| test / integration | Integration tests against an AWS emulator |
| test / image | Both Lambda images built and exercised through the Runtime Interface Emulator |
| test / goreleaser | GoReleaser configuration validation |
| release-snapshot | Trial build of all targets and both images for PRs affecting the release build |

The [tests](test.md) run on Ubuntu. The integration and image tests use the runner's Docker daemon without AWS credentials. When renaming jobs, update the required check names in branch protection as well.

### The release snapshot

The release-snapshot job belongs to ci.yml. It builds all targets and both images with GoReleaser's --snapshot flag only for PRs changing .goreleaser.yaml, build/, the root Dockerfile, go.mod or go.sum. It does not push images. The job still reports a result on pushes to main and other PRs by skipping just the build steps.

### Planning and publishing

Release calls the shared [plan.yml](https://github.com/moepig/release-workflows/blob/main/.github/workflows/plan.yml) via workflow_call to inspect tags, GitHub Releases, PRs and distribution changes. The [comparison](https://github.com/moepig/release-workflows/blob/main/impact.py) covers dependencies of reconciler, webconsole and cheapskate-cli, the Go toolchain and the release Dockerfiles.

For candidates outside check mode, Release runs the local tests and then calls the shared [publish.yml](https://github.com/moepig/release-workflows/blob/main/.github/workflows/publish.yml) via workflow_call. After tests pass, GoReleaser produces binaries and archives. The [image builder](https://github.com/moepig/release-workflows/blob/main/images.py) creates OCI archives. These build steps use read-only repository access and transfer the verified distribution to the publish job.

## Token permissions and action pins

The publish job uses the repository's GITHUB_TOKEN with contents and packages write access. The [publisher](https://github.com/moepig/release-workflows/blob/main/publish.py) checks the tag, attachments and images. The publish job moves latest only after verifying the newest stable version and its digests.

External actions use full commit SHAs with version comments. Verify that the upstream release matches the SHA when updating a pin. Local workflows use relative paths and run from the same commit as their caller.
