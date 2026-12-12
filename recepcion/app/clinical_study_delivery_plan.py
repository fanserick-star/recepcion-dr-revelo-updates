"""Pure contract for temporary study delivery. No patient reads or upload."""
import hashlib
import re
import secrets
from datetime import date

TYPES={"video":"video/mp4","jpg":"image/jpeg","png":"image/png","bmp":"image/bmp",
       "informe":"application/pdf","receta":"application/pdf","certificado":"application/pdf","reposo":"application/pdf","zip":"application/zip","fotos":"application/zip"}
BASE="https://dr-revelo-whatsapp-cloud.drrevelo.workers.dev/estudio/"
_ID=re.compile(r"[A-Za-z0-9_-]{32,64}")

def prepare_manifest(title, performed_at, files, now, *, direct=False):
    """Input must already have been verified against the same patient by Reception.
    IDs/keys are freshly generated, never names, cédulas, filenames or clinical IDs.
    Do not publish a manifest until every file has been uploaded and verified.
    """
    if title not in ("Cistoscopia","Ecografía","Estudio clínico"):
        raise ValueError("Tipo de estudio inválido")
    if date.fromisoformat(performed_at).isoformat()!=performed_at:
        raise ValueError("Fecha inválida")
    if not isinstance(now,int) or isinstance(now,bool) or now<=0:
        raise ValueError("Fecha inválida")
    if not isinstance(files,list) or not 1<=len(files)<=125:
        raise ValueError("Cantidad de archivos inválida")
    slug,code=secrets.token_urlsafe(32),secrets.token_urlsafe(32)
    out=[]
    for file in files:
        kind,size=file["kind"],file["size"]
        if kind not in TYPES or not isinstance(size,int) or isinstance(size,bool) or not 1<=size<=2*1024**3:
            raise ValueError("Archivo no admitido")
        fid=secrets.token_urlsafe(32)
        out.append({"id":fid,"kind":kind,"mime":TYPES[kind],"size":size,
                    "key":"clinical-temp/studies/"+slug+"/"+fid})
    manifest={"version":1,"slug":slug,"title":title,"date":performed_at,
              "expires_epoch":now+7*86400,"revoked":False,
              "access_digest":hashlib.sha256((slug+"|"+code).encode()).hexdigest(),"files":out}
    if direct:
        manifest.update(version=2,access_mode="direct")
        manifest.pop("access_digest")
        code=""
    return {"manifest":manifest,"manifest_key":"clinical-temp/studies/"+slug+"/manifest.json",
            "url":BASE+slug,"access_code":code}

def template_components(name, expiry, slug, media_id):
    """Exact approved Ecuador image template; no send action."""
    if not isinstance(media_id,str) or not re.fullmatch(r"\d{8,32}",media_id):
        raise ValueError("ID de imagen inválido")
    if not isinstance(slug,str) or not _ID.fullmatch(slug):
        raise ValueError("Identificador inválido")
    if not all(isinstance(x,str) and 1<=len(x)<=180 for x in (name,expiry)):
        raise ValueError("Variables inválidas")
    return {"name":"_entrega_estudio_clinico_v2","language":{"code":"es_EC"},
            "components":[{"type":"header","parameters":[{"type":"image","image":{"id":media_id}}]}, {"type":"body","parameters":[{"type":"text","text":name},{"type":"text","text":expiry}]},
                          {"type":"button","sub_type":"url","index":"0","parameters":[{"type":"text","text":slug}]}]}
