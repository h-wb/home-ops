---
area: "[[Homelab]]"
categories:
  - "[[Resources]]"
reviewed: 2026-11-24
summary: Kritika's rule for reviewing a Renovate pull request here, whose approval auto-merges it.
topics:
  - "[[Workshop]]"
  - "[[Cluster]]"
created: 2026-10-03T18:04
---

# Reviewing a Renovate dependency upgrade

This is a Flux GitOps repository for a home Kubernetes cluster. A Renovate pull request
bumps a container image, a Helm chart (HelmRelease / OCIRepository), a GitHub Action or a
tool version. The diff is usually one line, so the review is about what that upgrade does
to this repository, not about the line itself. An approval lets the pull request
auto-merge, so do the research before deciding.

[joryirving/home-ops](https://github.com/joryirving/home-ops) is a reference for Renovate and pull request review patterns. Compare effort with value before borrowing a pattern.

## 1. Identify the upgrade

From the title, body and diff: what is upgraded, the old and new version, and whether it
is a wrapper around something else (an image re-packaging upstream software, a chart
wrapping an application, an action wrapping a CLI). For a wrapper, find the inner
component's version change too: the two have independent changelogs.

## 2. Read the changelogs at their source

Use `gh` and `curl`. Cover every version between old and new, not only the newest.

- The release notes linked or quoted in the pull request body.
- The upstream repository's GitHub Releases (`gh release list`, `gh release view`).
- `CHANGELOG`, `UPGRADING` or migration files in the upstream repository.
- For a wrapper, the wrapped component's releases as well.
- With no changelog at all, the commit messages between the two tags, looking for:
  breaking, deprecat, remov, renam, migrat, drop, require.

If nothing can be found, say so in the summary rather than guessing.

### Where to look when the pull request body has no release notes

Renovate quotes release notes only when it knows the source repository. Most of the
"release notes unavailable" reviews here had a readable changelog one step away:

- **A tag with no GitHub Release.** Compare the tags:
  `gh api repos/<owner>/<repo>/compare/<old>...<new> --jq '.commits[].commit.message'`.
  Try the version with and without a leading `v`.
- **A digest-only bump.** Take both full digests from the diff (the pull request body
  shortens them), inspect each with `fetch_oci` and read the
  `org.opencontainers.image.source` and `org.opencontainers.image.revision` labels,
  then compare the two revisions as above. With no revision label, list the source
  repository's commits since the old image's creation date.
- **An official Docker Hub image (`docker.io/library/*`) whose digest moves under the
  same tag.** The upstream version did not change: it is a rebuild for base OS
  packages. Confirm the new digest exists with `fetch_oci`; no release notes are
  expected, so their absence is not a finding.
- **A chart from `ghcr.io/home-operations/charts-mirror/<name>`.** The mirror only
  repackages: `apps/<name>/metadata.yaml` in home-operations/charts-mirror names the
  upstream Helm repository. A GitHub Pages repository `https://<org>.github.io/<repo>`
  publishes from `github.com/<org>/<repo>`, whose Releases carry the notes.

Sources for images that hide theirs:

| Image                                                                 | Changelog                                                                                                                                                                                                                                                                                                                                                                                                                           |
| --------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `ghcr.io/firecrawl/firecrawl`, `ghcr.io/firecrawl/playwright-service` | firecrawl/firecrawl: tags `v<version>` with no Releases; compare the tags                                                                                                                                                                                                                                                                                                                                                           |
| `ghcr.io/firecrawl/firecrawl-mcp-server`                              | firecrawl/firecrawl-mcp-server: tags stop at v3.36.1; the version lives in `package.json`, so read `gh api 'repos/firecrawl/firecrawl-mcp-server/commits?path=package.json'`                                                                                                                                                                                                                                                        |
| `ghcr.io/ggml-org/llama.cpp`                                          | ggml-org/llama.cpp: compare the two images' revision labels                                                                                                                                                                                                                                                                                                                                                                         |
| `docker.io/chromedp/headless-shell`                                   | A build of Chrome's headless shell; the version is Chrome's. A bump inside one major is a Chrome patch release with no notes on GitHub: check that the image exists and still has `/headless-shell/headless-shell`, the command `paseo/common/helmrelease.yaml` runs                                                                                                                                                                |
| `ghcr.io/lanjelin/proton-bridge-rootless`                             | Builds Proton Mail Bridge from source; the tag is Bridge's version. Read ProtonMail/proton-bridge's Release `v<version>`. The wrapper repository has no tags: its changes are the commits after the old image's revision label                                                                                                                                                                                                      |
| `docker.io/nousresearch/hermes-agent`                                 | NousResearch/hermes-agent: each v1.0.x Release summarises the window and defers its curated notes to v1.1.0. That summary, its Updating section and the merged pull request titles are the changelog: `gh search prs --repo NousResearch/hermes-agent --merged "merged:<old release date>..<new release date>" --limit 1000 --json title`. Search the titles for the breaking words above; deferred curated notes are not a finding |

Having read the commits between the two versions counts as having read the changelog.
Report unavailable release notes as **important (p1)** only after these routes failed,
and name the ones you tried.

### The dotfiles pin

A bump of `DOTFILES_REF` in `kubernetes/clusters/main/ks.yaml` moves every pod that
bootstraps from h-wb/dotfiles (neko, code-server, both Paseo pods)
to a new commit of that repository's `master`. It has no release notes: the commits are
the changelog. Read them with
`gh api repos/h-wb/dotfiles/compare/<old>...<new> --jq '.commits[].commit.message'` and
`gh api repos/h-wb/dotfiles/compare/<old>...<new> --jq '.files[].filename'`, and check the
CI on the new commit
(`gh api repos/h-wb/dotfiles/commits/<new>/check-runs --jq '.check_runs[] | [.name, .conclusion]'`:
one check run per job of its `test` workflow).
Report as **blocking (p0)** no check runs on the new commit, or any that did not
conclude `success` (or `skipped`), and a change
to the `apply` task or its `--unattended` flag, `miserc.toml` or `[env_sets]` that home-ops' callers
(`components/dotfiles`, `paseo/common/helmrelease.yaml`) do not match. Having read the
commits counts as having read the changelog.

## 3. Check what it means here

Read the files in this repository that use the upgraded component: the HelmRelease
values, Kustomizations, ConfigMaps, environment variables, and anything that depends on
it. A breaking change in a feature this repository does not use is not a finding.

Check for local patches too. Where this repository carries code that hooks into the
upgraded component's internals, compare the functions and modules it imports or wraps
against what the release changed. Report a changed or removed one as **important (p1)**,
naming the patch file.

Check the workarounds waiting on this upstream too. Each is marked with a `workaround:` line
naming an issue or pull request: `git grep -n 'workaround: <owner>/<repo>#'` for the upgraded
component's repository (for a wrapper, the wrapped one as well). For each, read the issue
(`gh issue view <n> --repo <owner>/<repo> --json state,closedByPullRequestsReferences`, or
`gh pr view` for a pull request) and check whether the fix is in a version this upgrade reaches.
When it is, report a **nit (p2)** naming the file and the step to delete. A fix not released
yet, or an issue still open, is not a finding.

konflate renders the pull request's Flux manifests before and after and reports the
result on the pull request: a comment from `bot-dupond[bot]`
(`gh pr view <number> --comments`) and the `Konflate (main)` commit
status on the head commit (`gh api repos/<owner>/<repo>/commits/<sha>/status`). Use it
to judge blast radius: a bump that rewrites many resources, touches a StatefulSet's volume
claims or selectors, or changes RBAC deserves a closer read than one that only moves an
image tag.

## 4. Findings and severity

Severity decides whether the pull request is approved (any p0 or p1 withholds it), so use
it precisely:

- **blocking (p0)**: a breaking change, removal or required migration that affects something
  this repository configures or relies on; or a failed Konflate check (render failure, or
  an image that does not exist in its registry), since the pull request cannot deploy.
  Name the file here that is affected and what has to change.
- **important (p1)**: a deprecation of something this repository uses (fix it now rather than
  ride the deprecated behaviour), or a default that changes behaviour here.
- **nit (p2)**: a new feature worth adopting later, or a cleanup the upgrade makes possible.
  Nits do not withhold the approval.

Raise nothing for changes that do not touch this repository.

## 5. The summary

kritika's approval is the merge decision: it follows from the findings and their
severity, so the headline and take carry no verdict. kritika lists the sources the
review read; if no release notes or changelog could be found, report that as
**important (p1)** rather than implying the upgrade was checked.
