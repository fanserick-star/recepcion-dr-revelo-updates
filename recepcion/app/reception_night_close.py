"""Cierre fiscal nocturno: opt-in, una sola oportunidad, sin reintentos ciegos.

Los envíos al SRI son irreversibles. Este módulo NO activa automáticamente la
emisión al instalar la actualización. Hay que armarla desde Facturación.
La PC debe seguir encendida y Recepción ejecutándose a la hora programada.
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import core_runtime as core

app = core.app
ECUADOR = timezone(timedelta(hours=-5))
SETTINGS_PATH = Path(core.DATA_DIR) / "night_closing_4888.json"
LOCK = threading.Lock()
_STARTED = False
MAX_GROUPS = 25
# El cierre del consultorio se permite únicamente de miércoles a sábado.
# Python: lunes=0, miércoles=2, sábado=5.
WORKING_WEEKDAYS = frozenset((2, 3, 4, 5))
CONFIRMATION = "FACTURAR AUTOMATICAMENTE"
# Política del consultorio: el descanso nocturno NUNCA cierra Recepción,
# Historia Clínica, WebView2, Windows ni el servidor LAN. Solo reduce
# consultas a Neon y (si está habilitado) procesa la cola fiscal aprobada.
# Esta regla también forma parte del contrato de regresión en CI.
# El modo ahorro de Neon está desactivado; el cierre fiscal sigue siendo opt-in.
NIGHT_REST_AUTO_CLOSE_PROGRAMS = False


def _now():
    return datetime.now(ECUADOR)


def _load():
    defaults = {"enabled": False, "hour": 19, "last_date": "", "last_result": {}, "history": {}}
    try:
        obj = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
        if isinstance(obj, dict):
            defaults.update({k: obj[k] for k in defaults if k in obj})
    except (OSError, ValueError, TypeError):
        pass
    defaults["hour"] = 19  # horario estable, modificable solo en nueva versión auditada
    return defaults


def _save(obj):
    # Conservar cierres nuevos sin reemplazar el historial previo.
    history = obj.setdefault("history", {})
    if obj.get("last_date") and obj.get("last_result"):
        history[obj["last_date"]] = dict(obj["last_result"])
    SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = SETTINGS_PATH.with_suffix(".tmp")
    try:
        tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, SETTINGS_PATH)
    finally:
        if tmp.exists():
            tmp.unlink()


class ConfigIn(core.BaseModel):
    enabled: bool
    confirmation: str = ""


def _local_summary():
    """Solo SQLite, NUNCA Neon desde la pantalla informativa."""
    today = _now().date()
    with core.LocalSessionLocal() as db:
        grouped = db.execute(
            core.select(core.Visit.patient_id, core.Visit.fecha)
            .join(core.BillingRecord, core.BillingRecord.visit_id == core.Visit.id)
            .where(
                core.Visit.fecha == today,
                core.BillingRecord.estado.in_(["PENDIENTE", "APROBADA"]),
            )
            .group_by(core.Visit.patient_id, core.Visit.fecha)
        ).all()
        return len(grouped)


@app.get("/api/night-close/status")
def night_close_status(user=core.Depends(core.current_user)):
    cfg = _load()
    return {
        "enabled": bool(cfg["enabled"]),
        "hour": 19,
        "time_zone": "America/Guayaquil",
        "local_groups_to_review": _local_summary(),
        "pending_local_sync": int(core.queue_count()),
        "last_date": str(cfg.get("last_date") or ""),
        "last_result": cfg.get("last_result") or {},
        "history_dates": sorted((cfg.get("history") or {}).keys(), reverse=True),
        "requires_pc_on": True,
        "emits_only_current_day": True,
        "working_days": ["miércoles", "jueves", "viernes", "sábado"],
        "auto_close_programs": NIGHT_REST_AUTO_CLOSE_PROGRAMS,
        "programs_remain_open": True,
    }


@app.post("/api/night-close/config")
def night_close_config(data: ConfigIn, user=core.Depends(core.current_user)):
    if str(user.role or "").lower() != "admin":
        raise core.HTTPException(403, "Solo el administrador puede activar facturación automática")
    if data.enabled and str(data.confirmation or "").strip().upper() != CONFIRMATION:
        raise core.HTTPException(
            409, "Debes confirmar expresamente la emisión automática real a AZUR/SRI"
        )
    with LOCK:
        cfg = _load()
        cfg["enabled"] = bool(data.enabled)
        _save(cfg)
    return {
        "ok": True, "enabled": bool(data.enabled), "hour": 19,
        "auto_close_programs": NIGHT_REST_AUTO_CLOSE_PROGRAMS,
        "programs_remain_open": True,
    }


def _candidate_groups(db, today):
    grouped = db.execute(
        core.select(core.Visit.patient_id, core.Visit.fecha, core.func.min(core.Visit.id))
        .join(core.BillingRecord, core.BillingRecord.visit_id == core.Visit.id)
        .where(
            core.Visit.fecha == today,
            core.Visit.estado == "ACTIVA",
            core.BillingRecord.estado.in_(["PENDIENTE", "APROBADA"]),
        )
        .group_by(core.Visit.patient_id, core.Visit.fecha)
        .order_by(core.func.min(core.Visit.id).asc())
        .limit(MAX_GROUPS + 1)
    ).all()
    if len(grouped) > MAX_GROUPS:
        raise RuntimeError("Más facturas que el máximo automático; requiere revisión manual")
    return grouped


def _prepare(db, patient_id, date_value):
    p = db.get(core.Patient, int(patient_id))
    if p is None:
        return None, "Paciente no encontrado"
    rows = core.billing_group_records(db, int(patient_id), date_value)
    if not rows:
        return None, "Sin líneas pendientes"
    if any(
        str(b.estado or "").upper() not in {"PENDIENTE", "APROBADA"}
        or str(v.estado or "").upper() != "ACTIVA"
        or float(v.valor or 0) <= 0
        or v.cancelled_at is not None
        for b, v in rows
    ):
        return None, "Grupo mixto, gratuito, cancelado o incompleto"

    # Un envío anterior (incluso de otras líneas del mismo día) necesita
    # verificación humana; no arriesgar una segunda factura por confusión.
    any_sent = db.scalar(
        core.select(core.AzurEmission.id)
        .where(
            core.AzurEmission.patient_id == int(patient_id),
            core.AzurEmission.fecha == date_value,
        ).limit(1)
    )
    if any_sent:
        return None, "Existe intento previo de AZUR; no duplicar"

    data = core._apply_billing_preference(
        core.BillingGroupIn(patient_id=int(patient_id), fecha=date_value), db
    )
    try:
        core.validate_billing_recipient(data, p)
        payload = core._azur_payload_for_group(data, p, rows)
    except core.HTTPException as exc:
        return None, str(exc.detail)[:130]
    return (p, rows, payload), ""


def _run_one(db, pid, fecha):
    prepared, reason = _prepare(db, pid, fecha)
    if prepared is None:
        return {"patient_id": int(pid), "status": "skipped", "reason": reason}, False
    p, rows, payload = prepared
    group_key = core._azur_group_key_for_rows(int(pid), fecha, rows)
    digest = hashlib.sha256(json.dumps(
        payload, sort_keys=True, ensure_ascii=False
    ).encode("utf-8")).hexdigest()

    # Reservar EN NEON ANTES del POST irrepetible a AZUR.
    record = core.AzurEmission(
        group_key=group_key, patient_id=int(pid), fecha=fecha,
        estado="AUTO_RESERVADA", request_hash=digest,
        response_json=core._azur_pack_response({"auto": True}, rows),
    )
    db.add(record)
    try:
        core.audit(db, "robot_cierre_nocturno", "factura_auto_reservada",
                   f"Grupo {group_key}; {len(rows)} líneas")
        db.commit()
        core.mirror_azur_emission_to_local(record)
    except Exception as exc:
        db.rollback()
        return {"patient_id": int(pid), "status": "blocked",
                "reason": "No se pudo reservar emisión sin duplicados"}, True

    # Una sola llamada; si el resultado es ambiguo jamás volver a enviar.
    try:
        response_raw = core.azur_emit_invoice(
            core.AZUR_BASE_URL, core.AZUR_API_KEY, payload, timeout=25
        )
        response = response_raw.get("data") if isinstance(response_raw, dict) else {}
        response = response if isinstance(response, dict) else {}
        key = str(response.get("claveacceso") or response.get("clave_acceso") or "").strip()
        if response.get("creado") is not True or not key:
            raise RuntimeError("Respuesta de AZUR sin clave confirmada")
        number = core._azur_invoice_number_from_access_key(key) or str(
            response.get("numero_factura") or response.get("numero") or ""
        ).strip()
        record.estado = "EN_PROCESO"
        record.clave_acceso = key
        record.numero_factura = number or None
        record.response_json = core._azur_pack_response(response, rows)
        record.updated_at = datetime.utcnow()
        core.audit(db, "robot_cierre_nocturno", "factura_auto_enviada",
                   f"Grupo {group_key}; autorización SRI pendiente")
        db.commit()
        core.mirror_azur_emission_to_local(record)
        # No marcar BillingRecord EMITIDA antes de AUTORIZADA del SRI.
        return {"patient_id": int(pid), "status": "sent",
                "reason": "Recibida por AZUR; falta autorización SRI"}, False
    except Exception:
        db.rollback()
        try:
            with core.CloudSessionLocal() as recovery:
                current = recovery.scalar(core.select(core.AzurEmission).where(
                    core.AzurEmission.group_key == group_key))
                if current and not current.clave_acceso:
                    current.estado = "AUTO_INCIERTA"
                    recovery.commit()
                    core.mirror_azur_emission_to_local(current)
        except Exception:
            pass  # La reserva ya confirmada sigue bloqueando futuros intentos.
        return {"patient_id": int(pid), "status": "uncertain",
                "reason": "AZUR no confirmó resultado; comprobar manualmente, NO reenviar"}, True


def _execute(today):
    summary = {"date": today.isoformat(), "sent": 0, "skipped": 0,
               "uncertain": 0, "details": [], "status": "complete"}
    if today.weekday() not in WORKING_WEEKDAYS:
        return {**summary, "status": "closed", "reason": "Fuera de los días laborables (miércoles a sábado)"}
    if core.queue_count() > 0:
        return {**summary, "status": "deferred", "reason": "Hay cambios pendientes de sincronizar"}
    if _local_summary() == 0:
        # Ninguna factura pendiente en la copia local: no despertar Neon de
        # noche ni abrir una conexión fiscal inútil.
        return {**summary, "status": "complete", "reason": "No hay facturas del día"}
    if not core.cloud_configured() or not core.AZUR_LIVE_EMISSION:
        return {**summary, "status": "deferred", "reason": "Neon o emisión AZUR desactivados"}
    if not core.AZUR_BASE_URL or not core.AZUR_API_KEY:
        return {**summary, "status": "deferred", "reason": "Credenciales AZUR no configuradas"}
    if not core.CloudSessionLocal or not core.check_cloud(force=True):
        return {**summary, "status": "deferred", "reason": "Sin conexión Neon"}
    try:
        with core.CloudSessionLocal() as db:
            if not core._azur_mass_unlocked(db):
                return {**summary, "status": "deferred",
                        "reason": "Falta primera factura SRI autorizada de comprobación"}
            for pid, fecha, _ in _candidate_groups(db, today):
                # Se puede desactivar durante el lote; nunca emitir el siguiente
                # comprobante si el personal reanudó su trabajo.
                with core._state_lock:
                    idle_still = bool(core._state.get("client_idle"))
                if not _load()["enabled"] or not idle_still or core.queue_count() > 0:
                    summary["status"] = "deferred"
                    summary["reason"] = "Cierre interrumpido: actividad, cambios pendientes o modo desactivado"
                    break
                result, stop = _run_one(db, pid, fecha)
                summary["details"].append(result)
                if result["status"] == "sent":
                    summary["sent"] += 1
                elif result["status"] in {"uncertain", "blocked"}:
                    summary["uncertain"] += 1
                else:
                    summary["skipped"] += 1
                if stop:
                    summary["status"] = "needs_review"
                    break
    except Exception:
        summary["status"] = "needs_review"
        summary["reason"] = "Error de facturación automática; revisar sin reenviar"
    return summary


def _financial_summary(records, automatic_keys, known_visits):
    """Aggregate a single Ecuador issuance day; never disclose patient identities.

    Only records with SRI authorization enter authorized_value. Monetary values
    originate from the immutable-by-reference invoice visit IDs, not unmatched
    same-day encounters. An incomplete association is reported, never guessed.
    """
    from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

    def bucket():
        return {"count": 0, "authorized": 0, "in_process": 0,
                "needs_review": 0, "authorized_value_cents": 0,
                "in_process_value_cents": 0, "unknown_amount": 0}
    result = {"manual": bucket(), "automatic": bucket()}
    used_keys, used_visit_ids = set(), set()
    for record in records:
        key = str(record.get("group_key") or "")
        if not key or key in used_keys:
            raise ValueError("Registros fiscales duplicados o sin identificación")
        used_keys.add(key)
        dest = result["automatic" if key in automatic_keys else "manual"]
        dest["count"] += 1
        state = str(record.get("estado") or "").upper()
        if state == "AUTORIZADA" and bool(record.get("clave_acceso")):
            category = "authorized"
        elif state in {"EN_PROCESO", "CONSULTADA", "AUTO_RESERVADA"}:
            category = "in_process"
        else:
            category = "needs_review"
        dest[category] += 1
        raw_ids = record.get("visit_ids")
        if not isinstance(raw_ids, list) or not raw_ids:
            dest["unknown_amount"] += 1
            continue
        try:
            ids = [int(i) for i in raw_ids if str(i).isdigit()]
            if len(ids) != len(raw_ids) or len(ids) != len(set(ids)):
                raise ValueError("Identificadores de atenciones ambiguos")
            if any(i in used_visit_ids for i in ids):
                raise ValueError("Una atención figura en más de una factura")
            cents = 0
            for visit_id in ids:
                visit = known_visits.get(visit_id)
                if not visit or int(visit[0]) != int(record["patient_id"]) or str(visit[1]) != str(record["fecha"]):
                    raise ValueError("La atención no corresponde a la factura")
                price = Decimal(str(visit[2]))
                if not price.is_finite() or price < 0:
                    raise ValueError("Importe no verificable")
                cents += int((price * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
        except (ValueError, TypeError, InvalidOperation, KeyError):
            dest["unknown_amount"] += 1
            continue
        used_visit_ids.update(ids)
        if category == "authorized":
            dest["authorized_value_cents"] += cents
        elif category == "in_process":
            dest["in_process_value_cents"] += cents
    return {
        "manual": result["manual"],
        "automatic": result["automatic"],
        "total": {field: result["manual"][field] + result["automatic"][field]
                  for field in result["manual"]},
        "amount_currency": "USD",
        "amount_basis": "Valores de atenciones vinculadas, no XML tributario",
    }


@app.get("/api/night-close/financial-report")
def night_close_financial_report(report_date: str = "", user=core.Depends(core.current_user)):
    """Private, on-demand historical snapshot of SRI statuses recorded in Neon.

    Does not issue, retry, query AZUR, or mutate fiscal records.
    Historical run metadata is only available for locally archived runs.
    """
    cfg = _load()
    closing_date = str(report_date or cfg.get("last_date") or "")
    selected_run = (cfg.get("history") or {}).get(closing_date) or (cfg.get("last_result") if closing_date == cfg.get("last_date") else {}) or {}
    if not closing_date or selected_run.get("status") == "started":
        return {"ok": True, "available": False}
    try:
        local_day = datetime.strptime(closing_date, "%Y-%m-%d").date()
    except ValueError:
        raise core.HTTPException(409, "La fecha del cierre nocturno no es válida")
    # Las fechas anteriores se reconstruyen con los estados registrados actualmente.
    today = _now().date()
    if local_day > today:
        return {"ok": True, "available": False}
    local_start = datetime.combine(local_day, datetime.min.time(), tzinfo=ECUADOR)
    utc_start = local_start.astimezone(timezone.utc).replace(tzinfo=None)
    utc_end = (local_start + timedelta(days=1)).astimezone(timezone.utc).replace(tzinfo=None)
    if not core.cloud_configured() or core.CloudSessionLocal is None:
        raise core.HTTPException(503, "Sin conexión configurada a Neon Recepción; no se pueden validar las cifras fiscales")
    try:
        from sqlalchemy import text as sql_text
        with core.CloudSessionLocal() as db:
            db.execute(sql_text("SET TRANSACTION READ ONLY"))
            rows = db.scalars(
                core.select(core.AzurEmission)
                .where(core.AzurEmission.created_at >= utc_start,
                       core.AzurEmission.created_at < utc_end)
                .order_by(core.AzurEmission.id.asc()).limit(301)
            ).all()
            if len(rows) > 300:
                raise RuntimeError("Volumen fiscal inusual; informe requiere revisión")
            audits = db.scalars(
                core.select(core.Audit).where(
                    core.Audit.ts >= utc_start,
                    core.Audit.ts < utc_end,
                    core.Audit.username == "robot_cierre_nocturno",
                    core.Audit.action.in_(["factura_auto_reservada", "factura_auto_enviada"]),
                )
            ).all()
            import re
            automatic_keys = set()
            for audit in audits:
                match = re.search(r"Grupo (\d+:\d{4}-\d{2}-\d{2}:\d+);", str(audit.detail or ""))
                if match:
                    automatic_keys.add(match.group(1))
            records, all_ids = [], set()
            for row in rows:
                try:
                    payload = json.loads(row.response_json or "{}")
                    ids = payload.get("_billing_visit_ids") if isinstance(payload, dict) else None
                except (ValueError, TypeError):
                    ids = None
                if not ids and row.numero_factura:
                    # Recuperar únicamente vínculos exactos ya registrados con el mismo número.
                    exact = db.execute(core.select(core.Visit.id).join(core.BillingRecord, core.BillingRecord.visit_id == core.Visit.id).where(core.Visit.patient_id == row.patient_id, core.Visit.fecha == row.fecha, core.BillingRecord.numero_factura == row.numero_factura)).all()
                    ids = sorted({int(v[0]) for v in exact}) or None
                if isinstance(ids, list):
                    all_ids.update(int(v) for v in ids if str(v).isdigit())
                records.append({
                    "group_key": row.group_key, "patient_id": row.patient_id,
                    "fecha": str(row.fecha), "estado": row.estado,
                    "clave_acceso": bool(row.clave_acceso), "visit_ids": ids,
                })
            known_visits = {}
            if all_ids:
                visits = db.execute(
                    core.select(core.Visit.id, core.Visit.patient_id,
                                core.Visit.fecha, core.Visit.valor)
                    .where(core.Visit.id.in_(all_ids))
                ).all()
                known_visits = {int(vid): (pid, str(fecha), value)
                                for vid, pid, fecha, value in visits}
            summary = _financial_summary(records, automatic_keys, known_visits)
            # The night robot counted real sends; an incomplete audit cannot
            # silently mislabel its invoices as manual.
            reported_sent = int(selected_run.get("sent") or 0)
            if reported_sent and summary["automatic"]["count"] < reported_sent:
                raise RuntimeError("No se pudo identificar la procedencia de todas las facturas automáticas")
            db.rollback()
        return {
            "ok": True, "available": True, "date": closing_date,
            "local_cutoff": "19:00", "time_zone": "America/Guayaquil",
            "generated_at": _now().isoformat(timespec="minutes"),
            "run_status": str(selected_run.get("status") or "reconstructed"),
            "run_skipped": selected_run.get("skipped"), "run_uncertain": selected_run.get("uncertain"),
            "run_reason": selected_run.get("reason", ""),
            "run_omissions": [str(x.get("reason") or "") for x in selected_run.get("details", []) if x.get("status") != "sent"],
            "run_sent": reported_sent, "financial": summary,
            "next_day_visible": True,
            "scope": "Comprobantes emitidos desde Recepción en AZUR, por hora local de creación. No incluye facturas creadas externamente.",
        }
    except core.HTTPException:
        raise
    except Exception as exc:
        raise core.HTTPException(
            503, "No se pudo verificar el informe contra Neon Recepción. "
                 "No se mostrarán importes sin conciliar; reintenta."
        ) from exc


def _tick():
    today_local = _now()
    if today_local.weekday() not in WORKING_WEEKDAYS:
        return
    if today_local.hour < 19 or today_local.hour > 23:
        return
    with LOCK:
        cfg = _load()
        if not cfg["enabled"]:
            return
        # Reanudar solo aplazamientos seguros del mismo día; nunca resultados inciertos.
        if cfg.get("last_date") == today_local.date().isoformat():
            last = cfg.get("last_result") or {}
            if last.get("status") != "deferred" or last.get("sent", 0) or last.get("uncertain", 0):
                return
            if time.time() - float(last.get("finished_epoch") or 0) < 900:
                return
        # No emitir mientras Recepción se usa activamente. Evitar procesar
        # formularios o cobrar pacientes a mitad de jornada.
        with core._state_lock:
            app_is_idle = bool(core._state.get("client_idle"))
            idle_secs = time.time() - float(core._state.get("idle_since") or time.time())
        if not app_is_idle or idle_secs < 15 * 60:
            return
        if int(core.queue_count()) > 0:
            return
        # Guardar la ejecución como consumida ANTES del primer POST;
        # tras un corte jamás habrá un segundo lote accidental.
        cfg["last_date"] = today_local.date().isoformat()
        cfg["last_result"] = {"date": cfg["last_date"], "status": "started"}
        _save(cfg)
    try:
        result = _execute(today_local.date())
    finally:
        # La facturación nocturna NO debe dejar conexiones SQL en el pool:
        # de lo contrario Neon permanecería despierto después del cierre.
        with core._state_lock:
            still_idle = bool(core._state.get("client_idle"))
        if still_idle and getattr(core, "NEON_ECO_MODE", True) and core.cloud_engine is not None:
            try:
                core.cloud_engine.dispose()
            except Exception:
                pass
    with LOCK:
        cfg = _load()
        result["finished_epoch"] = time.time()
        cfg["last_result"] = result
        _save(cfg)


@app.get("/api/night-close/diagnostics")
def night_close_diagnostics(user=core.Depends(core.current_user)):
    if not core.cloud_configured() or core.CloudSessionLocal is None:
        raise core.HTTPException(503, "Neon no disponible")
    with core.CloudSessionLocal() as db:
        from sqlalchemy import text as sql_text
        db.execute(sql_text("SET TRANSACTION READ ONLY"))
        result = db.execute(sql_text("""
            SELECT count(*) FILTER (WHERE v.estado='ACTIVA' AND v.cancelled_at IS NULL) AS active,
                   count(*) FILTER (WHERE v.estado='CANCELADA' OR v.cancelled_at IS NOT NULL) AS cancelled
            FROM public.billing_records b JOIN public.visits v ON v.id=b.visit_id
            WHERE b.estado IN ('PENDIENTE','APROBADA')
        """)).mappings().one()
        fiscal = db.execute(sql_text("""
            SELECT count(*) FILTER (WHERE estado IN ('EN_PROCESO','CONSULTADA')) AS processing,
                   count(*) FILTER (WHERE estado='AUTORIZADA') AS authorized,
                   count(*) FILTER (WHERE estado IN ('AUTO_INCIERTA','AUTO_RESERVADA','RECHAZADA','DEVUELTA')) AS review
            FROM public.azur_emissions
        """)).mappings().one()
        return {"ok": True, **dict(result), **dict(fiscal)}


def _local_has_pending_authorizations():
    with core.LocalSessionLocal() as db:
        return bool(db.scalar(core.select(core.AzurEmission.id).where(
            core.AzurEmission.estado.in_(["EN_PROCESO", "CONSULTADA"]),
            core.AzurEmission.clave_acceso.is_not(None),
        ).limit(1)))


def _watch():
    # El vigilante nocturno permanece dentro del proceso actual: nunca intenta
    # terminar procesos ni ventanas. Los usuarios los cierran manualmente.
    last_reconcile = 0.0
    while True:
        try:
            _tick()
            # Consulta limitada, sin POST de emisión, únicamente con el proceso en reposo.
            now = _now()
            if now.weekday() in WORKING_WEEKDAYS and 19 <= now.hour <= 23 and time.monotonic() - last_reconcile >= 900:
                last_reconcile = time.monotonic()
                with core._state_lock:
                    idle = bool(core._state.get("client_idle"))
                if idle and core.queue_count() == 0 and _local_has_pending_authorizations() and core.cloud_configured() and core.CloudSessionLocal and core.AZUR_BASE_URL and core.AZUR_API_KEY:
                    with core.CloudSessionLocal() as db:
                        core.billing_azur_check_all_status(db, "robot_conciliacion", limit=12)
        except Exception:
            pass
        time.sleep(75)  # Reloj local; consultas fiscales acotadas y solo si existen pendientes.


def install():
    global _STARTED
    if _STARTED:
        return
    _STARTED = True
    threading.Thread(target=_watch, name="reception-night-close", daemon=True).start()
