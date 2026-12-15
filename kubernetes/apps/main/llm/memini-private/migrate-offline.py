#!/usr/bin/env python3
"""Build and verify a merged Memini v0.7.46 SQLite store offline."""

import argparse
from contextlib import closing, contextmanager
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile


VERSION = b"v0.7.46 (7c95db5dabf11d2badf2f939459685f844eee438,"
SIDECARS = ("-wal", "-shm", "-journal")
GUARDED_TABLES = ("api_keys", "namespace_links", "pins", "memory_jobs")
KNOWN_SETTINGS = {
    "embed_model", "client_settings_defaults", "dedup_watermark", "repair_adopt_clean_at",
    "personal_to_home_since", "vector_switch", "embed_dims_migration",
}
VEC_NEVER = 9223372036854775807
EXPORT_ALL = ("export", "--all-namespaces", "--include-expired", "--include-superseded")


class MigrationError(Exception):
    pass


def require(condition, message):
    if not condition:
        raise MigrationError(message)


def has_sidecars(path):
    return any(os.path.lexists(f"{path}{suffix}") for suffix in SIDECARS)


def source_stamp(path):
    require(path.is_file() and not has_sidecars(path),
            "input must be a regular, standalone snapshot with no SQLite sidecars")
    stat = path.stat()
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns


def backup(source, target):
    with closing(sqlite3.connect(source.as_uri() + "?mode=ro&immutable=1", uri=True)) as inp:
        with closing(sqlite3.connect(target)) as out:
            inp.backup(out)


@contextmanager
def open_db(path):
    # Never open an original with extension loading or write access.
    import sqlite_vec

    with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.enable_load_extension(True)
        try:
            sqlite_vec.load(db)
        finally:
            db.enable_load_extension(False)
        require(db.execute("SELECT vec_version()").fetchone()[0] == "v0.1.6",
                "sqlite-vec v0.1.6 is required")
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA secure_delete=ON")
        with db:
            yield db


class OfflineCLI:
    def __init__(self, binary, work, dims, model):
        self.binary = binary
        self.work = work
        self.env = {
            "HOME": str(work), "XDG_CONFIG_HOME": str(work), "XDG_DATA_HOME": str(work),
            "XDG_CACHE_HOME": str(work), "TMPDIR": str(work),
            "MEMINI_BACKEND": "sqlite", "MEMINI_EMBED_DIMS": str(dims),
            "MEMINI_EMBED_MODEL": model, "MEMINI_EMBED_BASE_URL": "",
        }

    def run(self, db, *args, error):
        result = subprocess.run(
            [self.binary, *args], cwd=self.work, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE if db is None else subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, env={**self.env, "MEMINI_SQLITE_PATH": db.name if db else "unused.db"},
        )
        require(result.returncode == 0, error)
        return result.stdout

    def export(self, db):
        path = self.work / "export.json"
        self.run(db, *EXPORT_ALL, "--output", path, error="Memini export failed")
        data = json.loads(path.read_text(encoding="utf-8"))
        path.unlink()
        require(not data.get("links"), "namespace links require separate review")
        records = data["memories"]
        by_id = {row["id"]: row for row in records}
        require(len(by_id) == len(records), "export contains duplicate IDs")
        return by_id


def schema(db):
    definitions = {}
    for kind, name, ddl in db.execute("SELECT type, name, sql FROM sqlite_schema WHERE sql IS NOT NULL"):
        if kind == "table":
            cols = db.execute("SELECT * FROM pragma_table_xinfo(?)", (name,))
            virtual = " ".join(ddl.split()) if ddl.startswith("CREATE VIRTUAL TABLE") else None
            definitions[name] = (kind, sorted(tuple(col)[1:] for col in cols), virtual)
        else:
            definitions[name] = (kind, " ".join(ddl.split()))
    return definitions


def check_schema(db, supported):
    actual = schema(db)
    require(any(actual == baseline for baseline in supported), "unsupported Memini SQLite schema")


def namespace(name, root):
    require(isinstance(name, str) and name and name == name.strip().strip("/")
            and "//" not in name and "*" not in name and name.isprintable()
            and all(part not in (".", "..") for part in name.split("/"))
            and len(f"{root}/{name}".encode()) <= 256,
            "invalid or noncanonical namespace")
    return f"{root}/{name}"


def records(db):
    rows = [dict(row) for row in db.execute("SELECT * FROM memories")]
    by_id = {row["id"]: row for row in rows}
    require(len(by_id) == len(rows) and all(isinstance(key, str) and key for key in by_id),
            "missing or duplicate memory ID")
    return by_id


def json_field(row, field):
    value = row[field]
    require(isinstance(value, str), f"memory column {field} is missing or not JSON text")
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        raise MigrationError(f"memory column {field} is not valid JSON") from None


def check_refs(rows, other):
    for row in rows.values():
        linked = json_field(row, "linked_memory_ids")
        require(isinstance(linked, list) and all(isinstance(key, str) for key in linked),
                "invalid linked-memory IDs")
        require(not any(key in other for key in [row["superseded_by"], *linked]),
                "memory reference would resolve into the other store")


def table_rows(db, table):
    return [dict(row) for row in db.execute(f"SELECT * FROM {table} ORDER BY rowid")]


def check_output_policy(db):
    for table in GUARDED_TABLES:
        require(not db.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone(),
                "output unexpectedly contains credentials, bindings or queued jobs")
    require(all(key == "embed_model" for (key,) in db.execute("SELECT key FROM meta")),
            "output contains unexpected database settings")


def prepare_copy(db, supported):
    check_schema(db, supported)
    for table in ("namespace_links", "memory_jobs"):
        require(not db.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone(),
                f"nonempty {table} requires separate review")
    require(not db.execute("SELECT 1 FROM meta WHERE key IN ('vector_switch', 'embed_dims_migration') "
                           "AND value <> ''").fetchone(),
            "unfinished embedding migration")
    require(all(key in KNOWN_SETTINGS for (key,) in db.execute("SELECT key FROM meta")),
            "unknown database settings require separate review")
    db.execute("DELETE FROM api_keys")
    db.execute("DELETE FROM meta WHERE key <> 'embed_model'")


def fts_has_namespace(db):
    return any(col[1] == "namespace" for col in db.execute("PRAGMA table_info(fts_memories)"))


def fts_tags(row):
    tags = json_field(row, "tags")
    require(isinstance(tags, list) and all(isinstance(tag, str) for tag in tags),
            "invalid memory tags")
    return " ".join(tags)


def check_fts(db, rows):
    scoped = fts_has_namespace(db)
    expected = {}
    for row in rows.values():
        fields = (row["content"], row["summary"], fts_tags(row))
        if scoped:
            fields += ("ns" + row["namespace"].encode().hex(),)
        expected[row["rowid"]] = fields
    actual = {row[0]: tuple(row)[1:] for row in db.execute("SELECT rowid, * FROM fts_memories")}
    require(actual == expected, "keyword index rows do not match memory records")
    db.execute("INSERT INTO fts_memories(fts_memories) VALUES ('integrity-check')")


def vector_state(db, rows):
    memories = {row["rowid"]: row for row in rows.values()}
    chunks = table_rows(db, "memory_chunks")
    require(all(chunk["memory_rowid"] in memories for chunk in chunks), "orphaned chunk rows")
    chunk_owners = {chunk["rowid"]: memories[chunk["memory_rowid"]] for chunk in chunks}
    state = {}
    for table, owners in (("vec_memories", memories), ("vec_chunks", chunk_owners)):
        vectors = []
        for vec in db.execute(f"SELECT rowid, * FROM {table} ORDER BY rowid"):
            owner = owners.get(vec["rowid"])
            require(owner and owner["namespace"] == vec["namespace"], "vector partition mismatch")
            if "tier" in vec.keys():
                for field in ("expires_at", "valid_to"):
                    expected = VEC_NEVER if owner[field] is None else owner[field]
                    require(vec[field] == expected, "vector validity metadata mismatch")
                require(vec["tier"] == owner["tier"]
                        and vec["superseded"] == (owner["superseded_by"] is not None),
                        "vector liveness metadata mismatch")
            # Compare embeddings by rowid with partition/metadata validated against their owners.
            vectors.append((vec["rowid"], vec["embedding"]))
        state[table] = vectors
    require({rowid for rowid, _ in state["vec_chunks"]} == chunk_owners.keys(),
            "missing chunk vector")
    return chunks, state


def check_integrity(db):
    require([tuple(row) for row in db.execute("PRAGMA integrity_check")] == [("ok",)]
            and not db.execute("PRAGMA foreign_key_check").fetchone(),
            "SQLite integrity or foreign-key check failed")


def projected_export(portable, rows, mapping):
    require(portable.keys() == rows.keys() and
            all(item["namespace"] == rows[key]["namespace"] for key, item in portable.items()),
            "export missed a row or returned the wrong namespace")
    return {key: {**item, "namespace": mapping[item["namespace"]]} for key, item in portable.items()}


def scoped_history(events, retired):
    return (
        [{**row, "namespace": namespace(row["namespace"], "private"),
          "memory_ns": namespace(row["memory_ns"], "private") if row["memory_ns"] else ""}
         for row in events],
        [{**row, "namespace": namespace(row["namespace"], "private")} for row in retired],
    )


def insert(db, table, row):
    columns = ", ".join(row)
    parameters = ", ".join("?" for _ in row)
    return db.execute(f"INSERT INTO {table} ({columns}) VALUES ({parameters})", tuple(row.values())).lastrowid


def transfer_shared(db, shared_rows, shared_vectors, expected_rows, expected_vectors):
    scoped_fts = fts_has_namespace(db)
    scoped_vectors = any(col[1] == "tier" for col in db.execute("PRAGMA table_info(vec_memories)"))
    chunks, vectors = shared_vectors
    memory_embeddings = dict(vectors["vec_memories"])
    chunk_embeddings = dict(vectors["vec_chunks"])
    targets = {}
    for key, source in shared_rows.items():
        row = {field: value for field, value in source.items() if field != "rowid"}
        row["rowid"] = insert(db, "memories", row)
        targets[source["rowid"]] = row
        expected_rows[key] = row
        fts = {field: row[field] for field in ("rowid", "content", "summary")}
        fts["tags"] = fts_tags(row)
        if scoped_fts:
            fts["namespace"] = "ns" + row["namespace"].encode().hex()
        insert(db, "fts_memories", fts)
        if source["rowid"] in memory_embeddings:
            embedding = memory_embeddings[source["rowid"]]
            vec = {"rowid": row["rowid"], "namespace": row["namespace"], "embedding": embedding}
            if scoped_vectors:
                vec.update(tier=row["tier"], superseded=int(row["superseded_by"] is not None))
                for field in ("expires_at", "valid_to"):
                    vec[field] = VEC_NEVER if row[field] is None else row[field]
            insert(db, "vec_memories", vec)
            expected_vectors[1]["vec_memories"].append((row["rowid"], embedding))
    for source in chunks:
        owner = targets[source["memory_rowid"]]
        chunk = {"memory_rowid": owner["rowid"], "chunk_idx": source["chunk_idx"], "text": source["text"]}
        chunk["rowid"] = insert(db, "memory_chunks", chunk)
        embedding = chunk_embeddings[source["rowid"]]
        insert(db, "vec_chunks", {"rowid": chunk["rowid"], "namespace": owner["namespace"], "embedding": embedding})
        expected_vectors[0].append(chunk)
        expected_vectors[1]["vec_chunks"].append((chunk["rowid"], embedding))


def run_migration(args, work, private, general, output, stamps):
    cli = OfflineCLI(Path(args.memini).resolve(strict=True), work, args.embed_dims, args.embed_model)
    require(cli.run(None, "version", error="could not verify Memini version").startswith(VERSION),
            "Memini v0.7.46 release CLI is required")

    # Derive the supported schema variants from the pinned release itself.
    reference = work / "schema.db"
    cli.export(reference)
    with open_db(reference) as db:
        base = schema(db)
    cli.run(reference, "migrate", "fts-namespace", "--yes", error="cannot build reference FTS schema")
    with open_db(reference) as db:
        fts = schema(db)
    cli.run(reference, "migrate", "vec-metadata", "--yes", error="cannot build reference vector schema")
    with open_db(reference) as db:
        both = schema(db)
    supported = (base, fts, both, {**base, **{k: v for k, v in both.items() if fts.get(k) != v}})

    working, staging = work / "combined.db", work / "general.db"
    backup(private, working)
    backup(general, staging)
    variants = {}
    for path in (working, staging):
        with open_db(path) as db:
            variants[path] = schema(db)
            prepare_copy(db, supported)
            check_integrity(db)
            model = db.execute("SELECT value FROM meta WHERE key='embed_model'").fetchone()
            require(model and model[0] == args.embed_model, "snapshot embedding model does not match the requested model")
    # The output keeps the private copy's schema, so both inputs must already be on
    # the fully migrated variant or shared rows would lose index protections.
    require(variants[working] == variants[staging] == both,
            "snapshots must both use the same fully migrated schema; "
            "run the CLI fts-namespace and vec-metadata migrations on each snapshot first")

    with open_db(working) as db:
        private_rows = records(db)
        private_names = {row["namespace"]: namespace(row["namespace"], "private") for row in private_rows.values()}
        check_fts(db, private_rows)
        expected_vectors = vector_state(db, private_rows)
        revisions = table_rows(db, "memory_revisions")
        events, retired = scoped_history(table_rows(db, "memory_events"), table_rows(db, "vector_archive"))
        private_pins = {key for (key,) in db.execute("SELECT key FROM pins")}
    with open_db(staging) as db:
        shared_rows = records(db)
        shared_names = {row["namespace"]: namespace(row["namespace"], "shared") for row in shared_rows.values()}
        check_fts(db, shared_rows)
        shared_vectors = vector_state(db, shared_rows)
        shared_pins = {key for (key,) in db.execute("SELECT key FROM pins")}

    require(not private_pins & shared_pins, "conflicting global project pins require separate review")
    require(not private_pins and not shared_pins, "global project pins require separate review")

    require(not private_rows.keys() & shared_rows.keys(), "duplicate IDs across inputs")
    check_refs(private_rows, shared_rows)
    check_refs(shared_rows, private_rows)
    require(not private_names.keys() & set(private_names.values()),
            "a private move target already exists in the source")

    expected = projected_export(cli.export(working), private_rows, private_names)
    expected.update(projected_export(cli.export(staging), shared_rows, shared_names))
    for old, new in sorted(private_names.items()):
        cli.run(working, "namespace", "move", f"--from={old}", f"--to={new}",
                error="Memini exact namespace move failed")
    expected_rows = {key: {**row, "namespace": private_names[row["namespace"]]}
                     for key, row in private_rows.items()}
    shared_expected = {key: {**row, "namespace": shared_names[row["namespace"]]}
                       for key, row in shared_rows.items()}

    with open_db(working) as db:
        db.execute("UPDATE memory_events SET namespace='private/' || namespace, "
                   "memory_ns=CASE WHEN memory_ns='' THEN '' ELSE 'private/' || memory_ns END")
        db.execute("UPDATE vector_archive SET namespace='private/' || namespace")
        transfer_shared(db, shared_expected, shared_vectors, expected_rows, expected_vectors)

    require(cli.export(working) == expected, "portable verification failed: combined export differs from its inputs")
    with open_db(working) as db:
        # Compact after removing keys and client settings so freed pages from the
        # copied database do not get published with the combined file.
        require(db.execute("PRAGMA journal_mode=DELETE").fetchone()[0] == "delete",
                "could not seal the output SQLite journal")
        db.execute("VACUUM")
        final_rows = records(db)
        require(final_rows == expected_rows, "combined memory rows differ from their inputs")
        check_output_policy(db)
        check_integrity(db)
        check_fts(db, final_rows)
        require(vector_state(db, final_rows) == expected_vectors, "vectors or chunks changed")
        require(table_rows(db, "memory_revisions") == revisions
                and table_rows(db, "memory_events") == events
                and table_rows(db, "vector_archive") == retired, "private history changed")
    require(not has_sidecars(working), "combined database still has SQLite sidecars")
    require((source_stamp(private), source_stamp(general)) == stamps, "input snapshot changed during migration")
    require(not has_sidecars(output), "output path has SQLite sidecars")
    working.chmod(0o600)
    with working.open("rb") as file:
        os.fsync(file.fileno())
    # Work is on the output filesystem. link publishes the complete file and
    # fails atomically if another invocation has already claimed the name.
    os.link(working, output)
    # fsync the directory so a crash cannot lose the published name.
    fd = os.open(output.parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
    return len(private_rows), len(shared_rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--memini", required=True, help="path to the official v0.7.46 CLI")
    parser.add_argument("--private", required=True, help="private SQLite snapshot")
    parser.add_argument("--general", required=True, help="general SQLite snapshot")
    parser.add_argument("--output", required=True, help="new combined SQLite file")
    parser.add_argument("--embed-model", required=True, help="model recorded in both snapshots")
    parser.add_argument("--embed-dims", type=int, required=True, help="dimension of both snapshots")
    parser.add_argument("--quiescent-snapshots", action="store_true", required=True,
                        help="attest both inputs are verified standalone, quiescent snapshots")
    # argparse's default errors echo unrecognized inputs.
    parser.error = lambda _message: parser.exit(2, "Invalid arguments; see --help.\n")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        private = Path(args.private).resolve(strict=True)
        general = Path(args.general).resolve(strict=True)
        destination = Path(args.output)
        require(destination.name not in ("", ".."), "invalid output file")
        output = destination.parent.resolve(strict=True) / destination.name
        require(not os.path.lexists(output) and not has_sidecars(output),
                "output already exists or has SQLite sidecars")
        stamps = source_stamp(private), source_stamp(general)
        require(stamps[0][:2] != stamps[1][:2], "input snapshots resolve to the same file")
        with tempfile.TemporaryDirectory(prefix=".memini-migration-", dir=output.parent) as temp:
            private_count, shared_count = run_migration(args, Path(temp), private, general, output, stamps)
    except MigrationError as error:
        print(f"Migration refused: {error}.", file=sys.stderr)
        return 1
    except FileExistsError:
        print("Migration refused: destination already exists.", file=sys.stderr)
        return 1
    except (OSError, sqlite3.Error, ValueError, TypeError, KeyError, ImportError, OverflowError):
        print("Migration failed: check snapshot format, SQLite dependencies, and file access.", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Migration interrupted.", file=sys.stderr)
        return 1
    print(f"Verified and published {private_count} private and {shared_count} shared records.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
