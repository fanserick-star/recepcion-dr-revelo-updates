"""One-action, locally authorized two-way differential Neon switching.

Clinical transfers run OFFLINE at the next restart, never during an appointment.
No credentials, patient records, or names appear in the UI or its status logs.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import sqlite3
import socket
import time
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path

from fastapi import HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse

from cloud_sync import _endpoint_id_from_url
from neon_official_return import (
    SOURCE, DESTINATION, _load_credentials, _load_direction_credentials, _stop_if_unsafe,
    _verify_complete, _pg_connect, build_plan, switch, _atomic_save,
    check_automatic_return, transfer, smart_plan, smart_copy
)

REQUEST_NAME = "neon_return_request.json"
STATUS_NAME = "neon_return_result.json"
_CACHE = {}  # Read-only summary from this local app process, never credentials.
_CACHE_SECONDS = 600


def _local(request: Request, *, write: bool = False):
    if not request.client or request.client.host not in {"127.0.0.1", "::1"}:
        raise HTTPException(status_code=403, detail="Solo desde la PC del doctor.")
    if write:
        origin = request.headers.get("origin", "")
        if origin:
            parsed = urllib.parse.urlsplit(origin)
            if parsed.hostname not in {"127.0.0.1", "localhost"}:
                raise HTTPException(403, "Origen no autorizado.")
        if request.headers.get("x-historia-neon-control") != "1":
            raise HTTPException(403, "Confirmación local requerida.")


def _file(root, name):
    return Path(root) / "data" / name


def _save_json(root, name, obj):
    data = json.dumps(obj, ensure_ascii=False, indent=2)
    _atomic_save(_file(root, name), data + "\n")


def _read_json(root, name):
    path = _file(root, name)
    try:
        obj = json.loads(path.read_text(encoding="utf-8"))
        return obj if isinstance(obj, dict) else {}
    except (OSError, ValueError):
        return {}


def _local_health(db_path):
    # Read-only snapshot of the local SQLite. No reset, no writes.
    con = sqlite3.connect(
        "file:" + Path(db_path).resolve().as_posix() + "?mode=ro",
        uri=True, timeout=4,
    )
    try:
        pending = int(con.execute("SELECT COUNT(*) FROM sync_dirty").fetchone()[0])
        try:
            conflicts = int(con.execute(
                "SELECT COUNT(*) FROM sync_conflicts WHERE resolved_at IS NULL"
            ).fetchone()[0])
        except sqlite3.OperationalError:
            conflicts = 0
        return {"pending": pending, "conflicts": conflicts}
    finally:
        con.close()


def _equivalent_conflict_snapshots(reason, local_json, remote_json):
    """Only identical complete saved snapshots can be closed automatically.
    A different field, missing field, tombstone, or malformed snapshot stays open.
    The only excluded field is the remote transport clock.
    """
    if reason not in {"remote_changed_before_local_push", "pull_skipped_local_dirty"}:
        return False
    try:
        a, b = json.loads(local_json), json.loads(remote_json)
        if not isinstance(a, dict) or not isinstance(b, dict) or not a or not b:
            return False
        a.pop("cloud_updated_at", None)
        b.pop("cloud_updated_at", None)
        if not a or not b:
            return False
        return json.dumps(a, sort_keys=True, ensure_ascii=False, allow_nan=False) == json.dumps(b, sort_keys=True, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError):
        return False


def _review_local_conflicts(con, *, apply=False):
    """Keep all original evidence; only close verified no-content-difference events."""
    rows = con.execute(
        "SELECT id,reason,local_json,remote_json FROM sync_conflicts WHERE resolved_at IS NULL"
    ).fetchall()
    identical = [r[0] for r in rows if _equivalent_conflict_snapshots(r[1], r[2], r[3])]
    if apply:
        if con.execute("SELECT COUNT(*) FROM sync_dirty").fetchone()[0] != 0:
            raise RuntimeError("Pending local changes")
        con.executemany(
            "UPDATE sync_conflicts SET resolved_at=? WHERE id=? AND resolved_at IS NULL",
            [(datetime.now(timezone.utc).isoformat(), key) for key in identical],
        )
    return {"total": len(rows), "identical": len(identical),
            "remaining": len(rows) - len(identical)}


def _local_conflict_breakdown(con):
    """Counts only. Never expose row keys, snapshots or clinical values."""
    tables = {"patients", "encounters", "prescriptions", "certificates",
              "patient_links", "waiting_queue", "encounter_addenda", "macros",
              "clinic_settings", "audit_log", "encounter_revisions"}
    reasons = {"remote_changed_before_local_push", "pull_skipped_local_dirty",
               "remote_tombstone_preserved"}
    grouped = {}
    for table, reason, events, records in con.execute(
        "SELECT table_name, reason, COUNT(*), COUNT(DISTINCT row_key) "
        "FROM sync_conflicts WHERE resolved_at IS NULL GROUP BY table_name, reason"
    ):
        key = (table if table in tables else "other",
               reason if reason in reasons else "other")
        old = grouped.get(key, (0, 0))
        grouped[key] = (old[0] + int(events), old[1] + int(records))
    unique = con.execute(
        "SELECT COUNT(*) FROM (SELECT table_name,row_key FROM sync_conflicts "
        "WHERE resolved_at IS NULL GROUP BY table_name,row_key)"
    ).fetchone()[0]
    return {"unique_records": int(unique), "groups": [
        {"table": table, "reason": reason, "events": events, "records": records}
        for (table, reason), (events, records) in sorted(grouped.items())
    ]}


def _read_local_conflict_breakdown(db_path):
    with contextlib.closing(sqlite3.connect(
        Path(db_path).resolve().as_uri() + "?mode=ro", uri=True, timeout=4
    )) as con:
        return _local_conflict_breakdown(con)


def _current(root, db_path):
    """Public, secret-free server status; no DB connections."""
    from cloud_sync import _load_env
    config = _load_env(Path(root))
    current_url = config.get("HISTORIA_DATABASE_URL", "")
    endpoint = _endpoint_id_from_url(current_url)
    if endpoint == SOURCE and config.get("HISTORIA_NEON_TARGET") == "emergency":
        target = "emergency"
    elif endpoint == DESTINATION and config.get("HISTORIA_NEON_TARGET") in ("official", ""):
        target = "official"
    else:
        target = "unknown"
    official_url = config.get("HISTORIA_OFFICIAL_DATABASE_URL", "")
    official_saved = _endpoint_id_from_url(official_url) == DESTINATION
    emergency_url = config.get("HISTORIA_EMERGENCY_DATABASE_URL", "")
    emergency_saved = _endpoint_id_from_url(emergency_url) == SOURCE
    try:
        health = _local_health(db_path)
    except Exception:
        health = {"pending": -1, "conflicts": -1}
    return {
        "target": target,
        "official_saved": official_saved,
        "emergency_saved": emergency_saved,
        "pending": health["pending"],
        "conflicts": health["conflicts"],
        "queued_return": bool(_read_json(root, REQUEST_NAME)),
        "last_result": _read_json(root, STATUS_NAME),
    }


def _compare(root, *, include_private=False, target="official"):
    """Read-only comparison, including the guarded one-action eligibility check."""
    source_url, dest_url, _ = _load_direction_credentials(Path(root), target)
    src = dst = None
    try:
        src = _pg_connect(source_url)
        dst = _pg_connect(dest_url)
        for pg in (src, dst):
            cur = pg.cursor()
            cur.execute("SET TRANSACTION READ ONLY")
            cur.execute("SET LOCAL statement_timeout='60000ms'")
        report, private = build_plan(src, dst)
        blocked = False
        try:
            _verify_complete(report)
        except RuntimeError:
            blocked = True
        if include_private:
            return report, not blocked, private
        return report, not blocked
    finally:
        for pg in (src, dst):
            if pg is not None:
                with contextlib.suppress(Exception):
                    pg.rollback()
                with contextlib.suppress(Exception):
                    pg.close()


def _summary(report):
    t = report["tables"]
    return {
        "source_rows": sum(x["source_rows"] for x in t.values()),
        "official_rows": sum(x["official_rows"] for x in t.values()),
        "missing": sum(x["missing"] for x in t.values()),
        "changed": sum(x["changed"] for x in t.values()),
        "official_only": sum(x["official_only"] for x in t.values()),
        "deletion_conflicts": sum(
            x["source_deleted_diff"] + x["reactivation_conflicts"]
            for x in t.values()
        ),
        "manual_review": sum(
            1 for x in t.values()
            if x["manual_review"] and (
                x["missing"] or x["changed"] or x["official_only"]
                or x["source_deleted_diff"] or x["reactivation_conflicts"]
            )
        ),
        "schema_issues": sum(
            1 for x in t.values() if x["unshared_source_columns"]
        ),
    }


def _make_backup(root, db_path, *, name="neon_return_before_switch.sqlite"):
    """Verified local SQLite snapshot before switching connection settings."""
    path = _file(root, name)
    src = sqlite3.connect(
        "file:" + Path(db_path).resolve().as_posix() + "?mode=ro", uri=True, timeout=10
    )
    try:
        dest = sqlite3.connect(str(path), timeout=10)
        try:
            src.backup(dest)
            if dest.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise RuntimeError("La copia SQLite no pasó la verificación.")
            dest.commit()
        finally:
            dest.close()
    finally:
        src.close()
    if path.stat().st_size < 1024:
        raise RuntimeError("Copia SQLite incompleta.")
    return {"verified": True, "bytes": path.stat().st_size}



def _smart_cutover(root, con):
    row = con.execute("SELECT value FROM sync_state WHERE key='neon_last_switch_at'").fetchone()
    if row and row[0]:
        return str(row[0])
    status = _read_json(root, "neon_cutover_status.json")
    if status.get("verified") is True and status.get("target") == "emergency":
        return str(status.get("updated_at") or "")
    return ""


def _smart_preview(root, db_path):
    src = dst = None
    try:
        source_url, official_url, _ = _load_direction_credentials(root, "official")
        src, dst = _pg_connect(source_url), _pg_connect(official_url)
        for pg in (src, dst):
            pg.cursor().execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            pg.cursor().execute("SET LOCAL statement_timeout='60000ms'")
        with contextlib.closing(sqlite3.connect(Path(db_path).resolve().as_uri()+"?mode=ro", uri=True)) as con:
            report, _, _ = smart_plan(src, dst, root, con, _smart_cutover(root, con))
            return report
    finally:
        for pg in (src, dst):
            if pg is not None:
                with contextlib.suppress(Exception):
                    pg.rollback(); pg.close()


def _complete_smart_copy(root, db_path, request):
    """Offline stage: never activate a different server with unresolved data."""
    lock = src = dst = None
    old = {k: os.environ.get(k) for k in ("HISTORIA_RETURN_MAINTENANCE_CONFIRMED",
                                          "HISTORIA_RETURN_BACKUPS_VERIFIED")}
    try:
        if _current(root, db_path)["target"] != "emergency":
            raise RuntimeError("Source changed")
        if not _make_backup(root, db_path, name="neon_smart_before_copy_"+str(time.time_ns())+".sqlite")["verified"]:
            raise RuntimeError("Backup not verified")
        for k in old:
            os.environ[k] = "1"
        lock = _stop_if_unsafe(root, require_backups=True, smart_copy_only=True)
        source_url, official_url, _ = _load_direction_credentials(root, "official")
        src, dst = _pg_connect(source_url), _pg_connect(official_url)
        src.cursor().execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        src.cursor().execute("SET LOCAL statement_timeout='60000ms'")
        report, private, operations = smart_plan(src, dst, root, lock, _smart_cutover(root, lock))
        if report["plan_sha256"] != request["plan_sha256"]:
            raise RuntimeError("Plan changed; preview again")
        copied = smart_copy(src, dst, report, private, operations)
        # Independent fresh scan. Do not activate if local synchronization or
        # unsupported differences remain, or if destination-only rows still
        # need reconciliation with local SQLite.
        src.rollback()
        src.cursor().execute("SET TRANSACTION READ ONLY")
        after, _ = build_plan(src, dst)
        health = _local_health(db_path)
        ready = health["pending"] == 0 and health["conflicts"] == 0
        try:
            _verify_complete(after)
        except RuntimeError:
            ready = False
        if ready:
            result = switch(root, lock, source_url, official_url,
                            after["plan_sha256"], dst, target="official")
            state = "official"
            message = "Neon Oficial activado tras verificar la fusión."
        else:
            state = "smart_copied"
            result = {"state": state}
            message = ("Fusión parcial verificada: "+str(copied["insert"])+" nuevos y "
                       +str(copied["update"])+" actualizados. Oficial conserva sus registros. "
                       "Emergencia sigue activa; el cambio de servidor aún requiere verificar la copia local y los datos exclusivos del Oficial. No se cerraron conflictos históricos.")
        _save_json(root, STATUS_NAME, {"state": state, "message": message,
                                     "inserted": copied["insert"], "updated": copied["update"]})
        return result
    except Exception:
        _save_json(root, STATUS_NAME, {"state": "blocked",
            "message": "Fusión no completada. El servidor activo no cambió. Vuelve a comprobar el plan."})
        return {"state": "blocked"}
    finally:
        _file(root, REQUEST_NAME).unlink(missing_ok=True)
        if lock is not None:
            with contextlib.suppress(Exception):
                lock.rollback(); lock.close()
        for pg in (src, dst):
            if pg is not None:
                with contextlib.suppress(Exception):
                    pg.rollback(); pg.close()
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def complete_scheduled_return(root, db_path):
    """Called before cloud sync starts, never while History is serving patients."""
    root, db_path = Path(root), Path(db_path)
    request = _read_json(root, REQUEST_NAME)
    if not request:
        return {"state": "not_scheduled"}
    if request.get("mode") == "smart_merge":
        if request.get("target") != "official" or not request.get("plan_sha256"):
            return {"state": "invalid_request"}
        if not _file(root, "neon_return_before_switch.sqlite").is_file():
            return {"state": "backup_missing"}
        return _complete_smart_copy(root, db_path, request)
    target = request.get("target")
    if target not in ("official", "emergency") or not request.get("plan_sha256"):
        return {"state": "invalid_request"}
    auto_sync = request.get("mode") == "auto_sync"
    if target == "emergency" and not auto_sync:
        return {"state": "invalid_request"}

    # Never run automatically in isolated launcher trial copies.
    if (root / "data" / "neon_return_before_switch.sqlite").is_file() is False:
        return {"state": "backup_missing"}

    lock = source = official = None
    old_env = {k: os.environ.get(k) for k in (
        "HISTORIA_RETURN_MAINTENANCE_CONFIRMED",
        "HISTORIA_RETURN_BACKUPS_VERIFIED",
    )}
    try:
        config = _current(root, db_path)
        if config["target"] == target:
            _file(root, REQUEST_NAME).unlink(missing_ok=True)
            _save_json(root, STATUS_NAME, {"state": target, "message": "El servidor solicitado ya está activo."})
            return {"state": target}
        expected_source = "emergency" if target == "official" else "official"
        if config["target"] != expected_source:
            raise RuntimeError("La configuración de nube cambió.")
        if request.get("source_target") not in (None, expected_source):
            raise RuntimeError("El origen autorizado no coincide.")
        # Re-snapshot after the final appointment, including edits made after
        # the button click. Never use the earlier snapshot as the only backup.
        if auto_sync:
            if not _make_backup(root, db_path,
                                name="neon_return_before_copy.sqlite")["verified"]:
                raise RuntimeError("La copia final local no pudo verificarse")
        os.environ["HISTORIA_RETURN_MAINTENANCE_CONFIRMED"] = "1"
        os.environ["HISTORIA_RETURN_BACKUPS_VERIFIED"] = "1"
        lock = _stop_if_unsafe(root, require_backups=True)
        source_url, dest_url, _ = _load_direction_credentials(root, target)
        source = _pg_connect(source_url)
        official = _pg_connect(dest_url)
        # Source stays read-only. Official must remain writable for the
        # differential copy; the current legacy parity-only path writes none.
        source.cursor().execute("SET TRANSACTION READ ONLY")
        source.cursor().execute("SET LOCAL statement_timeout='60000ms'")
        report, private = build_plan(source, official)
        transferred = {}
        if auto_sync:
            check_automatic_return(report, private)
            # A verified last switch proves when the destination became standby.
            # An older emergency cutover checkpoint is accepted only for the
            # initial return to Official. Missing provenance blocks updates.
            last_switch = lock.execute(
                "SELECT value FROM sync_state WHERE key='neon_last_switch_at'"
            ).fetchone()
            cutover = str(last_switch[0]) if last_switch else ""
            if not cutover and target == "official":
                cutover = str(
                    _read_json(root, "neon_cutover_status.json").get("updated_at") or ""
                )
            if not cutover and target == "emergency":
                # Version 1.4.90 did not record neon_last_switch_at.
                # Its successful Official return did record an authenticated
                # local status timestamp BEFORE the operator's next click.
                cutover = str(request.get("legacy_verified_switch_at") or "")
            transferred = transfer(
                source, official, report, private, report["plan_sha256"],
                allow_updates=True, cutover_at=cutover,
            )
            # Never switch unless a fresh, independent parity scan passes.
            report, _ = build_plan(source, official)
            _verify_complete(report)
        else:
            if report["plan_sha256"] != request["plan_sha256"]:
                raise RuntimeError("Los datos cambiaron: se requiere nueva comparación.")
            _verify_complete(report)
        result = switch(root, lock, source_url, dest_url,
                        report["plan_sha256"], official, target=target)
        lock.close(); lock = None
        _file(root, REQUEST_NAME).unlink(missing_ok=True)
        _save_json(root, STATUS_NAME, {
            "state": target,
            "message": ("Neon Oficial" if target == "official" else "Neon Respaldo")
                       + " activado tras sincronizar y verificar las diferencias.",
            "inserted": sum(item["inserted"] for item in transferred.values()),
            "updated": sum(item["updated"] for item in transferred.values()),
            "at": datetime.now(timezone.utc).isoformat(),
        })
        return result
    except Exception:
        # A transfer may have committed verified batches to Official; source
        # remains intact and the next plan skips rows already synchronized.
        _save_json(root, STATUS_NAME, {
            "state": "blocked",
            "message": "No se realizó el cambio. El servidor anterior sigue activo. Hay diferencias que requieren revisión.",
        })
        _file(root, REQUEST_NAME).unlink(missing_ok=True)
        return {"state": "blocked"}
    finally:
        if lock is not None:
            with contextlib.suppress(Exception):
                lock.rollback(); lock.close()
        for pg in (source, official):
            if pg is not None:
                with contextlib.suppress(Exception):
                    pg.rollback(); pg.close()
        for key, previous in old_env.items():
            if previous is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = previous


def install(app, root, db_path, base):
    root, db_path = Path(root), Path(db_path)

    @app.get("/configuracion/neon", response_class=HTMLResponse)
    def neon_page(request: Request):
        _local(request)
        current = _current(root, db_path)
        emergency_active = current["target"] == "emergency"
        official_active = current["target"] == "official"
        em_style = "border:2px solid #278b78;" if emergency_active else ""
        off_style = "border:2px solid #278b78;" if official_active else ""
        pending_label = (str(current["pending"]) if current["pending"] >= 0 else "Por verificar")
        conflict_label = (str(current["conflicts"]) if current["conflicts"] >= 0 else "Por verificar")
        last_message = str(current["last_result"].get("message") or "")
        requested_target = "official" if emergency_active else "emergency"
        destination_label = "Neon Oficial" if emergency_active else "Neon Respaldo"
        available = (
            (emergency_active and current["official_saved"])
            or (official_active and current["emergency_saved"])
        )
        button_disabled = not available or current["queued_return"]
        # All strings are HTML escaped. Never send credentials or patient data.
        from html import escape as esc
        content = f"""
<section class="page-head"><span class="eyebrow">CONFIGURACIÓN DE NUBE</span>
<h1>Servidores Neon</h1>
<p>Elige tu servidor con seguridad. Sin enlaces, claves ni ajustes técnicos.</p></section>
<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:14px">
<section class="panel" style="padding:22px;{em_style}">
<div style="display:flex;justify-content:space-between;gap:12px;align-items:center">
<strong>Neon de emergencia</strong><span style="font-size:12px;font-weight:700">{'● ACTIVO' if emergency_active else 'EN RESERVA'}</span></div>
<p style="margin:10px 0 0;color:var(--muted, #667085)">Respaldo clínico utilizado desde noviembre.</p>
</section>
<section class="panel" style="padding:22px;{off_style}">
<div style="display:flex;justify-content:space-between;gap:12px;align-items:center">
<strong>Neon Oficial</strong><span style="font-size:12px;font-weight:700">{'● ACTIVO' if official_active else 'EN RESERVA'}</span></div>
<p style="margin:10px 0 0;color:var(--muted, #667085)">Servidor principal para el regreso en diciembre.</p>
</section>
</div>
<section class="panel" style="padding:22px;margin-top:16px">
<h2>Migración incremental desde la activación de Emergencia</h2>
<p>En esta PC: <b>{esc(pending_label)} pendientes</b> · <b id="neon-conflict-count">{esc(conflict_label)} conflictos por revisar</b>.</p>
<p>Sin enlaces ni contraseñas: el programa compara ambos servidores y, al reiniciarse después de atender, sincroniza solo los cambios seguros y activa {destination_label}.</p>
<div style="display:flex;gap:10px;flex-wrap:wrap;margin:15px 0">
<button type="button" id="neon-return-review">Revisar conflictos locales</button>
<button type="button" id="neon-return-check">Comprobar ambos Neon</button>
{'<button type="button" id="neon-smart-preview">Analizar cambios desde Emergencia</button><button class="doc-primary" type="button" id="neon-smart-apply" disabled>Copiar cambios seguros del período</button>' if emergency_active else ''}
<button style="display:{'none' if emergency_active else 'inline-block'}" class="doc-primary" type="button" id="neon-return-oneclick" {'disabled' if button_disabled or emergency_active else ''}>Sincronizar y cambiar a {destination_label}</button>
</div>
<p id="neon-return-state" role="status" aria-live="polite">{esc(last_message) if last_message else ('Ya está usando Neon Oficial.' if official_active else 'Sin comprobación reciente.')}</p>
<div id="neon-return-results" style="display:none;margin-top:12px;padding:14px;border-radius:10px;background:var(--surface, #f5f7f9)"></div>
<p style="font-size:13px;color:var(--muted, #667085)">No interrumpe consultas. Cierra y reinicia Historia después de atender. Si hay datos pendientes, vínculos de Recepción distintos, eliminaciones o conflictos con firmas, permanecerá activo el servidor anterior. Si falta una conexión privada guardada, se desactiva el botón.</p>
</section>
<script>
(function(){{
const button=document.getElementById('neon-return-oneclick');
const msg=document.getElementById('neon-return-state');
const summary=document.getElementById('neon-return-results');
function show(s){{msg.textContent=s;}}
function setConflictCount(n){{
  const el=document.getElementById('neon-conflict-count');
  if(el && Number.isInteger(n))el.textContent=n+' conflictos por revisar';
}}
function showBreakdown(d){{
  const names={{patients:'Pacientes',encounters:'Consultas',prescriptions:'Recetas',
    certificates:'Certificados e informes',patient_links:'Vínculos',waiting_queue:'Cola',
    encounter_addenda:'Adendas',macros:'Macros',clinic_settings:'Configuración',
    audit_log:'Auditoría',encounter_revisions:'Revisiones clínicas',other:'Otros'}};
  const reasons={{remote_changed_before_local_push:'Cambio remoto antes del envío',
    pull_skipped_local_dirty:'Descarga omitida por cambio local',
    remote_tombstone_preserved:'Eliminación protegida',other:'Otro motivo'}};
  summary.style.display='block';
  summary.style.whiteSpace='pre-wrap';
  const local=d.local_breakdown;
  const lines=['CONFLICTOS LOCALES: '+local.unique_records+' registros distintos'];
  for(const g of local.groups)lines.push((names[g.table]||'Otros')+' · '+(reasons[g.reason]||'Otro motivo')+
    ': '+g.events+' eventos / '+g.records+' registros');
  lines.push('', 'DIFERENCIAS ENTRE NEON (nuevos / modificados / exclusivos destino / eliminación)');
  for(const g of d.cloud_breakdown)lines.push((names[g.table]||'Otros')+': '+
    g.missing+' / '+g.changed+' / '+g.official_only+' / '+g.deletion_conflicts);
  summary.textContent=lines.join('\\n');
}}
const smartPreview=document.getElementById('neon-smart-preview');
const smartApply=document.getElementById('neon-smart-apply');
let smartToken='';
if(smartPreview)smartPreview.addEventListener('click',async()=>{{
  smartPreview.disabled=true;smartApply.disabled=true;smartToken='';
  show('Verificando respaldo histórico y cambios entre servidores…');
  try{{
    const r=await fetch('/api/neon/smart/preview',{{method:'POST',headers:{{'X-Historia-Neon-Control':'1'}},cache:'no-store'}});
    const d=await r.json();if(!r.ok||!d.ok)throw new Error(d.message);
    const p=d.report;smartToken=p.plan_sha256;
    summary.style.display='block';summary.style.whiteSpace='pre-wrap';
    summary.textContent='Nuevos seguros: '+p.insert+' · Modificados seguros: '+p.update+
      ' · Conservar del Oficial: '+p.preserve+' · Por conciliar: '+p.review+
      ' · Diferencias antiguas omitidas: '+p.historical+
      ' · Eventos históricos conservados: '+p.historical_conflict_events+
      ' · Conflictos locales recientes o sin fecha: '+p.local_conflicts+
      ' · Respaldo histórico verificado: '+(p.baseline_verified?'Sí':'No');
    show('Plan incremental listo desde '+p.cutover+'. Los conflictos históricos no se reparan.');
    smartApply.disabled=false;
  }}catch(e){{show(e.message||'No se pudo analizar');}}finally{{smartPreview.disabled=false;}}
}});
if(smartApply)smartApply.addEventListener('click',async()=>{{
  if(!smartToken||!confirm('¿Preparar la fusión de cambios seguros al terminar la atención? Emergencia seguirá activa si quedan diferencias.'))return;
  smartApply.disabled=true;
  try{{
    const r=await fetch('/api/neon/smart/prepare',{{method:'POST',
      headers:{{'X-Historia-Neon-Control':'1','Content-Type':'application/json'}},
      body:JSON.stringify({{confirm:'FUSION_SEGURA',plan_sha256:smartToken}})}});
    const d=await r.json();if(!r.ok||!d.ok)throw new Error(d.message);
    show(d.message);
  }}catch(e){{show(e.message||'No se pudo preparar');smartToken='';}}
}});
const review=document.getElementById('neon-return-review');
const check=document.getElementById('neon-return-check');
if(review)review.addEventListener('click',async()=>{{
  if(!confirm('Revisar conflictos locales. Se guardará una copia y solo se cerrarán registros con ambas versiones idénticas. No se cambia de servidor.'))return;
  review.disabled=true;
  show('Revisando conflictos locales sin enviar datos clínicos…');
  try{{
    const r=await fetch('/api/neon/return/review-local',{{method:'POST',
      headers:{{'Content-Type':'application/json','X-Historia-Neon-Control':'1'}},
      body:JSON.stringify({{confirm:'REVISAR_IDENTICOS'}}),cache:'no-store'}});
    const d=await r.json();
    if(!r.ok||!d.ok)throw new Error(d.message||'Revisión bloqueada');
    show('Conflictos revisados: '+d.total+'. Idénticos cerrados: '+d.identical+
      '. Pendientes de revisión: '+d.remaining+'. No se cambió de servidor.');
    setConflictCount(d.remaining);
  }}catch(e){{show(e.message);}}finally{{review.disabled=false;}}
}});
if(check)check.addEventListener('click',async()=>{{
  check.disabled=true;
  show('Comparando Neon Oficial y Respaldo…');
  try{{
    const r=await fetch('/api/neon/return/check',{{method:'POST',
      headers:{{'X-Historia-Neon-Control':'1'}},cache:'no-store'}});
    const d=await r.json();
    if(!r.ok||!d.ok)throw new Error(d.message||'Comparación bloqueada');
    const x=d.summary;
    show('Comprobación realizada. Nuevos: '+x.missing+' · Modificados: '+x.changed+
      ' · Exclusivos del destino: '+x.official_only+' · Eliminaciones en conflicto: '+x.deletion_conflicts+
      ' · Tablas administrativas por revisar: '+x.manual_review+' · Esquemas incompatibles: '+x.schema_issues+
      ' · Conflictos locales: '+d.conflicts+'. No se cambió de servidor.');
    setConflictCount(d.conflicts);
    showBreakdown(d);
  }}catch(e){{show(e.message);}}finally{{check.disabled=false;}}
}});
if(button)button.addEventListener('click',async()=>{{
  if(!confirm('¿Preparar la sincronización diferencial y el cambio a {destination_label}? Se ejecutará al cerrar y reabrir Historia después de atender. Si detecta conflictos, el servidor anterior permanecerá activo.'))return;
  button.disabled=true;
  show('Comparando servidores y verificando pendientes locales…');
  try{{
    const response=await fetch('/api/neon/return/prepare',{{method:'POST',
      headers:{{'Content-Type':'application/json','X-Historia-Neon-Control':'1'}},
      body:JSON.stringify({{confirm:'SINCRONIZAR_Y_CAMBIAR',target:'{requested_target}'}}),cache:'no-store'}});
    const d=await response.json();
    if(!response.ok||!d.ok)throw new Error(d.message||'No se pudo preparar el cambio');
    const x=d.summary;
    summary.style.display='block';
    summary.textContent='Se revisarán '+x.missing+' registros nuevos y '+x.changed+
      ' modificados. Registros exclusivos del destino: '+x.official_only+
      '. Conflictos por eliminación: '+x.deletion_conflicts+'.';
    show(d.message);
  }}catch(e){{show(e.message||'El Neon Respaldo continúa activo.');button.disabled=false;}}
}});
}})();
</script>"""
        return HTMLResponse(base("Servidores Neon", content, "configuracion"))

    @app.post("/api/neon/return/review-local")
    async def neon_review_local(request: Request):
        _local(request, write=True)
        try:
            body = await request.json()
            if not isinstance(body, dict) or body.get("confirm") != "REVISAR_IDENTICOS":
                raise RuntimeError("Confirmation required")
            if _current(root, db_path)["queued_return"] or _local_health(db_path)["pending"] != 0:
                raise RuntimeError("Pending migration or local changes")
            # A unique verified backup preserves the original evidence.
            backup = _make_backup(root, db_path, name=f"neon_conflicts_before_review_{time.time_ns()}.sqlite")
            if not backup["verified"]:
                raise RuntimeError("Backup not verified")
            with contextlib.closing(sqlite3.connect(str(db_path), timeout=4)) as con:
                con.execute("BEGIN IMMEDIATE")
                result = _review_local_conflicts(con, apply=True)
                con.commit()
            _CACHE.pop(str(root), None)
            return {"ok": True, **result}
        except Exception:
            return JSONResponse({"ok": False,
                "message": "Revisión no completada. Comprueba que no haya cambios pendientes y que exista espacio para el respaldo. No se cambió de servidor."}, status_code=409)


    @app.post("/api/neon/smart/preview")
    def neon_smart_preview(request: Request):
        _local(request, write=True)
        try:
            if _current(root, db_path)["target"] != "emergency":
                raise RuntimeError("Wrong source")
            return {"ok": True, "report": _smart_preview(root, db_path)}
        except Exception:
            return JSONResponse({"ok": False, "message": "No se pudo calcular la fusión. No se modificó ningún servidor."}, status_code=409)

    @app.post("/api/neon/smart/prepare")
    async def neon_smart_prepare(request: Request):
        _local(request, write=True)
        try:
            body = await request.json()
            status = _current(root, db_path)
            if (not isinstance(body, dict) or body.get("confirm") != "FUSION_SEGURA"
                    or status["target"] != "emergency" or status["queued_return"]
                    or status["pending"] != 0):
                raise RuntimeError("Not ready")
            report = _smart_preview(root, db_path)
            if report["plan_sha256"] != body.get("plan_sha256"):
                return JSONResponse({"ok": False, "message": "Cambió algún registro del plan incremental. Analiza otra vez; las diferencias históricas no cuentan."}, status_code=409)
            if report["insert"] + report["update"] == 0:
                return JSONResponse({"ok": False, "message": "No quedan cambios seguros para copiar en este plan. Revisa el resultado del período."}, status_code=409)
            if not _make_backup(root, db_path)["verified"]:
                return JSONResponse({"ok": False, "message": "No se pudo verificar la copia SQLite. No se programó la fusión."}, status_code=409)
            _save_json(root, REQUEST_NAME, {"mode": "smart_merge", "target": "official",
                "source_target": "emergency", "plan_sha256": report["plan_sha256"]})
            message = "Fusión preparada. Termina la atención y reinicia Historia desde el launcher. Solo se copiarán los cambios seguros."
            _save_json(root, STATUS_NAME, {"state": "scheduled", "message": message})
            return {"ok": True, "message": message}
        except Exception:
            return JSONResponse({"ok": False, "message": "No se preparó la fusión incremental. Verifica que Emergencia esté activa, que no haya una copia ya programada y que pendientes sea cero. No se modificó ningún servidor."}, status_code=409)

    @app.post("/api/neon/return/prepare")
    async def neon_prepare(request: Request):
        _local(request, write=True)
        try:
            body = await request.json()
            if not isinstance(body, dict) or body.get("confirm") != "SINCRONIZAR_Y_CAMBIAR":
                raise RuntimeError("Confirmacion explicita requerida.")
            status = _current(root, db_path)
            current_target = status["target"]
            if current_target == "emergency":
                return JSONResponse({"ok": False, "message": "Usa la nueva fusión inteligente."}, status_code=409)
            if current_target not in ("official", "emergency"):
                raise RuntimeError("El servidor actual no esta reconocido.")
            target = "official" if current_target == "emergency" else "emergency"
            if body.get("target") != target:
                raise RuntimeError("La direccion seleccionada cambio.")
            if (target == "official" and not status["official_saved"]
                    or target == "emergency" and not status["emergency_saved"]):
                raise RuntimeError("La conexion privada del destino no esta guardada.")
            if status["queued_return"]:
                raise RuntimeError("Ya existe un cambio pendiente.")
            health = _local_health(db_path)
            if health["pending"] != 0 or health["conflicts"] != 0:
                return JSONResponse({"ok": False,
                    "message": "Cambio bloqueado: " + str(health["pending"]) +
                    " pendientes locales y " + str(health["conflicts"]) +
                    " conflictos abiertos. Usa Revisar conflictos locales. No se cambió de servidor."}, status_code=409)
            report, _, private = _compare(root, include_private=True, target=target)
            check_automatic_return(report, private)
            backup = _make_backup(root, db_path)
            if not backup["verified"]:
                raise RuntimeError("No se verifico el respaldo SQLite.")
            previous_result = status["last_result"]
            legacy_verified_switch = (
                str(previous_result.get("at") or "")
                if (current_target == "official"
                    and previous_result.get("state") == "official"
                    and not _read_json(root, REQUEST_NAME))
                else ""
            )
            _save_json(root, REQUEST_NAME, {
                "target": target,
                "source_target": current_target,
                "mode": "auto_sync",
                "legacy_verified_switch_at": legacy_verified_switch,
                "plan_sha256": report["plan_sha256"],
                "created_at": datetime.now(timezone.utc).isoformat(),
            })
            _save_json(root, STATUS_NAME, {
                "state": "scheduled",
                "message": "Cambio preparado. Cierra Historia al terminar de atender y abre de nuevo desde el launcher. Solo cambiara tras sincronizar y verificar.",
            })
            return {"ok": True, "summary": _summary(report),
                    "message": "Preparado. Al reiniciar, Historia sincronizara las diferencias seguras y cambiara de servidor. Si hay conflictos, permanecera el servidor actual."}
        except Exception:
            return JSONResponse({"ok": False,
                "message": "No se preparo el cambio: hay conexiones ausentes, datos pendientes o diferencias que requieren revision. El servidor actual sigue activo."}, status_code=409)

    @app.post("/api/neon/return/check")
    def neon_check(request: Request):
        _local(request, write=True)
        try:
            status = _current(root, db_path)
            if status["target"] != "emergency":
                return JSONResponse({"ok": False, "message": "Historia ya no utiliza Neon de emergencia."}, status_code=409)
            if not status["official_saved"]:
                return JSONResponse({"ok": False, "message": "Falta la conexión privada del Neon Oficial. No se cambió nada."}, status_code=409)
            report, parity = _compare(root)
            health = _local_health(db_path)
            ready = bool(parity and health["pending"] == 0 and health["conflicts"] == 0)
            _CACHE[str(root)] = {
                "at": time.monotonic(), "sha": report["plan_sha256"],
                "ready": ready,
            }
            return {"ok": True, "ready": ready, "plan_sha256": report["plan_sha256"],
                    "summary": _summary(report), "pending": health["pending"],
                    "conflicts": health["conflicts"],
                    "local_breakdown": _read_local_conflict_breakdown(db_path),
                    "cloud_breakdown": [
                        {"table": table, "missing": values["missing"],
                         "changed": values["changed"], "official_only": values["official_only"],
                         "deletion_conflicts": values["source_deleted_diff"] + values["reactivation_conflicts"]}
                        for table, values in sorted(report["tables"].items())
                    ]}
        except Exception:
            return JSONResponse({"ok": False,
                "message": "No se pudo completar la comparación. El Neon activo no cambió."}, status_code=409)

    @app.post("/api/neon/return/authorize")
    async def neon_authorize(request: Request):
        _local(request, write=True)
        try:
            body = await request.json()
            approved = str(body.get("plan_sha256") or "") if isinstance(body, dict) else ""
            cached = _CACHE.get(str(root), {})
            if (not approved or len(approved) != 64
                    or cached.get("sha") != approved or not cached.get("ready")
                    or time.monotonic() - cached.get("at", 0) > _CACHE_SECONDS):
                raise RuntimeError("Debes comprobar las diferencias nuevamente.")
            if _current(root, db_path)["target"] != "emergency":
                raise RuntimeError("El servidor activo cambió.")
            health = _local_health(db_path)
            if health["pending"] != 0 or health["conflicts"] != 0:
                raise RuntimeError("Existen pendientes o conflictos sin resolver.")
            fresh, parity = _compare(root)
            if not parity or fresh["plan_sha256"] != approved:
                raise RuntimeError("La nube cambió; debes comparar nuevamente.")
            # Preserve SQLite before the switch; original cloud is unchanged.
            backup = _make_backup(root, db_path)
            if not backup["verified"]:
                raise RuntimeError("No se pudo validar el respaldo local.")
            _save_json(root, REQUEST_NAME, {
                "target": "official",
                "plan_sha256": approved,
                "created_at": datetime.now(timezone.utc).isoformat(),
            })
            _save_json(root, STATUS_NAME, {
                "state": "scheduled",
                "message": "Regreso autorizado. Termina la atención, cierra Historia y ábrela desde el launcher. Solo cambiará si todo sigue correcto.",
            })
            _CACHE.pop(str(root), None)
            return {"ok": True,
                    "message": "Preparado. Termina la atención y reinicia Historia desde el launcher. El cambio solo se hará si se verifican todos los datos."}
        except Exception:
            return JSONResponse({"ok": False,
                "message": "No se programó el cambio: hay verificaciones pendientes. Repite la comparación cuando todo esté listo."}, status_code=409)
