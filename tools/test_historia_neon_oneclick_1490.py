"""Clinical Neon one-action return: dry-run safety guards, no live patients or secrets."""
from __future__ import annotations

import ast
import sys
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "historia-clinica" / "app"
sys.path.insert(0, str(APP))
import neon_official_return as migration

panel = (APP / "neon_return_settings.py").read_text(encoding="utf-8")
engine = (APP / "neon_official_return.py").read_text(encoding="utf-8")
ast.parse(panel)
ast.parse(engine)
assert "Sincronizar y cambiar a {destination_label}" in panel
assert '@app.post("/api/neon/return/prepare")' in panel
assert "neon_return_before_copy.sqlite" in panel
assert "check_automatic_return(report, private)" in panel
assert "allow_updates=True, cutover_at=cutover" in panel
assert panel.index("transferred = transfer(") < panel.index(
    "report, _ = build_plan(source, official)", panel.index("transferred = transfer(")
)
assert "source.cursor().execute(\"SET TRANSACTION READ ONLY\")" in panel
assert 'if health["pending"] != 0 or health["conflicts"] != 0:' in panel
assert "if auto_sync:" in panel
assert "No se preparo el cambio:" in panel

safe = {
    "missing": [], "changed": [], "tombstone_mismatch": [],
    "resurrection_conflict": [], "destination_only": [],
}
plan = {"plan_sha256": "approved", "tables": {
    t: {"missing":0,"changed":0,"official_only":0,"source_deleted_diff":0,
        "reactivation_conflicts":0,"unshared_source_columns":[]}
    for t in migration.TABLE_KEYS
}}
private = {t: {"delta":dict(safe), "shared":{"id"}}
           for t in migration.TABLE_KEYS}
migration.check_automatic_return(plan, private)
private["patients"]["delta"]["missing"]=["new"]
private["patients"]["delta"]["changed"]=["edited"]
migration.check_automatic_return(plan, private)

def must_block(table, field, value):
    private[table]["delta"][field] = value
    try:
        migration.check_automatic_return(plan, private)
    except RuntimeError:
        pass
    else:
        raise AssertionError(f"Unsafe auto return accepted: {table}/{field}")
    finally:
        private[table]["delta"][field] = []

must_block("patient_links", "missing", ["reception_owned"])
must_block("waiting_queue", "changed", ["active_turn"])
must_block("clinic_settings", "changed", ["server_setting"])
must_block("encounters", "destination_only", ["official_only"])
must_block("patients", "tombstone_mismatch", ["deleted"])
must_block("audit_log", "changed", ["immutable"])

class Cursor:
    result = (True,)
    def execute(self, statement, args):
        assert "cloud_updated_at::timestamptz" in statement
        assert len(args) == 2
    def fetchone(self):
        return self.result

class Conn:
    def __init__(self):
        self.c = Cursor()
    def cursor(self):
        return self.c

con = Conn()
migration._official_unchanged_since_cutover(con, "patients", "id", "a", "2026-11-12T10:00:00Z")
for result in [(False,), None]:
    con.c.result = result
    try:
        migration._official_unchanged_since_cutover(con, "patients", "id", "a", "2026-11-12T10:00:00Z")
    except RuntimeError:
        pass
    else:
        raise AssertionError("Newer Official write was not blocked")
try:
    migration._official_unchanged_since_cutover(con, "patients", "id", "a", None)
except RuntimeError:
    pass
else:
    raise AssertionError("Missing cutover checkpoint allowed")

print("HISTORIA_NEON_ONECLICK_1490_SAFE")


# 1.4.114: classify only exact snapshots; no destructive or cloud operations.
import json
import sqlite3
from datetime import datetime, timezone
tree = ast.parse(panel)
funcs = [n for n in tree.body if isinstance(n, ast.FunctionDef) and
         n.name in {"_equivalent_conflict_snapshots", "_review_local_conflicts"}]
assert len(funcs) == 2
ns = {"json": json, "datetime": datetime, "timezone": timezone}
exec(compile(ast.Module(body=funcs, type_ignores=[]), "<conflict-review>", "exec"), ns)
review = ns["_review_local_conflicts"]
db = sqlite3.connect(":memory:")
db.execute("CREATE TABLE sync_conflicts(id TEXT PRIMARY KEY,reason TEXT,local_json TEXT,remote_json TEXT,resolved_at TEXT)")
db.execute("CREATE TABLE sync_dirty(id TEXT)")
same = json.dumps({"id":"synthetic","clinical_note":"unchanged","deleted_at":None})
remote = json.dumps({"id":"synthetic","clinical_note":"unchanged","deleted_at":None,"cloud_updated_at":"clock"})
changed = json.dumps({"id":"synthetic","clinical_note":"different","deleted_at":None})
deleted = json.dumps({"id":"synthetic","clinical_note":"unchanged","deleted_at":"deleted"})
reason = "remote_changed_before_local_push"
rows = [("same",reason,same,remote,None), ("changed",reason,same,changed,None),
        ("deleted",reason,same,deleted,None), ("guard","remote_tombstone_preserved",same,same,None),
        ("invalid",reason,"{}",same,None), ("missing",reason,same,None,None)]
db.executemany("INSERT INTO sync_conflicts VALUES(?,?,?,?,?)",rows)
assert review(db) == {"total":6,"identical":1,"remaining":5}
assert db.execute("SELECT COUNT(*) FROM sync_conflicts WHERE resolved_at IS NOT NULL").fetchone()[0] == 0
db.execute("INSERT INTO sync_dirty VALUES('pending')")
try:
    review(db,apply=True)
except RuntimeError:
    pass
else:
    raise AssertionError("Pending writes must block review")
db.execute("DELETE FROM sync_dirty")
assert review(db,apply=True) == {"total":6,"identical":1,"remaining":5}
assert db.execute("SELECT id FROM sync_conflicts WHERE resolved_at IS NOT NULL").fetchall() == [("same",)]
assert db.execute("SELECT COUNT(*) FROM sync_conflicts").fetchone()[0] == 6
assert review(db,apply=True) == {"total":5,"identical":0,"remaining":5}
db.close()
print("HISTORIA_NEON_LOCAL_CONFLICT_REVIEW_SAFE")


# 1.4.115: aggregate local events without exposing row keys or stored snapshots.
func = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_local_conflict_breakdown")
exec(compile(ast.Module(body=[func], type_ignores=[]), "<breakdown>", "exec"), ns)
db = sqlite3.connect(":memory:")
db.execute("CREATE TABLE sync_conflicts(table_name TEXT, row_key TEXT, reason TEXT, resolved_at TEXT)")
db.executemany("INSERT INTO sync_conflicts VALUES(?,?,?,?)", [
    ("patients","private-key","remote_changed_before_local_push",None),
    ("patients","private-key","remote_changed_before_local_push",None),
    ("patients","private-key","pull_skipped_local_dirty",None),
    ("encounters","private-key","remote_tombstone_preserved",None),
    ("patients","resolved","pull_skipped_local_dirty","closed"),
    ("unrecognized-private-table","hidden","unrecognized-private-reason",None)])
result = ns["_local_conflict_breakdown"](db)
assert result["unique_records"] == 3
assert sum(g["events"] for g in result["groups"]) == 5
assert "private" not in json.dumps(result)
assert any(g["events"] == 2 and g["records"] == 1 for g in result["groups"])
assert db.execute("SELECT COUNT(*) FROM sync_conflicts").fetchone()[0] == 6
db.close()
print("HISTORIA_NEON_CONFLICT_BREAKDOWN_READONLY_OK")


# Intelligent merge: preserve destination-only, use baseline evidence and
# leave signed, deleted, conflicting or unsupported rows untouched.
from neon_official_return import smart_decision
cut = "2026-11-12T00:00:00+00:00"
b = {"id":"synthetic","name":"old","updated_at":"2026-11-01T00:00:00+00:00","deleted_at":None}
old = dict(b, cloud_updated_at="2026-11-10T00:00:00+00:00")
new = dict(b, name="new", updated_at="2026-11-20T00:00:00+00:00")
assert smart_decision(new, None, b, cut, table="patients") == "insert"
assert smart_decision(None, old, b, cut, table="patients") == "preserve"
assert smart_decision(new, old, b, cut, table="patients") == "update"
assert smart_decision(b, dict(old,name="independent"), b, cut, table="patients") == "preserve"
assert smart_decision(new, dict(old,name="independent"), b, cut, table="patients") == "review"
assert smart_decision(new, old, None, cut, table="patients") == "update"
assert smart_decision(new, dict(old,cloud_updated_at="2026-11-22T00:00:00+00:00"), None, cut, table="patients") == "review"
assert smart_decision(new, old, b, cut, table="patients",local_conflict=True) == "review"
assert smart_decision(dict(new,deleted_at="deleted"), old, b, cut, table="patients") == "review"
assert smart_decision(dict(new,signed_at="signed"), old, b, cut, table="encounters") == "review"
assert smart_decision(new, old, b, cut, table="prescriptions") == "review"
assert smart_decision(new, None, b, cut, table="patient_links") == "review"
print("HISTORIA_SMART_MERGE_DECISIONS_OK")


# 1.4.117: historical events remain open without blocking recent safe copies.
from neon_official_return import _period_scope, _period_conflicts, period_decision
cut = "2026-11-12T15:00:00+00:00"
prior = {"id":"synthetic","name":"old","updated_at":"2026-11-12T09:59:59","deleted_at":None,
         "cloud_updated_at":"2026-11-20T00:00:00+00:00"}
assert _period_scope(prior, cut) == "historical"
assert period_decision(prior, None, None, cut, table="patients", local_conflict=True) == "historical"
recent = dict(prior, name="new", updated_at="2026-11-12T10:00:01")
assert _period_scope(recent, cut) == "recent"
assert period_decision(recent, None, None, cut, table="patients") == "insert"
standby = dict(prior, cloud_updated_at="2026-11-12T14:59:00+00:00")
assert period_decision(recent, standby, None, cut, table="patients") == "update"
assert period_decision(recent, dict(standby, cloud_updated_at="2026-11-13T00:00:00Z"), None, cut, table="patients") == "review"
assert period_decision(recent, standby, None, cut, table="patients",local_conflict=True) == "review"
assert period_decision(dict(recent,signed_at="2026-11-12T10:01:00"), standby, None, cut, table="encounters") == "review"
assert _period_scope(dict(recent, updated_at="2026-12-04T10:00:00"), cut) == "recent"
assert _period_scope({"cloud_updated_at":"2026-11-20T00:00:00Z"},cut) == "unknown"
db = sqlite3.connect(":memory:")
db.execute("CREATE TABLE sync_conflicts(table_name TEXT,row_key TEXT,detected_at TEXT,resolved_at TEXT)")
db.executemany("INSERT INTO sync_conflicts VALUES(?,?,?,?)", [("patients","old","2026-11-12T14:59:59Z",None),("patients","new","2026-11-12T15:00:01Z",None),("patients","unknown","invalid",None)])
assert _period_conflicts(db,cut) == ({("patients","new"),("patients","unknown")},1)
assert db.execute("SELECT COUNT(*) FROM sync_conflicts WHERE resolved_at IS NULL").fetchone()[0] == 3
db.close()
print("HISTORIA_NEON_INCREMENTAL_SCOPE_OK")

# 1.4.118: local timestamps are Ecuador time, not unresolved dates.
db = sqlite3.connect(":memory:")
db.execute("CREATE TABLE sync_conflicts(table_name TEXT,row_key TEXT,detected_at TEXT,resolved_at TEXT)")
db.executemany("INSERT INTO sync_conflicts VALUES(?,?,?,?)", [("patients","local-old","2026-11-12T09:59:59",None),("patients","local-new","2026-11-12T10:00:01",None)])
assert _period_conflicts(db,cut) == ({("patients","local-new")},1)
assert db.execute("SELECT COUNT(*) FROM sync_conflicts").fetchone()[0] == 2
db.close()
assert _period_scope({"issued_at":"2026-11-20T10:00:00"},cut) == "recent"
print("HISTORIA_PERIOD_LOCAL_CLOCK_OK")
