"""Draft live pipeline. Independent activation, exact approval, no automatic retry."""
import hashlib
import json
import secrets
import sqlite3
import tempfile
import time
import urllib.request
import urllib.error
import zipfile
import shutil
from datetime import datetime, timezone
from pathlib import Path

from clinical_study_delivery_plan import prepare_manifest,TYPES

WORKER="https://dr-revelo-whatsapp-cloud.drrevelo.workers.dev/clinical/study/"
MAX=2*1024**3

def selection_digest(data):
    return hashlib.sha256(json.dumps({"study_id":data["study_id"],"performed_at":data["performed_at"],
        "files":[(f["kind"],f["id"],f["size"]) for f in data["files"]]},sort_keys=True,separators=(",",":")).encode()).hexdigest()

def locally_enabled(d):
    return d._clinical_setting("CLINICAL_STUDY_LIVE_ENABLED")=="1" and bool(d._setup()["ready_r2"] and d._setup()["ready_whatsapp"] and d._setup()["clinical_delivery_enabled"])

def worker_ready(d):
    if not locally_enabled(d):
        return False
    try:
        request=urllib.request.Request(WORKER+"status",headers={"Accept":"application/json","User-Agent":"curl/8.10.1"})
        with urllib.request.urlopen(request,timeout=8) as r:
            return json.loads(r.read(2048)).get("enabled") is True
    except Exception:
        return False

def worker_request(d,phone,slug,operation,name=None):
    # Separate hash domain prevents use of a normal clinical capability at this route.
    token=secrets.token_urlsafe(32)
    digest=hashlib.sha256(token.encode()).hexdigest()
    recipient=hashlib.sha256((token+"|"+phone+"|"+slug+"|"+operation).encode()).hexdigest()
    with d.core.CloudSessionLocal() as session:
        session.execute(d.core.text("""INSERT INTO whatsapp_cloud.clinical_delivery_caps
            (token_hash,recipient_hash,mode,expires_at) VALUES (:t,:r,'patient',now()+interval '120 seconds')"""),{"t":digest,"r":recipient})
        session.commit()
    payload={"token":token,"phone":phone,"slug":slug}
    if name is not None:payload["name"]=name
    request=urllib.request.Request(WORKER+operation,data=json.dumps(payload).encode(),headers={
        "Content-Type":"application/json","Accept":"application/json","User-Agent":"curl/8.10.1"},method="POST")
    with urllib.request.urlopen(request,timeout=30) as r:
        return json.loads(r.read(4096))

def ledger(d):
    d.AUDIT_DB.parent.mkdir(parents=True,exist_ok=True)
    conn=sqlite3.connect(d.AUDIT_DB,timeout=10)
    conn.execute("""CREATE TABLE IF NOT EXISTS study_delivery_attempts(
        patient_id INTEGER NOT NULL,study_id TEXT NOT NULL,slug TEXT NOT NULL,
        expires_at TEXT NOT NULL,status TEXT NOT NULL,PRIMARY KEY(patient_id,study_id))""")
    return conn

def reserve(d,pid,sid,slug,expiry):
    from contextlib import closing
    with closing(ledger(d)) as conn,conn:
        conn.execute("BEGIN IMMEDIATE")
        if conn.execute("SELECT 1 FROM study_delivery_attempts WHERE patient_id=? AND study_id=?",(pid,sid)).fetchone():
            raise d.core.HTTPException(409,"Ya existe un intento de entrega. Verifica WhatsApp antes de repetir.")
        conn.execute("INSERT INTO study_delivery_attempts VALUES(?,?,?,?,?)",(pid,sid,slug,expiry,"dispatching"))

def set_attempt(d,pid,sid,status):
    from contextlib import closing
    with closing(ledger(d)) as conn,conn:
        conn.execute("UPDATE study_delivery_attempts SET status=? WHERE patient_id=? AND study_id=?",(status,pid,sid))

def source_files(d,pid,inventory,temp):
    from clinical_video_library import _row_by_id,_image_row,_local_file,_image_file
    clinical_id,_,conn=d._linked_patient(pid)
    conn.close()
    result=[]
    for i,member in enumerate(inventory["files"],1):
        kind,ident=member["kind"],member["id"]
        if kind=="video":
            row=_row_by_id(ident,clinical_id);source=_local_file(row)
        elif kind in ("jpg","png","bmp"):
            row=_image_row(ident,clinical_id);source,_=_image_file(row)
        else:
            row=None;source=temp/f"document-{i}.pdf"
            source.write_bytes(d._signed_pdf(pid,kind,ident))
        size=source.stat().st_size
        if not 1<=size<=MAX or (member["size"] is not None and member["size"]!=size):
            raise d.core.HTTPException(409,"Un archivo cambió o supera el límite")
        if row is not None:
            with source.open("rb") as f:
                if hashlib.file_digest(f,"sha256").hexdigest()!=row["sha256"]:
                    raise d.core.HTTPException(409,"No coincide la integridad del original")
        ext={"video":"mp4","jpg":"jpg","png":"png","bmp":"bmp"}.get(kind,"pdf")
        result.append({"kind":kind,"size":size,"path":source,"name":f"{kind}-{i}.{ext}"})
    return result

def add_zips(d,files,temp):
    total=sum(f["size"] for f in files)
    photos=[f for f in files if f["kind"] in ("jpg","png","bmp")]
    if total>=MAX or len(files)+1+bool(photos)>125:
        raise d.core.HTTPException(413,"Estudio demasiado grande para descarga conjunta")
    required=total+sum(f["size"] for f in photos)+128*1024**2
    if shutil.disk_usage(temp).free<required:
        raise d.core.HTTPException(507,"No hay espacio local para preparar el ZIP")
    result=list(files)
    for kind,members in [("zip",files),("fotos",photos)]:
        if not members:continue
        target=temp/(kind+".zip")
        with zipfile.ZipFile(target,"w",compression=zipfile.ZIP_STORED,allowZip64=True) as z:
            for f in members:z.write(f["path"],f["name"])
        size=target.stat().st_size
        if not 1<=size<=MAX:raise d.core.HTTPException(413,"ZIP demasiado grande")
        result.append({"kind":kind,"size":size,"path":target,"name":kind+".zip"})
    return result

def deliver(d,pid,sid,patient,user,approval,inventory,expected_digest):
    if not worker_ready(d):
        raise d.core.HTTPException(503,"Entrega conjunta desactivada")
    phone=d._guard(patient,approval)
    snapshot=inventory(pid,sid)
    if snapshot["problems"] or selection_digest(snapshot)!=expected_digest:
        raise d.core.HTTPException(409,"Cambió el estudio. Revisa la selección de nuevo.")
    from contextlib import closing
    with closing(ledger(d)) as conn:
        if conn.execute("SELECT 1 FROM study_delivery_attempts WHERE patient_id=? AND study_id=?",(pid,sid)).fetchone():
            raise d.core.HTTPException(409,"Ya existe un intento; revisa WhatsApp y el registro")
    lock=(pid,"study",sid)
    with d._MUTEX:
        if lock in d._BUSY:raise d.core.HTTPException(409,"Ya se está preparando este estudio")
        d._BUSY.add(lock)
    uploaded=[];dispatch_started=False
    try:
        with tempfile.TemporaryDirectory(prefix="revelo_study_") as directory:
            temp=Path(directory)
            files=add_zips(d,source_files(d,pid,snapshot,temp),temp)
            date=datetime.fromisoformat(snapshot["performed_at"]).astimezone(d.TZ).date().isoformat()
            title=snapshot["title"] if snapshot["title"] in ("Cistoscopia","Ecografía") else "Estudio clínico"
            plan=prepare_manifest(title,date,files,int(time.time()))
            manifest=plan["manifest"];slug=manifest["slug"];expiry=datetime.fromtimestamp(manifest["expires_epoch"],timezone.utc).isoformat()
            # Exact template check with no media upload until it is verified.
            try:approved=worker_request(d,phone,slug,"check").get("approved") is True
            except Exception:approved=False
            if not approved:raise d.core.HTTPException(503,"Meta no confirmó la plantilla aprobada")
            target=temp/"manifest.json";target.write_text(json.dumps(manifest,separators=(",",":")),encoding="utf-8")
            sizes=sum(f["size"] for f in files)+target.stat().st_size
            try:used=d._r2_bucket_bytes()
            except Exception:raise d.core.HTTPException(503,"No se pudo verificar el espacio R2") from None
            if used+sizes>d._R2_TOTAL_BUDGET or used+sum(f["size"] for f in files if f["kind"]=="video")>d._R2_VIDEO_BUDGET:
                raise d.core.HTTPException(507,"El estudio completo y sus ZIP exceden el cupo preventivo de R2")
            # Individual guarded upload rechecks actual bucket use under the existing lock.
            paired=list(zip(files,manifest["files"]))
            paired.sort(key=lambda x:x[0]["kind"]!="video")
            for f,record in paired:
                uploaded.append(record["key"])
                d._upload_r2(f["path"],record["key"],record["mime"])
                d._verify_benchmark_r2(record["key"],f["size"])
            if selection_digest(inventory(pid,sid))!=expected_digest:
                raise d.core.HTTPException(409,"El estudio cambió durante la preparación")
            with d.core.LocalSessionLocal() as local:
                current=d._patient(local,pid)
                if d._phone(current)!=phone:raise d.core.HTTPException(409,"El teléfono cambió")
            uploaded.append(plan["manifest_key"])
            d._upload_r2(target,plan["manifest_key"],"application/json")
            d._verify_benchmark_r2(plan["manifest_key"],target.stat().st_size)
            reserve(d,pid,sid,slug,expiry)
            dispatch_started=True
            name=" ".join(str(patient.nombre or "").split())[:180]
            try:
                result=worker_request(d,phone,slug,"dispatch",name)
                mid=str(result.get("message_id") or "")
                if result.get("accepted_by_meta") is not True or not mid:raise RuntimeError("unconfirmed")
            except Exception:
                set_attempt(d,pid,sid,"uncertain")
                return {"ok":True,"accepted":False,"uncertain":True,"access_code":plan["access_code"],"expires_at":expiry}
            set_attempt(d,pid,sid,"accepted")
            try:d._audit(pid,"study",sid,mid,expiry,str(getattr(user,"username","recepcion")))
            except Exception:pass
            return {"ok":True,"accepted":True,"expires_at":expiry,"access_code":plan["access_code"]}
    finally:
        if not dispatch_started:
            for key in reversed(uploaded):
                try:d._delete_benchmark_r2(key)
                except Exception:pass # private lifecycle remains the fallback
        with d._MUTEX:d._BUSY.discard(lock)
