# Releases and dependency updates

This guide covers version selection, distribution targets and dependency updates. See [GitHub Actions](github-actions.md) for external dispatches, calls within the repository and required checks.

## Cutting a release

1. Open Release in Actions and select check on main. Review the diff since the previous stable release, the commit SHA and the decision.
2. Choose weekly to apply the dependency update policy. To release a reviewed change with an explicit version bump, use a human account and choose patch, minor or major. Release rejects bot requests for those three modes.
3. For a first release or an exact version, skip step 2 and push a new version tag on a tested commit in the history of main. A tag such as v1.2.0-rc.1 creates a prerelease.
4. Match the source SHA in the GitHub Release to the tag. Verify the CLI archives against checksums.txt and both image digests against digests.txt.

GoReleaser pushes both images before creating the GitHub Release. Only the newest stable version advances latest. If publication stops, check both versioned images and latest even if there is no release yet. Match the tag SHA, build log, image digests, draft and existing attachments. Complete missing steps manually and stop on any mismatch.

## Release artifacts

A release produces the following.

| Artifact | Destination | Image tags |
|---|---|---|
| The `cheapskate-reconciler` image | `ghcr.io/moepig/cheapskate-reconciler` | The version, `latest` |
| The `cheapskate-webconsole` image | `ghcr.io/moepig/cheapskate-webconsole` | The version, `latest` |
| The cheapskate-cli tar.gz archives for Linux and macOS, Windows ZIP files and checksums.txt | The GitHub release | — |

`latest` remains as a moving tag for trials and discovering the newest release; do not deploy it. Refer to a version tag for Lambda deployment, or to a digest where the exact same contents must be reproducible.

Both images are multi-architecture (`linux/amd64`, `linux/arm64`).

## Release image builds

buildx assembles release images from the binaries cross-compiled by goreleaser, using `build/Dockerfile.reconciler` and `build/Dockerfile.webconsole`.

Local builds and image tests build from source with the `Dockerfile` at the repository root. For the commands, see the container images section in [Building](build.md).

> [!IMPORTANT]
> The release Dockerfiles and the root `Dockerfile` have overlapping runtime stages. A change to the base image, an `ENV`, or the Lambda Web Adapter version has to be made in both.

## Initial GHCR publication

Pushing to GHCR uses the workflow's `GITHUB_TOKEN` (`packages: write`). There is no secret to configure.

> [!IMPORTANT]
> After the first release, manually change each GHCR package to public once. A freshly created GHCR package is private regardless of the repository's visibility, and an unauthenticated `docker pull` fails against it, because a package inherits the linked repository's permissions rather than its visibility. Change each package to public from the repository's Packages (package settings → Change visibility).

Later releases push to the existing package, so the visibility is preserved.

## Dependency updates

[Renovate](../../../renovate.json) controls dependency pull requests. Normal Go module patch and minor updates are eligible on weekends in Japan once they are at least three days old. AWS SDK for Go v2 service modules are grouped. Updates for vulnerability alerts skip the waiting period.

Eligible external Go modules can merge automatically for patches, and for minor updates starting at 1.0.0. Only patch updates qualify for the Go SDK. Docker images qualify for patch updates and changes to an existing digest. Review the first digest pin, Docker minor updates, all major updates and GitHub Actions changes manually. Enable auto-merge in repository settings and require the CI checks against the latest main branch.

For Lambda Web Adapter and base image updates, check both the root Dockerfile and the release Dockerfiles under build/. Merging a PR runs CI on main. The next Release run checks whether the updates qualify for a patch.
