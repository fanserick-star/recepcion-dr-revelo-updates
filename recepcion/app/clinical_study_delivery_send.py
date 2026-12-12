"""Manual live study delivery using the approved image template and local originals."""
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
    status=d._setup()
    return bool(status["ready_r2"] and status["ready_whatsapp"] and status["clinical_delivery_enabled"])

def worker_ready(d):
    if not locally_enabled(d):
        return False
    try:
        request=urllib.request.Request(WORKER+"status",headers={"Accept":"application/json","User-Agent":"curl/8.10.1"})
        with urllib.request.urlopen(request,timeout=8) as r:
            status=json.loads(r.read(2048))
            return status.get("enabled") is True and status.get("direct_access_version")==2
    except Exception:
        return False

def worker_request(d,phone,slug,operation,name=None):
    # Separate hash domain prevents use of a normal clinical capability at this route.
    token=secrets.token_urlsafe(32)
    digest=hashlib.sha256(token.encode()).hexdigest()
    recipient=hashlib.sha256((token+"|"+phone+"|"+slug+"|"+operation+"|"+(name or "")).encode()).hexdigest()
    with d.core.CloudSessionLocal() as session:
        session.execute(d.core.text("""INSERT INTO whatsapp_cloud.clinical_delivery_caps
            (token_hash,recipient_hash,mode,expires_at) VALUES (:t,:r,'patient',now()+interval '120 seconds')"""),{"t":digest,"r":recipient})
        session.commit()
    payload={"token":token,"phone":phone,"slug":slug}
    if name is not None:payload["name"]=name
    request=urllib.request.Request(WORKER+operation,data=json.dumps(payload).encode(),headers={
        "Content-Type":"application/json","Accept":"application/json","User-Agent":"curl/8.10.1"},method="POST")
    try:
        with urllib.request.urlopen(request,timeout=75) as r:
            return json.loads(r.read(4096))
    except urllib.error.HTTPError as exc:
        try:
            result=json.loads(exc.read(4096))
            if isinstance(result,dict) and (result.get("no_send") is True or result.get("uncertain") is True):
                return result
        except (ValueError,TypeError,OSError):pass
        raise RuntimeError("Resultado de entrega no confirmado") from None

def safe_diagnostic(result):
    """Only bounded numeric provider errors and known transport categories."""
    if not isinstance(result,dict):return ""
    parts=[]
    for key,label in (("meta_http","HTTP"),("meta_code","Meta"),("meta_subcode","Subcódigo")):
        value=result.get(key)
        if type(value) is int and 0<value<10000000:parts.append(f"{label} {value}")
    transport=result.get("transport_error")
    if transport=="timeout":parts.append("Tiempo de respuesta agotado")
    elif transport=="network_or_response":parts.append("Error de conexión o respuesta")
    return " · ".join(parts)

def ledger(d):
    d.AUDIT_DB.parent.mkdir(parents=True,exist_ok=True)
    conn=sqlite3.connect(d.AUDIT_DB,timeout=10)
    conn.execute("""CREATE TABLE IF NOT EXISTS study_delivery_attempts(
        patient_id INTEGER NOT NULL,study_id TEXT NOT NULL,slug TEXT NOT NULL,
        expires_at TEXT NOT NULL,status TEXT NOT NULL,access_code TEXT,PRIMARY KEY(patient_id,study_id))""")
    columns={r[1] for r in conn.execute("PRAGMA table_info(study_delivery_attempts)")}
    if "access_code" not in columns:conn.execute("ALTER TABLE study_delivery_attempts ADD COLUMN access_code TEXT")
    if "diagnostic" not in columns:conn.execute("ALTER TABLE study_delivery_attempts ADD COLUMN diagnostic TEXT")
    conn.commit()
    return conn

def previous_attempt(d,pid,sid):
    from contextlib import closing
    with closing(ledger(d)) as conn,conn:
        row=conn.execute("SELECT status,expires_at,access_code,diagnostic FROM study_delivery_attempts WHERE patient_id=? AND study_id=?",(pid,sid)).fetchone()
        if not row:return None
        if datetime.fromisoformat(row[1])<=datetime.now(timezone.utc):
            conn.execute("DELETE FROM study_delivery_attempts WHERE patient_id=? AND study_id=?",(pid,sid))
            return None
        return {"status":row[0],"expires_at":row[1],"access_code":row[2] or "","diagnostic":row[3] or ""}


def clear_attempt(d,pid,sid):
    from contextlib import closing
    with closing(ledger(d)) as conn,conn:
        conn.execute("DELETE FROM study_delivery_attempts WHERE patient_id=? AND study_id=?",(pid,sid))


def _study_r2_keys(d,slug):
    """List only the opaque prefix from the local trusted ledger, never a client path."""
    import re
    import xml.etree.ElementTree as ET
    if not isinstance(slug,str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}",slug):
        raise ValueError("Identificador de entrega inválido")
    prefix="clinical-temp/studies/"+slug+"/"
    keys=[]
    token=None
    seen=set()
    for _ in range(10):
        query={"list-type":"2","prefix":prefix,"max-keys":"1000"}
        if token:query["continuation-token"]=token
        with urllib.request.urlopen(d._r2_list_request(query),timeout=25) as response:
            raw=response.read(4*1024*1024+1)
        if len(raw)>4*1024*1024:raise ValueError("Listado R2 demasiado grande")
        root=ET.fromstring(raw)
        ns="{http://s3.amazonaws.com/doc/2006-03-01/}" if root.tag.startswith("{") else ""
        if root.tag!=ns+"ListBucketResult":raise ValueError("Listado R2 inválido")
        for item in root.findall(ns+"Contents"):
            key=item.findtext(ns+"Key","")
            if not key.startswith(prefix) or not re.fullmatch(r"(?:manifest\.json|[A-Za-z0-9_-]{43})",key[len(prefix):]):
                raise ValueError("Objeto no reconocido; limpieza cancelada")
            keys.append(key)
        truncated=root.findtext(ns+"IsTruncated","").lower()
        if truncated=="false":return keys
        token=root.findtext(ns+"NextContinuationToken","")
        if truncated!="true" or not token or token in seen:raise ValueError("Listado incompleto")
        seen.add(token)
    raise ValueError("Listado excede límite seguro")


def revoke_attempt(d,pid,sid):
    """Caller holds study lock. Retain ledger until exact prefix is verified empty."""
    from contextlib import closing
    with closing(ledger(d)) as conn:
        row=conn.execute("SELECT slug FROM study_delivery_attempts WHERE patient_id=? AND study_id=?",(pid,sid)).fetchone()
    if not row:return 0
    slug=row[0]
    try:
        keys=_study_r2_keys(d,slug)
        manifest="clinical-temp/studies/"+slug+"/manifest.json"
        if manifest in keys:d._delete_benchmark_r2(manifest)
        for key in keys:
            if key!=manifest:d._delete_benchmark_r2(key)
        if _study_r2_keys(d,slug):raise RuntimeError("Quedan objetos")
    except Exception:
        raise d.core.HTTPException(503,"No se pudo confirmar la limpieza en Cloudflare. Conservamos el registro; vuelve a intentar cancelar antes de reenviar.") from None
    clear_attempt(d,pid,sid)
    return len(keys)


def reserve(d,pid,sid,slug,expiry,code):
    from contextlib import closing
    with closing(ledger(d)) as conn,conn:
        conn.execute("BEGIN IMMEDIATE")
        if conn.execute("SELECT 1 FROM study_delivery_attempts WHERE patient_id=? AND study_id=?",(pid,sid)).fetchone():
            raise d.core.HTTPException(409,"Ya existe un intento de entrega. Verifica WhatsApp antes de repetir.")
        conn.execute("INSERT INTO study_delivery_attempts(patient_id,study_id,slug,expires_at,status,access_code) VALUES(?,?,?,?,?,?)",(pid,sid,slug,expiry,"dispatching",code))

def set_attempt(d,pid,sid,status,diagnostic=""):
    from contextlib import closing
    with closing(ledger(d)) as conn,conn:
        conn.execute("UPDATE study_delivery_attempts SET status=?,diagnostic=? WHERE patient_id=? AND study_id=?",(status,diagnostic,pid,sid))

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

def deliver(d,pid,sid,patient,user,approval,inventory,expected_digest,progress=None):
    progress=progress or (lambda **values:None)
    progress(stage='preparando')
    if not worker_ready(d):
        raise d.core.HTTPException(503,"Entrega conjunta desactivada")
    phone=d._guard(patient,approval)
    snapshot=inventory(pid,sid)
    if snapshot["problems"] or selection_digest(snapshot)!=expected_digest:
        raise d.core.HTTPException(409,"Cambió el estudio. Revisa la selección de nuevo.")
    if previous_attempt(d,pid,sid):
        raise d.core.HTTPException(409,"Este estudio tiene una entrega vigente. Consulta el código y verifica WhatsApp.")
    lock=(pid,"study",sid)
    with d._MUTEX:
        if lock in d._BUSY:raise d.core.HTTPException(409,"Ya se está preparando este estudio")
        d._BUSY.add(lock)
    uploaded=[];dispatch_started=False
    try:
        with tempfile.TemporaryDirectory(prefix="revelo_study_") as directory:
            temp=Path(directory)
            progress(stage='originales')
            originals=source_files(d,pid,snapshot,temp)
            progress(stage='zip')
            files=add_zips(d,originals,temp)
            date=datetime.fromisoformat(snapshot["performed_at"].replace("Z","+00:00")).astimezone(d.TZ).date().isoformat()
            title=snapshot["title"] if snapshot["title"] in ("Cistoscopia","Ecografía") else "Estudio clínico"
            plan=prepare_manifest(title,date,files,int(time.time()),direct=True)
            manifest=plan["manifest"];slug=manifest["slug"];expiry=datetime.fromtimestamp(manifest["expires_epoch"],timezone.utc).isoformat()
            # Exact template check with no media upload until it is verified.
            progress(stage='plantilla')
            try:check=worker_request(d,phone,slug,"check")
            except Exception:check={}
            if not (check.get("approved") is True and check.get("header_ready") is True):
                errors={"template_query_unavailable":"No se pudo consultar la plantilla en Meta", "template_not_verified_approved":"Meta no confirmó _entrega_estudio_clinico_v2 como aprobada", "approved_header_unavailable":"Meta no devolvió la imagen aprobada del encabezado"}
                raise d.core.HTTPException(503,errors.get(check.get("error"),"No se pudo comprobar la preparación de WhatsApp"))
            target=temp/"manifest.json";target.write_text(json.dumps(manifest,separators=(",",":")),encoding="utf-8")
            sizes=sum(f["size"] for f in files)+target.stat().st_size
            progress(stage='cupo',total_bytes=sizes,file_count=len(files)+1)
            try:used=d._r2_bucket_bytes()
            except Exception:raise d.core.HTTPException(503,"No se pudo verificar el espacio R2") from None
            if used+sizes>d._R2_TOTAL_BUDGET or used+sum(f["size"] for f in files if f["kind"]=="video")>d._R2_VIDEO_BUDGET:
                raise d.core.HTTPException(507,"El estudio completo y sus ZIP exceden el cupo preventivo de R2")
            # Individual guarded upload rechecks actual bucket use under the existing lock.
            paired=list(zip(files,manifest["files"]))
            paired.sort(key=lambda x:x[0]["kind"]!="video")
            sent=0
            progress(stage="subiendo",started=time.monotonic(),sent_bytes=0,verified_bytes=0)
            labels={"video":"Video original","jpg":"Fotografía","png":"Fotografía","bmp":"Fotografía",
                    "receta":"Receta médica","informe":"Informe médico","certificado":"Certificado",
                    "reposo":"Certificado de reposo","zip":"ZIP del estudio","fotos":"ZIP de fotografías"}
            for index,(f,record) in enumerate(paired,1):
                progress(stage="subiendo",file_index=index,file_label=labels.get(f["kind"],"Archivo"),
                         sent_bytes=sent,verified_bytes=sent)
                uploaded.append(record["key"])
                def transfer(written,total,base=sent):
                    progress(stage="confirmando" if written>=total else "subiendo",sent_bytes=base+min(written,total))
                d._upload_r2(f["path"],record["key"],record["mime"],progress_callback=transfer)
                progress(stage="confirmando",sent_bytes=sent+f["size"])
                d._verify_benchmark_r2(record["key"],f["size"])
                sent+=f["size"]
                progress(verified_bytes=sent,sent_bytes=sent)
            progress(stage='validando')
            if selection_digest(inventory(pid,sid))!=expected_digest:
                raise d.core.HTTPException(409,"El estudio cambió durante la preparación")
            with d.core.LocalSessionLocal() as local:
                current=d._patient(local,pid)
                if d._phone(current)!=phone:raise d.core.HTTPException(409,"El teléfono cambió")
            uploaded.append(plan["manifest_key"])
            progress(stage="subiendo",file_index=len(files)+1,file_label="Índice del portal")
            d._upload_r2(target,plan["manifest_key"],"application/json",progress_callback=lambda written,total:progress(stage="confirmando" if written>=total else "subiendo",sent_bytes=sent+min(written,total)))
            progress(stage="confirmando",sent_bytes=sizes)
            d._verify_benchmark_r2(plan["manifest_key"],target.stat().st_size)
            progress(stage="whatsapp",sent_bytes=sizes,verified_bytes=sizes)
            reserve(d,pid,sid,slug,expiry,plan["access_code"])
            dispatch_started=True
            name=" ".join(str(patient.nombre or "").split())[:180]
            result={}
            try:
                result=worker_request(d,phone,slug,"dispatch",name)
                mid=str(result.get("message_id") or "")
                if result.get("no_send") is True:
                    clear_attempt(d,pid,sid);dispatch_started=False
                    raise d.core.HTTPException(409,"WhatsApp rechazó el estudio. "+(safe_diagnostic(result) or str(result.get("error") or "Verifica configuración"))+". No se envió el mensaje.")
                if result.get("accepted_by_meta") is not True or not mid:raise RuntimeError("unconfirmed")
            except d.core.HTTPException:
                raise
            except Exception:
                diagnostic=safe_diagnostic(result) or "No se obtuvo una respuesta concluyente de WhatsApp"
                set_attempt(d,pid,sid,"uncertain",diagnostic)
                return {"ok":True,"accepted":False,"uncertain":True,"diagnostic":diagnostic,"access_code":plan["access_code"],"expires_at":expiry}
            try:set_attempt(d,pid,sid,"accepted")
            except Exception:pass
            try:d._audit(pid,"study",sid,mid,expiry,str(getattr(user,"username","recepcion")))
            except Exception:pass
            return {"ok":True,"accepted":True,"expires_at":expiry,"access_code":plan["access_code"]}
    finally:
        if not dispatch_started:
            if uploaded:progress(stage="limpiando")
            for key in reversed(uploaded):
                try:d._delete_benchmark_r2(key)
                except Exception:pass # private lifecycle remains the fallback
        with d._MUTEX:d._BUSY.discard(lock)
