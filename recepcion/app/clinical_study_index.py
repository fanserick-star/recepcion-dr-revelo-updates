"""Clinical study index, additive to the existing private video library.

Foundation only: deliberately not registered as an HTTP route until import,
patient identity, backup, LAN and delivery integration have been tested.
Callers must resolve the patient using the existing verified link mechanism.
Never store file content or patient identifiers in R2 object names.
"""
from datetime import datetime, timezone
import secrets
import re

STUDY_TYPES = {"cistoscopia": "Cistoscopia", "ecografia": "Ecografía",
               "otro": "Otro estudio"}
_ID = re.compile(r"^[A-Za-z0-9_-]{1,100}$")


def _id(value):
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise ValueError("Identificador inválido")
    return value


def _date(value):
    d = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if d.tzinfo is None:
        raise ValueError("La fecha requiere zona horaria")
    return d.astimezone(timezone.utc).isoformat(timespec="seconds")


def init_schema(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS clinical_studies (
      id TEXT PRIMARY KEY,
      clinical_patient_id TEXT NOT NULL,
      study_type TEXT NOT NULL CHECK(study_type IN ('cistoscopia','ecografia','otro')),
      performed_at TEXT NOT NULL,
      created_at TEXT NOT NULL,
      UNIQUE(id,clinical_patient_id)
    )""")
    conn.execute("""CREATE TABLE IF NOT EXISTS clinical_study_videos (
      study_id TEXT NOT NULL,
      clinical_patient_id TEXT NOT NULL,
      video_id TEXT NOT NULL UNIQUE,
      PRIMARY KEY(study_id,video_id),
      FOREIGN KEY(study_id,clinical_patient_id)
        REFERENCES clinical_studies(id,clinical_patient_id),
      FOREIGN KEY(video_id) REFERENCES videos(id)
    )""")
    conn.execute("""CREATE TABLE IF NOT EXISTS clinical_study_documents (
      study_id TEXT NOT NULL,
      clinical_patient_id TEXT NOT NULL,
      kind TEXT NOT NULL CHECK(kind IN ('receta','informe','certificado','reposo')),
      document_id TEXT NOT NULL,
      PRIMARY KEY(clinical_patient_id,kind,document_id),
      FOREIGN KEY(study_id,clinical_patient_id)
        REFERENCES clinical_studies(id,clinical_patient_id)
    )""")
    conn.execute("""CREATE INDEX IF NOT EXISTS ix_clinical_studies_patient
                    ON clinical_studies(clinical_patient_id,performed_at DESC)""")


def create_study(conn, patient_id, study_type, performed_at):
    patient_id = _id(patient_id)
    if study_type not in STUDY_TYPES:
        raise ValueError("Tipo de estudio inválido")
    performed_at = _date(performed_at)
    sid = secrets.token_hex(16)
    conn.execute("""INSERT INTO clinical_studies
                 (id,clinical_patient_id,study_type,performed_at,created_at)
                 VALUES(?,?,?,?,?)""",
                 (sid,patient_id,study_type,performed_at,
                  datetime.now(timezone.utc).isoformat(timespec="seconds")))
    return sid


def attach_video(conn, patient_id, study_id, video_id):
    """One study per existing video. Never infer identity from filename/date.

    All mutations run inside the caller's transaction.
    The SQL predicate checks both patient identities atomically.
    """
    patient_id, study_id, video_id = map(_id, (patient_id,study_id,video_id))
    cursor = conn.execute("""INSERT INTO clinical_study_videos
        (study_id,clinical_patient_id,video_id)
        SELECT s.id,s.clinical_patient_id,v.id
        FROM clinical_studies s JOIN videos v
          ON v.clinical_patient_id=s.clinical_patient_id
        WHERE s.id=? AND s.clinical_patient_id=? AND v.id=?
          AND v.archived_at IS NULL
        ON CONFLICT(video_id) DO NOTHING""",(study_id,patient_id,video_id))
    if cursor.rowcount == 1:
        return True
    same = conn.execute("""SELECT 1 FROM clinical_study_videos m
        JOIN videos v ON v.id=m.video_id
        JOIN clinical_studies s ON s.id=m.study_id
        WHERE m.study_id=? AND m.clinical_patient_id=? AND m.video_id=?
          AND v.clinical_patient_id=? AND s.clinical_patient_id=?
          AND v.archived_at IS NULL""",
        (study_id,patient_id,video_id,patient_id,patient_id)).fetchone()
    if same:
        return False
    raise ValueError("Video no disponible para este estudio o ya agrupado")


def list_studies(conn, patient_id):
    """Metadata only; no storage paths, no cloud requests, no media reads."""
    patient_id = _id(patient_id)
    rows = conn.execute("""SELECT id,study_type,performed_at
        FROM clinical_studies WHERE clinical_patient_id=?
        ORDER BY performed_at DESC,id DESC""",(patient_id,)).fetchall()
    members = conn.execute("""SELECT m.study_id,v.id,v.recorded_at,v.size_bytes
        FROM clinical_study_videos m JOIN videos v ON v.id=m.video_id
        JOIN clinical_studies s ON s.id=m.study_id
        WHERE s.clinical_patient_id=? AND m.clinical_patient_id=?
          AND v.clinical_patient_id=? AND v.archived_at IS NULL
        ORDER BY v.recorded_at,v.id""",(patient_id,patient_id,patient_id)).fetchall()
    grouped = {}
    for sid,vid,recorded,size in members:
        grouped.setdefault(sid,[]).append({"id":vid,"recorded_at":recorded,
                                         "size_bytes":size})
    return [{"id":sid,"type":kind,"title":STUDY_TYPES[kind],
             "performed_at":performed,"videos":grouped.get(sid,[])}
            for sid,kind,performed in rows]


def attach_document(conn, patient_id, study_id, kind, document_id, verified_documents):
    """References only. Caller supplies freshly verified same-patient catalog."""
    patient_id, study_id, document_id = map(_id,(patient_id,study_id,document_id))
    if kind not in ("receta","informe","certificado","reposo") or (kind,document_id) not in verified_documents:
        raise ValueError("Documento no pertenece a esta ficha")
    if not conn.execute("SELECT 1 FROM clinical_studies WHERE id=? AND clinical_patient_id=?",(study_id,patient_id)).fetchone():
        raise ValueError("Estudio no pertenece a esta ficha")
    prior=conn.execute("SELECT study_id FROM clinical_study_documents WHERE clinical_patient_id=? AND kind=? AND document_id=?",(patient_id,kind,document_id)).fetchone()
    if prior:
        if prior[0]!=study_id:
            raise ValueError("Documento ya agrupado")
        return False
    conn.execute("INSERT INTO clinical_study_documents VALUES(?,?,?,?)",(study_id,patient_id,kind,document_id))
    return True

def document_memberships(conn, patient_id):
    patient_id=_id(patient_id)
    return {(kind,did):{"id":sid,"title":STUDY_TYPES[typ],"performed_at":date}
            for kind,did,sid,typ,date in conn.execute("""SELECT d.kind,d.document_id,s.id,s.study_type,s.performed_at
            FROM clinical_study_documents d JOIN clinical_studies s
              ON s.id=d.study_id AND s.clinical_patient_id=d.clinical_patient_id
            WHERE d.clinical_patient_id=?""",(patient_id,))}
