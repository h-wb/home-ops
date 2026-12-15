---
area: "[[Homelab]]"
categories:
  - "[[Resources]]"
reviewed: 2026-12-15
summary: Verify a combined Memini SQLite database offline before changing clients or routes.
created: 2026-12-15T18:00
---

# Offline Memini migration

## Prepare and run

Use the official Memini v0.7.46 binary and Python with SQLite FTS5, extension loading,
and `sqlite-vec==0.1.6`. Provision the Python environment once and run every command
below with that interpreter (or any `python3` that imports `sqlite_vec` 0.1.6):

```sh
uv venv .venv-memini
uv pip install --python .venv-memini/bin/python sqlite-vec==0.1.6
```

Use an access-restricted local filesystem that supports hard
links, with room for both snapshots, copies, indexes and temporary JSON exports.
Keep the two original snapshots separately as the rollback source and offline archive.
Use standalone, verified SQLite backup files captured into a consistent state. Do
not use a live volume, an active WAL database, or a copy of only the main file from
an active WAL database. The tool rejects sidecars but cannot prove how the backup was
obtained. Confirm each snapshot's source identity before running; the two inputs can
have identical namespace labels and cannot be distinguished by those labels.

Run from this directory. Use the same recorded embedding model and vector width
for both stores. Confirm the embedding model name denotes the same actual model in
both source deployments; SQLite cannot verify model weights behind a name.

Both snapshots must already be on the same fully migrated schema. On each snapshot
copy, run `memini migrate fts-namespace --yes` then `memini migrate vec-metadata --yes`
with that store's embedding settings first. The combined file keeps the private
copy's index schema, so the tool refuses snapshots on partial or mismatched schema
variants instead of publishing shared rows without the FTS namespace column or the
vector metadata columns.

```sh
python3 migrate-offline.py --memini /path/to/memini \
  --private /secure/private.db --general /secure/general.db \
  --output /secure/combined.db --embed-model embed --embed-dims 768 \
  --quiescent-snapshots
```

Success prints the two verified counts and publishes a new mode-`0600` file without
overwriting an existing path. The tool uses SQLite backup on read-only sources,
works in a private temporary directory and compares complete portable exports by ID.
It also verifies the SQLite rows, history, foreign keys, FTS integrity, and vector
partitions, metadata and bytes. A refusal leaves no new output; address the reported
condition and retry with a fresh destination. If a process is killed, handle any
leftover `.memini-migration-*` directory as private database material.

## What carries over

- The private working copy uses the CLI's exact namespace moves into `private/`.
  Private revisions, events and retired vectors remain; structured namespace
  columns in events and retired vectors are prefixed as well.
- The schema-checked SQLite transfer copies every general memory into `shared/`,
  including short and duplicate content, expired and superseded rows, and JSON
  metadata. Shared rowids are reassigned; stable IDs, supersession, linked-memory
  IDs, validity, access counters, and active vectors and indexed chunks carry over.
  The original general snapshot alone retains general events, revisions and retired
  vector sets. Both inputs share the fully migrated schema and the combined file keeps
  it, with FTS namespace and vector metadata populated for both halves.
- DB API keys, global client settings and store-level maintenance watermarks are
  excluded. The tool refuses unsupported schemas, mismatched model/width, duplicate
  IDs, invalid, dot-segment or colliding namespace names, references into the other input,
  pending namespace-linked jobs, links, and project pins. Pins are global and beat
  explicit namespace settings. A project pinned in both inputs would need two
  different destinations, which cannot coexist; either choice can deny the other
  restricted client. The tool refuses all existing pins pending explicit review.
- Memory metadata is kept verbatim. Reserved `copied_from_namespace` and
  `import_source_namespace` still name historical namespaces; review them before
  using namespace repair or split. `handoff_author` and `handoff_author_kind` retain
  original attribution: new key names can make older handoffs invisible under
  same-key-only settings. Treat key-name continuity and any metadata remapping as
  separate cutover decisions.

## Why native restore is not used

v0.7.46 export can include expired and superseded records but omits `superseded_by`,
access counters and last access time, assessed importance, level, linked memory IDs,
fingerprints, and embedding repair state. It does not carry active embeddings,
chunks, retired vectors, revisions, events, jobs, project pins, DB API keys, or
global client settings. Namespace links **are** portable, but are refused here.
Local native import requires an embedding endpoint, adds provenance metadata and
tags, may scrub data, skips empty or all-whitespace content even at minimum length
zero, and defaults missing validity start, expiry or confidence for some rows.
The SQLite transfer preserves the row state and indices independently of that format.

Run the rehearsal with `.venv-memini/bin/python check-migration.py /path/to/memini`. This stage
prepares a file only. Before exposing it, migrate clients to scoped keys with
server per-key `settings.namespace_prefix`, and verify cross-scope denies.

## Stage and cut over (HOMEL-222)

The `memini-unified` release pre-provisions a separate backup identity and claim
with zero replicas and no client ingress. Both existing releases remain live.
From a trusted Kubernetes operator workstation, freeze both old writers and take
consistent snapshots. Run the migration offline, keeping the originals. Stage the
verified output as `/data/memini.db` on the `memini-unified` claim, owned by
65532:65532 and mode `0600`. Write `/data/.migration-ready` only after that file
has been installed. Do not mount that claim in a general workshop or copy it to
an external service. Remove the staging pod before starting the StatefulSet.

Before opening routes, start the unified StatefulSet and probe it from the
trusted operator workstation. Confirm the shared writer and private writer can
work only under their own roots, the two shared readers can read but cannot
write, and the old shared admin key cannot authenticate. Exercise both REST and
MCP and a project handshake in each scope. If any check fails, keep the new
Service unrouted and resume both old releases.

Once the tests pass, point clients at the unified Service and verify they read
the intended namespaces and write synthetic markers only to their own scope.
Roll back by returning client routes and config to the old releases and resuming
those writers. Once writes begin on the unified store, retain its latest snapshot
and account for those writes before routing to the old stores. Keep both legacy
claims and their backups through verification and the rollback window. Never
downgrade a data-bearing unified release to a build that ignores file-key ACLs.
