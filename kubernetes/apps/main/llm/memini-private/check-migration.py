#!/usr/bin/env python3
"""Synthetic offline migration check using the v0.7.46 release binary."""

import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile

import sqlite_vec


def sha(path):
    return hashlib.sha256(path.read_bytes()).digest()


def connect(path):
    db = sqlite3.connect(path)
    db.enable_load_extension(True)
    sqlite_vec.load(db)
    db.enable_load_extension(False)
    return db


def fixture(binary, work, name, prefix, migrated=True):
    db_path = work / name
    env = {"HOME": str(work), "MEMINI_SQLITE_PATH": str(db_path),
           "MEMINI_EMBED_DIMS": "4", "MEMINI_EMBED_MODEL": "synthetic-model"}

    def cli(*args):
        result = subprocess.run([binary, *args], env=env, cwd=work, capture_output=True, text=True)
        assert result.returncode == 0, result.stderr

    cli("export", "--output", work / "empty.json")
    fixtures = [
        ("team", "semantic", "ox"), ("team", "semantic", "ox"),
        ("team-extra", "working", "expired synthetic fixture"),
        ("team/sub", "procedural", "synthetic procedure"),
        ("team/sub", "episodic", "synthetic episode"),
    ]
    with connect(db_path) as db:
        for i, (namespace, tier, content) in enumerate(fixtures):
            inserted = db.execute(
                "INSERT INTO memories(id,namespace,tier,content,summary,tags,metadata,created_at,updated_at,"
                "last_accessed_at,valid_from,confidence,authorship,citations) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (f"{prefix}{i}", namespace, tier, content, "synthetic summary", '["fixture"]',
                 '{"nested":{"a":[true,"value"]}}', 1577872800000, 1577959200000,
                 1577959200000, 1577876400000, 0.3, "user", '[{"path":"synthetic.txt","line_start":1}]'),
            ).lastrowid
            db.execute("INSERT INTO fts_memories(rowid,content,summary,tags) VALUES (?,?,?,?)",
                       (inserted, content, "synthetic summary", "fixture"))
        db.execute("UPDATE memories SET expires_at=1577959200000 WHERE id=?", (prefix + "2",))
        db.execute("UPDATE memories SET superseded_by=?, valid_to=NULL, valid_from=NULL, confidence=NULL, "
                   "access_count=17, assessed_importance=0.4, linked_memory_ids=? WHERE id=?",
                   (prefix + "1", json.dumps([prefix + "1"]), prefix + "0"))
        db.execute("UPDATE memories SET expires_at=NULL WHERE id=?", (prefix + "4",))
        db.execute("UPDATE memories SET validation_state='invalid', validated_hash='fixture', "
                   "validated_at=1577970000000, valid_to=1577970000000 WHERE id=?", (prefix + "3",))
        db.execute("INSERT INTO api_keys(name,key_hash,created_at) VALUES ('synthetic-key','synthetic-hash','')")
        db.execute("INSERT INTO meta VALUES ('client_settings_defaults', '{\"synthetic\": true}')")
        db.execute("INSERT INTO memory_revisions(memory_id,seq,content,changed_at) VALUES (?,1,'synthetic revision',0)",
                   (prefix + "0",))
        db.execute("INSERT INTO memory_events(op_id,kind,namespace,memory_ns,created_at) "
                   "VALUES ('synthetic','forget','events-only','team',0)")
        vec = sqlite_vec.serialize_float32([1, 0, 0, 0])
        db.execute("INSERT INTO vec_memories(rowid,namespace,embedding) "
                   "SELECT rowid,namespace,? FROM memories WHERE id=?", (vec, prefix + "0"))
        db.execute("INSERT INTO memory_chunks(rowid,memory_rowid,chunk_idx,text) "
                   "SELECT 80,rowid,0,'synthetic chunk' FROM memories WHERE id=?", (prefix + "0",))
        db.execute("INSERT INTO vec_chunks(rowid,namespace,embedding) VALUES (80,'team',?)", (vec,))
        db.execute("INSERT INTO vector_archive VALUES ('old-model',4,'team',?,'synthetic',?,0)", (prefix + "0", vec))
    db.close()
    if migrated:
        cli("migrate", "fts-namespace", "--yes")
        cli("migrate", "vec-metadata", "--yes")
    with connect(db_path) as db:
        assert db.execute("PRAGMA journal_mode=DELETE").fetchone() == ("delete",)
    db.close()
    return db_path


def main(binary):
    script = Path(__file__).with_name("migrate-offline.py")
    with tempfile.TemporaryDirectory(prefix="memini-check-") as temp:
        work = Path(temp)
        private = fixture(binary, work, "private.db", "p")
        general = fixture(binary, work, "general.db", "g")
        output = work / "combined.db"
        before = sha(private), sha(general)

        def migrate(src=general, dst=output, priv=private, dims="4"):
            return subprocess.run(
                [sys.executable, script, "--memini", binary, "--private", priv, "--general", src,
                 "--output", dst, "--quiescent-snapshots", "--embed-dims", dims, "--embed-model", "synthetic-model"],
                text=True, capture_output=True,
            )

        result = migrate()
        assert result.returncode == 0, result.stderr
        assert result.stdout == "Verified and published 5 private and 5 shared records.\n"
        assert not result.stderr and output.stat().st_mode & 0o777 == 0o600
        with connect(output) as db:
            assert db.execute("SELECT id, namespace FROM memories ORDER BY id").fetchall() == [
                (f"{prefix}{i}", f"{root}/{ns}")
                for prefix, root in (("g", "shared"), ("p", "private"))
                for i, ns in enumerate(("team", "team", "team-extra", "team/sub", "team/sub"))
            ]
            assert db.execute("SELECT superseded_by, valid_to, valid_from, confidence, access_count "
                              "FROM memories WHERE id='g0'").fetchone() == ("g1", None, None, None, 17)
            assert db.execute("SELECT count(*) FROM memories WHERE id='g2' AND expires_at < 1700000000000").fetchone() == (1,)
            assert db.execute("SELECT count(*) FROM memories WHERE id='g4' AND expires_at IS NULL").fetchone() == (1,)
            assert db.execute("SELECT m.id FROM fts_memories f JOIN memories m ON m.rowid=f.rowid "
                              "WHERE fts_memories MATCH 'namespace:ns7368617265642f7465616d AND ox' "
                              "ORDER BY m.id").fetchall() == [("g0",), ("g1",)]
            assert db.execute("SELECT count(*) FROM api_keys").fetchone() == (0,)
            assert db.execute("SELECT key FROM meta").fetchall() == [("embed_model",)]
            assert db.execute("SELECT memory_id FROM memory_revisions").fetchall() == [("p0",)]
            assert db.execute("SELECT namespace, memory_ns FROM memory_events").fetchall() == [("private/events-only", "private/team")]
            assert db.execute("SELECT namespace, superseded FROM vec_memories ORDER BY namespace").fetchall() == [("private/team", 1), ("shared/team", 1)]
            assert db.execute("SELECT namespace FROM vec_chunks ORDER BY namespace").fetchall() == [("private/team",), ("shared/team",)]
            matches = db.execute("SELECT rowid FROM vec_memories WHERE embedding MATCH ? "
                                 "AND k=1 AND namespace='shared/team' AND superseded=0",
                                 (sqlite_vec.serialize_float32([1, 0, 0, 0]),)).fetchall()
            assert matches == []
            assert db.execute("SELECT namespace FROM vector_archive").fetchall() == [("private/team",)]
        db.close()
        print("PASS: v0.7.46 exports match for all 10 IDs; exact scopes, short duplicates, tombstones, validity and indices")

        output_hash = sha(output)
        for dst in (output, private, general):
            refused = migrate(dst=dst)
            assert refused.returncode == 1 and "output already exists" in refused.stderr
        assert sha(output) == output_hash
        failed = work / "failed.db"
        refused = migrate(src=work / "missing.db", dst=failed)
        assert refused.returncode == 1 and not failed.exists()
        refused = migrate(src=private, dst=failed)
        assert refused.returncode == 1 and "same file" in refused.stderr and not failed.exists()
        assert (sha(private), sha(general)) == before
        assert sorted(path.name for path in work.glob("*.db*")) == ["combined.db", "general.db", "private.db"]
        print("PASS: output and source collisions, missing and aliased inputs, unchanged input hashes and no sidecars")

        with connect(general) as db:
            db.execute("UPDATE memories SET id='p1' WHERE id='g1'")
        db.close()
        refused = migrate(dst=failed)
        assert refused.returncode == 1 and "duplicate IDs across inputs" in refused.stderr and not failed.exists()
        with connect(general) as db:
            db.execute("UPDATE memories SET id='g1' WHERE id='p1'")
            db.execute("UPDATE memories SET namespace=' shared-looking ' WHERE id='g1'")
        db.close()
        refused = migrate(dst=failed)
        assert refused.returncode == 1 and "invalid or noncanonical namespace" in refused.stderr and not failed.exists()
        assert "shared-looking" not in refused.stdout + refused.stderr
        with connect(general) as db:
            db.execute("UPDATE memories SET namespace='team/../private' WHERE id='g1'")
        db.close()
        refused = migrate(dst=failed)
        assert refused.returncode == 1 and "invalid or noncanonical namespace" in refused.stderr and not failed.exists()
        assert "team/../private" not in refused.stdout + refused.stderr
        print("PASS: duplicate IDs and invalid namespaces, including dot segments, fail closed without printing names")

        with connect(general) as db:
            db.execute("UPDATE memories SET namespace='team' WHERE id='g1'")
            db.execute("UPDATE meta SET value='wrong-model' WHERE key='embed_model'")
        db.close()
        refused = migrate(dst=failed)
        assert refused.returncode == 1 and "embedding model does not match" in refused.stderr and not failed.exists()
        refused = migrate(dst=failed, dims="8")
        assert refused.returncode == 1 and "unsupported Memini SQLite schema" in refused.stderr and not failed.exists()
        with connect(general) as db:
            db.execute("UPDATE meta SET value='synthetic-model' WHERE key='embed_model'")
        db.close()
        for snapshot in (private, general):
            with connect(snapshot) as db:
                db.execute("INSERT INTO pins(key,namespace,created_at,updated_at) "
                           "VALUES ('remote:synthetic-project','team','','')")
            db.close()
        refused = migrate(dst=failed)
        assert refused.returncode == 1 and "conflicting global project pins" in refused.stderr and not failed.exists()
        assert "synthetic-project" not in refused.stdout + refused.stderr
        print("PASS: mismatched embedding model/width and conflicting global pins block publication")

        for snapshot in (private, general):
            with connect(snapshot) as db:
                db.execute("DELETE FROM pins")
            db.close()
        with connect(general) as db:
            db.execute("UPDATE memories SET tags='not json' WHERE id='g1'")
        db.close()
        refused = migrate(dst=failed)
        assert refused.returncode == 1 and "tags is not valid JSON" in refused.stderr and not failed.exists()
        with connect(general) as db:
            db.execute("UPDATE memories SET tags='[\"fixture\"]', linked_memory_ids='not json' WHERE id='g1'")
        db.close()
        refused = migrate(dst=failed)
        assert refused.returncode == 1 and "linked_memory_ids is not valid JSON" in refused.stderr and not failed.exists()
        with connect(general) as db:
            db.execute("UPDATE memories SET linked_memory_ids='[]' WHERE id='g1'")
        db.close()
        print("PASS: invalid JSON columns refuse with an explicit message")

        private_base = fixture(binary, work, "private-base.db", "q", migrated=False)
        refused = migrate(priv=private_base, dst=failed)
        assert refused.returncode == 1 and "fully migrated schema" in refused.stderr and not failed.exists()
        general_base = fixture(binary, work, "general-base.db", "b", migrated=False)
        refused = migrate(src=general_base, dst=failed)
        assert refused.returncode == 1 and "fully migrated schema" in refused.stderr and not failed.exists()
        print("PASS: partial or mismatched index schema variants refuse publication")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve(strict=True))
