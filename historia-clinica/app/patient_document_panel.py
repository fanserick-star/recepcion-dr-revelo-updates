"""Panel de documentos de UNA ficha clínica: lectura local sin copias ni cambios en Neón.

Las recetas e informes se relacionan por patient_id canónico, incluso si no
tienen encounter_id. Los PDFs PAdES se sirven por la ruta segura de solo lectura.
"""
from __future__ import annotations

import html
import json
import sqlite3
from urllib.parse import quote


def _e(value: object) -> str:
    return html.escape(str(value or ""), quote=True)


def _kind(certificate_type: str) -> tuple[str, str]:
    kinds = {
        "report_cystoscopy": ("informe", "Informe de cistoscopía"),
        "report_ultrasound": ("informe", "Informe de ecografía"),
        "rest_isolation": ("reposo", "Certificado de reposo"),
        "document_free": ("certificado", "Documento libre"),
    }
    return kinds.get(certificate_type, ("certificado", "Certificado médico"))


def _unsigned_url(item: dict) -> str:
    doc_id = quote(str(item["id"]), safe="")
    kind = item["kind"]
    if kind == "receta":
        return f"/recetas/{doc_id}/vista"
    if kind == "informe":
        return f"/informes/{doc_id}/vista"
    if kind == "reposo":
        return f"/certificados/reposo/{doc_id}/vista"
    return f"/certificados/{doc_id}/vista"


def _has_table(conn: sqlite3.Connection, table_name: str) -> bool:
    return bool(conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table_name,)
    ).fetchone())


def read_documents(conn: sqlite3.Connection, patient_id: str) -> list[dict]:
    """Sin JOIN por nombre ni identificación: solo patient_id de ficha activa."""
    patient_id = str(patient_id or "").strip()
    if not patient_id:
        return []
    documents = []
    if _has_table(conn, "prescriptions"):
        rx = conn.execute(
            """SELECT id,issued_at,COALESCE(diagnosis,'') AS diagnosis
               FROM prescriptions WHERE patient_id=?
                 AND COALESCE(deleted_at,'')=''
               ORDER BY issued_at DESC""", (patient_id,),
        ).fetchall()
        documents.extend({
            "id": str(r["id"]), "issued_at": str(r["issued_at"] or ""),
            "description": str(r["diagnosis"] or ""),
            "kind": "receta", "label": "Receta médica",
        } for r in rx)
    if _has_table(conn, "certificates"):
        cols = {r[1] for r in conn.execute('PRAGMA table_info(certificates)')}
        description_sql = "CASE WHEN certificate_type='document_free' THEN COALESCE(procedure_text,'') ELSE COALESCE(diagnosis,'') END" if 'procedure_text' in cols else "COALESCE(diagnosis,'')"
        subtype_sql = "extra_json" if "extra_json" in cols else "'{}'"
        certs = conn.execute(
            f"""SELECT id,issued_at,{description_sql} AS diagnosis,{subtype_sql} AS extra_json,
                      COALESCE(certificate_type,'medical') AS certificate_type
               FROM certificates WHERE patient_id=?
                 AND COALESCE(deleted_at,'')=''
               ORDER BY issued_at DESC""", (patient_id,),
        ).fetchall()
        for r in certs:
            kind, label = _kind(str(r["certificate_type"]))
            if str(r["certificate_type"]) == "report_ultrasound":
                try:
                    extra = json.loads(str(r["extra_json"] or "{}"))
                    if isinstance(extra, dict) and extra.get("report_type") == "ecografia_testicular":
                        label = "Informe de ecografía testicular"
                except (ValueError, TypeError):
                    pass
            documents.append({
                "id": str(r["id"]), "issued_at": str(r["issued_at"] or ""),
                "description": str(r["diagnosis"] or ""),
                "kind": kind, "label": label, "is_free": str(r["certificate_type"]) == "document_free",
            })
    if _has_table(conn, "electronic_signatures") and documents:
        # Sólo IDs que ya corresponden al paciente exacto. No cruza fichas.
        relevant_ids = sorted({x["id"] for x in documents})
        signed = set()
        for at in range(0, len(relevant_ids), 300):
            segment = relevant_ids[at:at + 300]
            marks = ",".join("?" for _ in segment)
            signed.update(
                (str(r["document_type"]), str(r["document_id"]))
                for r in conn.execute(
                    f"""SELECT DISTINCT document_type,document_id
                        FROM electronic_signatures
                        WHERE document_id IN ({marks})""", segment
                ).fetchall()
            )
        for item in documents:
            item["signed"] = (item["kind"], item["id"]) in signed
    else:
        for item in documents:
            item["signed"] = False
    documents.sort(key=lambda x: (x["issued_at"], x["id"]), reverse=True)
    return documents


def render_patient_documents(conn: sqlite3.Connection, patient_id: str, documents: list[dict] | None = None) -> str:
    """Dibujar los documentos sin repetir la lectura si la ficha ya los consultó."""
    docs = documents if documents is not None else read_documents(conn, patient_id)
    counts = {
        "informe": sum(x["kind"] == "informe" for x in docs),
        "certificado": sum(x["kind"] in {"certificado", "reposo"} and not x.get("is_free") for x in docs),
        "libre": sum(bool(x.get("is_free")) for x in docs),
        "receta": sum(x["kind"] == "receta" for x in docs),
    }
    chips = (
        f"<span class='cp-docs-chip cp-docs-info'>📄 <strong>{counts['informe']}</strong> Informes</span>"
        f"<span class='cp-docs-chip cp-docs-cert'>✓ <strong>{counts['certificado']}</strong> Certificados</span>"
        f"<span class='cp-docs-chip cp-docs-rx'>Rx <strong>{counts['receta']}</strong> Recetas</span>"
        f"<span class='cp-docs-chip'>✎ <strong>{counts['libre']}</strong> Libres</span>"
    )
    rows = []
    for d in docs:
        is_signed = bool(d["signed"])
        id_ = quote(d["id"], safe="")
        kind = d["kind"]
        url = (f"/api/firma/original/{kind}/{id_}"
               if is_signed else _unsigned_url(d))
        print_url = url if is_signed else url + "?print_now=1"
        status = ("<span class='cp-docs-status signed'>🔒 Firmado</span>"
                  if is_signed else "<span class='cp-docs-status'>Guardado</span>")
        hint = ("PDF firmado original; el visor permite imprimirlo."
                if is_signed else "Imprimir documento sin firma electrónica.")
        date_text = d["issued_at"][:16].replace("T", " ")
        rows.append(
            "<div class='cp-docs-item'>"
            "<div class='cp-docs-item-copy'>"
            f"<strong>{_e(d['label'])}</strong>"
            f"<span>{_e(date_text)}{(' · ' + _e(d['description'])) if d['description'] else ''}</span>"
            "</div>"
            + status
            + "<div class='cp-docs-item-actions'>"
            f"<a href='{_e(url)}' target='_blank' rel='noopener'>Ver</a>"
            f"<a href='{_e(print_url)}' title='{_e(hint)}' target='_blank' rel='noopener'>"
            + ("Imprimir PDF" if is_signed else "Imprimir")
            + "</a></div></div>"
        )
    contents = "".join(rows) if rows else (
        "<div class='cp-docs-empty'>Todavía no hay documentos guardados para este paciente.</div>"
    )
    return (
        "<section class='cp-patient-documents' aria-label='Documentos del paciente'>"
        "<div class='cp-patient-documents-title'>"
        "<div><span class='cp-docs-kicker'>ARCHIVO CLÍNICO</span>"
        "<h2>Documentos del paciente</h2>"
        "<p>Recetas, certificados e informes de esta ficha, recientes primero.</p></div>"
        f"<strong class='cp-docs-total'>{len(docs)} documento{'s' if len(docs)!=1 else ''}</strong>"
        "</div>"
        f"<div class='cp-docs-counts'>{chips}</div>"
        f"<div class='cp-docs-list'>{contents}</div>"
        "</section>"
    )


def render_patient_videos(patient_id: str) -> str:
    """Visor separado: mantiene rutas privadas, ficha vinculada y originales intactos."""
    return (
        f"<section class='cp-clinical-videos' data-clinical-video-patient='{_e(patient_id)}'>"
        "<div class='cp-video-section-head'>"
        "<strong>🎥 Videocistoscopías</strong>"
        "<button type='button' class='cp-video-refresh'>Actualizar</button></div>"
        "<p class='cp-video-status'>Consulta las grabaciones almacenadas en Recepción.</p>"
        "<div class='cp-video-list'></div></section>"
        "<script defer src='/static/clinical_video_library.js?v=1.4.99&study=1.4.126'></script>"
    )


def resolve_study_documents(conn, patient_id, references):
    """Intersect the authenticated LAN membership with this active local chart.
    Return only known local viewer URLs; never trust a URL or label from LAN.
    """
    if not isinstance(references,list) or not references:
        return []
    import re
    safe = re.compile(r"^[A-Za-z0-9_-]{1,100}$")
    available = {(d["kind"], d["id"]): d for d in read_documents(conn,patient_id)}
    output, seen = [], set()
    for item in references[:300]:
        if not isinstance(item,dict):
            continue
        kind,did,study = item.get("kind"),item.get("id"),item.get("study")
        if not isinstance(kind,str) or not isinstance(did,str) or not safe.fullmatch(did) or not isinstance(study,dict):
            continue
        sid=study.get("id")
        if not isinstance(sid,str) or not safe.fullmatch(sid):
            continue
        ref=(kind,did)
        d=available.get(ref)
        if not d or ref in seen:
            continue
        seen.add(ref)
        signed=bool(d["signed"])
        url=f"/api/firma/original/{kind}/{quote(did,safe='')}" if signed else _unsigned_url(d)
        output.append({"id":did,"kind":kind,"label":d["label"],"signed":signed,
                       "preview_url":url,"print_url":url if signed else url+"?print_now=1",
                       "recorded_at":d["issued_at"][:32],
                       "study":{"id":sid,"title":str(study.get("title") or "Estudio")[:80],
                                "performed_at":str(study.get("performed_at") or "")[:32]}})
    return output
