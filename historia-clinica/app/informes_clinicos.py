"""Informes urológicos de ecografía y cistoscopia.

Se almacenan como documentos clínicos tipados dentro de certificates para usar
la sincronización y protección transaccional ya probadas, sin nuevas tablas Neon.
Nunca se convierten en certificados médicos ni generan diagnósticos automáticos.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from datetime import date, datetime
from urllib.parse import quote, urlsplit
from fastapi import HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
import firma_electronica as firma

from documentos_clinicos import (
    _age, _canonical_patient_id, _connect, _e, _id, _now,
    _patient, _row_value, _settings, _styles, _inline_signature_activation_dialog,
    _document_editor_shell,
)

REPORT_TYPES = {
    "cistoscopia": {
        "storage": "report_cystoscopy",
        "title": "INFORME DE CISTOSCOPIA",
        "description": "Registrar los hallazgos endoscópicos sin texto clínico predefinido.",
        "fields": (
            ("equipo", "Equipo e instrumental utilizado", "Ej. modelo y óptica; completar si corresponde"),
            ("uretra_anterior", "Uretra anterior", "Hallazgos de la uretra anterior"),
            ("uretra_posterior", "Uretra posterior", "Hallazgos de la uretra posterior"),
            ("cuello", "Cuello vesical", "Descripción de los hallazgos"),
            ("vejiga", "Vejiga y paredes vesicales", "Descripción de los hallazgos"),
            ("meatos", "Meatos ureterales", "Descripción de los hallazgos"),
            ("trigono", "Trígono vesical", "Descripción de los hallazgos"),
            ("otros", "Otros hallazgos / observaciones", "Opcional"),
            ("conclusion", "Diagnóstico / conclusión cistoscópica", "Conclusión redactada por el médico"),
        ),
    },
    "ecografia": {
        "storage": "report_ultrasound",
        "title": "INFORME DE ECOGRAFÍA",
        "description": "Informe urológico flexible; completar solo las estructuras examinadas.",
        "fields": (
            ("estudio", "Tipo de ecografía / región evaluada", "Ej. renal, vesical, prostática, testicular"),
            ("tecnica", "Técnica / equipo", "Opcional"),
            ("rinon_derecho", "Riñón derecho", "Hallazgos y medidas, si se evaluó"),
            ("rinon_izquierdo", "Riñón izquierdo", "Hallazgos y medidas, si se evaluó"),
            ("vejiga", "Vejiga / residuo posmiccional", "Hallazgos y medidas, si se evaluó"),
            ("prostata", "Próstata u otros órganos", "Solo si corresponde"),
            ("otros", "Otros hallazgos / medidas", "Opcional"),
            ("conclusion", "Impresión diagnóstica / conclusión", "Conclusión redactada por el médico"),
        ),
    },
    "ecografia_testicular": {
        # Subtipo explícito dentro de la familia de ecografías ya sincronizada.
        "storage": "report_ultrasound",
        "title": "INFORME DE ECOGRAFÍA TESTICULAR",
        "description": "Evaluación bilateral de testículos, epidídimos, líquido escrotal y cordones espermáticos con Doppler cuando corresponda.",
        "fields": (
            ("testiculo_derecho", "Testículo derecho", "Ecogenicidad, parénquima, lesiones, dimensiones (mm), volumen (mL), epidídimo y líquido escrotal"),
            ("testiculo_izquierdo", "Testículo izquierdo", "Ecogenicidad, parénquima, lesiones, dimensiones (mm), volumen (mL), epidídimo y líquido escrotal"),
            ("cordones_doppler", "Cordones espermáticos / Doppler color", "Flujos, índices si se midieron, venas escrotales y hallazgos"),
            ("conclusion", "Impresión diagnóstica (ID)", "Conclusión redactada por el médico"),
        ),
    },
}
TYPE_BY_STORAGE = {v["storage"]: k for k, v in REPORT_TYPES.items() if k != "ecografia_testicular"}


def _report_kind(row) -> str:
    storage = str(row["certificate_type"])
    if storage == "report_ultrasound":
        try:
            data = json.loads(str(row["extra_json"] or "{}"))
            if isinstance(data, dict) and data.get("report_type") == "ecografia_testicular":
                return "ecografia_testicular"
        except (ValueError, TypeError, KeyError, IndexError):
            pass
    return TYPE_BY_STORAGE[storage]

# Equipo habitual de cistoscopia: sugerido solo al crear un informe nuevo.
# Permanece editable y nunca reemplaza el valor de informes ya guardados.
CYSTOSCOPY_EQUIPMENT_DEFAULT = "STORTZ GOKART 9601F"


def _report_row(conn, report_id: str):
    return conn.execute(
        """SELECT c.*, p.name, p.national_id, p.birth_date, p.sex
           FROM certificates c JOIN patients p ON p.id=c.patient_id
           WHERE c.id=? AND c.certificate_type IN ('report_cystoscopy','report_ultrasound')
             AND COALESCE(c.deleted_at,'')='' LIMIT 1""",
        (report_id,),
    ).fetchone()


def _stored_raw_fields(row) -> dict:
    """Leer hallazgos tal como se guardaron, sin reinterpretar anatomía previa."""
    try:
        data = json.loads(str(row["extra_json"] or "{}")) if row else {}
        fields = data.get("fields", {}) if isinstance(data, dict) else {}
        return fields if isinstance(fields, dict) else {}
    except (ValueError, TypeError):
        return {}


def _legacy_uretra(row, kind: str) -> str:
    """Los informes previos tenían un campo único. No se reparte automáticamente."""
    if kind != "cistoscopia":
        return ""
    return str(_stored_raw_fields(row).get("uretra") or "")


def _report_fields(row, kind: str) -> dict:
    raw = _stored_raw_fields(row)
    return {key: str(raw.get(key) or "") for key, _, _ in REPORT_TYPES[kind]["fields"]}


def _has_report_signature(conn, report_id: str) -> bool:
    """Compatibilidad con bases de pruebas/legado aún sin tabla de firmas."""
    if not report_id:
        return False
    exists = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='electronic_signatures'"
    ).fetchone()
    if not exists:
        return False
    return bool(conn.execute(
        "SELECT 1 FROM electronic_signatures WHERE document_type='informe' AND document_id=? LIMIT 1",
        (report_id,),
    ).fetchone())


def _valid_date(value: str) -> bool:
    try:
        parsed = date.fromisoformat(value)
        return 1900 <= parsed.year <= 2200 and parsed.isoformat() == value
    except (TypeError, ValueError):
        return False


def _age_at(birth: str, issued: str) -> str:
    try:
        dob = date.fromisoformat(str(birth or "")[:10])
        when = date.fromisoformat(issued)
        years = when.year - dob.year - ((when.month, when.day) < (dob.month, dob.day))
        return str(years) if 0 <= years < 130 else ""
    except (ValueError, TypeError):
        return ""


def _body_from_fields(kind: str, values: dict, legacy_uretra: str = "") -> str:
    paragraphs = []
    for key, label, _ in REPORT_TYPES[kind]["fields"]:
        content = str(values.get(key) or "").strip()
        if content:
            paragraphs.append(f"{label.upper()}: {content}")
        if key == "uretra_posterior" and legacy_uretra.strip() and kind == "cistoscopia":
            paragraphs.append(f"URETRA (REGISTRO ANTERIOR): {legacy_uretra.strip()}")
    return "\n\n".join(paragraphs)


def _form(base, conn, patient, kind: str, row=None, encounter_id="", queue_id="", from_consultation=0) -> HTMLResponse:
    config = REPORT_TYPES[kind]
    patient_id = str(patient["id"])
    report_id = str(row["id"]) if row else ""
    if row:
        encounter_id = str(row["encounter_id"] or "")
    stored = _report_fields(row, kind)
    if row is None and kind == "cistoscopia":
        stored["equipo"] = CYSTOSCOPY_EQUIPMENT_DEFAULT
    issued = str(row["issued_at"] or "")[:10] if row else date.today().isoformat()
    if not _valid_date(issued):
        issued = date.today().isoformat()
    fields_markup = "".join(
        "<label class='full'>" + _e(label) +
        ("<input" if key in {"estudio", "equipo", "tecnica"} else "<textarea") +
        " class='report-input' data-field='" + _e(key) + "' " +
        ("type='text' value='" + _e(stored[key]) + "' placeholder='" + _e(hint) + "'>" if key in {"estudio", "equipo", "tecnica"}
         else "rows='3' placeholder='" + _e(hint) + "'>" + _e(stored[key]) + "</textarea>") +
        "</label>"
        for key, label, hint in config["fields"]
    )
    legacy_uretra = _legacy_uretra(row, kind)
    if legacy_uretra.strip():
        # Solo en fichas anteriores: visible y legible, no se mezcla con
        # anterior/posterior ni se manda como campo nuevo desde el navegador.
        fields_markup += (
            "<label class='full'>Uretra (registro anterior, conservado)"
            "<textarea class='report-input' readonly rows='3' "
            "title='Contenido histórico que se conserva sin clasificar'>"
            + _e(legacy_uretra) + "</textarea></label>"
        )
    signed = bool(row and _has_report_signature(conn, report_id))
    status_text = "Informe firmado electrónicamente: solo lectura" if signed else ("Editando informe guardado" if row else "Sin guardar")
    report_json = json.dumps({
        "id": report_id, "patient_id": patient_id, "type": kind,
        "encounter_id": encounter_id, "queue_id": queue_id,
        "from_consultation": bool(from_consultation),
    }, ensure_ascii=False)
    testicular_class = " report-testicular" if kind == "ecografia_testicular" else ""
    body = f"""
{_styles()}
<style>
.report-intro{{margin:0 0 14px;color:#526781;line-height:1.5}}
.report-card{{border-top:4px solid #1a789f}}
.report-card .report-input{{font-size:16px;line-height:1.5;min-height:50px}}
.report-card textarea.report-input{{min-height:85px}}
.report-actions{{position:sticky;bottom:0;background:#f7fafddf;backdrop-filter:blur(7px);padding:14px;border:1px solid #dce5ed;border-radius:12px;z-index:4}}
.report-state{{font-size:13px;color:#536779;align-self:center;font-weight:700}}
/* Cuatro bloques simétricos, sin valores clínicos predeterminados. */
body.clinical-document-editor .report-testicular .report-card .docs-fields{{grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}}
body.clinical-document-editor .report-testicular .report-card .docs-fields>label.full{{grid-column:auto}}
.report-testicular .report-card textarea.report-input{{height:112px;min-height:90px}}
.report-testicular .report-intro{{margin-bottom:8px}}
@media(max-width:850px){{body.clinical-document-editor .report-testicular .report-card .docs-fields{{grid-template-columns:1fr}}}}
@media(max-width:700px){{.report-actions{{position:static}}}}
</style>
<section class='docs-wrap{testicular_class}'>
 <div class='docs-head'><div><span class='eyebrow'>DOCUMENTOS / INFORMES</span>
 <h1>{_e(config["title"].title())}</h1>
 <p class='report-intro'>{_e(config["description"])}</p>
 </div></div>
 <div class='docs-grid'>
  <div class='docs-card'><h3>Paciente</h3><div class='docs-fields'>
   <label class='full'>Apellidos y nombres<input readonly value='{_e(patient["name"])}'></label>
   <label>Identificación<input readonly value='{_e(_row_value(patient,"national_id"))}'></label>
   <label>Edad<input readonly value='{_e(_age_at(_row_value(patient,"birth_date"),issued))}'></label>
   <label>Sexo<input readonly value='{_e(_row_value(patient,"sex"))}'></label>
   <label>Fecha del estudio<input id='report-date' type='date' value='{_e(issued)}'></label>
  </div></div>
  <div class='docs-card'><h3>Indicaciones</h3>
   <p class='report-intro'>Describa únicamente los hallazgos reales del procedimiento. Ningún hallazgo ni diagnóstico se rellena automáticamente.</p>
   <p class='report-intro'>Los campos no utilizados se omiten del documento impreso. Guarde solo cuando esté listo.</p>
   <a class='doc-light' style='display:inline-block;padding:10px;border-radius:8px;text-decoration:none'
      href='/informes?patient_id={_e(patient_id)}'>Ver informes de este paciente</a>
  </div>
 </div>
 <div class='docs-card report-card' style='margin-top:16px'><h3>Descripción del estudio</h3>
 <div class='docs-fields'>{fields_markup}</div></div>
 <div class='doc-actions report-actions'>
  <button id='report-save' class='doc-primary' type='button'>Guardar informe</button>
  <button id='report-preview' class='doc-light' type='button'>Vista previa</button>
  <button id='report-print' class='doc-primary' type='button'>Guardar e imprimir</button>
  <button id='report-sign' class='doc-light' type='button'>Guardar y firmar PDF</button>
  <span class='report-state' id='report-state'>{_e(status_text)}</span>
 </div>
</section>
{_inline_signature_activation_dialog()}
"""
    if signed:
        # El PDF firmado es definitivo. Evitar que una reimpresión o edición
        # posterior altere el contenido clínico al que corresponde la firma.
        body = body.replace(
            "<div class='doc-actions report-actions'>",
            "<div class='doc-actions report-actions' data-signed-report='1'>", 1
        )
        actions_start = body.index("<div class='doc-actions report-actions' data-signed-report='1'>")
        actions_end = body.index("</div>", actions_start)
        body = (body[:actions_start] +
            "<div class='doc-actions report-actions'>"
            "<a class='doc-primary' target='_blank' rel='noopener' "
            "style='display:inline-block;padding:12px 17px;border-radius:8px;text-decoration:none' "
            "href='/informes/" + quote(report_id) + "/firmado'>Ver PDF firmado original</a>"
            "<span class='report-state'>Este informe está firmado y no puede modificarse.</span>"
            "</div>" + body[actions_end + len("</div>"):])
        body = body.replace("class='report-input' data-field=", "class='report-input' readonly data-field=")
        body = body.replace("id='report-date' type='date'", "id='report-date' disabled type='date'")
        return HTMLResponse(_document_editor_shell(base, "Informe médico firmado", body, "informes"))
    script = """
<script>
(()=>{
const state = REPORT_CONTEXT;
const buttons = ['report-save','report-preview','report-print','report-sign'].map(x=>document.getElementById(x));
const marker = document.getElementById('report-state');
const reportDate = document.getElementById('report-date');
const dataFields = [...document.querySelectorAll('[data-field]')];
function unsaved(){marker.textContent='Cambios sin guardar';}
reportDate.addEventListener('change', unsaved);
dataFields.forEach(el=>el.addEventListener('input', unsaved));
function payload(){
  const fields={};dataFields.forEach(el=>fields[el.dataset.field]=el.value);
  return {...state,issued_date:reportDate.value,fields:fields,report_id:state.id};
}
async function saveReport(){
  const revision=window.historiaEditorRevision?.();
  const response=await fetch('/api/informes',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload())});
  const data=await response.json().catch(()=>({}));
  if(!response.ok||!data.ok)throw Error(data.error||'No se pudo guardar el informe');
  state.id=data.id;state.encounter_id=data.encounter_id||state.encounter_id;
  marker.textContent='Guardado';
  window.historiaEditorMarkSaved?.(revision);
  try{(window.opener&&!window.opener.closed?window.opener:(window.parent!==window?window.parent:null))?.postMessage({type:'clinical-document-saved',encounter_id:state.encounter_id||''},location.origin)}catch(_e){}
  return data;
}
// El mismo archivo firmado se conserva para Recepción; no se genera una
// segunda copia ni se modifica ninguna firma ya emitida.
async function signSavedReport(id){
  const response=await fetch('/api/firma/documento/informe/'+encodeURIComponent(id),
    {cache:'no-store',credentials:'same-origin',headers:{Accept:'application/pdf'}});
  if(!response.ok){
    const problem=await response.json().catch(()=>({}));
    throw Error(problem.error||problem.detail||'No se pudo generar el PDF firmado. El informe quedó guardado sin firma.');
  }
  const mime=(response.headers.get('Content-Type')||'').split(';')[0].trim().toLowerCase();
  if(mime!=='application/pdf')throw Error('Historia no devolvió un PDF firmado válido.');
  const pdf=await response.blob();
  if(pdf.size<100||pdf.size>20*1024*1024||(await pdf.slice(0,5).text())!=='%PDF-')
    throw Error('La respuesta de firma no es un PDF válido. Revise el informe antes de imprimir.');
  marker.textContent='Firmado electrónicamente · Disponible en Recepción';
  return true;
}
function signatureNotice(message,type='info'){
  if(typeof window.showAppToast==='function')window.showAppToast(message,type);
  else window.alert(message);
}
async function act(mode){
  buttons.forEach(x=>x.disabled=true);
  try{
    if(mode==='sign'&&window.historiaEnsureSignatureReady && !(await window.historiaEnsureSignatureReady()))return false;
    const data=await saveReport();
    if(mode==='print'){
      // Igual que recetas y certificados: al imprimir con la firma activa,
      // firmar/archivar el original primero, sin depender de ventanas emergentes.
      // Si la firma está bloqueada o falla, NO aparentar que el PDF está firmado.
      let signed=false;
      try{
        const sr=await fetch('/api/firma/status?t='+Date.now(),{cache:'no-store'});
        if(!sr.ok)throw Error('No se pudo comprobar el estado de la firma.');
        const ss=await sr.json().catch(()=>({}));
        if(ss.configured&&ss.unlocked){
          signed=await signSavedReport(data.id);
        }else{
          marker.textContent='Guardado sin firma electrónica';
          signatureNotice(ss.configured
            ? 'Firma electrónica bloqueada: el informe se imprimirá sin PDF firmado para Recepción.'
            : 'Firma electrónica sin configurar: el informe se imprimirá sin PDF firmado para Recepción.');
        }
      }catch(error){
        marker.textContent='Guardado sin firma electrónica';
        signatureNotice('No se pudo crear el PDF firmado: '+(error.message||String(error))+'. La impresión continuará sin firma.','error');
      }
      if(!window.historiaNativePrint)throw Error('Reabra Historia Clínica para habilitar la impresión directa.');
      try{
        return await window.historiaNativePrint(data.preview_url,'certificate');
      }finally{
        // Tras firmar el documento pasa a solo lectura; incluso si la
        // impresora falla el original firmado queda intacto y consultable.
        if(signed)window.location.assign('/informes/'+encodeURIComponent(data.id)+'/editar');
      }
    }else if(mode==='sign'){
      await signSavedReport(data.id);
      window.location.assign('/informes/'+encodeURIComponent(data.id)+'/editar');
      return true;
    }else if(mode==='preview'){
      window.open(data.preview_url,'_blank');
    }
  }catch(e){alert(e.message||String(e));return false;}
  finally{buttons.forEach(x=>x.disabled=false);}
}
document.getElementById('report-save').onclick=()=>window.historiaDocumentAction('save',['report-save','report-preview','report-print','report-sign'],'report-state',()=>act('save'));
document.getElementById('report-preview').onclick=()=>window.historiaDocumentAction('preview',['report-save','report-preview','report-print','report-sign'],'report-state',()=>act('preview'));
document.getElementById('report-print').onclick=()=>window.historiaDocumentAction('print',['report-save','report-preview','report-print','report-sign'],'report-state',()=>act('print'));
document.getElementById('report-sign').onclick=()=>window.historiaDocumentAction('sign',['report-save','report-preview','report-print','report-sign'],'report-state',()=>act('sign'));
})();
</script>
""".replace("REPORT_CONTEXT", report_json)
    return HTMLResponse(_document_editor_shell(base, "Informes médicos", body + script, "informes"))


def _print_html(row, settings, print_now: bool, compact: bool = False) -> str:
    kind = _report_kind(row)
    config = REPORT_TYPES[kind]
    fields = _report_fields(row, kind)
    # El contenido almacenado se muestra exactamente como lo redactó el médico.
    section_parts = []
    legacy_uretra = _legacy_uretra(row, kind)
    for key, label, _ in config["fields"]:
        if str(fields.get(key) or "").strip():
            section_parts.append(
                f"<section class='finding'><h3>{_e(label)}</h3><div>{_e(fields[key])}</div></section>"
            )
        if key == "uretra_posterior" and legacy_uretra.strip():
            # PDF histórico: texto íntegro con su etiqueta de origen.
            section_parts.append(
                "<section class='finding'><h3>Uretra (registro anterior)</h3>"
                f"<div>{_e(legacy_uretra)}</div></section>"
            )
    sections = "".join(section_parts)
    patient_name = _e(row["name"])
    national_id = _e(row["national_id"])
    issued = str(row["issued_at"] or "")[:10]
    try:
        d = date.fromisoformat(issued)
        fecha = f"{d.day:02d}/{d.month:02d}/{d.year}"
    except ValueError:
        fecha = issued
    age = _age_at(row["birth_date"], issued)
    doctor = _e(settings.get("doctor_name") or "Dr. Armando Revelo")
    logo = "/static/doctor_logo.png"
    js = """<script>window.addEventListener('load',()=>setTimeout(()=>window.print(),450),{once:true});</script>""" if print_now else ""
    # El PDF firmado se valida antes de sellar: si Edge detecta desbordamiento,
    # se prueba una segunda densidad con letra de hallazgos aún de 12 pt.
    compact_css = """@media print {
      .sheet{padding:7mm 11mm 6mm}
      .brand{padding-bottom:4px}
      .report-title{margin:3.5mm 0 3mm}
      .patient{padding:6px 10px;gap:4px 8px}
      .findings{padding-top:2mm}
      .finding{margin-bottom:1.8mm;line-height:1.40;font-size:12pt}
      .finding h3{margin-bottom:.8mm;padding-bottom:.6mm}
      .signature{margin:4mm 0 1.5mm}
      .footer{padding-top:1.5mm}
    }""" if compact else ""
    return f"""<!doctype html>
<html lang='es'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>
<title>{_e(config["title"].title())} · {patient_name}</title>
<style>
:root{{--navy:#173b66;--blue:#1595c6;--green:#45972f;--muted:#53677d}}
*{{box-sizing:border-box}}
body{{margin:0;background:#e8edf2;color:#17253b;font-family:Arial,Helvetica,sans-serif}}
.toolbar{{max-width:210mm;margin:12px auto;display:flex;justify-content:flex-end;gap:12px}}
.toolbar button{{background:var(--navy);color:white;border:0;border-radius:8px;padding:11px 18px;font-weight:800;cursor:pointer}}
.sheet{{max-width:210mm;min-height:297mm;margin:0 auto 20px;background:white;padding:14mm 15mm 16mm;box-shadow:0 6px 28px #14283a33;display:flex;flex-direction:column;position:relative}}
.brand{{border-bottom:2px solid var(--blue);display:flex;align-items:center;gap:16px;padding-bottom:12px}}
.brand img{{height:22mm;width:22mm;object-fit:contain;flex-shrink:0}}
.brand-main{{flex:1;text-align:center}}
.brand h1{{font-family:Georgia,serif;margin:0;color:var(--navy);font-size:19pt;letter-spacing:.4px}}
.brand h2{{margin:4px 0;font-size:12pt}}
.brand small{{color:var(--muted);line-height:1.4;font-size:8pt}}
.band{{height:4px;background:linear-gradient(90deg,var(--green) 0 42%,var(--blue) 42% 100%);border-radius:2px;margin-top:6px}}
.report-title{{text-align:center;margin:13mm 0 9mm;font-size:16pt;letter-spacing:1px;color:var(--navy)}}
.patient{{border:1px solid #d6e3ed;background:#f8fbfd;display:grid;grid-template-columns:1.2fr 1fr;gap:8px 18px;padding:12px 16px;border-radius:8px;font-size:10pt}}
.patient b{{color:var(--navy)}}
.findings{{padding-top:9mm;position:relative;z-index:1;flex:1}}
.finding{{margin:0 0 8mm;break-inside:avoid;page-break-inside:avoid;line-height:1.6;font-size:11pt}}
.finding h3{{margin:0 0 3mm;color:var(--navy);font-size:10.2pt;text-transform:uppercase;letter-spacing:.4px;border-bottom:1px solid #dfe7f0;padding-bottom:2mm}}
.finding div{{white-space:pre-wrap;overflow-wrap:anywhere;text-align:justify}}
.finding:last-child{{margin-bottom:3mm}}
.signature{{margin:17mm auto 7mm 0;max-width:80mm;text-align:center;font-size:10pt;line-height:1.45;break-inside:avoid}}
.signature .line{{border-top:1px solid #6d8294;padding-top:3mm}}
.signature b{{font-size:11pt;color:var(--navy)}}
.footer{{border-top:1px solid #d5e3eb;padding-top:4mm;text-align:center;color:var(--muted);font-size:8pt;line-height:1.35;break-inside:avoid}}
.watermark{{position:absolute;z-index:0;top:48%;left:50%;width:70mm;transform:translate(-50%,-50%);opacity:.055;pointer-events:none}}
@page{{size:A4 portrait;margin:0}}
@media print{{
 html,body{{width:210mm;margin:0;padding:0;background:white}}
 .toolbar{{display:none!important}}
 /* A4 grande y legible: sin min-height, sin flex ni salto artificial. */
 .sheet{{width:210mm;max-width:none;min-height:0;height:auto;margin:0;
         padding:8mm 12mm 7mm;box-shadow:none;display:block;
         break-after:auto;overflow:visible}}
 .brand{{gap:12px;padding-bottom:6px}}
 .brand img{{height:21mm;width:21mm}}
 .brand h1{{font-size:19pt}}
 .brand h2{{font-size:12.5pt;margin:3px 0}}
 .brand small{{font-size:8pt;line-height:1.38}}
 .report-title{{margin:5mm 0 4mm;font-size:17pt}}
 .patient{{padding:8px 11px;gap:5px 9px;font-size:10.5pt}}
 .findings{{padding-top:3mm;flex:none}}
 .finding{{margin:0 0 3mm;line-height:1.43;font-size:12pt}}
 .finding h3{{margin:0 0 1mm;padding-bottom:.9mm;font-size:10.8pt}}
 .finding:last-child{{margin-bottom:0}}
 .signature{{margin:6mm 0 2mm;max-width:95mm;font-size:10pt;line-height:1.4}}
 .signature .line{{padding-top:2.5mm}}
 .signature b{{font-size:10.5pt}}
 .footer{{padding-top:2mm;font-size:8pt;line-height:1.22}}
 .patient,.finding{{-webkit-print-color-adjust:exact;print-color-adjust:exact}}
}}
{compact_css}
</style></head><body>
<div class='toolbar'><button onclick='window.print()'>Imprimir / Guardar PDF</button></div>
<main class='sheet'>
<header><div class='brand'><img src='{logo}' alt='Logo'><div class='brand-main'>
<h1>DR. ARMANDO REVELO</h1><h2>Cirujano Urólogo</h2>
<small>{_e(settings.get("center_name"))}<br>{_e(settings.get("address"))}</small>
</div></div><div class='band'></div></header>
<h2 class='report-title'>{_e(config["title"])}</h2>
<div class='patient'>
<div><b>PACIENTE:</b> {patient_name}</div>
<div><b>FECHA:</b> {_e(fecha)}</div>
<div><b>IDENTIFICACIÓN:</b> {national_id or "—"}</div>
<div><b>EDAD:</b> {_e(age) + " años" if age else "—"}</div>
</div>
<img class='watermark' src='{logo}' alt=''>
<div class='findings'>{sections}</div>
<div class='signature'><div class='line'><b>{doctor}</b><div>{_e(settings.get("specialty"))}</div>
<div>Reg. Senescyt: {_e(settings.get("senescyt_registration"))}</div>
<div>Reg. M.S.P.: {_e(settings.get("msp_registration"))}</div>
</div></div>
<footer class='footer'>{_e(settings.get("address"))}<br>Tel.: {_e(settings.get("phones"))}</footer>
</main>{js}</body></html>"""


def _report_patient_popup_shell(base, body: str) -> str:
    """Listado de informes de una ficha en ventana propia, sin clonar Historia.

    La navegación global de /informes sin patient_id continúa intacta.
    No altera la lista ni acciones de informes existentes.
    """
    page = base("Informes médicos", body, "informes")
    current = '<body class="cp-remaster-app">'
    if current not in page:
        return page  # Compatibilidad con renderizadores de pruebas.
    page = page.replace(
        current,
        '<body class="cp-remaster-app clinical-document-editor clinical-report-list-popup">',
        1,
    )
    page = page.replace("</head>", """
<style>
/* Historia 1.4.100: no duplicar la Historia Clínica dentro de una ventana.
   Se mantiene la página completa del menú cuando no hay paciente seleccionado. */
body.clinical-report-list-popup > header.topbar,
body.clinical-report-list-popup > footer,
body.clinical-report-list-popup > .hc-g-sidebar{display:none!important}
body.clinical-report-list-popup > main{
    display:block!important;width:100%!important;max-width:none!important;
    margin:0!important;box-sizing:border-box!important;
    padding:22px clamp(14px,3vw,36px) 42px!important;
    min-height:100vh!important;height:auto!important;
}
body.clinical-report-list-popup .docs-wrap{
    width:100%;max-width:1500px;margin:0 auto;padding:8px 0 24px;
}
body.clinical-report-list-popup .report-list-card{min-width:0}
body.clinical-report-list-popup .report-list-table{width:100%;min-width:0}
body.clinical-report-list-popup .docs-head{flex-wrap:wrap}
@media(max-width:800px){
    body.clinical-report-list-popup > main{padding:12px!important}
}
</style>
</head>""", 1)
    return page


def install(app, context: dict) -> None:
    db_path = context["DB_PATH"]
    root = Path(context["ROOT"])
    base = context["base"]

    @app.get("/informes", response_class=HTMLResponse)
    def list_reports(patient_id: str = "", encounter_id: str = "", queue_id: str = "", from_consultation: int = 0):
        with _connect(db_path) as conn:
            args = []
            where = "WHERE c.certificate_type IN ('report_cystoscopy','report_ultrasound') AND COALESCE(c.deleted_at,'')=''"
            if patient_id:
                patient_id = _canonical_patient_id(conn, patient_id)
                where += " AND c.patient_id=?"
                args.append(patient_id)
            rows = conn.execute(
                f"""SELECT c.id,c.issued_at,c.certificate_type,c.extra_json,p.name
                    FROM certificates c JOIN patients p ON p.id=c.patient_id
                    {where} ORDER BY c.issued_at DESC LIMIT 300""", args,
            ).fetchall()
            # Respetar PDFs certificados y firmas registradas: jamás ofrecer
            # un control de borrado en un documento ya firmado.
            signed_ids = set()
            if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='electronic_signatures'").fetchone() and rows:
                placeholders = ",".join("?" for _ in rows)
                signed_ids = {
                    str(v[0]) for v in conn.execute(
                        f"SELECT DISTINCT document_id FROM electronic_signatures "
                        f"WHERE document_type='informe' AND document_id IN ({placeholders})",
                        [str(r["id"]) for r in rows],
                    ).fetchall()
                }
        table_rows = "".join(
            "<tr><td>"+_e(str(r["issued_at"] or "")[:10])+"</td>"
            "<td>"+_e(r["name"])+"</td>"
            "<td>"+_e(REPORT_TYPES[_report_kind(r)]["title"].title())+"</td>"
            "<td class='report-delete-actions'>"
            + ("<span class='report-signed-protected' title='Documento firmado con respaldo conservado'>🔒 Firmado</span>" if str(r["id"]) in signed_ids else "")
            + "<button type='button' class='report-delete-btn' data-report-id='" + _e(str(r["id"]))
            + "' data-signed='" + ("1" if str(r["id"]) in signed_ids else "0") + "'>🗑 Eliminar</button>"
            + "<a href='/informes/"+quote(r["id"])+("/firmado" if str(r["id"]) in signed_ids else "/vista")+"' target='_blank'>"
            + ("Ver PDF firmado" if str(r["id"]) in signed_ids else "Ver")+"</a>"
            + "<a href='/informes/"+quote(r["id"])+"/editar'>"+("Detalles" if str(r["id"]) in signed_ids else "Editar")+"</a>"
            + "<a href='/informes/"+quote(r["id"])+("/firmado" if str(r["id"]) in signed_ids else "/vista?print_now=1")+"' target='_blank'>Imprimir</a>"
            + "</td></tr>"
            for r in rows
        ) or "<tr><td colspan='4'>No existen informes guardados.</td></tr>"
        context = "&encounter_id="+quote(encounter_id)+"&queue_id="+quote(queue_id)+"&from_consultation="+str(int(bool(from_consultation)))
        start = (
            "<div class='doc-actions'>"
            "<a class='doc-light' href='/informes/nuevo?patient_id="+quote(patient_id)+"&tipo=cistoscopia"+context+"'>+ Cistoscopia</a>"
            "<a class='doc-light' href='/informes/nuevo?patient_id="+quote(patient_id)+"&tipo=ecografia"+context+"'>+ Ecografía</a>"
            "<a class='doc-light' href='/informes/nuevo?patient_id="+quote(patient_id)+"&tipo=ecografia_testicular"+context+"'>+ Ecografía testicular</a>"
            "</div>" if patient_id else ""
        )
        body = _styles() + "<section class='docs-wrap'><div class='docs-head'><div><span class='eyebrow'>DOCUMENTOS</span><h1>Informes médicos</h1><p>Ecografías y cistoscopias del paciente.</p>"+start+"</div></div><div class='docs-card report-list-card'><table class='list-table report-list-table'><thead><tr><th>Fecha</th><th>Paciente</th><th>Estudio</th><th>Acciones</th></tr></thead><tbody>"+table_rows+"</tbody></table></div></section>"
        body += """<style>
.report-list-card{overflow-x:auto}
.report-list-table .report-delete-actions{min-width:195px;white-space:normal}
.report-delete-actions a{display:inline-block;margin:4px 9px 4px 0}
.report-delete-btn{border:1px solid #cc8989;color:#992b2b;background:#fff0f0;
 margin:4px 9px 4px 0;padding:8px 11px;border-radius:7px;font:inherit;font-size:13px;font-weight:800;cursor:pointer}
.report-delete-btn:hover{background:#ffebeb;border-color:#d17d7d}
.report-delete-btn:disabled{opacity:.6;cursor:wait}
.report-signed-protected{font-size:12px;color:#687a8b;font-weight:750;white-space:nowrap}
</style><script>
(function(){
 document.addEventListener('click',async function(ev){
  const button=ev.target.closest('.report-delete-btn');
  if(!button)return;
  const id=String(button.dataset.reportId||'');
  if(!/^[a-zA-Z0-9_-]{1,100}$/.test(id))return;
  const row=button.closest('tr');
  const patient=String(row?.cells?.[1]?.textContent||'').trim();
  const study=String(row?.cells?.[2]?.textContent||'').trim();
  const isSigned=button.dataset.signed==='1';
  if(!window.confirm('¿Eliminar este informe de '+patient+' ('+study+')?\\n\\nSe quitará de los informes guardados, pero NO se eliminará la consulta ni el paciente.'+(isSigned?'\\n\\nESTÁ FIRMADO: se preservarán el PDF original y la auditoría de firma como respaldo.':'')))return;
  if(isSigned&&window.prompt('CONFIRMACIÓN DE DOCUMENTO FIRMADO\\nEscriba ELIMINAR para retirarlo del listado.\\nEl PDF original y la constancia de firma se conservarán.')!=='ELIMINAR')return;
  button.disabled=true;button.textContent='Eliminando…';
  try{
   const response=await fetch('/api/informes/'+encodeURIComponent(id)+'/eliminar',{
    method:'POST',headers:{'X-Historia-Delete-Report':'1',...(isSigned?{'X-Historia-Confirm-Signed-Delete':'ELIMINAR'}:{})},cache:'no-store'
   });
   const data=await response.json().catch(()=>({}));
   if(!response.ok||!data.ok)throw new Error(data.error||'No se pudo eliminar el informe.');
   location.reload();
  }catch(e){
   window.alert(e.message||'No se pudo eliminar el informe.');
   button.disabled=false;button.textContent='🗑 Eliminar';
  }
 });
})();
</script>"""
        # Desde la consulta o ficha, /informes?patient_id=... abre un
        # documento contextual sin duplicar barra lateral ni navegación.
        # Desde el menú principal, /informes conserva la pantalla habitual.
        if patient_id:
            return HTMLResponse(_report_patient_popup_shell(base, body))
        return HTMLResponse(base("Informes médicos", body, "informes"))

    @app.post("/api/informes/{report_id}/eliminar")
    def delete_unsigned_report(report_id: str, request: Request):
        """Retirar informe (también firmado con doble confirmación).

        Sin destruir el PDF PAdES ni la auditoría electrónica; el borrado
        de la fila dispara el tombstone de sincronización existente.
        """
        firma._require_local(request)
        if str(request.headers.get("x-historia-delete-report") or "") != "1":
            return JSONResponse({"ok":False,"error":"Solicitud de eliminación no autorizada."}, status_code=403)
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", report_id or ""):
            return JSONResponse({"ok":False,"error":"Identificador no válido."}, status_code=400)
        with _connect(db_path) as conn:
            # Serializar borrado y auditoría para no alterar registros parciales.
            conn.execute("BEGIN IMMEDIATE")
            row = _report_row(conn, report_id)
            if not row:
                return JSONResponse({"ok":False,"error":"Informe no encontrado o ya eliminado."}, status_code=404)
            signed = _has_report_signature(conn, report_id)
            if signed and str(request.headers.get("x-historia-confirm-signed-delete") or "") != "ELIMINAR":
                return JSONResponse({"ok":False,"error":"Este informe firmado requiere confirmación reforzada. El PDF firmado se conservará."}, status_code=409)
            result = conn.execute(
                """DELETE FROM certificates
                   WHERE id=? AND certificate_type IN ('report_cystoscopy','report_ultrasound')
                     AND COALESCE(deleted_at,'')=''""",
                (report_id,),
            )
            if result.rowcount != 1:
                raise RuntimeError("No pudo verificarse la eliminación del informe.")
            audit = context.get("audit")
            if callable(audit) and conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='audit_log'"
            ).fetchone():
                # Auditoría mínima sin copiar contenido médico ni cédulas.
                audit(conn, "delete_signed_report" if signed else "delete_unsigned_report", "certificate", report_id, {
                    "document_type":str(row["certificate_type"]),
                    "patient_id":str(row["patient_id"]),
                    "signed":signed,
                    "signed_original_retained":signed,
                    "reason":"Eliminación manual confirmada",
                })
            conn.commit()
        return JSONResponse({"ok":True,"id":report_id,"signed":signed,"original_retained":signed,"message":"Informe retirado del listado. La firma y su PDF original se conservaron." if signed else "Informe sin firmar eliminado."})

    @app.get("/informes/nuevo", response_class=HTMLResponse)
    def new_report(patient_id: str, tipo: str = "cistoscopia", encounter_id: str = "", queue_id: str = "", from_consultation: int = 0):
        if tipo not in REPORT_TYPES:
            return HTMLResponse("Tipo de informe no válido.", status_code=400)
        with _connect(db_path) as conn:
            patient_id = _canonical_patient_id(conn, patient_id)
            patient = _patient(conn, patient_id)
            if not patient:
                return HTMLResponse("Paciente no encontrado.", status_code=404)
            if encounter_id:
                enc = conn.execute("SELECT patient_id FROM encounters WHERE id=? AND COALESCE(deleted_at,'')=''", (encounter_id,)).fetchone()
                if not enc or str(enc["patient_id"]) != patient_id:
                    return HTMLResponse("La consulta no pertenece al paciente.", status_code=409)
            return _form(base, conn, patient, tipo, encounter_id=encounter_id, queue_id=queue_id, from_consultation=from_consultation)

    @app.get("/informes/{report_id}/editar", response_class=HTMLResponse)
    def edit_report(report_id: str):
        with _connect(db_path) as conn:
            row = _report_row(conn, report_id)
            if not row:
                return HTMLResponse("Informe no encontrado.", status_code=404)
            patient = _patient(conn, str(row["patient_id"]))
            if not patient:
                return HTMLResponse("Paciente no encontrado.", status_code=404)
            kind = _report_kind(row)
            return _form(base, conn, patient, kind, row=row)

    @app.post("/api/informes")
    async def save_report(request: Request):
        payload = await request.json()
        kind = str(payload.get("type") or "")
        if kind not in REPORT_TYPES:
            return JSONResponse({"ok":False,"error":"Tipo de informe no válido."}, status_code=400)
        issued_date = str(payload.get("issued_date") or "")
        if not _valid_date(issued_date):
            return JSONResponse({"ok":False,"error":"Fecha del estudio no válida."}, status_code=400)
        fields = payload.get("fields")
        if not isinstance(fields, dict):
            return JSONResponse({"ok":False,"error":"Hallazgos no válidos."}, status_code=400)
        allowed = {k for k, _, _ in REPORT_TYPES[kind]["fields"]}
        if any(k not in allowed for k in fields):
            return JSONResponse({"ok":False,"error":"Campos no válidos."}, status_code=400)
        values = {k: str(fields.get(k) or "").strip() for k in allowed}
        if any(len(v) > 12000 for v in values.values()):
            return JSONResponse({"ok":False,"error":"Un campo del informe es demasiado extenso."}, status_code=400)
        if not any(values.get(key) for key in allowed if kind != "cistoscopia" or key != "equipo"):
            return JSONResponse({"ok":False,"error":"Escriba al menos un hallazgo o conclusión."}, status_code=400)
        patient_id = str(payload.get("patient_id") or "").strip()
        report_id = str(payload.get("report_id") or "").strip() or _id()
        encounter_id = str(payload.get("encounter_id") or "").strip()
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", report_id):
            return JSONResponse({"ok":False,"error":"Identificador del informe no válido."}, status_code=400)
        stamp = _now()
        with _connect(db_path) as conn:
            patient_id = _canonical_patient_id(conn, patient_id)
            if not _patient(conn, patient_id):
                return JSONResponse({"ok":False,"error":"Paciente no encontrado."}, status_code=404)
            if encounter_id:
                enc = conn.execute("SELECT patient_id FROM encounters WHERE id=? AND COALESCE(deleted_at,'')=''", (encounter_id,)).fetchone()
                if not enc or str(enc["patient_id"]) != patient_id:
                    return JSONResponse({"ok":False,"error":"La consulta no pertenece a este paciente."}, status_code=409)
            if payload.get("from_consultation") and not encounter_id:
                return JSONResponse({"ok":False,"error":"Guarde primero la consulta antes de crear el informe."}, status_code=409)
            current = conn.execute("SELECT patient_id,certificate_type,encounter_id,extra_json FROM certificates WHERE id=? AND COALESCE(deleted_at,'')=''",(report_id,)).fetchone()
            storage = REPORT_TYPES[kind]["storage"]
            if current and (str(current["patient_id"]) != patient_id or str(current["certificate_type"]) != storage or _report_kind(current) != kind):
                return JSONResponse({"ok":False,"error":"El informe pertenece a otro paciente o tiene otro tipo."},status_code=409)
            # Un PDF ya firmado es un documento final e inmutable. Evitar que
            # editar un informe modifique el contenido visible de un PDF emitido.
            if current and _has_report_signature(conn, report_id):
                return JSONResponse({"ok":False,"error":"Este informe ya fue firmado electrónicamente. Para corregirlo, cree un nuevo informe sin modificar el firmado."},status_code=409)
            if current and current["encounter_id"] and encounter_id and str(current["encounter_id"]) != encounter_id:
                return JSONResponse({"ok":False,"error":"No se puede cambiar la consulta asociada."},status_code=409)
            if current and not encounter_id:
                encounter_id = str(current["encounter_id"] or "")
            # Si se edita una cistoscopía anterior al cambio, nunca borrar
            # silenciosamente sus hallazgos de uretra. Mantenerlos originales
            # en extra_json y en el cuerpo, sin atribuirlos a una región.
            legacy_uretra = ""
            if current and kind == "cistoscopia":
                legacy_uretra = _legacy_uretra(_report_row(conn, report_id), kind)
            retained_fields = dict(values)
            if legacy_uretra:
                retained_fields["uretra"] = legacy_uretra
            issued_at = issued_date + "T" + datetime.now().strftime("%H:%M:%S")
            details = json.dumps({"version":1,"report_type":kind,"fields":retained_fields}, ensure_ascii=False)
            body_text = _body_from_fields(kind, values, legacy_uretra)
            conclusion = values.get("conclusion", "")
            if current:
                conn.execute(
                    """UPDATE certificates SET issued_at=?,diagnosis=?,body_text=?,extra_json=?,updated_at=?
                       WHERE id=? AND certificate_type=?""",
                    (issued_at,conclusion,body_text,details,stamp,report_id,storage),
                )
            else:
                conn.execute(
                    """INSERT INTO certificates
                       (id,patient_id,encounter_id,issued_at,diagnosis,cie10,additional_diagnosis,
                        additional_cie10,procedure_text,rest_days,rest_from,rest_to,body_text,
                        certificate_no,certificate_type,extra_json,created_at,updated_at,deleted_at)
                       VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,NULL)""",
                    (report_id,patient_id,encounter_id or None,issued_at,conclusion,"","","",
                     REPORT_TYPES[kind]["title"],0,"","",body_text,"",storage,details,stamp,stamp),
                )
            conn.commit()
        return JSONResponse({"ok":True,"id":report_id,"encounter_id":encounter_id,"preview_url":f"/informes/{report_id}/vista"})

    @app.get("/informes/{report_id}/vista", response_class=HTMLResponse)
    def preview_report(report_id: str, print_now: int = 0, compact: int = 0):
        with _connect(db_path) as conn:
            row = _report_row(conn, report_id)
            if not row:
                return HTMLResponse("Informe no encontrado.", status_code=404)
            settings = _settings(conn)
        return HTMLResponse(_print_html(row, settings, bool(print_now), bool(compact)))

    @app.get("/informes/{report_id}/firmado")
    def get_signed_report(request: Request, report_id: str):
        """Devuelve el mismo PDF firmado, sin firmar otra vez ni regenerarlo."""
        firma._require_local(request)
        with _connect(db_path) as conn:
            if not _report_row(conn, report_id):
                raise HTTPException(status_code=404, detail="Informe no encontrado.")
            signed = (conn.execute(
                """SELECT relative_path,pdf_sha256 FROM electronic_signatures
                   WHERE document_type='informe' AND document_id=?
                   ORDER BY id DESC LIMIT 1""",
                (report_id,),
            ).fetchone() if _has_report_signature(conn, report_id) else None)
        if not signed:
            raise HTTPException(status_code=404, detail="Este informe todavía no está firmado.")
        archive_dir = (root / "data" / "documentos_firmados").resolve()
        pdf_path = (root / str(signed["relative_path"])).resolve()
        if not pdf_path.is_relative_to(archive_dir) or not pdf_path.is_file():
            raise HTTPException(status_code=404, detail="El PDF firmado no está disponible en esta computadora.")
        if hashlib.sha256(pdf_path.read_bytes()).hexdigest() != str(signed["pdf_sha256"] or ""):
            raise HTTPException(status_code=409, detail="La huella digital del PDF no coincide con la copia firmada.")
        return FileResponse(
            pdf_path, media_type="application/pdf", filename="Informe_firmado.pdf",
            content_disposition_type="inline", headers={"Cache-Control":"no-store"},
        )

