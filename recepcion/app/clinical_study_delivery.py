"""Prepare and manually deliver the verified complete study; no automatic sends."""
from datetime import datetime
from pathlib import Path
import re
import shutil
import sqlite3
import time
import threading
from fastapi import Request

from clinical_study_delivery_plan import TYPES
from clinical_study_delivery_send import worker_ready,selection_digest,deliver,previous_attempt,revoke_attempt
MAX_FILE=2*1024**3
MAX_FILES=125

# Local, ephemeral counters only: no clinical content, cloud polling or extra writes.
_PROGRESS_LOCK=threading.Lock()
_PROGRESS={}
def _progress_start(key):
    with _PROGRESS_LOCK:
        now=time.monotonic()
        for k,v in list(_PROGRESS.items()):
            if v["done"] and now-v["updated"]>600:
                _PROGRESS.pop(k,None)
        if key in _PROGRESS or len(_PROGRESS)>=256:
            return False
        _PROGRESS[key]={"stage":"preparando","total_bytes":0,"sent_bytes":0,
                        "verified_bytes":0,"file_index":0,"file_count":0,"file_label":"",
                        "started":0.0,"updated":now,"done":False}
        return True

def _progress_update(key,**values):
    with _PROGRESS_LOCK:
        item=_PROGRESS.get(key)
        if item and not item["done"]:
            item.update(values,updated=time.monotonic())

def _progress_read(key):
    with _PROGRESS_LOCK:
        item=_PROGRESS.get(key)
        if item is None:return None
        data=dict(item)
    now=time.monotonic()
    elapsed=max(0,(data["updated"] if data["done"] else now)-data["started"]) if data["started"] else 0
    rate=data["sent_bytes"]/elapsed if elapsed>0 else 0
    data["upload_mibps"]=round(rate/1048576,2)
    data["eta_seconds"]=round(max(0,data["total_bytes"]-data["sent_bytes"])/rate) if rate>0 and data["stage"]=="subiendo" else None
    data.pop("started");data.pop("updated")
    return data

def _progress_key(user,pid,sid,job):
    # Same authenticated operator, patient and study, plus unpredictable request ID.
    return (str(getattr(user,"id",None) or getattr(user,"username","")),pid,sid,job)

def install(app, delivery):
    core=delivery.core

    def inventory(pid,sid):
        from clinical_video_library import _db,_local_file,_image_file
        import clinical_study_index as studies
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,100}",sid):
            raise core.HTTPException(400,"Estudio inválido")
        documents,_,clinical_id=delivery._documents(pid,refresh=True)
        catalog={(str(d["kind"]),str(d["id"])):d for d in documents}
        with _db() as index:
            study=index.execute("SELECT id,study_type,performed_at FROM clinical_studies WHERE id=? AND clinical_patient_id=?",(sid,clinical_id)).fetchone()
            if not study:
                raise core.HTTPException(404,"Estudio no pertenece a la ficha verificada")
            videos=index.execute("""SELECT v.* FROM clinical_study_videos m
                JOIN videos v ON v.id=m.video_id AND v.clinical_patient_id=m.clinical_patient_id
                WHERE m.study_id=? AND m.clinical_patient_id=? AND v.archived_at IS NULL
                ORDER BY v.recorded_at,v.id""",(sid,clinical_id)).fetchall()
            images=index.execute("""SELECT * FROM clinical_images WHERE study_id=? AND clinical_patient_id=? AND archived_at IS NULL
                ORDER BY recorded_at,id""",(sid,clinical_id)).fetchall()
            refs=index.execute("""SELECT kind,document_id FROM clinical_study_documents
                WHERE study_id=? AND clinical_patient_id=? ORDER BY kind,document_id""",(sid,clinical_id)).fetchall()
        files=[]; problems=[]
        for row in videos:
            try:
                f=_local_file(row)
                files.append({"kind":"video","id":str(row["id"]),"size":f.stat().st_size,"label":"Video original"})
            except OSError:
                problems.append("Falta un video original en Recepción")
        for row in images:
            try:
                f,mime=_image_file(row)
                kind={".jpg":"jpg",".jpeg":"jpg",".png":"png",".bmp":"bmp"}[f.suffix.lower()]
                files.append({"kind":kind,"id":str(row["id"]),"size":f.stat().st_size,"label":"Fotografía clínica"})
            except (OSError,KeyError):
                problems.append("Falta una fotografía original en Recepción")
        for kind,did in refs:
            d=catalog.get((kind,did))
            if not d:
                problems.append("Un documento vinculado ya no está disponible en la ficha")
                continue
            if kind not in TYPES:
                problems.append("Hay un tipo de documento aún no admitido en el portal")
                continue
            files.append({"kind":kind,"id":did,"size":None,"label":str(d.get("label") or kind)[:100]})
        total=sum(f["size"] or 0 for f in files)
        images_bytes=sum(f["size"] or 0 for f in files if f["kind"] in ("jpg","png","bmp"))
        # ZIP del estudio + ZIP de fotos: conservatively count duplicated bytes.
        known_minimum=2*total+images_bytes
        if len(files)+1+bool(images)>MAX_FILES or any((f["size"] or 0)>MAX_FILE for f in files) or total>=MAX_FILE:
            problems.append("El estudio completo excede el tamaño o cantidad admitidos por el portal")
        if not files:
            problems.append("No hay archivos disponibles para entregar")
        return {"study_id":sid,"title":studies.STUDY_TYPES[study["study_type"]],
                "performed_at":study["performed_at"],"files":files,
                "known_bytes":total,"minimum_with_zips":known_minimum,
                "pdf_sizes_pending":sum(f["size"] is None for f in files),
                "problems":problems}

    @app.get("/api/clinical-delivery/patients/{pid}/study/{sid}/prepare")
    def prepare_study(pid:int,sid:str,request:Request,db=core.Depends(core.get_db),user=core.Depends(core.current_user)):
        from clinical_video_library import _require_reception_loopback
        _require_reception_loopback(request)
        patient=delivery._patient(db,pid)
        data=inventory(pid,sid)
        data["phone"]=delivery._phone(patient)
        data["name"]=" ".join(str(patient.nombre or "").split())
        data["previous_delivery"]=previous_attempt(delivery,pid,sid)
        data["ready"]=worker_ready(delivery) and not data["problems"] and not data["previous_delivery"]
        data["selection_digest"]=selection_digest(data)
        data["template"]="_entrega_estudio_clinico_v2"
        data["language"]="es_EC"
        data["activation_status"]="ready_for_manual_send" if data["ready"] else "check_configuration_or_existing_delivery"
        data["r2_budget_bytes"]=delivery._R2_TOTAL_BUDGET
        data["r2_video_budget_bytes"]=delivery._R2_VIDEO_BUDGET
        return {"ok":True,**data}

    @app.post("/api/clinical-delivery/patients/{pid}/study/{sid}/manage")
    def manage_study(pid:int,sid:str,request:Request,payload:dict,db=core.Depends(core.get_db),user=core.Depends(core.current_user)):
        from clinical_video_library import _require_reception_loopback,_db,_backup_copy,_local_file,_image_file
        _require_reception_loopback(request)
        delivery._patient(db,pid)
        action=payload.get("action")
        if action not in ("revoke","delete") or payload.get("confirmed") is not True or not re.fullmatch(r"[a-f0-9]{32}",sid):
            raise core.HTTPException(400,"Confirma la acción sobre este estudio")
        clinical_id,_,conn=delivery._linked_patient(pid)
        conn.close()
        lock=(pid,"study",sid)
        with delivery._MUTEX:
            if lock in delivery._BUSY:raise core.HTTPException(409,"Ya hay una operación en este estudio")
            delivery._BUSY.add(lock)
        try:
            with _db() as index:
                if not index.execute("SELECT 1 FROM clinical_studies WHERE id=? AND clinical_patient_id=?",(sid,clinical_id)).fetchone():
                    raise core.HTTPException(404,"Estudio no pertenece a esta ficha")
            removed=revoke_attempt(delivery,pid,sid)
            if action=="revoke":return {"ok":True,"removed_objects":removed}
            # Delete grouping, not the medical originals. Documents stay in their original chart.
            with _db() as index:
                index.execute("BEGIN IMMEDIATE")
                row=index.execute("""SELECT v.* FROM clinical_study_videos m JOIN videos v
                    ON v.id=m.video_id AND v.clinical_patient_id=m.clinical_patient_id
                    WHERE m.study_id=? AND m.clinical_patient_id=? LIMIT 1""",(sid,clinical_id)).fetchone()
                photo=index.execute("SELECT * FROM clinical_images WHERE study_id=? AND clinical_patient_id=? LIMIT 1",(sid,clinical_id)).fetchone()
                index.execute("DELETE FROM clinical_study_documents WHERE study_id=? AND clinical_patient_id=?",(sid,clinical_id))
                index.execute("DELETE FROM clinical_study_videos WHERE study_id=? AND clinical_patient_id=?",(sid,clinical_id))
                index.execute("UPDATE clinical_images SET study_id=NULL WHERE study_id=? AND clinical_patient_id=?",(sid,clinical_id))
                if index.execute("DELETE FROM clinical_studies WHERE id=? AND clinical_patient_id=?",(sid,clinical_id)).rowcount!=1:
                    raise core.HTTPException(409,"El estudio cambió")
            backup=False
            try:
                if row:backup=_backup_copy(row,_local_file(row))
                elif photo:backup=_backup_copy(photo,_image_file(photo)[0])
            except (OSError,ValueError,core.HTTPException):pass
            return {"ok":True,"removed_objects":removed,"originals_preserved":True,"backup":backup}
        finally:
            with delivery._MUTEX:delivery._BUSY.discard(lock)

    @app.get("/api/clinical-delivery/patients/{pid}/study/{sid}/progress/{job}")
    def study_progress(pid:int,sid:str,job:str,request:Request,user=core.Depends(core.current_user)):
        from clinical_video_library import _require_reception_loopback
        from fastapi.responses import JSONResponse
        _require_reception_loopback(request)
        if not re.fullmatch(r"[a-f0-9]{32}",job):
            raise core.HTTPException(400,"Identificador de progreso inválido")
        data=_progress_read(_progress_key(user,pid,sid,job))
        if data is None:data={"stage":"preparando","total_bytes":0,"sent_bytes":0,"verified_bytes":0,"done":False}
        return JSONResponse({"ok":True,**data},headers={"Cache-Control":"no-store"})

    @app.post("/api/clinical-delivery/patients/{pid}/study/{sid}/send")
    def send_study(pid:int,sid:str,request:Request,payload:dict,db=core.Depends(core.get_db),user=core.Depends(core.current_user)):
        from clinical_video_library import _require_reception_loopback
        _require_reception_loopback(request)
        if not worker_ready(delivery):
            raise core.HTTPException(503,"Comprueba conexión de WhatsApp, Cloudflare y Neón")
        patient=delivery._patient(db,pid)
        approval=delivery.DeliverDocument(document_id=sid,kind="study",confirmed_phone=str(payload.get("confirmed_phone") or ""),
            identity_confirmed=payload.get("identity_confirmed") is True,consent_confirmed=payload.get("consent_confirmed") is True)
        job=str(payload.get("progress_id") or "")
        if not job:
            return deliver(delivery,pid,sid,patient,user,approval,inventory,str(payload.get("selection_digest") or ""))
        if not re.fullmatch(r"[a-f0-9]{32}",job):
            raise core.HTTPException(400,"Identificador de progreso inválido")
        key=_progress_key(user,pid,sid,job)
        if not _progress_start(key):
            raise core.HTTPException(409,"Esta solicitud de entrega ya existe")
        def update(**values):_progress_update(key,**values)
        try:
            result=deliver(delivery,pid,sid,patient,user,approval,inventory,str(payload.get("selection_digest") or ""),progress=update)
            update(stage="aceptado" if result.get("accepted") else "incierto",done=True)
            return result
        except Exception:
            update(stage="error",done=True)
            raise
