"""Versioned training-only MovieLens knowledge graph (SQLite, no graph server)."""
from __future__ import annotations
import argparse
import hashlib
import importlib.util
import json
import os
import tempfile
from contextlib import closing
from pathlib import Path
if os.name == "nt":
    # Python 3.8+ does not use PATH to resolve extension DLL dependencies.
    conda_dlls = Path(__import__('sys').base_prefix) / "Library/bin"
    if conda_dlls.is_dir():
        _dll_directory = os.add_dll_directory(str(conda_dlls))
import sqlite3
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("iteration2", ROOT / "ml-analysis/experiment.py")
upstream = importlib.util.module_from_spec(spec)
spec.loader.exec_module(upstream)
VERSION = upstream.EXPECTED_VERSION
ARTIFACT = ROOT / "artifacts/iteration2" / VERSION
OUTPUT = ROOT / "artifacts/iteration3"


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load_profiles(path):
    # NpzFile.__getitem__ decompresses an entire member on every access.
    # Materialize each array once, then close the archive before iterating users.
    with np.load(path, allow_pickle=False) as archive:
        return {name: archive[name] for name in archive.files}


def build():
    data = ROOT / "data/processed" / VERSION
    users, movies, ratings, provenance = upstream.load_clean(
        data, ROOT / "reports/iteration1/agent-20260929-124232-bfc440f2-quality-report.json")
    report = json.loads((ARTIFACT / "experiment-report.json").read_text(encoding="utf-8"))
    if (report.get("status") != "SUCCEEDED" or report["provenance"]["dataVersion"] != VERSION
            or report["provenance"]["sha256"] != provenance["sha256"]
            or report["provenance"]["T1"] != upstream.T1
            or report["provenance"]["T2"] != upstream.T2):
        raise ValueError("Iteration-2 provenance mismatch")
    source_hashes = {p.name: digest(p) for p in ARTIFACT.glob("*.joblib")}
    source_hashes.update({n: digest(ARTIFACT / n) for n in ("user_profiles.npz", "experiment-report.json")})
    identity = {"schema": "kg-v1", "inputs": provenance, "iteration2": source_hashes}
    version = "kg-" + hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()[:20]
    OUTPUT.mkdir(parents=True, exist_ok=True)
    target = OUTPUT / (version + ".sqlite")
    if target.exists():
        with sqlite3.connect(target) as db:
            result = json.loads(db.execute("SELECT value FROM metadata WHERE key='report'").fetchone()[0])
        db.close()
        (OUTPUT / "current.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
        return result
    train = [r for r in ratings if r[0] <= upstream.T1]
    profiles = load_profiles(ARTIFACT / "user_profiles.npz")
    ids = profiles["user_ids"].tolist()
    if ids != sorted({r[1] for r in train}):
        raise ValueError("Profile coverage differs from training users")
    for k in profiles:
        if profiles[k].shape[0] != len(ids) or not np.isfinite(profiles[k]).all():
            raise ValueError("Invalid iteration-2 profile array: " + k)
    # Each attempt has its own staging file. Interrupted attempts are preserved
    # for inspection, never reused or mistaken for a complete graph.
    handle, staging_name = tempfile.mkstemp(prefix=version + ".", suffix=".staging.sqlite", dir=OUTPUT)
    os.close(handle)
    staging = Path(staging_name)
    print("Building graph: validated inputs; writing training relationships", file=sys.stderr, flush=True)
    with closing(sqlite3.connect(staging)) as db, db:
        db.executescript("""
          PRAGMA foreign_keys=ON;
          CREATE TABLE metadata(key TEXT PRIMARY KEY,value TEXT NOT NULL);
          CREATE TABLE entity(id TEXT PRIMARY KEY,kind TEXT NOT NULL,attributes TEXT NOT NULL,
            source TEXT NOT NULL,cutoff INTEGER NOT NULL,version TEXT NOT NULL);
          CREATE TABLE relation(subject TEXT REFERENCES entity(id),predicate TEXT,object TEXT REFERENCES entity(id),
            attributes TEXT NOT NULL,source TEXT NOT NULL,cutoff INTEGER NOT NULL,version TEXT NOT NULL,
            derived INTEGER NOT NULL);
          CREATE INDEX relation_subject ON relation(subject,predicate);
          CREATE INDEX relation_object ON relation(object,predicate);
        """)
        def entity(key, kind, attrs, source):
            db.execute("INSERT INTO entity VALUES(?,?,?,?,?,?)", (key, kind, json.dumps(attrs), source, upstream.T1, version))
        def relation(s, p, o, attrs, source, derived=0):
            db.execute("INSERT INTO relation VALUES(?,?,?,?,?,?,?,?)",
                       (s, p, o, json.dumps(attrs), source, upstream.T1, version, derived))
        genres = sorted({g for gs in movies.values() for g in gs})
        for g in genres:
            entity("genre:" + g, "genre", {"name": g}, "movies.dat")
        for row in upstream._rows(data / "users.dat", 5):
            entity("user:" + row[0], "user", dict(zip(("gender", "age", "occupation", "zip"), row[1:])), "users.dat")
        for row in upstream._rows(data / "movies.dat", 3):
            entity("movie:" + row[0], "movie", {"title": row[1], "genres": row[2].split("|")}, "movies.dat")
            for g in row[2].split("|"):
                relation("movie:" + row[0], "HAS_GENRE", "genre:" + g, {}, "movies.dat")
        for timestamp, uid, mid, rating in train:
            relation(f"user:{uid}", "RATED", f"movie:{mid}", {"rating": rating, "timestamp": timestamp}, "ratings.dat")
        for i, uid in enumerate(ids):
            attrs = {k: array[i].tolist() for k, array in profiles.items() if k != "user_ids"}
            entity(f"profile:{uid}", "profile", attrs, "iteration2/user_profiles.npz")
            relation(f"user:{uid}", "HAS_PROFILE", f"profile:{uid}", {}, "iteration2/user_profiles.npz", 1)
        if db.execute("PRAGMA foreign_key_check").fetchall():
            raise ValueError("Graph contains dangling relations")
        result = {"status": "SUCCEEDED", "kind": "knowledge_graph", "graphVersion": version,
                  "dataVersion": VERSION, "trainingCutoff": upstream.T1,
                  "entities": dict(db.execute("SELECT kind,count(*) FROM entity GROUP BY kind")),
                  "relations": dict(db.execute("SELECT predicate,count(*) FROM relation GROUP BY predicate")),
                  "coverage": {"profileUsers": len(ids), "users": len(users), "movies": len(movies)},
                  "validation": {"foreignKeys": "PASSED", "trainingOnly": True, "anomalies": []},
                  "provenance": identity, "limitations": ["User attributes are self-reported and unverified"]}
        db.execute("INSERT INTO metadata VALUES('report',?)", (json.dumps(result),))
    db.close()
    staging.rename(target)
    (OUTPUT / "current.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


def open_graph():
    report = json.loads((OUTPUT / "current.json").read_text(encoding="utf-8"))
    version = report["graphVersion"]
    if not version.startswith("kg-") or not version[3:].isalnum():
        raise ValueError("Invalid graph version")
    db = sqlite3.connect(f"file:{(OUTPUT / (version + '.sqlite')).as_posix()}?mode=ro", uri=True)
    stored = json.loads(db.execute("SELECT value FROM metadata WHERE key='report'").fetchone()[0])
    if stored != report or report["status"] != "SUCCEEDED":
        db.close()
        raise ValueError("Graph is unvalidated or version inconsistent")
    if db.execute("PRAGMA quick_check").fetchone()[0] != "ok" or db.execute("PRAGMA foreign_key_check").fetchall():
        db.close()
        raise ValueError("Graph integrity check failed")
    return db, report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["build", "status"])
    args = parser.parse_args()
    try:
        if args.action == "build":
            result = build()
        else:
            db, result = open_graph()
            db.close()
        print(json.dumps(result, ensure_ascii=True))
    except Exception as exc:
        print(json.dumps({"status": "DATA_UNAVAILABLE", "message": str(exc)}))
        sys.exit(2)
