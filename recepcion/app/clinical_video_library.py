"""Private videocystoscopy library on the Reception PC; no cloud video storage.

Only Reception can attach an original MP4 to an already verified clinical
patient. Historia can catalogue/play via LAN with a separate shared HMAC,
without modifying patient links or copying video into Historia or Neon.
"""
from __future__ import annotations

import hashlib
import hmac
import ipaddress
import os
import re
import secrets
import shutil
import sqlite3
import tempfile
import time
from datetime import datetime, timezone
from contextlib import contextmanager, closing
from pathlib import Path

import core_runtime as core
import clinical_study_index as studies
from fastapi import Request
from fastapi.responses import FileResponse, StreamingResponse, Response

app = core.app
BASE = Path(core.DATA_DIR).resolve() / "clinical_videos"
STORE = BASE / "objects"
INDEX = BASE / "library.sqlite3"
MAX_VIDEO = 2 * 1024 * 1024 * 1024
CHUNK = 1024 * 1024
_UUID = re.compile(r"^[A-Za-z0-9_-]{1,100}$")
_FILENAME = re.compile(r"[^a-zA-Z0-9_. -]")

@contextmanager
def _db():
    BASE.mkdir(parents=True, exist_ok=True)
    STORE.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(str(INDEX), timeout=20)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA busy_timeout=20000")
    db.execute("""CREATE TABLE IF NOT EXISTS videos(
        id TEXT PRIMARY KEY,
        reception_patient_id TEXT NOT NULL,
        clinical_patient_id TEXT NOT NULL,
        filename TEXT NOT NULL,
        stored_name TEXT NOT NULL UNIQUE,
        sha256 TEXT NOT NULL,
        size_bytes INTEGER NOT NULL,
        recorded_at TEXT NOT NULL,
        imported_at TEXT NOT NULL,
        archived_at TEXT,
        UNIQUE(clinical_patient_id,sha256)
    )""")
    db.execute("CREATE INDEX IF NOT EXISTS ix_videos_clinical ON videos(clinical_patient_id,recorded_at DESC)")
    studies.init_schema(db)
    db.execute("""CREATE TABLE IF NOT EXISTS clinical_images(
        id TEXT PRIMARY KEY, clinical_patient_id TEXT NOT NULL,
        stored_name TEXT NOT NULL UNIQUE, sha256 TEXT NOT NULL,
        size_bytes INTEGER NOT NULL, recorded_at TEXT NOT NULL,
        study_id TEXT, UNIQUE(clinical_patient_id,sha256)
    )""")
    db.execute("CREATE INDEX IF NOT EXISTS ix_images_patient ON clinical_images(clinical_patient_id,recorded_at)")
    if "archived_at" not in {r[1] for r in db.execute("PRAGMA table_info(clinical_images)")}:
        try:
            db.execute("ALTER TABLE clinical_images ADD COLUMN archived_at TEXT")
        except sqlite3.OperationalError:
            if "archived_at" not in {r[1] for r in db.execute("PRAGMA table_info(clinical_images)")}:
                raise
    db.commit()
    try:
        with db:
            yield db
    finally:
        db.close()

def _safe_row(row):
    return {
        "id": str(row["id"]), "recorded_at": str(row["recorded_at"]),
        "size_bytes": int(row["size_bytes"]),
        "backup": _has_backup(row),
    }

def _local_file(row):
    stored = str(row["stored_name"])
    if not re.fullmatch(r"[0-9a-f]{32}\.mp4", stored):
        raise FileNotFoundError("Ruta del video inválida")
    file = (STORE / stored).resolve()
    if not file.is_relative_to(STORE.resolve()) or not file.is_file():
        raise FileNotFoundError("Video no disponible en la PC de Recepción")
    if file.stat().st_size != int(row["size_bytes"]):
        raise FileNotFoundError("El tamaño del original cambió")
    return file

def _backup_path(row):
    dest = str(os.getenv("CLINICAL_VIDEO_BACKUP_DIR", "")).strip()
    if not dest:
        return None
    folder = Path(dest).expanduser().resolve()
    if folder == BASE or folder.is_relative_to(BASE):
        return None
    return folder / str(row["stored_name"])

def _has_backup(row):
    path = _backup_path(row)
    try:
        return bool(path and path.is_file() and path.stat().st_size == int(row["size_bytes"])
                    and (path.parent / "library.sqlite3").is_file())
    except OSError:
        return False

def _backup_copy(row, source):
    dest = _backup_path(row)
    if dest is None:
        return False
    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        already_copied = False
        if dest.is_file() and dest.stat().st_size == int(row["size_bytes"]):
            with dest.open("rb") as check:
                already_copied = hmac.compare_digest(
                    hashlib.file_digest(check, "sha256").hexdigest(), row["sha256"])
        temp = dest.with_name(dest.name + "." + secrets.token_hex(4) + ".part")
        try:
            if not already_copied:
                with source.open("rb") as src, temp.open("xb") as target:
                    shutil.copyfileobj(src, target, CHUNK)
                    target.flush()
                    os.fsync(target.fileno())
                with temp.open("rb") as check:
                    backup_hash = hashlib.file_digest(check, "sha256").hexdigest()
                if backup_hash != row["sha256"]:
                    raise OSError("Backup checksum mismatch")
                os.replace(temp, dest)
            # A backup without the patient-to-file index is not recoverable.
            # Use SQLite's online backup API; never copy an open WAL file.
            index_tmp = dest.parent / ("library.sqlite3." + secrets.token_hex(5) + ".part")
            try:
                with closing(sqlite3.connect(str(INDEX), timeout=20)) as original:
                    with closing(sqlite3.connect(str(index_tmp), timeout=20)) as copy:
                        original.backup(copy)
                os.replace(index_tmp, dest.parent / "library.sqlite3")
            finally:
                index_tmp.unlink(missing_ok=True)
            return True
        finally:
            temp.unlink(missing_ok=True)
    except (OSError, ValueError):
        return False

def _secret():
    # Reuse ONLY the independent clinical-delivery LAN secret; never turn-token
    # or appointment WhatsApp credentials.
    from clinical_delivery import _clinical_setting
    return _clinical_setting("CLINICAL_DELIVERY_LAN_SECRET")

def _verify_lan(request: Request, action, clinical_id, video_id):
    try:
        address = ipaddress.ip_address(str(request.client.host))
        if not (address.is_private or address.is_loopback):
            raise ValueError("not a private LAN client")
        stamp = str(request.query_params.get("ts") or "")
        proof = str(request.query_params.get("proof") or "")
        key = _secret()
        if not key or len(key) < 32 or not stamp.isascii() or not stamp.isdigit():
            raise ValueError("invalid authorization")
        if abs(int(time.time()) - int(stamp)) > 90:
            raise ValueError("expired authorization")
        if not _UUID.fullmatch(clinical_id) or (video_id != "-" and not _UUID.fullmatch(video_id)):
            raise ValueError("invalid identifier")
        payload = f"{action}|{clinical_id}|{video_id}|{stamp}"
        expected = hmac.new(key.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, proof):
            raise ValueError("invalid authorization")
    except (ValueError, AttributeError, TypeError):
        raise core.HTTPException(403, "Acceso clínico LAN no autorizado") from None

def _records(clinical_id):
    with _db() as conn:
        rows = conn.execute("""SELECT * FROM videos
            WHERE clinical_patient_id=? AND archived_at IS NULL
            ORDER BY recorded_at DESC, imported_at DESC LIMIT 150""", (clinical_id,)).fetchall()
        groups = {v['id']: {'id': s['id'], 'title': s['title'], 'performed_at': s['performed_at']} for s in studies.list_studies(conn, clinical_id) for v in s['videos']}
    results = []
    for row in rows:
        try:
            _local_file(row)
        except (FileNotFoundError, OSError):
            continue
        item = _safe_row(row)
        if item['id'] in groups:
            item['study'] = groups[item['id']]
        results.append(item)
    return results

def _row_by_id(video_id, clinical_id):
    with _db() as conn:
        row = conn.execute("""SELECT * FROM videos
            WHERE id=? AND clinical_patient_id=? AND archived_at IS NULL""",
            (video_id, clinical_id)).fetchone()
    if not row:
        raise core.HTTPException(404, "Videocistoscopía no encontrada en esta ficha")
    return row

@app.post("/api/clinical-videos/patients/{pid}/import")
async def import_video(pid: int, request: Request, filename: str = "Videocistoscopia.mp4",
                       recorded_at: str = "", db=core.Depends(core.get_db),
                       user=core.Depends(core.current_user)):
    from clinical_delivery import _linked_patient, _patient
    _patient(db, pid)
    clinical_id, reception_id, conn = _linked_patient(pid)
    conn.close()
    filename = _FILENAME.sub("_", Path(filename.replace("\\", "/")).name)[:120]
    if not filename.lower().endswith(".mp4"):
        raise core.HTTPException(415, "Solo se admiten archivos originales MP4")
    if "video/mp4" not in request.headers.get("content-type", "").lower():
        raise core.HTTPException(415, "El archivo debe ser MP4")
    if not recorded_at:
        recorded_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    else:
        try:
            datetime.fromisoformat(recorded_at.replace("Z", "+00:00"))
        except ValueError:
            raise core.HTTPException(400, "Fecha de grabación inválida")
    STORE.mkdir(parents=True, exist_ok=True)
    fd, part_name = tempfile.mkstemp(prefix=".import-", suffix=".part", dir=STORE)
    total = 0
    digest = hashlib.sha256()
    try:
        with os.fdopen(fd, "wb") as out:
            async for piece in request.stream():
                if not piece:
                    continue
                total += len(piece)
                if total > MAX_VIDEO:
                    raise core.HTTPException(413, "El video supera el límite de 2 GB")
                digest.update(piece)
                out.write(piece)
            out.flush()
            os.fsync(out.fileno())
        with open(part_name, "rb") as probe:
            header = probe.read(32)
        if total < 1024 or header[4:8] != b"ftyp":
            raise core.HTTPException(415, "El archivo no tiene una cabecera MP4 válida")
        sha = digest.hexdigest()
        with open(part_name,"rb") as verify:
            if hashlib.file_digest(verify,"sha256").hexdigest()!=sha:
                raise core.HTTPException(409,"La copia local no coincide con el archivo leído")
        with _db() as index:
            existing = index.execute("""SELECT * FROM videos
                WHERE clinical_patient_id=? AND sha256=?""", (clinical_id, sha)).fetchone()
            if existing:
                # Never create duplicates; importing an archived duplicate does
                # not unarchive it without explicit operator decision.
                return {"ok": True, "duplicate": True, "video": _safe_row(existing)}
            video_id = secrets.token_hex(16)
            stored_name = secrets.token_hex(16) + ".mp4"
            path = STORE / stored_name
            os.replace(part_name, path)
            try:
                index.execute("""INSERT INTO videos
                    (id,reception_patient_id,clinical_patient_id,filename,stored_name,
                     sha256,size_bytes,recorded_at,imported_at)
                    VALUES(?,?,?,?,?,?,?,?,?)""",
                    (video_id, reception_id, clinical_id, filename, stored_name, sha,
                     total, recorded_at, datetime.now(timezone.utc).isoformat()))
                index.commit()
            except Exception:
                path.unlink(missing_ok=True)
                raise
            row = index.execute("SELECT * FROM videos WHERE id=?", (video_id,)).fetchone()
        backup = _backup_copy(row, path)
        return {"ok": True, "duplicate": False, "video": _safe_row(row),
                "backup": backup,
                "message": "Video original archivado en Recepción sin subirlo a internet"}
    finally:
        Path(part_name).unlink(missing_ok=True)

_IMAGE_TYPES = {".jpg":"image/jpeg", ".jpeg":"image/jpeg", ".png":"image/png", ".bmp":"image/bmp"}
MAX_IMAGE = 25 * 1024 * 1024

def _image_file(row):
    name = str(row["stored_name"])
    if not re.fullmatch(r"[0-9a-f]{32}\.(jpg|jpeg|png|bmp)", name):
        raise FileNotFoundError("Imagen inválida")
    path = (STORE / name).resolve()
    if not path.is_relative_to(STORE.resolve()) or not path.is_file() or path.stat().st_size != row["size_bytes"]:
        raise FileNotFoundError("Imagen original no disponible")
    return path, _IMAGE_TYPES[path.suffix]

def _image_row(image_id, clinical_id):
    with _db() as db:
        row = db.execute("SELECT * FROM clinical_images WHERE id=? AND clinical_patient_id=? AND archived_at IS NULL", (image_id, clinical_id)).fetchone()
    if not row:
        raise core.HTTPException(404,"Imagen no disponible en esta ficha")
    return row

def _image_records(clinical_id):
    with _db() as db:
        rows = db.execute("""SELECT i.*,s.study_type,s.performed_at FROM clinical_images i
            LEFT JOIN clinical_studies s ON s.id=i.study_id AND s.clinical_patient_id=i.clinical_patient_id
            WHERE i.clinical_patient_id=? AND i.archived_at IS NULL ORDER BY i.recorded_at DESC LIMIT 300""", (clinical_id,)).fetchall()
    out = []
    for row in rows:
        try:
            _image_file(row)
        except OSError:
            continue
        item = {"id":row["id"],"recorded_at":row["recorded_at"],"size_bytes":row["size_bytes"],"backup":_has_backup(row)}
        if row["study_type"]:
            item["study"] = {"id":row["study_id"],"title":studies.STUDY_TYPES[row["study_type"]],"performed_at":row["performed_at"]}
        out.append(item)
    return out

def _image_magic(ext, header):
    if ext in (".jpg",".jpeg"):
        return header.startswith(b"\xff\xd8\xff")
    if ext == ".png":
        return header.startswith(b"\x89PNG\r\n\x1a\n")
    return ext == ".bmp" and header.startswith(b"BM")

async def _import_image(pid, stream, filename, recorded_at, db):
    from clinical_delivery import _linked_patient, _patient
    _patient(db,pid)
    clinical_id,_,conn = _linked_patient(pid)
    conn.close()
    ext = Path(filename).suffix.lower()
    if _usb_thumbnail_name(filename):
        raise core.HTTPException(415,"La miniatura del grabador no es una fotografía clínica")
    if ext not in _IMAGE_TYPES:
        raise core.HTTPException(415,"Formato de imagen no admitido")
    STORE.mkdir(parents=True,exist_ok=True)
    fd,tmp = tempfile.mkstemp(prefix=".image-",suffix=".part",dir=STORE)
    digest = hashlib.sha256()
    total = 0
    try:
        with os.fdopen(fd,"wb") as out:
            async for piece in stream.stream():
                total += len(piece)
                if total > MAX_IMAGE:
                    raise core.HTTPException(413,"Imagen superior a 25 MiB")
                out.write(piece)
                digest.update(piece)
            out.flush()
            os.fsync(out.fileno())
        with open(tmp,"rb") as probe:
            if total < 16 or not _image_magic(ext,probe.read(32)):
                raise core.HTTPException(415,"La imagen no corresponde al formato indicado")
        sha = digest.hexdigest()
        with open(tmp,"rb") as verify:
            if hashlib.file_digest(verify,"sha256").hexdigest()!=sha:
                raise core.HTTPException(409,"La copia local de la imagen no coincide")
        with _db() as index:
            index.execute("BEGIN IMMEDIATE")
            old = index.execute("SELECT * FROM clinical_images WHERE clinical_patient_id=? AND sha256=?", (clinical_id,sha)).fetchone()
            if old:
                return {"ok":True,"duplicate":True,"image":{"id":old["id"]}}
            image_id, stored = secrets.token_hex(16), secrets.token_hex(16)+ext
            dest = STORE / stored
            os.replace(tmp,dest)
            try:
                index.execute("INSERT INTO clinical_images(id,clinical_patient_id,stored_name,sha256,size_bytes,recorded_at) VALUES(?,?,?,?,?,?)",
                    (image_id,clinical_id,stored,sha,total,recorded_at))
                index.commit()
            except Exception:
                dest.unlink(missing_ok=True)
                raise
            row = index.execute("SELECT * FROM clinical_images WHERE id=?",(image_id,)).fetchone()
        return {"ok":True,"duplicate":False,"image":{"id":image_id},"backup":_backup_copy(row,dest)}
    finally:
        Path(tmp).unlink(missing_ok=True)

@app.post("/api/clinical-videos/patients/{pid}/import-image")
async def import_image(pid:int,request:Request,filename:str,db=core.Depends(core.get_db),user=core.Depends(core.current_user)):
    _require_reception_loopback(request)
    return await _import_image(pid,request,filename,datetime.now(timezone.utc).isoformat(),db)

@app.get("/api/clinical-videos/patients/{pid}/image/{image_id}")
def reception_image(pid:int,image_id:str,request:Request,db=core.Depends(core.get_db),user=core.Depends(core.current_user)):
    _require_reception_loopback(request)
    from clinical_delivery import _linked_patient,_patient
    _patient(db,pid)
    clinical_id,_,conn = _linked_patient(pid)
    conn.close()
    try:
        source,mime = _image_file(_image_row(image_id,clinical_id))
    except OSError:
        raise core.HTTPException(503,"Imagen original no disponible") from None
    return FileResponse(source,media_type=mime,content_disposition_type="inline",headers={"Cache-Control":"private, no-store","X-Content-Type-Options":"nosniff"})

@app.get("/api/clinical-videos/patients/{pid}")
def video_list(pid: int, db=core.Depends(core.get_db), user=core.Depends(core.current_user)):
    from clinical_delivery import _linked_patient, _patient
    _patient(db, pid)
    clinical_id, _, conn = _linked_patient(pid)
    conn.close()
    return {"ok": True, "videos": _records(clinical_id)}

@app.post("/api/clinical-videos/patients/{pid}/studies")
def create_video_study(pid: int, payload: dict, request: Request,
                       db=core.Depends(core.get_db), user=core.Depends(core.current_user)):
    """Group verified documents and archived media after explicit patient confirmation."""
    _require_reception_loopback(request)
    from clinical_delivery import _linked_patient, _patient
    _patient(db, pid)
    clinical_id, _, conn = _linked_patient(pid)
    conn.close()
    ids = payload.get("video_ids", [])
    image_ids = payload.get("image_ids", [])
    documents = payload.get("documents", [])
    if not isinstance(documents,list) or len(documents)>40 or any(
        not isinstance(d,dict) or d.get("kind") not in ("receta","informe","certificado","reposo")
        or not isinstance(d.get("id"),str) or not _UUID.fullmatch(d["id"]) for d in documents):
        raise core.HTTPException(400,"Documentos inválidos")
    doc_refs = [(d["kind"],d["id"]) for d in documents]
    if len(set(doc_refs))!=len(doc_refs):
        raise core.HTTPException(400,"Documentos repetidos")
    verified_docs = set()
    if doc_refs:
        from clinical_delivery import _documents
        available,_,verified_id = _documents(pid,refresh=True)
        if verified_id!=clinical_id:
            raise core.HTTPException(409,"La vinculación del paciente cambió")
        verified_docs={(d["kind"],str(d["id"])) for d in available}
        if not set(doc_refs).issubset(verified_docs):
            raise core.HTTPException(409,"Documento ajeno a la ficha")
    if not isinstance(ids,list) or not isinstance(image_ids,list) or len(ids)>20 or len(image_ids)>100 or not (ids or image_ids or doc_refs) or any(
            not isinstance(v, str) or not _UUID.fullmatch(v) for v in ids+image_ids):
        raise core.HTTPException(400, "Selecciona documentos, imágenes o videos válidos de esta ficha")
    if len(set(ids)) != len(ids) or len(set(image_ids)) != len(image_ids):
        raise core.HTTPException(400, "Selección repetida")
    try:
        with _db() as index:
            index.execute("BEGIN IMMEDIATE")
            sid = payload.get("study_id")
            if sid:
                if not isinstance(sid,str) or not _UUID.fullmatch(sid) or not index.execute("SELECT 1 FROM clinical_studies WHERE id=? AND clinical_patient_id=?",(sid,clinical_id)).fetchone():
                    raise ValueError("Estudio ajeno")
            else:
                kind = payload.get("type") if ids or image_ids else "otro"
                sid = studies.create_study(index, clinical_id, kind,payload.get("performed_at"))
            for vid in ids:
                studies.attach_video(index, clinical_id, sid, vid)
            for image_id in image_ids:
                changed = index.execute("UPDATE clinical_images SET study_id=? WHERE id=? AND clinical_patient_id=? AND archived_at IS NULL AND (study_id IS NULL OR study_id=?)",(sid,image_id,clinical_id,sid))
                if changed.rowcount != 1:
                    raise ValueError("Imagen no pertenece a la ficha o ya agrupada")
            for kind,doc_id in doc_refs:
                studies.attach_document(index,clinical_id,sid,kind,doc_id,verified_docs)
    except (ValueError, TypeError, AttributeError):
        raise core.HTTPException(409, "Fecha, tipo o selección inválidos; no se creó ningún estudio") from None
    # Keep the independent backup index current after grouping; originals
    # are immutable. If backup fails the local study remains available.
    backup = False
    try:
        if ids:
            row = _row_by_id(ids[0], clinical_id)
            backup = _backup_copy(row, _local_file(row))
        elif image_ids:
            row = _image_row(image_ids[0],clinical_id)
            backup = _backup_copy(row,_image_file(row)[0])
        else:
            with _db() as index:
                members=index.execute("SELECT m.video_id FROM clinical_study_videos m JOIN videos v ON v.id=m.video_id AND v.clinical_patient_id=m.clinical_patient_id WHERE m.study_id=? AND m.clinical_patient_id=? AND v.archived_at IS NULL LIMIT 1",(sid,clinical_id)).fetchone()
                photo=index.execute("SELECT id FROM clinical_images WHERE study_id=? AND clinical_patient_id=? AND archived_at IS NULL LIMIT 1",(sid,clinical_id)).fetchone()
            if members:
                row=_row_by_id(members[0],clinical_id)
                backup=_backup_copy(row,_local_file(row))
            elif photo:
                row=_image_row(photo[0],clinical_id)
                backup=_backup_copy(row,_image_file(row)[0])
            else:
                target = _backup_path({"stored_name": "library.sqlite3"})
                if target is not None:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    tmp = target.with_name("library.sqlite3." + secrets.token_hex(5) + ".part")
                    try:
                        with closing(sqlite3.connect(str(INDEX),timeout=20)) as src, closing(sqlite3.connect(str(tmp))) as dest:
                            src.backup(dest)
                        os.replace(tmp,target)
                        backup=True
                    finally:
                        tmp.unlink(missing_ok=True)
    except (OSError, ValueError, sqlite3.Error, core.HTTPException):
        pass
    return {"ok": True, "study_id": sid, "backup": backup}


@app.get("/api/clinical-videos/lan/catalog")
def video_lan_catalog(request: Request, clinical_id: str):
    _verify_lan(request, "catalog", clinical_id, "-")
    return {"ok": True, "videos": _records(clinical_id)}

@app.get("/api/clinical-videos/lan/stream/{video_id}")
def video_lan_stream(video_id: str, clinical_id: str, request: Request):
    _verify_lan(request, "stream", clinical_id, video_id)
    row = _row_by_id(video_id, clinical_id)
    try:
        source = _local_file(row)
    except (FileNotFoundError, OSError):
        raise core.HTTPException(503, "El original no está disponible en Recepción")
    return FileResponse(source, media_type="video/mp4",
        content_disposition_type="inline",
        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff",
                 "Accept-Ranges": "bytes"})


# Reception-only original player and Windows removable-media detection.
def _require_reception_loopback(request):
    try:
        local = ipaddress.ip_address(str(request.client.host)).is_loopback
    except (ValueError, AttributeError):
        local = False
    if not local:
        raise core.HTTPException(403, "Disponible únicamente en la PC de Recepción")


def _usb_roots():
    if os.name != "nt":
        return []
    import ctypes
    kernel = ctypes.windll.kernel32
    mask = kernel.GetLogicalDrives()
    return [chr(65+i)+":\\" for i in range(26)
            if mask & (1<<i) and kernel.GetDriveTypeW(
                ctypes.c_wchar_p(chr(65+i)+":\\")) == 2]


@app.get("/api/clinical-videos/usb")
def reception_usb_drives(request: Request, user=core.Depends(core.current_user)):
    _require_reception_loopback(request)
    return {"ok": True, "drives": _usb_roots(), "supported": os.name == "nt"}


# Scan only removable media, with bounded work and opaque short-lived selections.
# No path supplied by the browser is ever opened.
import threading as _usb_threading
import stat as _usb_stat
import asyncio as _usb_asyncio

_USB_LOCK = _usb_threading.Lock()
_USB_SELECTIONS = {}
_USB_FORMATS = {".mp4", ".mov", ".avi", ".mkv", ".mts", ".m2ts", ".mpg", ".mpeg", ".ts", ".m4v"}


def _usb_regular(path, root):
    root = Path(root).resolve(strict=True)
    path = Path(path)
    if not path.resolve(strict=True).is_relative_to(root):
        raise OSError("Ruta fuera del USB")
    relative = path.relative_to(root)
    current = root
    for part in relative.parts:
        current = current / part
        info = current.lstat()
        if _usb_stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 1024:
            raise OSError("Acceso a enlace no permitido")
    if not _usb_stat.S_ISREG(info.st_mode):
        raise OSError("No es un archivo")
    return info


def _usb_thumbnail_name(name):
    return bool(re.search(r"_ths\.jpe?g$",str(name),re.IGNORECASE))

def _pair_usb_thumbnails(found):
    """Only exact same drive, directory and stem; never infer clinical sessions."""
    previews = {}
    visible = []
    technical = 0
    for item in found:
        name = str(item["name"])
        if _usb_thumbnail_name(name):
            technical += 1
            if item.get("token") and item.get("supported") and item["size"] <= 2*1024*1024:
                key = (item["drive"],item["folder"],re.sub(r"_ths\.jpe?g$","",name,flags=re.I).casefold())
                previews[key] = item["token"]
        else:
            visible.append(item)
    for item in visible:
        if item["kind"]=="video":
            key = (item["drive"],item["folder"],Path(item["name"]).stem.casefold())
            if key in previews:
                item["preview_token"]=previews[key]
    return visible,technical

@app.get("/api/clinical-videos/usb/recordings")
def reception_usb_recordings(request: Request, user=core.Depends(core.current_user)):
    _require_reception_loopback(request)
    roots = _usb_roots()
    from clinical_delivery import _faststart_ffmpeg_path
    can_convert = bool(_faststart_ffmpeg_path())
    found, tokens = [], {}
    deadline = time.monotonic()+5
    visited = 0
    truncated = False
    for root in roots:
        preferred=Path(root)/"video"
        # ClearClick uses /video. Scan it first while retaining other USB formats.
        stack = [Path(root)]
        preferred_scanned=False
        try:
            if preferred.is_dir() and not preferred.is_symlink() and not (getattr(preferred.lstat(),"st_file_attributes",0)&1024):
                stack.append(preferred)
                preferred_scanned=True
        except OSError:
            pass
        while stack and not truncated:
            folder = stack.pop()
            try:
                with os.scandir(folder) as entries:
                    for entry in entries:
                        visited += 1
                        if visited > 15000 or len(found) >= 300 or time.monotonic() > deadline:
                            truncated = True
                            break
                        try:
                            info = entry.stat(follow_symlinks=False)
                            if entry.is_symlink() or getattr(info,"st_file_attributes",0) & 1024:
                                continue
                            if _usb_stat.S_ISDIR(info.st_mode):
                                if entry.name.lower() not in ("system volume information", "$recycle.bin") and not (preferred_scanned and folder==Path(root) and Path(entry.path)==preferred):
                                    stack.append(Path(entry.path))
                                continue
                            ext = Path(entry.name).suffix.lower()
                            if not _usb_stat.S_ISREG(info.st_mode) or ext not in _USB_FORMATS and ext not in _IMAGE_TYPES:
                                continue
                            token = secrets.token_urlsafe(24)
                            is_image = ext in _IMAGE_TYPES
                            ready = (16 <= info.st_size <= MAX_IMAGE) if is_image else (ext == ".mp4" or can_convert) and 1024 <= info.st_size <= MAX_VIDEO
                            if ready:
                                tokens[token] = (root, entry.path, info.st_size, info.st_mtime_ns, time.monotonic()+3600)
                            found.append({"token":token if ready else None, "name":entry.name,
                                "folder":str(Path(entry.path).parent.relative_to(Path(root))),
                                "drive":root,"size":info.st_size,
                                "modified":datetime.fromtimestamp(info.st_mtime,timezone.utc).isoformat(),
                                "supported":ready,"kind":"image" if is_image else "video","needs_conversion":not is_image and ext != ".mp4"})
                        except OSError:
                            continue
            except OSError:
                continue
        if truncated:
            break
    with _USB_LOCK:
        now = time.monotonic()
        for token,item in list(_USB_SELECTIONS.items()):
            if item[4] < now or item[0] not in roots:
                _USB_SELECTIONS.pop(token,None)
        _USB_SELECTIONS.update(tokens)
        while len(_USB_SELECTIONS)>1800:
            _USB_SELECTIONS.pop(next(iter(_USB_SELECTIONS)))
    found.sort(key=lambda row:row["modified"],reverse=True)
    visible,technical = _pair_usb_thumbnails(found)
    return {"ok":True,"drives":roots,"recordings":visible,"technical_thumbnails":technical,"truncated":truncated}


@app.get("/api/clinical-videos/usb/preview/{token}")
def reception_usb_preview(token:str,request:Request,user=core.Depends(core.current_user)):
    _require_reception_loopback(request)
    with _USB_LOCK:
        item=_USB_SELECTIONS.get(token)
    if not item or item[4] <= time.monotonic():
        raise core.HTTPException(404,"Vista previa caducada")
    root,path,size,mtime,_=item
    if root not in _usb_roots() or not 16<=size<=25*1024*1024:
        raise core.HTTPException(404,"Vista previa no disponible")
    ext=Path(path).suffix.lower()
    if ext not in _IMAGE_TYPES:
        raise core.HTTPException(415,"Solo se permiten vistas previas de imágenes")
    try:
        info=_usb_regular(path,root)
        if info.st_size!=size or info.st_mtime_ns!=mtime:
            raise OSError("Archivo cambiado")
        with open(path,"rb") as source:
            data=source.read(size+1)
            info=os.fstat(source.fileno())
        if len(data)!=size or info.st_mtime_ns!=mtime or not _image_magic(ext,data[:32]):
            raise OSError("Imagen no válida")
    except OSError:
        raise core.HTTPException(409,"Actualiza la memoria USB") from None
    return Response(data,media_type=_IMAGE_TYPES[ext],headers={"Cache-Control":"private, no-store","X-Content-Type-Options":"nosniff"})

@app.get("/api/clinical-videos/usb/play/{token}")
def reception_usb_play(token:str,request:Request,user=core.Depends(core.current_user)):
    _require_reception_loopback(request)
    with _USB_LOCK:
        item=_USB_SELECTIONS.get(token)
    if not item or item[4]<=time.monotonic():
        raise core.HTTPException(404,"Actualiza las grabaciones del USB")
    root,path,size,mtime,_=item
    if root not in _usb_roots() or Path(path).suffix.lower()!=".mp4" or not 1024<=size<=MAX_VIDEO:
        raise core.HTTPException(415,"Vista previa disponible para MP4. Importa otros formatos primero.")
    try:
        info=_usb_regular(path,root)
        if info.st_size!=size or info.st_mtime_ns!=mtime:
            raise OSError("Archivo cambiado")
        with open(path,"rb") as source:
            info=os.fstat(source.fileno())
            if info.st_size!=size or info.st_mtime_ns!=mtime or source.read(12)[4:8]!=b"ftyp":
                raise OSError("Grabación inválida")
        return _local_mp4_response(Path(path),request.headers.get("range",""))
    except OSError:
        raise core.HTTPException(409,"USB retirado o grabación modificada. Actualiza la lista.") from None

def _study_document_records(clinical_id):
    with _db() as db:
        return studies.document_memberships(db,clinical_id)

def _trashed_media(clinical_id):
    with _db() as index:
        result=[]
        for kind,table in (("video","videos"),("image","clinical_images")):
            for row in index.execute(f"SELECT id,size_bytes,recorded_at,archived_at FROM {table} WHERE clinical_patient_id=? AND archived_at IS NOT NULL ORDER BY archived_at DESC LIMIT 300",(clinical_id,)):
                result.append({"kind":kind,"id":row["id"],"size_bytes":row["size_bytes"],"recorded_at":row["recorded_at"],"archived_at":row["archived_at"]})
        return result


def _purge_trashed_media(clinical_id,kind,media_id):
    """Remove only one explicitly trashed, patient-owned local object.
    Leave external backups, delivered links, source originals and medical documents untouched.
    """
    table="videos" if kind=="video" else "clinical_images"
    moved=None
    source=None
    try:
        with _db() as index:
            index.execute("BEGIN IMMEDIATE")
            row=index.execute(f"SELECT * FROM {table} WHERE id=? AND clinical_patient_id=?",(media_id,clinical_id)).fetchone()
            if not row:
                raise core.HTTPException(404,"Archivo no pertenece a esta ficha")
            if not row["archived_at"]:
                raise core.HTTPException(409,"Primero mueve el archivo a la papelera")
            name=str(row["stored_name"])
            pattern=r"[0-9a-f]{32}\.mp4" if kind=="video" else r"[0-9a-f]{32}\.(jpg|jpeg|png|bmp)"
            if not re.fullmatch(pattern,name):
                raise core.HTTPException(409,"Ruta del archivo inválida")
            source=STORE/name
            if source.is_symlink() or not source.resolve().is_relative_to(STORE.resolve()):
                raise core.HTTPException(409,"Ruta del archivo inválida")
            if source.exists():
                if not source.is_file():
                    raise core.HTTPException(409,"Ruta del archivo inválida")
                target=STORE/(".purge-"+secrets.token_hex(16)+".part")
                try:
                    os.replace(source,target)
                except OSError:
                    raise core.HTTPException(409,"Cierra los reproductores y vuelve a intentar") from None
                moved=target
            if kind=="video":
                index.execute("DELETE FROM clinical_study_videos WHERE clinical_patient_id=? AND video_id=?",(clinical_id,media_id))
                if index.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='video_sources'").fetchone():
                    index.execute("DELETE FROM video_sources WHERE video_id=?",(media_id,))
            index.execute(f"DELETE FROM {table} WHERE id=? AND clinical_patient_id=? AND archived_at IS NOT NULL",(media_id,clinical_id))
            index.commit()
    except Exception:
        if moved is not None and source is not None and moved.exists():
            os.replace(moved,source)
        raise
    cleanup_pending=False
    if moved is not None:
        try:
            moved.unlink(missing_ok=True)
        except OSError:
            cleanup_pending=True
    return {"ok":True,"cleanup_pending":cleanup_pending}


def _change_media_archive(clinical_id,kind,media_id,action):
    if kind not in ("video","image") or action not in ("trash","restore","purge") or not isinstance(media_id,str) or not re.fullmatch(r"[0-9a-f]{32}",media_id):
        raise core.HTTPException(400,"Acción o archivo inválido")
    if action=="purge":
        return _purge_trashed_media(clinical_id,kind,media_id)
    table="videos" if kind=="video" else "clinical_images"
    with _db() as index:
        index.execute("BEGIN IMMEDIATE")
        row=index.execute(f"SELECT * FROM {table} WHERE id=? AND clinical_patient_id=?",(media_id,clinical_id)).fetchone()
        if not row:
            raise core.HTTPException(404,"Archivo no pertenece a esta ficha")
        try:
            source=_local_file(row) if kind=="video" else _image_file(row)[0]
        except OSError:
            raise core.HTTPException(409,"El original local no está disponible") from None
        stamp=datetime.now(timezone.utc).isoformat() if action=="trash" else None
        index.execute(f"UPDATE {table} SET archived_at=? WHERE id=? AND clinical_patient_id=?",(stamp,media_id,clinical_id))
    return {"ok":True,"backup":_backup_copy(row,source)}


@app.post("/api/clinical-videos/patients/{pid}/media-archive")
def reception_media_archive(pid:int,payload:dict,request:Request,
                            db=core.Depends(core.get_db),user=core.Depends(core.current_user)):
    _require_reception_loopback(request)
    from clinical_delivery import _linked_patient,_patient
    _patient(db,pid)
    clinical_id,_,conn=_linked_patient(pid)
    conn.close()
    if payload.get("action")=="purge" and payload.get("confirmation")!="ELIMINAR DEFINITIVAMENTE":
        raise core.HTTPException(400,"Confirma la eliminación definitiva")
    return _change_media_archive(clinical_id,payload.get("kind"),payload.get("id"),payload.get("action"))


# Volatile, authenticated, local-only USB progress; no patient details in response.
_IMPORT_LOCK = _usb_threading.Lock()
_IMPORT_PROGRESS = {}

def _import_progress_key(pid,job,request,user):
    return (pid,job,str(user.id),str(request.cookies.get("rp_session") or ""))

def _set_import_progress(key,done,total,stage):
    if key is None:
        return
    with _IMPORT_LOCK:
        now=time.monotonic()
        for k,v in list(_IMPORT_PROGRESS.items()):
            if now-v[3]>1800:
                _IMPORT_PROGRESS.pop(k,None)
        if len(_IMPORT_PROGRESS)>=128 and key not in _IMPORT_PROGRESS:
            _IMPORT_PROGRESS.pop(next(iter(_IMPORT_PROGRESS)))
        _IMPORT_PROGRESS[key]=(done,total,stage,now)

@app.get("/api/clinical-videos/patients/{pid}/import-progress/{job}")
def reception_import_progress(pid:int,job:str,request:Request,user=core.Depends(core.current_user)):
    _require_reception_loopback(request)
    if not re.fullmatch(r"[0-9a-f]{32}",job):
        raise core.HTTPException(400,"Identificador inválido")
    with _IMPORT_LOCK:
        value=_IMPORT_PROGRESS.get(_import_progress_key(pid,job,request,user))
    return {"ok":True,"bytes":value[0] if value else 0,"total":value[1] if value else 0,"stage":value[2] if value else "preparing"}


class _UsbImportStream:
    headers = {"content-type":"video/mp4"}

    def __init__(self, source, size, mtime, progress=None):
        self.source,self.size,self.mtime = source,size,mtime
        self.progress=progress

    async def stream(self):
        total = 0
        while True:
            piece = await _usb_asyncio.to_thread(self.source.read,CHUNK)
            if not piece:
                break
            total += len(piece)
            if total > self.size:
                raise core.HTTPException(409,"El archivo cambió durante la importación")
            yield piece
            if self.progress:
                self.progress(total,self.size,"copying")
        info = os.fstat(self.source.fileno())
        if total != self.size or info.st_size != self.size or info.st_mtime_ns != self.mtime:
            raise core.HTTPException(409,"El archivo cambió durante la importación")
        if self.progress:
            self.progress(total,self.size,"verifying")


@app.post("/api/clinical-videos/patients/{pid}/import-usb/{token}")
async def reception_import_usb(pid:int, token:str, request:Request,
                               job:str="",db=core.Depends(core.get_db),user=core.Depends(core.current_user)):
    _require_reception_loopback(request)
    if job and not re.fullmatch(r"[0-9a-f]{32}",job):
        raise core.HTTPException(400,"Identificador inválido")
    key=_import_progress_key(pid,job,request,user) if job else None
    def progress(done,total,stage):
        _set_import_progress(key,done,total,stage)
    progress(0,0,"preparing")
    with _USB_LOCK:
        item = _USB_SELECTIONS.get(token)
    if not item or item[4] < time.monotonic():
        raise core.HTTPException(409,"Actualiza la lista de grabaciones USB")
    root,path,size,mtime,_ = item
    if _usb_thumbnail_name(Path(path).name):
        raise core.HTTPException(415,"Miniatura técnica: solo sirve como vista previa")
    if root not in _usb_roots():
        raise core.HTTPException(409,"La memoria USB fue retirada")
    try:
        info = _usb_regular(path,root)
        if info.st_size != size or info.st_mtime_ns != mtime:
            raise OSError("Archivo modificado")
        source = open(path,"rb")
    except OSError:
        raise core.HTTPException(409,"El archivo cambió o no está disponible; actualiza la lista")
    with source:
        info = os.fstat(source.fileno())
        if info.st_size != size or info.st_mtime_ns != mtime:
            raise core.HTTPException(409,"El archivo cambió; actualiza la lista")
        if Path(path).suffix.lower() in _IMAGE_TYPES:
            return await _import_image(pid,_UsbImportStream(source,size,mtime,progress),Path(path).name,datetime.fromtimestamp(mtime/1e9,timezone.utc).isoformat(),db)
        if Path(path).suffix.lower() == ".mp4":
            from clinical_delivery import _mp4_atom_details
            STORE.mkdir(parents=True,exist_ok=True)
            if shutil.disk_usage(STORE).free < size+128*1024*1024:
                raise core.HTTPException(507,"Espacio local insuficiente. El original sigue en el USB.")
            try:
                valid=await _usb_asyncio.to_thread(_mp4_atom_details,path)
                if not valid["moov_found"]:
                    raise ValueError("MP4 sin índice")
            except (OSError,ValueError):
                raise core.HTTPException(415,"Grabación incompleta o MP4 inválido. Detén REC y vuelve a conectar el USB.") from None
            return await import_video(pid,_UsbImportStream(source,size,mtime,progress),
                                      filename=Path(path).name,recorded_at=datetime.fromtimestamp(mtime/1e9,timezone.utc).isoformat(),db=db,user=user)
        progress(0,size,"converting")
        return await _import_other_usb_video(pid,source,path,size,mtime,db,user)


def _remux_usb_copy(source, size, mtime, original, playable, ffmpeg):
    import subprocess
    digest = hashlib.sha256()
    copied = 0
    with original.open("xb") as target:
        while True:
            piece = source.read(CHUNK)
            if not piece:
                break
            copied += len(piece)
            if copied > size:
                raise OSError("El archivo cambió")
            target.write(piece)
            digest.update(piece)
        target.flush()
        os.fsync(target.fileno())
    info = os.fstat(source.fileno())
    if copied != size or info.st_size != size or info.st_mtime_ns != mtime:
        raise OSError("El archivo cambió")
    # Local-only remux; never recompress, run shell commands or use network media.
    subprocess.run([ffmpeg,"-nostdin","-hide_banner","-loglevel","error",
                    "-protocol_whitelist","file","-i",str(original),
                    "-map","0:v:0","-map","0:a?","-c","copy","-movflags","+faststart",
                    "-f","mp4","-fs",str(MAX_VIDEO+1),str(playable)],
                   stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL,check=True,timeout=600,
                   creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    if not playable.is_file() or not 1024 <= playable.stat().st_size <= MAX_VIDEO:
        raise OSError("MP4 fuera de tamaño")
    from clinical_delivery import _mp4_atom_details
    if not _mp4_atom_details(playable).get("moov_found"):
        raise OSError("MP4 sin índice")
    return digest.hexdigest()


async def _import_other_usb_video(pid,source,path,size,mtime,db,user):
    from clinical_delivery import _faststart_ffmpeg_path, _linked_patient
    import subprocess
    # Validate the patient before expensive disk work.
    _,_,conn = _linked_patient(pid)
    conn.close()
    ffmpeg = _faststart_ffmpeg_path()
    if not ffmpeg:
        raise core.HTTPException(415,"Instala FFmpeg desde Herramientas técnicas para preparar este formato")
    STORE.mkdir(parents=True,exist_ok=True)
    if shutil.disk_usage(STORE).free < size*3+128*1024*1024:
        raise core.HTTPException(507,"Espacio insuficiente para conservar el original y preparar el MP4")
    ext = Path(path).suffix.lower()
    if ext not in _USB_FORMATS:
        raise core.HTTPException(415,"Formato no admitido")
    with tempfile.TemporaryDirectory(prefix="usb-remux-",dir=STORE) as folder:
        original = Path(folder)/("original"+ext)
        playable = Path(folder)/"playable.mp4"
        try:
            digest = await _usb_asyncio.to_thread(_remux_usb_copy,source,size,mtime,original,playable,ffmpeg)
        except (OSError,subprocess.SubprocessError,ValueError):
            raise core.HTTPException(415,"No se pudo preparar un MP4 sin recomprimir. El original permanece en el USB")
        # Preserve original in private local storage before publishing the MP4.
        originals = BASE/"source_originals"
        originals.mkdir(parents=True,exist_ok=True)
        stored = digest+ext
        destination = originals/stored
        if destination.exists():
            with destination.open("rb") as verify:
                if hashlib.file_digest(verify,"sha256").hexdigest()!=digest:
                    raise core.HTTPException(409,"No se pudo verificar el original local")
        else:
            os.replace(original,destination)
        with playable.open("rb") as stream:
            info = os.fstat(stream.fileno())
            result = await import_video(pid,_UsbImportStream(stream,info.st_size,info.st_mtime_ns),
                                       filename=Path(path).stem+".mp4",db=db,user=user)
        with _db() as index:
            index.execute("""CREATE TABLE IF NOT EXISTS video_sources(
                video_id TEXT NOT NULL,source_sha256 TEXT NOT NULL,stored_name TEXT NOT NULL,
                filename TEXT NOT NULL,size_bytes INTEGER NOT NULL,
                PRIMARY KEY(video_id,source_sha256))""")
            index.execute("INSERT OR IGNORE INTO video_sources VALUES(?,?,?,?,?)",
                          (result["video"]["id"],digest,stored,Path(path).name,size))
        result["source_preserved"] = True
        result["source_backup_pending"] = True
        return result


# Short-lived playback authorization, scoped to the verified patient, video,
# authenticated local user and browser session. Never stored in Neon or on disk.
_PLAYBACK_LOCK = _usb_threading.Lock()
_PLAYBACK_GRANTS = {}
_PLAYBACK_TTL = 20 * 60
_COMPAT_LOCK = _usb_threading.Lock()
_COMPAT_FILES = {}
_COMPAT_TTL = 60 * 60


def _playback_identity(request, user):
    return (str(user.id),str(user.username),str(request.cookies.get("rp_session") or ""))

def _playback_grant(pid,video_id,clinical_id,request,user):
    token = secrets.token_urlsafe(32)
    now = time.monotonic()
    with _PLAYBACK_LOCK:
        for k,item in list(_PLAYBACK_GRANTS.items()):
            if item[0] <= now:
                _PLAYBACK_GRANTS.pop(k,None)
        while len(_PLAYBACK_GRANTS)>=128:
            _PLAYBACK_GRANTS.pop(next(iter(_PLAYBACK_GRANTS)))
        _PLAYBACK_GRANTS[token] = (now+_PLAYBACK_TTL,pid,video_id,clinical_id,_playback_identity(request,user))
    return token

def _playback_patient(pid,video_id,token,request,user):
    if token:
        with _PLAYBACK_LOCK:
            item = _PLAYBACK_GRANTS.get(token)
        if not item or item[0]<=time.monotonic() or item[1:3]!=(pid,video_id) or item[4]!=_playback_identity(request,user):
            raise core.HTTPException(403,"Sesión de reproducción vencida o no autorizada. Cierra y vuelve a abrir el video.")
        return item[3]
    # Compatibility with an older browser UI: still verify each request.
    from clinical_delivery import _linked_patient
    clinical_id,_,conn = _linked_patient(pid)
    conn.close()
    return clinical_id

@app.post("/api/clinical-videos/patients/{pid}/play/{video_id}/authorize")
def authorize_reception_playback(pid:int,video_id:str,request:Request,user=core.Depends(core.current_user)):
    _require_reception_loopback(request)
    if not re.fullmatch(r"[0-9a-f]{32}",video_id):
        raise core.HTTPException(404,"Video no encontrado")
    clinical_id = _playback_patient(pid,video_id,"",request,user)
    try:
        _local_file(_row_by_id(video_id,clinical_id))
    except OSError:
        raise core.HTTPException(503,"El original no está disponible") from None
    return {"ok":True,"token":_playback_grant(pid,video_id,clinical_id,request,user)}

@app.delete("/api/clinical-videos/patients/{pid}/play/{video_id}/authorize")
def revoke_reception_playback(pid:int,video_id:str,request:Request,token:str,user=core.Depends(core.current_user)):
    _require_reception_loopback(request)
    revoked=False
    with _PLAYBACK_LOCK:
        item = _PLAYBACK_GRANTS.get(token)
        if item and item[1:3]==(pid,video_id) and item[4]==_playback_identity(request,user):
            _PLAYBACK_GRANTS.pop(token,None)
            revoked=True
    if revoked:
        _discard_compat_playback(token)
    return {"ok":True}

def _local_mp4_response(source,range_header):
    # Explicit byte-range support even on installations with older Starlette.
    total = source.stat().st_size
    headers = {"Cache-Control":"private, no-store","X-Content-Type-Options":"nosniff","Accept-Ranges":"bytes"}
    if not range_header:
        response = FileResponse(source,media_type="video/mp4",content_disposition_type="inline",headers=headers)
        response.chunk_size = 512*1024
        return response
    match = re.fullmatch(r"bytes=(\d*)-(\d*)",range_header.strip())
    if not match or len(range_header)>100 or not any(match.groups()) or total<=0:
        return Response(status_code=416,headers={**headers,"Content-Range":f"bytes */{total}"})
    first,last = match.groups()
    if first:
        start,end = int(first),min(int(last),total-1) if last else total-1
    else:
        start,end = max(0,total-int(last)),total-1
    if start>=total or start>end:
        return Response(status_code=416,headers={**headers,"Content-Range":f"bytes */{total}"})
    count = end-start+1
    def chunks():
        with source.open("rb") as stream:
            stream.seek(start)
            remaining = count
            while remaining:
                block = stream.read(min(512*1024,remaining))
                if not block:
                    break
                remaining -= len(block)
                yield block
    return StreamingResponse(chunks(),status_code=206,media_type="video/mp4",headers={**headers,"Content-Range":f"bytes {start}-{end}/{total}","Content-Length":str(count)})

def _verified_playback_original(pid,video_id,token,request,user):
    _require_reception_loopback(request)
    if not re.fullmatch(r"[0-9a-f]{32}",video_id):
        raise core.HTTPException(404,"Video no encontrado")
    if not token:
        raise core.HTTPException(403,"Abre nuevamente el video para autorizar esta acción")
    clinical_id = _playback_patient(pid,video_id,token,request,user)
    row = _row_by_id(video_id,clinical_id)
    try:
        source = _local_file(row)
        with source.open("rb") as stream:
            digest = hashlib.file_digest(stream,"sha256").hexdigest()
    except OSError:
        raise core.HTTPException(503,"El original local no está disponible o su tamaño cambió") from None
    if not hmac.compare_digest(digest,str(row["sha256"])):
        raise core.HTTPException(409,"El archivo local no coincide con la huella de importación. Conserva el USB y no borres el estudio.")
    return source


@app.post("/api/clinical-videos/patients/{pid}/play/{video_id}/verify")
def verify_reception_playback(pid:int,video_id:str,request:Request,token:str,user=core.Depends(core.current_user)):
    source = _verified_playback_original(pid,video_id,token,request,user)
    return {"ok":True,"size_bytes":source.stat().st_size}


@app.post("/api/clinical-videos/patients/{pid}/play/{video_id}/windows")
def open_reception_playback_windows(pid:int,video_id:str,request:Request,token:str,user=core.Depends(core.current_user)):
    source = _verified_playback_original(pid,video_id,token,request,user)
    if os.name != "nt":
        raise core.HTTPException(501,"El reproductor externo está disponible en Windows")
    try:
        os.startfile(str(source),"open")
    except OSError:
        raise core.HTTPException(503,"Windows no pudo abrir el MP4. Comprueba el reproductor predeterminado.") from None
    return {"ok":True}


def _compat_key(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _discard_compat_playback(token):
    if not token:
        return
    with _PLAYBACK_LOCK:
        item=_COMPAT_FILES.pop(_compat_key(token),None)
    if item:
        shutil.rmtree(item[1].parent,ignore_errors=True)


def _compat_command(executable,source,target,mode):
    # Explicit local file access only. A derivative is never a clinical original.
    args=[executable,"-nostdin","-hide_banner","-loglevel","error","-xerror",
          "-protocol_whitelist","file","-i",str(source),"-map","0:v:0","-map","0:a?","-map_metadata","-1","-map_chapters","-1"]
    if mode=="remux":
        args+=["-c","copy"]
    else:
        args+=["-c:v","libx264","-preset","veryfast","-crf","18","-pix_fmt","yuv420p",
               "-threads","2","-c:a","aac","-b:a","192k"]
    return args+["-movflags","+faststart","-fs",str(MAX_VIDEO),"-f","mp4",str(target)]


def _compat_cleanup(root):
    # Only private, application-generated scratch directories. Never touch STORE.
    cutoff=time.time()-_COMPAT_TTL
    with _PLAYBACK_LOCK:
        live={item[1].parent for item in _COMPAT_FILES.values()}
        for key,item in list(_COMPAT_FILES.items()):
            if key not in {_compat_key(t) for t in _PLAYBACK_GRANTS}:
                _COMPAT_FILES.pop(key,None)
                live.discard(item[1].parent)
    for directory in root.glob("play-*"):
        try:
            if directory not in live and not directory.is_symlink() and directory.is_dir() and directory.stat().st_mtime<cutoff:
                shutil.rmtree(directory,ignore_errors=True)
        except OSError:
            pass


@app.post("/api/clinical-videos/patients/{pid}/play/{video_id}/compatible")
def prepare_compatible_playback(pid:int,video_id:str,request:Request,token:str,mode:str="remux",user=core.Depends(core.current_user)):
    import subprocess
    from clinical_delivery import _faststart_ffmpeg_path,_mp4_atom_details
    if mode not in ("remux","software"):
        raise core.HTTPException(400,"Modo de compatibilidad inválido")
    source=_verified_playback_original(pid,video_id,token,request,user)
    executable=_faststart_ffmpeg_path()
    if not executable:
        raise core.HTTPException(503,"Falta FFmpeg. Instálalo desde Herramientas técnicas de Archivos o reproduce el original en Windows.")
    if not _COMPAT_LOCK.acquire(blocking=False):
        raise core.HTTPException(409,"Ya hay una copia compatible en preparación. Vuelve a intentarlo cuando termine.")
    folder=None
    key=_compat_key(token)
    try:
        root=BASE/"playback_tmp"
        root.mkdir(parents=True,exist_ok=True)
        _compat_cleanup(root)
        with _PLAYBACK_LOCK:
            count=len(_COMPAT_FILES)
        if count>=4 and key not in _COMPAT_FILES:
            raise core.HTTPException(409,"Cierra otros reproductores antes de preparar una copia")
        if shutil.disk_usage(root).free < MAX_VIDEO+128*1024*1024:
            raise core.HTTPException(507,"Espacio local insuficiente para preparar una copia compatible")
        folder=Path(tempfile.mkdtemp(prefix="play-",dir=root))
        target=folder/"compatible.mp4"
        try:
            subprocess.run(_compat_command(executable,source,target,mode),stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=900,check=True,
                           creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
            if not target.is_file() or not 1024<target.stat().st_size<MAX_VIDEO-16*1024*1024:
                raise ValueError("Copia incompleta o fuera de tamaño")
            if not _mp4_atom_details(target).get("moov_found"):
                raise ValueError("MP4 sin índice")
        except (OSError,ValueError,subprocess.SubprocessError):
            raise core.HTTPException(415,"No se pudo preparar una copia compatible completa. El original se conserva; puedes abrirlo en Windows.") from None
        clinical_id=_playback_patient(pid,video_id,token,request,user)
        _local_file(_row_by_id(video_id,clinical_id))
        with _PLAYBACK_LOCK:
            grant=_PLAYBACK_GRANTS.get(token)
            if not grant or grant[0]<=time.monotonic():
                raise core.HTTPException(403,"La sesión de reproducción terminó")
            previous=_COMPAT_FILES.get(key)
            _COMPAT_FILES[key]=(mode,target)
        folder=None
        if previous:
            shutil.rmtree(previous[1].parent,ignore_errors=True)
        return {"ok":True,"mode":mode}
    finally:
        if folder is not None:
            shutil.rmtree(folder,ignore_errors=True)
        _COMPAT_LOCK.release()


@app.get("/api/clinical-videos/patients/{pid}/play/{video_id}/compatible")
def serve_compatible_playback(pid:int,video_id:str,request:Request,token:str,mode:str="remux",user=core.Depends(core.current_user)):
    _require_reception_loopback(request)
    if not token or not re.fullmatch(r"[0-9a-f]{32}",video_id):
        raise core.HTTPException(403,"Sesión de reproducción no autorizada")
    clinical_id=_playback_patient(pid,video_id,token,request,user)
    _local_file(_row_by_id(video_id,clinical_id))
    with _PLAYBACK_LOCK:
        item=_COMPAT_FILES.get(_compat_key(token))
    if not item or item[0]!=mode or not item[1].is_file():
        raise core.HTTPException(404,"La copia temporal ya no está disponible")
    return _local_mp4_response(item[1],request.headers.get("range",""))


@app.post("/api/clinical-videos/patients/{pid}/play/{video_id}/vlc")
def open_reception_playback_vlc(pid:int,video_id:str,request:Request,token:str,user=core.Depends(core.current_user)):
    source=_verified_playback_original(pid,video_id,token,request,user)
    from clinical_vlc_player import launch_verified
    try:
        return launch_verified(source)
    except (OSError,RuntimeError) as error:
        message=str(error) if isinstance(error,RuntimeError) else "No se pudo iniciar VLC en esta PC"
        raise core.HTTPException(503,message) from None


@app.post("/api/clinical-videos/patients/{pid}/play/{video_id}/inline-vlc")
def authorize_inline_vlc(pid:int,video_id:str,request:Request,token:str,user=core.Depends(core.current_user)):
    source=_verified_playback_original(pid,video_id,token,request,user)
    from clinical_vlc_player import inline_ticket
    try:return inline_ticket(source)
    except (OSError,RuntimeError):raise core.HTTPException(503,"Motor VLC local no disponible") from None

@app.post("/api/clinical-vlc/consume/{ticket}")
def consume_reception_vlc(ticket:str,request:Request):
    _require_reception_loopback(request)
    if request.headers.get("origin") or request.headers.get("sec-fetch-site"):
        raise core.HTTPException(403,"Solo launcher nativo")
    from clinical_vlc_player import consume_inline_ticket
    try:return consume_inline_ticket(ticket)
    except RuntimeError:raise core.HTTPException(403,"Autorización vencida") from None

@app.get("/api/clinical-videos/patients/{pid}/play/{video_id}")
def reception_play_video(pid: int, video_id: str, request: Request,
                         token: str = "", user=core.Depends(core.current_user)):
    _require_reception_loopback(request)
    if not re.fullmatch(r"[0-9a-f]{32}", video_id):
        raise core.HTTPException(404, "Video no encontrado")
    clinical_id = _playback_patient(pid,video_id,token,request,user)
    row = _row_by_id(video_id, clinical_id)
    try:
        source = _local_file(row)
    except (FileNotFoundError, OSError):
        raise core.HTTPException(503, "El original no está disponible")
    return _local_mp4_response(source,request.headers.get("range",""))
