"""Controlled, differential return from emergency Neon to the original clinical Neon.

Local OFFLINE maintenance tool. Never runs at app startup. No cloud credentials
or patient-level data are written to logs or source control.

Phases: plan (read-only), copy (user-approved, guarded), verify (read-only),
switch (separate explicit approval after clinical parity and local checkpoint).
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
import re
import socket
import sqlite3
import tempfile
import urllib.parse
from datetime import datetime, timezone, timedelta
from pathlib import Path

from cloud_sync import _pg_connect, _endpoint_id_from_url

ROOT = Path(__file__).resolve().parent
SOURCE = "ep-noisy-paper-arf28291"
DESTINATION = "ep-sweet-mud-arlsk7qa"
PRIMARY = {
    "patients": "id",
    "encounters": "id",
    "prescriptions": "id",
    "certificates": "id",
    "encounter_addenda": "id",
    "macros": "id",
    "audit_log": "id",
    "encounter_revisions": "id",
}
MANUAL = {
    "patient_links": "reception_patient_id",  # Reception-owned
    "waiting_queue": "id",                       # Live turn status
    "clinic_settings": "setting_key",            # Server-specific settings
}
TABLE_KEYS = {**PRIMARY, **MANUAL}
IMMUTABLE = {"audit_log", "encounter_revisions"}
SIGNED = {"encounters", "prescriptions", "certificates"}
BATCH = 25


def _ident(value):
    if not re.fullmatch(r"[a-z_][a-z0-9_]*", value):
        raise ValueError("Unexpected SQL identifier")
    return '"' + value + '"'


def classify(src, dst):
    """Row summaries: {key: (content_hash, deleted_flag)}."""
    missing, changed, source_deleted, resurrection, extra = [], [], [], [], []
    for key, (digest, deleted) in src.items():
        if key not in dst:
            missing.append(key)
        else:
            previous, was_deleted = dst[key]
            if was_deleted and not deleted:
                resurrection.append(key)
            elif was_deleted != deleted:
                source_deleted.append(key)
            elif digest != previous:
                changed.append(key)
    extra = sorted(set(dst) - set(src))
    return {"missing": sorted(missing), "changed": sorted(changed),
            "tombstone_mismatch": sorted(source_deleted),
            "resurrection_conflict": sorted(resurrection),
            "destination_only": extra}


def _load_credentials(root):
    p = root / ".env"
    if not p.is_file():
        raise RuntimeError("Missing protected local configuration")
    values = {}
    for raw in p.read_text(encoding="utf-8-sig").splitlines():
        line = raw.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            values[k.strip()] = v.strip().strip('"').strip("'")
    if values.get("HISTORIA_NEON_TARGET") != "emergency":
        raise RuntimeError("Historia is not configured for the emergency Neon")
    src = values.get("HISTORIA_DATABASE_URL", "")
    dst = values.get("HISTORIA_OFFICIAL_DATABASE_URL", "")
    for url, expected in ((src, SOURCE), (dst, DESTINATION)):
        parts = urllib.parse.urlsplit(url)
        if (parts.scheme not in ("postgres", "postgresql")
                or _endpoint_id_from_url(url) != expected
                or (parts.path or "").lstrip("/") != "neondb"
                or not parts.username or not parts.password):
            raise RuntimeError("Missing or invalid dedicated clinical Neon endpoint")
    return src, dst, values


def _load_direction_credentials(root, target):
    """Read only private, pre-approved Historia URLs; no UI secrets or fallbacks."""
    if target == "official":
        return _load_credentials(root)
    if target != "emergency":
        raise RuntimeError("Neon destination not recognized")
    path = Path(root) / ".env"
    if not path.is_file():
        raise RuntimeError("Private Historia configuration missing")
    values = {}
    for raw in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip().strip('"').strip("'")
    if values.get("HISTORIA_NEON_TARGET") != "official":
        raise RuntimeError("Historia must be on the Official Neon to select emergency")
    src = values.get("HISTORIA_DATABASE_URL", "")
    dst = values.get("HISTORIA_EMERGENCY_DATABASE_URL", "")
    for url, expected in ((src, DESTINATION), (dst, SOURCE)):
        parts = urllib.parse.urlsplit(url)
        if (parts.scheme not in ("postgres", "postgresql")
                or _endpoint_id_from_url(url) != expected
                or (parts.path or "").lstrip("/") != "neondb"
                or not parts.username or not parts.password):
            raise RuntimeError("Dedicated emergency Neon connection is not saved/valid")
    return src, dst, values


def _columns(pg, table):
    cur = pg.cursor()
    cur.execute("SELECT column_name FROM information_schema.columns "
                "WHERE table_schema='public' AND table_name=%s", (table,))
    return {row[0] for row in cur.fetchall()}


def _row_hash(columns):
    fields = sorted(columns - {"cloud_updated_at", "deleted_at"})
    if not fields:
        raise ValueError("No comparable columns")
    pairs = []
    for c in fields:
        pairs.extend(["'" + c + "'", "t." + _ident(c)])
    return "md5(jsonb_build_object(" + ",".join(pairs) + ")::text)"


def _tombstone(columns):
    return "NULLIF(t.deleted_at::text,'') IS NOT NULL" if "deleted_at" in columns else "FALSE"


def _buckets(pg, table, pk, fp, deleted):
    cur = pg.cursor()
    cur.execute(
        "WITH h AS (SELECT left(md5(t." + _ident(pk) + "::text),2) AS bucket,"
        "t." + _ident(pk) + "::text AS row_key," + fp + " AS digest,"
        "(" + deleted + ") AS gone FROM public." + _ident(table) + " t) "
        "SELECT bucket,count(*),md5(string_agg("
        "row_key || ':' || digest || ':' || gone::text,E'\\n' ORDER BY row_key)) "
        "FROM h GROUP BY bucket ORDER BY bucket"
    )
    return {str(b): (int(n), str(fp)) for b, n, fp in cur.fetchall()}


def _bucket_rows(pg, table, pk, fp, deleted, buckets):
    if not buckets:
        return {}
    if any(not re.fullmatch(r"[0-9a-f]{2}", b) for b in buckets):
        raise RuntimeError("Unexpected bucket")
    cur = pg.cursor()
    sql = (
        "SELECT t." + _ident(pk) + "::text," + fp + ",(" + deleted + ") "
        "FROM public." + _ident(table) + " t WHERE "
        "left(md5(t." + _ident(pk) + "::text),2) IN ("
        + ",".join(["%s"] * len(buckets)) + ")"
    )
    cur.execute(sql, tuple(buckets))
    return {str(k): (str(digest), bool(gone)) for k, digest, gone in cur.fetchall()}


def build_plan(src, dst):
    """Compute fingerprints on-server, transfer only changed bucket IDs/digests."""
    tables, private = {}, {}
    for table, pk in TABLE_KEYS.items():
        sc, dc = _columns(src, table), _columns(dst, table)
        shared = sc & dc
        if pk not in shared:
            raise RuntimeError("Missing key in " + table)
        extra = sorted(sc - dc - {"cloud_updated_at"})
        # The emergency-only deleted_at on immutable tables is always a
        # consistency marker; never silently drop other clinical fields.
        unshared = sorted(c for c in extra
                          if not (table in IMMUTABLE and c == "deleted_at"))
        fp = _row_hash(shared)
        gone = _tombstone(shared)
        sb = _buckets(src, table, pk, fp, gone)
        db = _buckets(dst, table, pk, fp, gone)
        diffs = sorted(k for k in set(sb) | set(db) if sb.get(k) != db.get(k))
        sr = _bucket_rows(src, table, pk, fp, gone, diffs)
        dr = _bucket_rows(dst, table, pk, fp, gone, diffs)
        d = classify(sr, dr)
        # Keep row-level hashes only inside this process, not reports or logs.
        private[table] = {"source": sr, "dest": dr, "delta": d,
                          "shared": shared, "source_columns": sc,
                          "dest_columns": dc, "hash_sql": fp,
                          "deleted_sql": gone, "pk": pk}
        tables[table] = {
            "source_rows": sum(n for n, _ in sb.values()),
            "official_rows": sum(n for n, _ in db.values()),
            "different_buckets": len(diffs),
            "missing": len(d["missing"]),
            "changed": len(d["changed"]),
            "source_deleted_diff": len(d["tombstone_mismatch"]),
            "reactivation_conflicts": len(d["resurrection_conflict"]),
            "official_only": len(d["destination_only"]),
            "manual_review": table in MANUAL or bool(unshared),
            "unshared_source_columns": unshared,
        }
    canonical = json.dumps(
        {t: {"source": sorted((k, *v) for k,v in p["source"].items()),
             "official": sorted((k, *v) for k,v in p["dest"].items()),
             "columns": sorted(p["shared"])} for t,p in private.items()},
        sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    token = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return {"direction": "emergency_to_official", "plan_sha256": token,
            "tables": tables}, private


def _stop_if_unsafe(root, *, require_backups=False, smart_copy_only=False):
    """Fail closed when live app still open or pending local SQLite writes."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.8)
        if s.connect_ex(("127.0.0.1", 8787)) == 0:
            raise RuntimeError("Close Historia Clínica before maintenance")
    if os.environ.get("HISTORIA_RETURN_MAINTENANCE_CONFIRMED") != "1":
        raise RuntimeError("Explicit offline-maintenance confirmation required")
    if require_backups and os.environ.get("HISTORIA_RETURN_BACKUPS_VERIFIED") != "1":
        raise RuntimeError("Verified backups are required before writing")
    path = root / "data" / "historia_clinica.db"
    if not path.is_file():
        raise RuntimeError("Local SQLite is missing")
    db = sqlite3.connect(path, timeout=3)
    db.execute("BEGIN IMMEDIATE")
    try:
        pending = int(db.execute("SELECT COUNT(*) FROM sync_dirty").fetchone()[0])
        if pending:
            raise RuntimeError("Finish emergency sync before return: pending local rows")
        try:
            conflicts = int(db.execute(
                "SELECT COUNT(*) FROM sync_conflicts WHERE resolved_at IS NULL"
            ).fetchone()[0])
        except sqlite3.OperationalError:
            conflicts = 0
        if conflicts and not smart_copy_only:
            raise RuntimeError("Unresolved clinical sync conflicts require review")
    except Exception:
        db.rollback()
        db.close()
        raise
    return db


def _check_plan(plan, private, approved, *, allow_updates=False):
    if plan["plan_sha256"] != approved:
        raise RuntimeError("Plan changed since approval; run plan again")
    for table, item in private.items():
        d = item["delta"]
        if d["resurrection_conflict"] or d["tombstone_mismatch"]:
            raise RuntimeError("Conflicting deletion states require review in " + table)
        if plan["tables"][table]["unshared_source_columns"]:
            raise RuntimeError("Incompatible schema needs review in " + table)
        if table in MANUAL:
            continue
        if d["changed"] and (table in IMMUTABLE or not allow_updates):
            raise RuntimeError("Existing changed records require explicit review in " + table)



def check_automatic_return(plan, private):
    """Fail closed before any writes for unsupported or competing differences."""
    _check_plan(plan, private, plan["plan_sha256"], allow_updates=True)
    for table, item in private.items():
        differences = item["delta"]
        if differences["destination_only"]:
            raise RuntimeError("Existen registros exclusivos del Oficial en " + table)
        if table in MANUAL and any(differences[key] for key in (
            "missing", "changed", "tombstone_mismatch",
            "resurrection_conflict", "destination_only"
        )):
            # Reception owns patient links. Turn and server settings require
            # separate review; never clone or overwrite them from Historia.
            raise RuntimeError("Diferencias administrativas requieren revision: " + table)


def _official_unchanged_since_cutover(pg, table, pk, key, cutover_at):
    """Do not overwrite an Official row touched after emergency was activated."""
    if not cutover_at:
        raise RuntimeError("No hay fecha verificada de activacion del respaldo")
    cur = pg.cursor()
    cur.execute(
        "SELECT cloud_updated_at::timestamptz <= %s::timestamptz "
        "FROM public." + _ident(table) + " WHERE " + _ident(pk) +
        "::text=%s AND cloud_updated_at IS NOT NULL",
        (cutover_at, key),
    )
    row = cur.fetchone()
    if row is None or row[0] is not True:
        raise RuntimeError("El Oficial tuvo cambios posteriores al respaldo en " + table)


def _row(pg, table, pk, key, columns):
    cur = pg.cursor()
    names = sorted(columns)
    cur.execute("SELECT " + ",".join(_ident(c) for c in names)
                + " FROM public." + _ident(table)
                + " WHERE " + _ident(pk) + "::text=%s LIMIT 1", (key,))
    data = cur.fetchone()
    return dict(zip(names, data)) if data else None


def _fingerprint(pg, table, pk, key, fp, deleted):
    cur = pg.cursor()
    cur.execute("SELECT " + fp + ",(" + deleted + ") FROM public."
                + _ident(table) + " t WHERE t." + _ident(pk)
                + "::text=%s LIMIT 1", (key,))
    got = cur.fetchone()
    return (str(got[0]), bool(got[1])) if got else None


def _apply_one(src, dst, table, item, key, action, *, cutover_at=None):
    pk = item["pk"]
    expected_src = item["source"][key]
    current = _fingerprint(src, table, pk, key,
                           item["hash_sql"], item["deleted_sql"])
    if current != expected_src:
        raise RuntimeError("Source changed during transfer")
    expected_dest = item["dest"].get(key)
    current_dest = _fingerprint(dst, table, pk, key,
                                item["hash_sql"], item["deleted_sql"])
    if current_dest != expected_dest:
        raise RuntimeError("Official data changed during transfer")
    data = _row(src, table, pk, key, item["shared"] - {"cloud_updated_at"})
    if data is None:
        raise RuntimeError("Source row disappeared during transfer")
    names = sorted(item["shared"] - {"cloud_updated_at"})
    if "deleted_at" in data and not str(data["deleted_at"] or "").strip():
        data["deleted_at"] = None
    values = [data[c] for c in names]
    cur = dst.cursor()
    if action == "insert":
        cur.execute(
            "INSERT INTO public." + _ident(table) + " ("
            + ",".join(_ident(c) for c in names) + ",cloud_updated_at)"
            + " VALUES (" + ",".join(["%s"] * len(names)) + ",now())"
            + " ON CONFLICT DO NOTHING",
            tuple(values),
        )
    elif action == "update":
        if table in IMMUTABLE:
            raise RuntimeError("Immutable records cannot be updated automatically")
        if expected_src[1] or expected_dest[1]:
            raise RuntimeError("Tombstone changes cannot be updated automatically")
        if cutover_at is not None:
            _official_unchanged_since_cutover(dst, table, pk, key, cutover_at)
        if table in SIGNED:
            old = _row(dst, table, pk, key, set(names))
            signature_fields = [
                column for column in names
                if column in {"signed_at", "signature_id", "signature_hash",
                              "signed_pdf_path", "signed_pdf_sha256"}
                or column.startswith(("firma_", "signed_", "signature_"))
            ]
            if any(data.get(column) or old.get(column)
                   for column in signature_fields):
                raise RuntimeError("Documento firmado: requiere revision en " + table)
            if table == "encounters" and data.get("note_status") != old.get("note_status"):
                raise RuntimeError("Estado de consulta distinto: requiere revision")
        assignments = [(_ident(c) + "=%s") for c in names if c != pk]
        assignments.append("cloud_updated_at=now()")
        # Optimistic guard against an intervening clinical write. All
        # comparisons are rechecked immediately within this transaction.
        cur.execute("UPDATE public." + _ident(table) + " AS t SET "
                    + ",".join(assignments) + " WHERE " + _ident(pk)
                    + "::text=%s AND " + item["hash_sql"] + "=%s"
                    + " AND NOT (" + item["deleted_sql"] + ")",
                    tuple(data[c] for c in names if c != pk)
                    + (key, expected_dest[0]),
                    )
    else:
        raise RuntimeError("Invalid operation")
    if int(cur.rowcount or 0) != 1:
        raise RuntimeError("Clinical row changed or conflicted; rolled back")
    latest = _fingerprint(dst, table, pk, key,
                          item["hash_sql"], item["deleted_sql"])
    if latest != expected_src:
        raise RuntimeError("Written row content was not verified")


def transfer(src, dst, plan, private, approved, *, allow_updates=False, cutover_at=None):
    _check_plan(plan, private, approved, allow_updates=allow_updates)
    result = {}
    for table in PRIMARY:
        item = private[table]
        delta = item["delta"]
        operations = [(k, "insert") for k in delta["missing"]]
        if allow_updates:
            operations += [(k, "update") for k in delta["changed"]]
        inserted = updated = 0
        try:
            for i in range(0, len(operations), BATCH):
                for key, action in operations[i:i+BATCH]:
                    _apply_one(src, dst, table, item, key, action, cutover_at=cutover_at)
                    inserted += int(action == "insert")
                    updated += int(action == "update")
                dst.commit()
            result[table] = {"inserted": inserted, "updated": updated}
        except Exception:
            dst.rollback()
            raise
    return result



# Intelligent merge: the old parity engine remains only for legacy rollback
# compatibility. This workflow never changes a signed document or a tombstone.
SMART_TABLES = ("patients", "encounters", "prescriptions", "certificates",
                "encounter_addenda", "macros")


def _smart_time(value):
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return dt if dt.tzinfo is not None else None
    except (ValueError, TypeError):
        return None


def smart_decision(source, dest, baseline, cutover, *, table, local_conflict=False):
    """Three-way comparison when the verified original copy is available.
    Otherwise a verified cutoff and both timestamps are required for updates.
    Equality of content is checked by the caller; this decides only differences.
    """
    if source is None:
        return "preserve"
    if local_conflict:
        return "review"
    if source.get("deleted_at") or (dest is not None and dest.get("deleted_at")):
        return "review"
    if table not in SMART_TABLES:
        return "review"
    if dest is None:
        return "insert"
    if table in {"prescriptions", "certificates", "encounter_addenda"}:
        return "review"
    if table == "encounters":
        if source.get("signed_at") or dest.get("signed_at"):
            return "review"
        if source.get("note_status") != dest.get("note_status"):
            return "review"
    if any(value for row in (source, dest) for key, value in row.items()
           if key.startswith(("signed_", "signature_", "firma_"))):
        return "review"
    fields = (set(source) & set(dest)) - {"cloud_updated_at"}
    if baseline is not None and fields and fields <= set(baseline):
        # Preserve the destination if the source did not change since the
        # baseline, even if the standby was modified independently.
        unchanged_src = all(source[k] == baseline[k] for k in fields)
        unchanged_dst = all(dest[k] == baseline[k] for k in fields)
        if unchanged_src and not unchanged_dst:
            return "preserve"
        if unchanged_dst and not unchanged_src:
            return "update"
        # A trustworthy baseline disagreement on both sides is a real conflict.
        return "review"
    # Legacy cutover data uses local timestamps without a timezone. Never
    # guess the timezone: lack of an explicit offset remains review-only.
    cut = _smart_time(cutover)
    src = _smart_time(source.get("updated_at"))
    dst = _smart_time(dest.get("cloud_updated_at"))
    if cut and src and dst and src > cut >= dst:
        return "update"
    return "review"


@contextlib.contextmanager
def smart_baseline(root, cutover):
    """Open the locally retained, hash-verified initial emergency archive."""
    import zipfile
    root = Path(root)
    try:
        status = json.loads((root / "data" / "neon_emergency_copy_status.json").read_text(encoding="utf-8"))
        name = status.get("local_archive", "")
        backup_id = status.get("backup_id", "")
        archive_time = _smart_time(status.get("updated_at"))
        cut = _smart_time(cutover)
        if (status.get("verified") is not True or not name or Path(name).name != name
                or not re.fullmatch(r"[0-9a-f]{48}", str(backup_id))
                or not archive_time or not cut or archive_time > cut):
            raise ValueError("Unverified baseline")
        archive = root / "data" / "backups" / name
        h = hashlib.sha256()
        with archive.open("rb") as stream:
            for chunk in iter(lambda: stream.read(2 * 1024 * 1024), b""):
                h.update(chunk)
        if h.hexdigest()[:48] != backup_id:
            raise ValueError("Baseline hash mismatch")
    except (OSError, ValueError, TypeError):
        yield None
        return
    with tempfile.TemporaryDirectory(prefix="neon_smart_", dir=str(root / "data")) as td:
        path = Path(td) / "baseline.sqlite"
        with zipfile.ZipFile(archive) as z, z.open("historia_clinica.db") as src, path.open("wb") as dst:
            import shutil
            shutil.copyfileobj(src, dst, 2 * 1024 * 1024)
        with contextlib.closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            db.row_factory = sqlite3.Row
            if db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                yield None
            else:
                yield db


def _baseline_record(db, table, key, pk):
    if db is None:
        return None
    try:
        row = db.execute("SELECT * FROM " + _ident(table) + " WHERE CAST("
                         + _ident(pk) + " AS TEXT)=?", (key,)).fetchone()
        return dict(row) if row else None
    except sqlite3.OperationalError:
        return None


# The clinical application creates naive timestamps on the Ecuador clinic PC.
CLINIC_TZ = timezone(timedelta(hours=-5))
PERIOD_CLOCKS = {"created_at", "updated_at", "issued_at", "deleted_at", "signed_at",
                 "saved_at", "occurred_at", "verified_at", "queued_at"}


def _clinical_time(value):
    if value is None or not str(value).strip():
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=CLINIC_TZ)
    except (TypeError, ValueError):
        return None


def _period_scope(row, cutover):
    """Use clinical timestamps, never the cloud transport clock from reseeding."""
    cut = _smart_time(cutover)
    if cut is None:
        raise RuntimeError("Unverified emergency cutoff")
    values = [row.get(k) for k in PERIOD_CLOCKS if row.get(k)]
    clocks = [_clinical_time(v) for v in values]
    if any(v is not None and v >= cut for v in clocks):
        return "recent"
    if not clocks or any(v is None for v in clocks):
        return "unknown"
    return "historical"


def _period_conflicts(local_db, cutover):
    cut = _smart_time(cutover)
    if cut is None:
        raise RuntimeError("Unverified emergency cutoff")
    blocked, old = set(), 0
    for table, key, detected in local_db.execute(
            "SELECT table_name,row_key,detected_at FROM sync_conflicts WHERE resolved_at IS NULL"):
        dt = _clinical_time(detected)
        if dt is not None and dt < cut:
            old += 1
        else:
            blocked.add((str(table), str(key)))
    return blocked, old


def period_decision(source, dest, baseline, cutover, *, table, local_conflict=False):
    """Only recent changes can write. Historical conflict evidence stays open."""
    if source is None:
        return "preserve"
    scope = _period_scope(source, cutover)
    if scope == "historical":
        return "historical"
    if scope != "recent":
        return "review"
    result = smart_decision(source, dest, baseline, cutover,
                            table=table, local_conflict=local_conflict)
    if result != "review":
        if result == "update" and _period_scope(dest, cutover) != "historical":
            return "review"
        return result
    if (local_conflict or table not in SMART_TABLES or dest is None
            or source.get("deleted_at") or dest.get("deleted_at")
            or table in {"prescriptions", "certificates", "encounter_addenda"}):
        return "review"
    if table == "encounters" and (source.get("signed_at") or dest.get("signed_at")
            or source.get("note_status") != dest.get("note_status")):
        return "review"
    if any(value for row in (source, dest) for key, value in row.items()
           if key.startswith(("signed_", "signature_", "firma_"))):
        return "review"
    cut = _smart_time(cutover)
    dst_clock = _smart_time(dest.get("cloud_updated_at"))
    if dst_clock is not None and dst_clock < cut and _period_scope(dest, cutover) == "historical":
        return "update"
    return "review"


def _smart_rows(pg, table, item, keys, *, only_clocks=False):
    """Fetch only changed rows in bounded parameterized batches."""
    columns = sorted((item["shared"] & PERIOD_CLOCKS) | {item["pk"]}) if only_clocks else sorted(item["shared"] | {"cloud_updated_at"})
    out = {}
    for i in range(0, len(keys), 100):
        batch = keys[i:i+100]
        cur = pg.cursor()
        cur.execute("SELECT " + ",".join(_ident(c) for c in columns) +
                    " FROM public." + _ident(table) + " WHERE " + _ident(item["pk"]) +
                    "::text IN (" + ",".join(["%s"] * len(batch)) + ")", tuple(batch))
        for values in cur.fetchall():
            row = dict(zip(columns, values))
            out[str(row[item["pk"]])] = row
    return out


def smart_plan(src, dst, root, local_db, cutover):
    """Only the verified emergency interval is eligible for migration."""
    if _smart_time(cutover) is None:
        raise RuntimeError("Unverified emergency cutoff")
    report, private = build_plan(src, dst)
    blocked, historical_events = _period_conflicts(local_db, cutover)
    operations, counts = {}, {}
    with smart_baseline(root, cutover) as baseline:
        baseline_verified = baseline is not None
        for table, item in private.items():
            d = item["delta"]
            keys = sorted(set(d["missing"] + d["changed"] +
                              d["tombstone_mismatch"] + d["resurrection_conflict"]))
            c = {"insert": 0, "update": 0, "preserve": len(d["destination_only"]),
                 "review": 0, "historical": 0}
            selected = []
            clocks = _smart_rows(src, table, item, keys, only_clocks=True)
            recent = []
            for key in keys:
                if key not in clocks:
                    raise RuntimeError("Cloud changed during planning")
                scope = _period_scope(clocks[key], cutover)
                if scope == "historical":
                    c["historical"] += 1
                elif scope == "unknown":
                    c["review"] += 1
                else:
                    recent.append(key)
            if table not in SMART_TABLES or report["tables"][table]["unshared_source_columns"]:
                c["review"] += len(recent)
            else:
                deletion_keys = set(d["tombstone_mismatch"] + d["resurrection_conflict"])
                sr = _smart_rows(src, table, item, recent)
                dr = _smart_rows(dst, table, item, [k for k in recent if k in item["dest"]])
                for key in recent:
                    if key not in sr or (key in item["dest"] and key not in dr):
                        raise RuntimeError("Cloud changed during planning")
                    old = _baseline_record(baseline, table, key, item["pk"])
                    action = ("review" if key in deletion_keys else period_decision(
                        sr[key], dr.get(key), old, cutover,
                        table=table, local_conflict=(table, key) in blocked))
                    c[action] += 1
                    if action in {"insert", "update"}:
                        selected.append((key, action))
            operations[table] = selected
            counts[table] = c
    # Approval binds exact proposed writes, not unrelated historical changes.
    selected_rows = {table: [(key, action, private[table]["source"][key],
                              private[table]["dest"].get(key))
                             for key, action in ops]
                     for table, ops in operations.items() if ops}
    token = hashlib.sha256(json.dumps(
        {"scope": "emergency_interval_v1", "rows": selected_rows,
         "columns": {t: sorted(private[t]["shared"]) for t in selected_rows},
         "cutover": cutover, "baseline": baseline_verified},
        sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    totals = {kind: sum(row[kind] for row in counts.values())
              for kind in ("insert", "update", "preserve", "review", "historical")}
    return {"plan_sha256": token, "cloud_sha256": report["plan_sha256"],
            "tables": counts, "baseline_verified": baseline_verified,
            "cutover": cutover, "historical_conflict_events": historical_events,
            "local_conflicts": len(blocked), **totals}, private, operations


def smart_copy(src, dst, report, private, operations):
    """Apply only planned safe rows, one atomic destination transaction.
    Source remains read-only; all existing optimistic guards remain active.
    """
    done = {"insert": 0, "update": 0}
    try:
        # Lock only tables we will modify; prevent an intervening write to a
        # verified row. Fail promptly instead of interrupting normal work.
        cur = dst.cursor()
        cur.execute("SET LOCAL lock_timeout='5000ms'")
        for table in sorted(t for t, ops in operations.items() if ops):
            cur.execute("LOCK TABLE public." + _ident(table) + " IN SHARE ROW EXCLUSIVE MODE")
        for table in SMART_TABLES:  # FK order: patients, encounters, then children
            for key, action in operations.get(table, []):
                _apply_one(src, dst, table, private[table], key, action)
                done[action] += 1
        dst.commit()
    except Exception:
        dst.rollback()
        raise
    return done


def _verify_complete(plan):
    for table in PRIMARY:
        row = plan["tables"][table]
        if (row["missing"] or row["changed"] or row["official_only"] or row["source_deleted_diff"]
                or row["reactivation_conflicts"] or row["unshared_source_columns"]):
            raise RuntimeError("Clinical parity not verified in " + table)
    for table in MANUAL:
        row = plan["tables"][table]
        if (row["missing"] or row["changed"] or row["source_deleted_diff"]
                or row["reactivation_conflicts"] or row["official_only"]):
            raise RuntimeError("Manual review pending in " + table)


def _atomic_save(path, value):
    # Temporary file is created beside destination; atomic os.replace.
    fd, temp_name = tempfile.mkstemp(prefix=".neon-official-", dir=path.parent)
    try:
        os.chmod(temp_name, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(value)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp_name, path)
    finally:
        with contextlib.suppress(OSError):
            os.unlink(temp_name)


def switch(root, local_db, source_url, official_url, plan_sha, official_pg, *,
           target="official"):
    """Atomic local endpoint switch, after independently verified cloud parity.

    A successful switch stamps the checkpoint before the new cloud synchronizer
    is created. Neither database is deleted or overwritten by the switch itself.
    """
    if target not in ("official", "emergency"):
        raise RuntimeError("Unexpected clinical target")
    expected_source, expected_dest, _ = _load_direction_credentials(root, target)
    if (expected_source, expected_dest) != (source_url, official_url):
        raise RuntimeError("Clinical connection changed during verification")
    target_endpoint = DESTINATION if target == "official" else SOURCE
    path = root / ".env"
    previous = path.read_text(encoding="utf-8-sig")
    remote = official_pg.cursor()
    remote.execute("SELECT now()::text")
    destination_now = str(remote.fetchone()[0])
    official_pg.commit()
    updated_at = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
    replacements = {
        "HISTORIA_DATABASE_URL": official_url,
        "HISTORIA_NEON_TARGET": target,
        "HISTORIA_OFFICIAL_DATABASE_URL": (
            official_url if target == "official" else source_url
        ),
        "HISTORIA_EMERGENCY_DATABASE_URL": (
            source_url if target == "official" else official_url
        ),
    }
    lines = []
    found = set()
    for line in previous.splitlines():
        key = line.split("=", 1)[0].strip() if "=" in line else ""
        if key in replacements:
            lines.append(key + "=" + replacements[key])
            found.add(key)
        else:
            lines.append(line)
    if "HISTORIA_DATABASE_URL" not in found or "HISTORIA_NEON_TARGET" not in found:
        raise RuntimeError("Missing protected local connection settings")
    for key, value in replacements.items():
        if key not in found:
            lines.append(key + "=" + value)
    backup = root / "data" / (
        "neon_before_return_private.env" if target == "official"
        else "neon_before_emergency_private.env"
    )
    if not backup.exists():
        _atomic_save(backup, previous)
    keys = ["cloud_endpoint_id", "last_pull", "cloud_bootstrap_complete",
            "official_return_verified_sha", "emergency_return_verified_sha",
            "emergency_cutover_seeded_1478", "neon_last_switch_at"]
    old = {k: local_db.execute(
        "SELECT value FROM sync_state WHERE key=?", (k,)
    ).fetchone() for k in keys}
    replacements_state = [
        ("cloud_endpoint_id", target_endpoint),
        ("last_pull", destination_now),
        ("cloud_bootstrap_complete", "1"),
        ("neon_last_switch_at", updated_at),
        (("official_return_verified_sha" if target == "official"
          else "emergency_return_verified_sha"), plan_sha),
    ]
    if target == "emergency":
        # This is a VERIFIED differential return, not the original empty
        # emergency ZIP cutover. Never seed and re-upload the entire SQLite.
        replacements_state.append(("emergency_cutover_seeded_1478", updated_at))
    try:
        for key, value in replacements_state:
            local_db.execute(
                "INSERT OR REPLACE INTO sync_state(key,value) VALUES(?,?)",
                (key, value),
            )
        local_db.commit()
        local_db.execute("BEGIN IMMEDIATE")
        _atomic_save(path, "\n".join(lines).rstrip("\n") + "\n")
    except Exception:
        local_db.execute("BEGIN IMMEDIATE")
        for key, row in old.items():
            if row:
                local_db.execute(
                    "INSERT OR REPLACE INTO sync_state(key,value) VALUES(?,?)",
                    (key, row[0]),
                )
            else:
                local_db.execute("DELETE FROM sync_state WHERE key=?", (key,))
        local_db.commit()
        with contextlib.suppress(Exception):
            _atomic_save(path, previous)
        raise
    local_db.commit()
    return {"connection": target, "rollback_file_preserved": True,
            "verification_sha": plan_sha, "restart_required": True}


def main(argv=None):
    parser = argparse.ArgumentParser(description="Controlled return to official clinical Neon")
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--phase", choices=("plan","copy","verify","switch"), required=True)
    parser.add_argument("--approved-plan", default="")
    parser.add_argument("--allow-reviewed-updates", action="store_true")
    parser.add_argument("--confirm", default="")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    source_url, official_url, _ = _load_credentials(root)
    if args.phase in ("copy", "switch"):
        if args.confirm != ("COPIAR_DIFERENCIAS" if args.phase == "copy"
                            else "ACTIVAR_NEON_OFICIAL"):
            raise RuntimeError("Missing explicit action authorization")
    lock = _stop_if_unsafe(root, require_backups=args.phase in ("copy", "switch"))
    source = official = None
    try:
        source = _pg_connect(source_url)
        official = _pg_connect(official_url)
        # Same-session read-only source. The original is read-only until copy.
        source.cursor().execute("SET TRANSACTION READ ONLY")
        source.cursor().execute("SET LOCAL statement_timeout='60000ms'")
        report, private = build_plan(source, official)
        if args.phase == "copy":
            result = transfer(source, official, report, private, args.approved_plan,
                              allow_updates=args.allow_reviewed_updates)
            print(json.dumps({"applied": True, "changes": result,
                              "rerun_plan_and_verify": True}))
        elif args.phase in ("verify", "switch"):
            if args.phase == "switch" and report["plan_sha256"] != args.approved_plan:
                raise RuntimeError("Verification plan no longer matches approved plan")
            _verify_complete(report)
            if args.phase == "verify":
                print(json.dumps({"verified": True,
                                  "plan_sha256": report["plan_sha256"]}))
            else:
                result = switch(root, lock, source_url, official_url,
                                report["plan_sha256"], official)
                print(json.dumps(result))
        else:
            print(json.dumps(report, indent=2, ensure_ascii=False))
    finally:
        if source is not None:
            source.rollback(); source.close()
        if official is not None:
            official.rollback(); official.close()
        lock.rollback(); lock.close()


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        # Errors must not include patient records or DB connection strings.
        print("NEON_RETURN_BLOCKED: " + type(error).__name__)
        raise SystemExit(2)
