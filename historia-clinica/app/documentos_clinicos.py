from __future__ import annotations

import base64
import html
import json
import re
import sqlite3
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path

from fastapi import Request
from fastapi.responses import HTMLResponse, JSONResponse
import firma_electronica as firma


SHARED_DEFAULTS = {
    "doctor_name": "Dr. Armando Revelo",
    "specialty": "Cirujano Urólogo",
    "msp_registration": "LIBRO V FOLIO 0052 No. 5888",
    "senescyt_registration": "1006-07-669163",
    "society_membership": "MIEMBRO DE LA SOCIEDAD ECUATORIANA DE UROLOGIA",
    "center_name": "CENTRO DE UROLOGIA",
    "address": "QUEVEDO, SAN CAMILO, AV. JOSÉ JOAQUÍN DE OLMEDO Y PANAMÁ A 2 CUADRAS PARQUE BOCACHICO",
    "phones": "0968840690",
    "email": "Urorevelo-95@hotmail.com",
    "services_line": "Tratamientos especializados en riñones, cálculos, vejiga, próstata, venéreas, impotencia, infecciones recurrentes",
    "prescription_series_start": "100",
    "prescription_footer": "Dirección : Quevedo, san Camilo Av. José Joaquín de Olmedo y Panamá a 2 cuadras parque Bocachico\nTelf: 0968840690",
    "certificate_closing": "ES TODO CUANTO PUEDO CERTIFICAR A PETICION DEL INTERESADO.",
}

LOCAL_DEFAULTS = {
    "prescription_printer": "",
    "certificate_printer": "",
}

_OFFICIAL_DOCTOR_LOGO_B64 = "iVBORw0KGgoAAAANSUhEUgAAAGAAAABgCAMAAADVRocKAAAAwFBMVEX///////7///3+///+//7+//z8//3//v/+/v/+/v7+/vz+/f39/v79/vv9/f39/fv8/f38/fv6/fz9/Pz7/Pv4+/n2+ffw9PHn8ezh7Obe5+PS49nM3dq92MW10r6yys2jyquYwMGLvnl2u1tyvFlyullvvFeHt4x1uFx0uFpzuVpzuVlzuVhzuFtyuFpst1N8s4Nts1V4ro54obNos1FdoK5Qkq85iq46gaMkf6kRfLILdqwmbY4DcaogU2gHPlVMJVWFAAAJqklEQVR42u1aa3eqShItfKOogLxReUoaRbgMqCCa/P9/NdVoEvXOWoMe76eZWmfFxMbeXa9dVe0B+L/8sTCdTuef2bnP9YaCMAQGf/bY/uMay4vT0UiQpt1e/zWAFsfP8EWWZn0YCeN7tVhu9v27yA1fBJgC6EsXxTZ5EO7XhgNcs13bXqgA41e273ZGoNkkTZIoSVJXg7tjdlnFJnme5HnqLhWY9J93U08A081Xayqel7vqkGn/rg5ndh57Hq6s49TVQRgyT+7fnoBJoija1BL66RKmgx8EDha5Ry6LgZ8QHWZPOrrNg05iPwwvAHGQuNyI+wHoiG4SROt6bbXyEqLCk47uCLKbepvLFgiwWeEp+R8DgUZW26t26zD0EldinwOgNvA3N7KKjVsAnQTkd3Hrpwv8yDMKgOoGQX2+6x4RaiDcAvg3AOE6dlX2CR06PCxzsqIHDzbhZr1ahZGrjHp3+Ojj7SaKwhqAqjBpzhHjkeLGflArv95G4Wrr58vbVGPBzv0ojnF1W8dBmLhKv9dYAQnMlNQhGqY5cSOPYB50bkzA9lWSED9K4zRY1VZcpyZMn8ixj7wO0XVq28sFJizm0l2u8pgl+O6CuCS6AtgwbppsAp6v9vDGQ8soyEVLDUYPYYw84rq6rrpJbaN14qrQ1M1IEuklekIMHi236yM/CD2u+wHL1L8ko482GjYGWOYXgDWmkGy78kQSHh+aCNOpa+qY45dwpso2TYUpxoiHn4mjJF/lC5OoyBHD1h2V0GqgfXTcnHqBhoOX2I1NxAhuQtMoiG3bTReL1ADHAaHVvnXyfA6GqyxMSbbTOt5iV2pKdOjX2nMIYKq6RrZq3/pyQOr8IExggW+oxATDdklAU3IdIeN1GvKERoIQyYEEqatqLlmwEuw/VfanSHZY+fMEEixdfUGi+EIqEdEa2oilVIZODsPYs7Fu2TCSOYeqcNWgK4L1lWGxBpssTTu95jzS4XMA9FRpuiLEVscw/9r9APRkyL4smMkLL8ljQlbURNsIAYbPAmyCICZ+7spgfJ2Y7hWAE6H4MoCz8yD0VsiE4YWymwLUPrgCkO0qWHm5CdrnSWpdLTAYTk+fBhgpfQrXLwBBqDc0EQPyJUy/heaQ+vmpfCdSh5E/PzUsSevopuhQrmjYW4z7drq+A7BBOeGW3He9UT4/VZruNwBIRgNoTBWLvwGgBvojQHILQB9qShVDZNMoJNeOYhUQ7Fk0uuXVxGP6l44afHc1m2gVBERvTBX9EZKkt70CrFeUKA3qg8E3AOpjIuWGvz2BjwoIjUvmaDq2Uw+tRE9IfCyHmFknuXs94aglnDAPVHd7tVHkE8z5UXOA4ZhTkMK8kKw3IRKGCZhZOxCuQTIUYI+ZjJ7yt9gVYckPaPPKP9W3jJglNr5B4EcRFkOJoTtKV8YeS+B87UFiMdP8LVJWnn40L2ffkcSBjkSZprFrgthSqE2ka83tzpA5TspkPMZDYH9NPsx2fwpPSh+5U9JN01BA5KmPdYZnvqcPGkYGTFhQF8ulqSF/j54fzbpjoY7rPt+b1SYRfhNpUrMdP/hOjEm3+9qQw3LDYYfWrx1l69/3KeKOerXNobxhRkQXmLet4QSd8KmwLLxHWHTBSWLbtwaUT1/z+270D+B4NEh2H+YSOgGNxv5uzrKT2esAdDf+ERNL3PBR1ddkggXMegRA7mBGP7HDTiaTl63EXXzM3r9nfiG9jn8B6L8XVcB5kKbVA4BB35veaAmow6sAxt8Arrl8D8D+iQYP1YRl1AcA9mUTMZ12hxbkexNdAH59MJugAq8FKrZD/EMiX32gPxbh16KIGc4Gp8cwZWknJnHc3e6vpgFD0zaDWf/mOoJnaXcq9H4zjH0dAD+rYjM9GvRvZ5TiS+Om3Tex3QTz1gJxxHFsh+mwLIfzR2209ruu7ySwMla8VSrDEj1qvw2gL4AIkmnb9sfHB47OBqggMPA+aXPYwLtpkudJgj/yrc3MJu03Agzo/VQSRBtCPM8jHh17+HcCjDicC73tKorjTUTF3xrPNVr/td/WU/+24V7f3768AeC+ocex+wOGbwSYYa/u3QKQxJ313wjA/ycA9p0A7AMAzjODydtygMdiuLgH2OQL6HI892eh2mkPJrxEG0NRs5N7DVJHU2rdRL7bbb149B4vyjjXG87uUOxJdBulEdkXxd6ZK/SGj+deJKAZBuI8O5S4kap5UXjj49zm1LmzK4qdpUBLfsFSDIOcLFl73EEGZe7s/+VhFl/Pv4lIsc8sFdrzrCgyOh88y3z9qTwCqygcFWRrX1bn8ylex6vr+QM/PZ/PVbnH4/fwEI4C0rM9vMiou9LBwztlVVXHw86xk/CazFFEFhaajmLQ488PxfxZZmJBL3YqgHWojriLhcPHYnu9rg794K85et9w6kUL7emcrGcQmP6kpZUZtMCpjscyM6ivy3MRJ34YbVdB8ldxrs2jOsXxWGWiBHNEEBtX6PZo2t7tQL7sjyec76tqbxmmG0d+FG9tVaOABwerxL46nh181DppXGN6bYvMvFCmnF4ej8c5dJzqvJ/TBdVL/4pdnd74gJZVZzSiekAdDETYYWPTuH6JgDW9VqDaAWdVx70KkiBwmpcWdCwfDwUcyp3jOcM5oSqpCsP5QWycDQMJdg4rQ1aVlYMTa1VZoHToTJD8q0zdWYthWpzIK+WxVFnjSE/Bt/SDCk0vjPrSRYMM7Zthh1JVDihTGllhWuR1paFdgFYeDwrMUU18mJsX8qipCn0Rc4yXGIv6WAejrEp0Acfz3JIQV2cn+Gsf1N0RNWN2FX1RINv9XDU0GJqGcoF2FemH9zom0vnoaPVtnmYqUH8np1iHc4lzZkYfkbGpOT2VaxxqbsFUw51pJnHO4Vwh5dUM3ZJVw8IoLTOdxu+xOugCmuv33rZhjbTwI6ChDnhCS54iq56qsjygFEge5c5SGUyGY60izMusPRN7z3AFJmdBg59yxZHup2N2WZZDxZrTP7LDkTIFHkPNTg6MuSe/9eVBycodhdgfq+qMfLfPcG8qTrY7UII9Hw+OCJpT7A0Qni86HAN6VhyQsDVnVx7phreCZO3oIFq7Yo9kIvVeqDk8Zqvm7Gll1DSDnnt/uAjqYpmqajj7sqBUKE2HrzRJHY6nV0SaRUvyDq0zRzFQ8AXhLkUZQ3Mq/sGcMOBpeyXoc9ywjiCUWgcENC5tBQd/KJwkXb4gYkRF01E0Ve5eM17k3tDDt7nxWKTSbV2poNXtSiLP80PuXSMC3ZhpMe32YIATINtq/WP/l+N/Uv4NlQ2QvT14AJYAAAAASUVORK5CYII="

def _ensure_official_doctor_logo(root: Path) -> None:
    """Materializa el isotipo oficial del doctor para cabecera, receta y marca de agua."""
    try:
        static_dir = Path(root) / "static"
        static_dir.mkdir(parents=True, exist_ok=True)
        logo_path = static_dir / "doctor_logo.png"
        logo_bytes = base64.b64decode(_OFFICIAL_DOCTOR_LOGO_B64)
        if (not logo_path.is_file()) or logo_path.read_bytes() != logo_bytes:
            logo_path.write_bytes(logo_bytes)
    except Exception:
        # El programa debe seguir abriendo aunque Windows bloquee temporalmente el archivo.
        pass


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _id() -> str:
    return str(uuid.uuid4())


def _e(value) -> str:
    return html.escape("" if value is None else str(value))


def _connect(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def ensure_schema(db_path: Path) -> None:
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = _connect(db_path)
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS prescriptions(
              id TEXT PRIMARY KEY,
              patient_id TEXT NOT NULL,
              encounter_id TEXT,
              issued_at TEXT NOT NULL,
              series_no TEXT,
              diagnosis TEXT,
              cie10 TEXT,
              allergies TEXT,
              allergies_detail TEXT,
              items_json TEXT NOT NULL DEFAULT '[]',
              instructions TEXT,
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL,
              deleted_at TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_prescriptions_patient
              ON prescriptions(patient_id, issued_at DESC);
            CREATE INDEX IF NOT EXISTS idx_prescriptions_encounter
              ON prescriptions(encounter_id);

            CREATE TABLE IF NOT EXISTS certificates(
              id TEXT PRIMARY KEY,
              patient_id TEXT NOT NULL,
              encounter_id TEXT,
              issued_at TEXT NOT NULL,
              diagnosis TEXT,
              cie10 TEXT,
              additional_diagnosis TEXT,
              additional_cie10 TEXT,
              procedure_text TEXT,
              rest_days INTEGER NOT NULL DEFAULT 0,
              rest_from TEXT,
              rest_to TEXT,
              body_text TEXT NOT NULL,
              certificate_no TEXT,
              certificate_type TEXT NOT NULL DEFAULT 'medical',
              extra_json TEXT NOT NULL DEFAULT '{}',
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL,
              deleted_at TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_certificates_patient
              ON certificates(patient_id, issued_at DESC);
            CREATE INDEX IF NOT EXISTS idx_certificates_encounter
              ON certificates(encounter_id);

            CREATE TABLE IF NOT EXISTS clinic_settings(
              setting_key TEXT PRIMARY KEY,
              setting_value TEXT NOT NULL,
              updated_at TEXT NOT NULL,
              deleted_at TEXT
            );

            CREATE TABLE IF NOT EXISTS local_settings(
              setting_key TEXT PRIMARY KEY,
              setting_value TEXT NOT NULL,
              updated_at TEXT NOT NULL
            );
            """
        )
        def _ensure_columns(table: str, columns: list[tuple[str, str]]) -> None:
            existing = {str(r[1]) for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
            for name, ddl in columns:
                if name not in existing:
                    conn.execute(f'ALTER TABLE "{table}" ADD COLUMN "{name}" {ddl}')

        _ensure_columns("prescriptions", [
            ("patient_id","TEXT"),("encounter_id","TEXT"),("issued_at","TEXT"),
            ("series_no","TEXT"),("diagnosis","TEXT"),("cie10","TEXT"),
            ("allergies","TEXT"),("allergies_detail","TEXT"),
            ("items_json","TEXT NOT NULL DEFAULT '[]'"),("instructions","TEXT"),
            ("created_at","TEXT"),("updated_at","TEXT"),("deleted_at","TEXT"),
        ])
        _ensure_columns("certificates", [
            ("patient_id","TEXT"),("encounter_id","TEXT"),("issued_at","TEXT"),
            ("diagnosis","TEXT"),("cie10","TEXT"),("additional_diagnosis","TEXT"),
            ("additional_cie10","TEXT"),("procedure_text","TEXT"),
            ("rest_days","INTEGER NOT NULL DEFAULT 0"),("rest_from","TEXT"),
            ("rest_to","TEXT"),("body_text","TEXT"),("certificate_no","TEXT"),
            ("certificate_type","TEXT NOT NULL DEFAULT 'medical'"),("extra_json","TEXT NOT NULL DEFAULT '{}'"),
            ("created_at","TEXT"),("updated_at","TEXT"),("deleted_at","TEXT"),
        ])
        _ensure_columns("clinic_settings", [
            ("setting_value","TEXT"),("updated_at","TEXT"),("deleted_at","TEXT"),
        ])
        _ensure_columns("local_settings", [
            ("setting_value","TEXT"),("updated_at","TEXT"),
        ])

        stamp = _now()

        confirmed_migrations = {
            "address": {
                "",
                "QUEVEDO, SAN CAMILO, AV. JOSÉ JOAQUÍN DE OLMEDO Y PANAMÁ",
            },
            "phones": {"", "0989286631"},
            "services_line": {
                "",
                "Riñones - Próstata - Vejiga - Cálculos - Impotencia - Venéreas",
            },
            "prescription_footer": {
                "",
                "Dirección: Quevedo, San Camilo Av. José Joaquín de Olmedo y Panamá. Telf: 0989286631",
            },
        }
        for key, old_values in confirmed_migrations.items():
            current = conn.execute(
                "SELECT setting_value FROM clinic_settings WHERE setting_key=? AND COALESCE(deleted_at,'')=''",
                (key,),
            ).fetchone()
            if current and str(current["setting_value"] or "").strip() in old_values:
                conn.execute(
                    "UPDATE clinic_settings SET setting_value=?,updated_at=?,deleted_at=NULL WHERE setting_key=?",
                    (SHARED_DEFAULTS[key], stamp, key),
                )

        for key, value in SHARED_DEFAULTS.items():
            conn.execute(
                """INSERT OR IGNORE INTO clinic_settings(
                     setting_key,setting_value,updated_at,deleted_at
                   ) VALUES(?,?,?,NULL)""",
                (key, value, stamp),
            )
        for key, value in LOCAL_DEFAULTS.items():
            conn.execute(
                """INSERT OR IGNORE INTO local_settings(
                     setting_key,setting_value,updated_at
                   ) VALUES(?,?,?)""",
                (key, value, stamp),
            )
        conn.commit()
    finally:
        conn.close()


def _settings(conn: sqlite3.Connection) -> dict:
    out = dict(SHARED_DEFAULTS)
    for row in conn.execute(
        "SELECT setting_key,setting_value FROM clinic_settings WHERE deleted_at IS NULL"
    ).fetchall():
        out[str(row["setting_key"])] = str(row["setting_value"] or "")
    return out


def _local_settings(conn: sqlite3.Connection) -> dict:
    out = dict(LOCAL_DEFAULTS)
    for row in conn.execute(
        "SELECT setting_key,setting_value FROM local_settings"
    ).fetchall():
        out[str(row["setting_key"])] = str(row["setting_value"] or "")
    return out


def _age(birth_date: str | None) -> str:
    raw = str(birth_date or "").strip()
    if not raw:
        return ""
    try:
        born = date.fromisoformat(raw[:10])
        today = date.today()
        return str(today.year - born.year - ((today.month, today.day) < (born.month, born.day)))
    except Exception:
        return ""


def _canonical_patient_id(conn: sqlite3.Connection, patient_id: str) -> str:
    current = str(patient_id or "").strip()
    if not current:
        return current
    cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(patients)").fetchall()}
    if "merged_into_patient_id" not in cols:
        return current
    seen = set()
    for _ in range(8):
        if not current or current in seen:
            break
        seen.add(current)
        row = conn.execute(
            "SELECT merged_into_patient_id FROM patients WHERE id=? LIMIT 1",
            (current,),
        ).fetchone()
        if not row:
            break
        nxt = str(row["merged_into_patient_id"] or "").strip()
        if not nxt:
            break
        current = nxt
    return current


def _patient(conn: sqlite3.Connection, patient_id: str):
    patient_id = _canonical_patient_id(conn, patient_id)
    """
    Compatible con bases migradas antiguas.

    Algunas instalaciones históricas de Consulta Práctica tienen patients sin
    columna deleted_at. Las recetas/certificados no deben fallar por eso.
    """
    cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(patients)").fetchall()}
    if "deleted_at" in cols:
        return conn.execute(
            "SELECT * FROM patients WHERE id=? AND COALESCE(deleted_at,'')=''",
            (patient_id,),
        ).fetchone()
    return conn.execute(
        "SELECT * FROM patients WHERE id=?",
        (patient_id,),
    ).fetchone()


def _encounter(conn: sqlite3.Connection, encounter_id: str | None):
    if not encounter_id:
        return None
    return conn.execute("SELECT * FROM encounters WHERE id=?", (encounter_id,)).fetchone()


def _row_value(row, key: str, default=""):
    if row is None:
        return default
    try:
        keys = set(row.keys())
        if key not in keys:
            return default
        value = row[key]
        return default if value is None else value
    except Exception:
        return default


def _series(conn: sqlite3.Connection, settings: dict) -> str:
    start = 100
    try:
        start = int(settings.get("prescription_series_start") or 100)
    except Exception:
        pass
    rows = conn.execute(
        "SELECT series_no FROM prescriptions WHERE COALESCE(deleted_at,'')='' ORDER BY created_at DESC LIMIT 500"
    ).fetchall()
    nums = []
    for row in rows:
        try:
            nums.append(int(str(row["series_no"] or "").strip()))
        except Exception:
            pass
    return f"{max([start - 1, *nums]) + 1:05d}"


def _next_certificate_no(conn: sqlite3.Connection) -> str:
    rows = conn.execute(
        "SELECT certificate_no FROM certificates WHERE COALESCE(deleted_at,'')='' AND COALESCE(certificate_no,'')<>''"
    ).fetchall()
    nums = []
    for row in rows:
        raw = str(row["certificate_no"] or "").strip().upper()
        m = re.search(r"(\d+)$", raw)
        if m:
            try:
                nums.append(int(m.group(1)))
            except Exception:
                pass
    return f"CERT-{max([0, *nums]) + 1:06d}"


def _date_short(value: str) -> str:
    try:
        d = date.fromisoformat(str(value or "")[:10])
        return d.strftime("%d/%m/%Y")
    except Exception:
        return str(value or "")


def _date_words(value: str) -> str:
    months = [
        "", "ENERO", "FEBRERO", "MARZO", "ABRIL", "MAYO", "JUNIO",
        "JULIO", "AGOSTO", "SEPTIEMBRE", "OCTUBRE", "NOVIEMBRE", "DICIEMBRE",
    ]
    try:
        d = date.fromisoformat(value[:10])
        return f"{d.day} DE {months[d.month]} DEL {d.year}"
    except Exception:
        return value.upper()


def _number_words_es(value: int) -> str:
    n = max(0, int(value or 0))
    units = {
        0:"CERO",1:"UNO",2:"DOS",3:"TRES",4:"CUATRO",5:"CINCO",6:"SEIS",
        7:"SIETE",8:"OCHO",9:"NUEVE",10:"DIEZ",11:"ONCE",12:"DOCE",
        13:"TRECE",14:"CATORCE",15:"QUINCE",16:"DIECISÉIS",17:"DIECISIETE",
        18:"DIECIOCHO",19:"DIECINUEVE",20:"VEINTE",21:"VEINTIUNO",
        22:"VEINTIDÓS",23:"VEINTITRÉS",24:"VEINTICUATRO",25:"VEINTICINCO",
        26:"VEINTISÉIS",27:"VEINTISIETE",28:"VEINTIOCHO",29:"VEINTINUEVE",
        30:"TREINTA",
    }
    if n in units:
        return units[n]
    if n < 100:
        tens = {40:"CUARENTA",50:"CINCUENTA",60:"SESENTA",70:"SETENTA",80:"OCHENTA",90:"NOVENTA"}
        base = (n // 10) * 10
        return f"{tens.get(base, str(base))} Y {units.get(n % 10, str(n % 10))}"
    return str(n)


def _certificate_rest_date(value: str) -> str:
    months = [
        "", "ENERO", "FEBRERO", "MARZO", "ABRIL", "MAYO", "JUNIO",
        "JULIO", "AGOSTO", "SEPTIEMBRE", "OCTUBRE", "NOVIEMBRE", "DICIEMBRE",
    ]
    try:
        d = date.fromisoformat(str(value or "")[:10])
        return f"{d.day:02d} ({_number_words_es(d.day)}) DE {months[d.month]} DEL {d.year}"
    except Exception:
        return str(value or "").upper()


def _date_natural_es(value: str) -> str:
    months = [
        "", "enero", "febrero", "marzo", "abril", "mayo", "junio",
        "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre",
    ]
    try:
        d = date.fromisoformat(str(value or "")[:10])
        return f"{d.day} de {months[d.month]} de {d.year}"
    except Exception:
        return str(value or "")


def _date_short_two_year(value: str) -> str:
    try:
        d = date.fromisoformat(str(value or "")[:10])
        return d.strftime("%d/%m/%y")
    except Exception:
        return str(value or "")


def _certificate_body(patient, encounter, diagnosis: str, cie10: str,
                      additional: str, additional_cie10: str, procedure: str,
                      rest_days: int, rest_from: str, rest_to: str,
                      settings: dict) -> str:
    name = str(patient["name"] or "").upper()
    national_id = str(patient["national_id"] or "").strip()
    date_text = _date_words((encounter["encounter_date"] if encounter else "") or date.today().isoformat())
    time_text = str((encounter["encounter_time"] if encounter else "") or "").strip()
    dx = str(diagnosis or "").strip().upper()
    c10 = str(cie10 or "").strip().upper()
    adx = str(additional or "").strip().upper()
    ac10 = str(additional_cie10 or "").strip().upper()
    proc = str(procedure or "").strip().upper()

    pieces = []
    if dx:
        pieces.append(dx + (f" CIE-10: {c10}" if c10 else ""))

    if isinstance(additional, list):
        for item in additional:
            if not isinstance(item, dict):
                continue
            item_dx = str(item.get("diagnosis") or "").strip().upper()
            item_cie = str(item.get("cie10") or "").strip().upper()
            if item_dx:
                pieces.append(item_dx + (f" CIE-10: {item_cie}" if item_cie else ""))
    elif adx:
        pieces.append(adx + (f" CIE-10: {ac10}" if ac10 else ""))

    diagnoses = " + ".join(pieces) or "CUADRO CLÍNICO DESCRITO EN LA HISTORIA"

    identity = f" CON C.I. N.º {national_id}" if national_id else ""
    text = f"CERTIFICO, QUE {name}{identity}, FUE ATENDIDO(A) EL DÍA {date_text}"
    if time_text:
        text += f" A LAS {time_text}"
    text += f", POR PRESENTAR: {diagnoses}."
    if proc:
        text += f" POR LO CUAL SE REALIZA: {proc}."
    if rest_days > 0:
        day_label = "DÍA" if rest_days == 1 else "DÍAS"
        text += (
            f"\n\nTOTAL DE DÍAS CERTIFICADOS: {rest_days} ({_number_words_es(rest_days)}) {day_label}"
            f"\nDESDE: {_certificate_rest_date(rest_from)}"
            f"\nHASTA: {_certificate_rest_date(rest_to)}"
        )
    text += "\n\n" + str(settings.get("certificate_closing") or "").upper()
    return text


def _certificate_body_html(body_text: str, patient_name: str, national_id: str) -> str:
    """Escapa el texto y aplica énfasis visual sin modificar lo guardado."""
    safe = html.escape(str(body_text or ""))

    # Compatibilidad visual: unifica certificados antiguos y nuevos como "CIE-10:".
    safe = re.sub(r"\bCIE\s*-?\s*10\s*:?\s*", "CIE-10: ", safe, flags=re.IGNORECASE)

    escaped_name = html.escape(str(patient_name or "").strip())
    if escaped_name:
        safe = safe.replace(escaped_name, f"<strong>{escaped_name}</strong>", 1)

    escaped_id = html.escape(str(national_id or "").strip())
    if escaped_id:
        safe = safe.replace(escaped_id, f"<strong>{escaped_id}</strong>", 1)

    # Resalta toda la fecha de atención en la frase principal.
    safe = re.sub(
        r"(EL D[IÍ]A\s+)(\d{1,2}\s+DE\s+[A-ZÁÉÍÓÚÑ]+\s+DEL\s+\d{4})",
        lambda m: m.group(1) + "<strong>" + m.group(2) + "</strong>",
        safe,
        count=1,
        flags=re.IGNORECASE,
    )

    # Etiquetas clave del bloque de reposo.
    for label in ("TOTAL DE DÍAS CERTIFICADOS:", "DESDE:", "HASTA:"):
        safe = safe.replace(label, f"<strong>{label}</strong>")

    return safe


def _styles() -> str:
    return """
<style>
.docs-wrap{max-width:1180px;margin:0 auto;padding:24px}
.docs-head{display:flex;justify-content:space-between;gap:16px;align-items:flex-start;margin-bottom:18px}
.docs-grid{display:grid;grid-template-columns:1fr 1fr;gap:18px}
.docs-card{background:#fff;border:1px solid #d9e1eb;border-radius:14px;padding:18px;box-shadow:0 4px 18px #173b6610}
.docs-card h2,.docs-card h3{margin-top:0;color:#173b66}
.docs-fields{display:grid;grid-template-columns:1fr 1fr;gap:12px}
.docs-fields .full{grid-column:1/-1}
.docs-card label{display:flex;flex-direction:column;gap:5px;font-size:12px;font-weight:800;color:#44546a}
.docs-card input,.docs-card textarea,.docs-card select{padding:10px 11px;border:1px solid #cbd5e1;border-radius:9px;font:inherit;background:#fff}
.docs-card textarea{min-height:110px;resize:vertical}
.doc-actions{display:flex;gap:10px;flex-wrap:wrap;margin-top:16px}
.doc-actions button,.doc-actions a{border:0;border-radius:9px;padding:10px 14px;font-weight:800;text-decoration:none;cursor:pointer}
.doc-primary{background:#2b6aa7;color:#fff}.doc-light{background:#edf3f9;color:#173b66}.doc-muted{background:#e5e7eb;color:#374151}
.med-table{width:100%;border-collapse:collapse;table-layout:fixed}.med-table th,.med-table td{padding:7px 5px;border-bottom:1px solid #e5e7eb;text-align:left;overflow-wrap:break-word}.med-table th:first-child,.med-table td:first-child{width:32%}.med-table th:nth-child(2),.med-table td:nth-child(2){width:33%}.med-table th:nth-child(3),.med-table td:nth-child(3){width:35%}.med-table input{width:100%;box-sizing:border-box;min-height:48px;padding:10px 8px;font-size:14px}.med-table .m-presentation,.med-table .m-indications{font-size:14px}.med-table th{font-size:12px;line-height:1.3}
.list-table{width:100%;border-collapse:collapse}.list-table th,.list-table td{padding:10px;border-bottom:1px solid #e5e7eb;text-align:left}
.config-nav{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:16px}.config-nav a{padding:8px 10px;border-radius:8px;background:#edf3f9;color:#173b66;text-decoration:none;font-weight:800}
.config-status-grid{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin-top:12px}
.config-status-item{border:1px solid #d7e0ea;border-radius:11px;padding:13px 14px;display:flex;gap:10px;align-items:flex-start;background:#fff}
.config-status-item .mark{width:26px;height:26px;border-radius:50%;display:grid;place-items:center;background:#e8f5ee;color:#238451;font-weight:900;flex:none}
.config-status-item.pending .mark{background:#fff5dc;color:#a16a00}
.config-status-item.error .mark{background:#fdecec;color:#b42318}
.config-status-item b{display:block;color:#173b66}.config-status-item small{display:block;color:#64748b;margin-top:3px}
.config-tool-grid{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin-top:12px}
.config-tool-btn{border:1px solid #cbd5e1;border-radius:11px;background:#f8fafc;text-align:left;padding:14px;cursor:pointer;color:#173b66}
.config-tool-btn:hover{background:#edf3f9}.config-tool-btn:disabled{opacity:.65;cursor:wait}
.config-tool-btn b{display:block;font-size:14px}.config-tool-btn small{display:block;color:#64748b;margin-top:4px;line-height:1.3}
@media(max-width:850px){.config-status-grid,.config-tool-grid{grid-template-columns:1fr}}
@media(max-width:850px){.docs-grid,.docs-fields{grid-template-columns:1fr}.docs-fields .full{grid-column:auto}}
@media print{.no-print,header,footer{display:none!important}.print-sheet{box-shadow:none!important;border:0!important;margin:0!important}.docs-wrap{padding:0!important}}
</style>
"""




def _document_editor_shell(base, title: str, body: str, active: str) -> str:
    """Ventana de documento amplia, sin duplicar la navegación de Historia.

    El envoltorio normal conserva sus scripts y seguridad; solo el editor
    recibe una presentación independiente y protección de acciones repetidas.
    """
    page = base(title, body, active)
    marker = '<body class="cp-remaster-app">'
    if marker not in page:
        return page  # wrappers de pruebas y compatibilidad antigua
    page = page.replace(marker, '<body class="cp-remaster-app clinical-document-editor">', 1)
    page = page.replace("</head>", """
<style>
body.clinical-document-editor > header.topbar,
body.clinical-document-editor > footer{display:none!important}
body.clinical-document-editor > main{width:100%;max-width:1690px;box-sizing:border-box;
  padding:16px clamp(12px,2vw,32px) 40px}
body.clinical-document-editor .docs-wrap{max-width:1760px;padding:10px 0 26px}
body.clinical-document-editor .docs-head h1{font-size:clamp(24px,2.4vw,31px)}
body.clinical-document-editor .docs-card{padding:clamp(15px,1.6vw,24px)}
body.clinical-document-editor .docs-card label{font-size:14px}
body.clinical-document-editor .docs-card input,
body.clinical-document-editor .docs-card select,
body.clinical-document-editor .docs-card textarea{font-size:16px;min-height:43px}
body.clinical-document-editor .doc-actions button{min-height:48px;font-size:15px}
body.clinical-document-editor .doc-actions button:disabled{opacity:.58;cursor:wait}
body.clinical-document-editor .docs-grid{grid-template-columns:minmax(280px,.88fr) minmax(0,1.45fr);gap:20px}

/* v1.4.100 · controles sin desbordes en la ventana nativa WebView2.
   Respeta las columnas en pantallas amplias y evita campos sobrepuestos. */
body.clinical-document-editor .docs-wrap,
body.clinical-document-editor .docs-grid,
body.clinical-document-editor .docs-card,
body.clinical-document-editor .docs-fields,
body.clinical-document-editor .docs-fields > *,
body.clinical-document-editor .docs-card label{min-width:0;max-width:100%;box-sizing:border-box}
body.clinical-document-editor .docs-card input,
body.clinical-document-editor .docs-card select,
body.clinical-document-editor .docs-card textarea{
  display:block;width:100%;min-width:0;max-width:100%;box-sizing:border-box
}
body.clinical-document-editor .docs-fields{
  grid-template-columns:repeat(2,minmax(0,1fr))
}
body.clinical-document-editor .docs-fields .full{grid-column:1/-1}
body.clinical-document-editor .docs-card .med-table{
  width:100%;max-width:100%;table-layout:fixed;min-width:0
}
body.clinical-document-editor .docs-card .med-table th,
body.clinical-document-editor .docs-card .med-table td{
  min-width:0;overflow:hidden
}
body.clinical-document-editor .docs-card .med-table input{
  width:100%;min-width:0;max-width:100%;box-sizing:border-box
}
/* Historia 1.4.101: los formularios recuperan dos columnas en la
   ventana modal amplia. Sólo apilan paneles si el área útil es menor a 970px. */
@media(max-width:970px){
  body.clinical-document-editor .docs-grid{grid-template-columns:minmax(0,1fr);gap:14px}
}
@media(max-width:560px){
  body.clinical-document-editor .docs-fields{grid-template-columns:minmax(0,1fr)}
  body.clinical-document-editor .docs-fields .full{grid-column:1/-1}
}

body.clinical-document-editor .docs-wrap>.doc-actions{
  position:sticky;bottom:0;z-index:20;align-items:center;padding:14px;
  background:rgba(246,250,253,.97);border:1px solid #d4e1ed;
  border-radius:12px;box-shadow:0 -5px 22px rgba(21,57,96,.10)
}
body.clinical-document-editor .doc-dirty-warning{
  margin:0 0 14px;padding:10px 14px;border:1px solid #eacb87;
  border-radius:9px;background:#fff8e8;color:#754d12;
  font-size:13px;font-weight:750
}
body.clinical-document-editor .doc-dirty-warning[hidden]{display:none!important}
@media(max-width:970px){body.clinical-document-editor .docs-grid{grid-template-columns:1fr}}
body.clinical-document-editor .doc-progress{position:fixed;z-index:9990;bottom:18px;
  left:50%;transform:translateX(-50%);width:min(92vw,640px);box-sizing:border-box;
  padding:17px 22px;text-align:center;border-radius:12px;
  border:2px solid #2b6aa7;background:#fff;color:#173b66;
  box-shadow:0 12px 40px #173b6640;font-size:17px;font-weight:800}
body.clinical-document-editor .doc-progress[data-state="done"]{border-color:#21744e}
body.clinical-document-editor .doc-progress[data-state="error"]{border-color:#b42318}
body.clinical-document-editor .doc-progress[hidden]{display:none!important}
@media(max-width:850px){
  body.clinical-document-editor > main{padding:12px 12px 30px}
  body.clinical-document-editor .docs-wrap{padding:8px 0}
}
@media print{body.clinical-document-editor .doc-progress{display:none!important}}
</style>
</head>""", 1)
    page = page.replace("</body>", """
<div id="clinical-document-progress" class="doc-progress" role="status" aria-live="polite" hidden></div>
<script>
window.historiaDocumentAction=(function(){
  'use strict';
  let busy=false,lastPrintAt=0,releaseTimer=0;
  const REPEAT_WAIT_MS=20000;
  const banner=document.getElementById('clinical-document-progress');
  let editorDirty=false, editorRevision=0;
  window.historiaEditorHasUnsaved=()=>editorDirty;
  window.historiaEditorConfirmDiscard=()=>{editorDirty=false;return true;};
  window.historiaDocumentClose=()=>{
    if(window.parent!==window && typeof window.parent.historiaReturnToDocuments==='function')
      return window.parent.historiaReturnToDocuments();
    if(window.parent!==window && typeof window.parent.historiaCloseClinicalOverlay==='function')
      return window.parent.historiaCloseClinicalOverlay();
    window.close();return true;
  };
  // El protector también funciona en WebView2 y en pruebas sin DOM completo.
  const wrap=typeof document.querySelector==='function'?document.querySelector('.docs-wrap'):null;
  const warning=wrap?document.createElement('div'):{hidden:true};
  if(wrap){
    warning.className='doc-dirty-warning';
    warning.hidden=true;
    warning.setAttribute('role','status');
    warning.textContent='Hay cambios sin guardar en este documento. Guárdelos antes de cerrar la ventana.';
    wrap.querySelector('.docs-head')?.insertAdjacentElement('afterend',warning);
  }
  function trackEdit(event){
    const field=event.target;
    if(!wrap||!wrap.contains(field)||!field?.matches?.('input,textarea,select')
       ||field.readOnly||field.disabled)return;
    editorDirty=true;
    editorRevision+=1;
    warning.hidden=false;
  }
  if(typeof document.addEventListener==='function'){
    document.addEventListener('input',trackEdit,true);
    document.addEventListener('change',trackEdit,true);
  }
  window.historiaEditorRevision=()=>editorRevision;
  window.historiaEditorMarkSaved=(revision)=>{
    if(typeof revision==='number'&&revision!==editorRevision)return;
    editorDirty=false;
    warning.hidden=true;
  };
  if(typeof window.addEventListener==='function'){
    window.addEventListener('beforeunload',event=>{
      if(!editorDirty)return;
      event.preventDefault();
      event.returnValue='';
    });
  }
  function announce(message,level){
    banner.textContent=message;
    banner.dataset.state=level||'working';
    banner.hidden=false;
  }
  function updatePrintGate(id){
    const button=document.getElementById(id);
    if(!button)return;
    clearTimeout(releaseTimer);
    const wait=Math.max(0,REPEAT_WAIT_MS-(Date.now()-lastPrintAt));
    button.disabled=busy||wait>0;
    if(wait>0)releaseTimer=setTimeout(()=>{if(!busy)button.disabled=false;},wait+30);
  }
  return async function(mode, ids, stateId, work){
    const printing=mode==='print';
    const printId=ids.find(id=>id.endsWith('-print'));
    const remaining=REPEAT_WAIT_MS-(Date.now()-lastPrintAt);
    if(busy){announce('Ya estamos preparando este documento. Evite pulsar de nuevo.','working');return false;}
    if(printing&&remaining>0){
      announce('Impresión ya solicitada. Espere '+Math.ceil(remaining/1000)+' segundos para otra copia.','done');
      return false;
    }
    busy=true;
    const buttons=ids.map(id=>document.getElementById(id)).filter(Boolean);
    const printButton=document.getElementById(printId);
    const original=printButton?printButton.textContent:'';
    const state=document.getElementById(stateId);
    buttons.forEach(button=>button.disabled=true);
    if(printing){
      if(printButton)printButton.textContent='Preparando impresión…';
      if(state)state.textContent='Preparando documento e impresora…';
      announce('Preparando documento y enviando a la impresora…','working');
    }else{
      announce(mode==='save'?'Guardando documento…':mode==='sign'?'Preparando firma…':'Preparando vista previa…','working');
    }
    let sent=false;
    const actionRevision=window.historiaEditorRevision?.();
    try{
      const result=await work();
      if(printing){
        sent=result===true;
        if(sent){
          lastPrintAt=Date.now();
          if(state)state.textContent='Solicitud de impresión enviada';
          announce('Solicitud enviada a Windows. Espere antes de solicitar otra copia.','done');
          window.historiaEditorMarkSaved?.(actionRevision);
        }else{
          announce('No se confirmó el envío de impresión. Revise el aviso y la impresora.','error');
        }
      }else if(result!==false){
        if(mode==='save'||mode==='preview')window.historiaEditorMarkSaved?.(actionRevision);
        banner.hidden=true;
      }else{
        banner.hidden=true;
      }
      return result;
    }catch(error){
      announce(error&&error.message?error.message:'No se pudo procesar el documento.','error');
      return false;
    }finally{
      busy=false;
      buttons.forEach(button=>button.disabled=false);
      if(printButton)printButton.textContent=original;
      updatePrintGate(printId);
    }
  };
})();
</script>
</body>""", 1)
    return page

def _inline_signature_activation_dialog() -> str:
    """Activación local de firma sin abandonar el editor o guardar el documento."""
    return """
<style>
.hcs-backdrop[hidden]{display:none!important}
.hcs-backdrop{position:fixed;inset:0;z-index:99999;display:flex;align-items:center;justify-content:center;background:#10223699;padding:16px}
.hcs-dialog{width:min(100%,520px);max-height:90vh;overflow:auto;box-sizing:border-box;background:#fff;border-radius:16px;padding:22px;box-shadow:0 20px 65px #173b6655;color:#173b66}
.hcs-dialog h2{font-size:21px;margin:0 0 8px}.hcs-dialog p{line-height:1.5}
.hcs-dialog label{display:block;font-weight:800;margin-top:16px}
.hcs-dialog input{width:100%;box-sizing:border-box;margin-top:6px;padding:11px;border:1px solid #cbd5e1;border-radius:9px;font-size:16px}
.hcs-dialog input[type=checkbox]{width:18px;height:18px;margin:2px 0;padding:0;flex:none}
.hcs-dialog button{padding:10px 14px;border:0;border-radius:9px;font-weight:800;cursor:pointer;background:#edf3f9;color:#173b66}
.hcs-dialog button:disabled{opacity:.65}.hcs-dialog .hcs-primary{background:#2b6aa7;color:#fff}
.hcs-buttons{display:flex;flex-wrap:wrap;gap:10px;margin-top:15px}
#hcs-message{min-height:22px;color:#a12e2a;margin-top:12px;font-size:13px}
</style>
<div class="hcs-backdrop" id="hcs-backdrop" hidden>
 <div class="hcs-dialog" role="dialog" aria-modal="true" aria-labelledby="hcs-title">
  <h2 id="hcs-title">Activar firma electrónica</h2>
  <p id="hcs-help">El certificado permanece abierto sin perder lo que ha escrito.</p>
  <button id="hcs-select" type="button">Seleccionar certificado .p12 / .pfx</button>
  <label>Contraseña del certificado<input id="hcs-password" type="password" autocomplete="off"></label>
  <label style="display:flex;align-items:flex-start;gap:9px;font-weight:650;font-size:14px;line-height:1.4">
   <input id="hcs-remember" type="checkbox">Recordar de forma cifrada en este usuario de Windows al reiniciar Historia Clínica
  </label>
  <p style="font-size:12px;color:#64748b">Solo en esta PC; no se envía a Neón. Bloquee la sesión de Windows al ausentarse. Cada firma requiere pulsar Firmar PDF.</p>
  <div class="hcs-buttons">
   <button type="button" id="hcs-cancel">Volver al certificado</button>
   <button type="button" id="hcs-activate" class="hcs-primary">Activar y continuar</button>
  </div>
  <div id="hcs-message" role="status" aria-live="polite"></div>
 </div>
</div>
<script>
window.historiaEnsureSignatureReady=async function(){
 const resp=await fetch('/api/firma/status?t='+Date.now(),{cache:'no-store'});
 const status=await resp.json().catch(()=>({}));
 if(!resp.ok||!status.ok)throw new Error(status.error||'No se pudo comprobar la firma electrónica.');
 if(status.configured&&status.unlocked)return true;
 return new Promise(resolve=>{
  const overlay=document.getElementById('hcs-backdrop'),pass=document.getElementById('hcs-password');
  const remember=document.getElementById('hcs-remember');
  const message=document.getElementById('hcs-message'),choose=document.getElementById('hcs-select');
  const activate=document.getElementById('hcs-activate'),cancel=document.getElementById('hcs-cancel');
  const previous=document.activeElement;let busy=false;
  overlay.hidden=false;pass.value='';message.textContent='';
  remember.checked=!!status.remembered;remember.disabled=!status.remember_supported;
  document.getElementById('hcs-help').textContent=status.configured?
   'La firma está configurada, pero bloqueada. Ingrese su contraseña sin salir del certificado.':
   'Seleccione el certificado .p12 o .pfx y active su firma aquí. El texto del certificado no se perderá.';
  choose.textContent=status.configured?'Cambiar certificado .p12 / .pfx':'Seleccionar certificado .p12 / .pfx';
  pass.focus();
  function setBusy(value){busy=value;choose.disabled=value;activate.disabled=value;cancel.disabled=value;}
  function done(ok){if(busy)return;overlay.hidden=true;pass.value='';remember.checked=false;choose.onclick=null;activate.onclick=null;cancel.onclick=null;pass.onkeydown=null;if(previous&&previous.focus)previous.focus();resolve(ok);}
  cancel.onclick=()=>done(false);
  pass.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();activate.click();}};
  choose.onclick=async()=>{
   if(busy)return;setBusy(true);message.textContent='Seleccionando certificado…';
   try{const r=await fetch('/api/firma/seleccionar-certificado',{method:'POST'});
    const j=await r.json().catch(()=>({}));
    if(!r.ok||!j.ok)throw new Error(j.error||'No se pudo seleccionar el certificado.');
    message.textContent='Archivo seleccionado. Ingrese la contraseña.';pass.focus();
   }catch(e){message.textContent=e.message||'Error al seleccionar el archivo.';}finally{setBusy(false);}
  };
  activate.onclick=async()=>{
   if(busy)return;if(!pass.value){message.textContent='Ingrese la contraseña.';pass.focus();return;}
   setBusy(true);message.textContent='Activando firma…';
   try{const r=await fetch('/api/firma/desbloquear',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({password:pass.value,remember:remember.checked})});
    const j=await r.json().catch(()=>({}));pass.value='';
    if(!r.ok||!j.ok)throw new Error(j.error||'No se pudo activar la firma.');
    setBusy(false);done(true);
   }catch(e){message.textContent=e.message||'Contraseña incorrecta.';setBusy(false);pass.focus();}
  };
 });
};
</script>
"""


def _paginate_free_document(page_html: str, text: str) -> str:
    """Repeat the original letterhead, footer and watermark on each A4 sheet."""
    import textwrap
    lines = []
    for paragraph in text.split("\n"):
        lines.extend(textwrap.wrap(paragraph.expandtabs(4), width=62, replace_whitespace=False,
                                   drop_whitespace=False, break_long_words=True, break_on_hyphens=False) or [""])
    chunks = [lines[i:i+19] for i in range(0,len(lines),19)] or [[]]
    first = page_html.index("<main class='sheet'>")
    last = page_html.index("</main>", first) + len("</main>")
    template = page_html[first:last]
    body_start = template.index("<div class='body'>") + len("<div class='body'>")
    body_end = template.index("</div>", body_start)
    sheets = []
    for index, chunk in enumerate(chunks):
        sheet = template[:body_start] + _e("\n".join(chunk)) + template[body_end:]
        if index != len(chunks)-1:
            sheet = sheet[:sheet.index("<div class='sign'>")] + sheet[sheet.index("<img class='watermark'"):]
        sheet = sheet.replace("</main>",f"<span class='free-page-no'>{index+1} / {len(chunks)}</span></main>")
        sheets.append(sheet)
    page_html = page_html[:first] + "\n".join(sheets) + page_html[last:]
    styles = """<style>
.sheet{width:210mm!important;height:297mm!important;min-height:297mm!important;padding:8mm 14mm 19mm!important;overflow:hidden!important;margin:0 auto 10px!important}
.cert-title{font-size:15pt!important;margin:5mm 0 0!important;overflow-wrap:anywhere}
.issue-date{margin:4mm 1mm 0!important}.body{font-size:12pt!important;line-height:1.35!important;margin-top:6mm!important;text-align:left!important;overflow-wrap:anywhere}
.sign{position:absolute!important;left:14mm!important;bottom:21mm!important;margin:0!important}.sign .atte{margin-bottom:7mm!important}
.free-page-no{position:absolute;right:14mm;bottom:16mm;font-size:8pt;color:#64748b}
@media print{.sheet{margin:0!important;break-after:page;page-break-after:always}.sheet:last-of-type{break-after:auto;page-break-after:auto}html,body{height:auto!important}}
</style>"""
    return page_html.replace("</head>",styles+"</head>",1)

def install(app, context: dict) -> None:
    db_path = Path(context["DB_PATH"])
    base = context["base"]
    get_sync_status = context.get("get_sync_status")
    data_dir = Path(context["ROOT"]) / "data"
    _ensure_official_doctor_logo(Path(context["ROOT"]))


    @app.get("/api/documentos/impresora")
    def document_printer(kind: str = "certificate"):
        with _connect(db_path) as conn:
            local = _local_settings(conn)
        key = "prescription_printer" if str(kind or "").lower() in {"recipe", "receta", "rx"} else "certificate_printer"
        return JSONResponse({"ok": True, "printer": str(local.get(key) or "")})
    doctor_name = str(context.get("DOCTOR_NAME") or "Dr. Armando Revelo")

    def ensure_document_encounter(conn, patient_id: str, encounter_id: str = "", queue_id: str = "",
                                  encounter_date: str = "", encounter_time: str = "",
                                  from_consultation: bool = False):
        enc_id = str(encounter_id or "").strip()
        qid = str(queue_id or "").strip()
        if enc_id:
            row = conn.execute(
                "SELECT id,patient_id,queue_id,note_status FROM encounters WHERE id=? LIMIT 1",
                (enc_id,),
            ).fetchone()
            if not row or str(row["patient_id"] or "") != str(patient_id):
                raise ValueError("La consulta indicada no pertenece a este paciente.")
            return enc_id, (str(row["queue_id"] or "").strip() or qid)
        if not from_consultation:
            return None, qid

        if qid:
            row = conn.execute(
                """SELECT id FROM encounters
                   WHERE patient_id=? AND queue_id=? AND note_status='draft'
                     AND COALESCE(deleted_at,'')=''
                   ORDER BY updated_at DESC LIMIT 1""",
                (patient_id, qid),
            ).fetchone()
            if row:
                return str(row["id"]), qid

        stamp = _now()
        enc_id = _id()
        enc_date = str(encounter_date or date.today().isoformat())
        enc_time = str(encounter_time or datetime.now().strftime("%H:%M"))
        conn.execute(
            """INSERT INTO encounters(
               id,patient_id,encounter_date,encounter_time,clinical_note,diagnosis,treatment,
               source,source_record_hash,is_legacy_locked,created_at,updated_at,deleted_at,
               note_status,signed_at,signed_by,copied_from_encounter_id,queue_id,created_by
               ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                enc_id,patient_id,enc_date,enc_time,"","","",
                "historia_clinica","document:"+enc_id,0,stamp,stamp,None,
                "draft",None,None,None,qid or None,doctor_name,
            ),
        )
        return enc_id, qid

    def mark_document_activity(conn, queue_id: str, patient_id: str, stamp: str):
        qid = str(queue_id or "").strip()
        if not qid:
            return
        try:
            conn.execute(
                """UPDATE waiting_queue
                   SET status='in_consultation',started_at=COALESCE(started_at,?),
                       clinical_patient_id=COALESCE(clinical_patient_id,?),updated_at=?
                   WHERE id=? AND status IN ('waiting','in_consultation')""",
                (stamp, patient_id, stamp, qid),
            )
        except sqlite3.OperationalError:
            pass


    @app.get("/documentos/centro", response_class=HTMLResponse)
    def patient_document_center(patient_id: str, encounter_id: str = "", queue_id: str = "",
                                encounter_date: str = "", encounter_time: str = "", from_consultation: int = 0):
        from urllib.parse import urlencode, quote
        import patient_document_panel as panel
        with _connect(db_path) as conn:
            patient_id = _canonical_patient_id(conn, patient_id)
            patient = _patient(conn, patient_id)
            if not patient:
                return HTMLResponse("Paciente no encontrado.", status_code=404)
            if encounter_id:
                enc = _encounter(conn, encounter_id)
                if not enc or str(enc["patient_id"]) != patient_id:
                    return HTMLResponse("La consulta no pertenece a este paciente.", status_code=409)
            archive = panel.render_patient_documents(conn, patient_id)
        qs = urlencode(dict(patient_id=patient_id, encounter_id=encounter_id, queue_id=queue_id,
                            encounter_date=encounter_date, encounter_time=encounter_time,
                            from_consultation=1 if from_consultation else 0))
        back = "/paciente/" + quote(patient_id, safe="")
        if from_consultation:
            back += "/nueva?" + urlencode(dict(encounter_id=encounter_id, queue_id=queue_id))
        cards = [
            ("Rx", "Receta médica", "Medicamentos e indicaciones", "/recetas/nueva", ""),
            ("✓", "Certificado médico", "Certificado de atención", "/certificados/nuevo", ""),
            ("◷", "Certificado de reposo", "Reposo o aislamiento", "/certificados/reposo/nuevo", ""),
            ("▤", "Informe de cistoscopia", "Hallazgos y conclusiones", "/informes/nuevo", "&tipo=cistoscopia"),
            ("▥", "Informe de ecografía", "Estudio y resultados", "/informes/nuevo", "&tipo=ecografia"),
            ("▤", "Ecografía testicular", "Testículos, epidídimos y Doppler", "/informes/nuevo", "&tipo=ecografia_testicular"),
            ("✎", "Documento libre", "Título y contenido personalizados", "/documentos/libre/nuevo", ""),
            ("§", "Consentimiento informado", "Formulario para imprimir", "/consentimiento/nuevo", ""),
        ]
        tiles = "".join(
            f"<a class='hub-card' href='{_e(route+'?'+qs+suffix)}'><span class='hub-icon'>{_e(icon)}</span><b>{_e(title)}</b><small>{_e(desc)}</small><span class='hub-arrow'>→</span></a>"
            for icon,title,desc,route,suffix in cards
        )
        body = f"""<style>
.hub{{max-width:1400px;margin:auto;color:#183d5c;padding:0}}
.hub-head{{display:flex;justify-content:space-between;align-items:center;gap:15px;background:white;border:1px solid #d6e5f1;border-radius:15px;padding:10px 16px;margin-bottom:9px}}
.hub-head h1{{margin:3px 0;font-size:20px}}.hub-head small{{font-size:11px;letter-spacing:.08em;color:#6a8197;font-weight:800}}.hub-head p{{margin:4px 0;color:#566e85;font-size:14px}}
.hub-head a{{border:1px solid #caddec;border-radius:9px;padding:10px 14px;background:#fff;color:#255c89;text-decoration:none;font-weight:800}}
.hub-tabs{{display:flex;gap:8px;margin:0 0 9px}}.hub-tabs button{{flex:1;max-width:220px;padding:9px 15px;border:1px solid #cddfec;border-radius:9px;background:white;color:#355c7d;font-weight:800;cursor:pointer}}
.hub-tabs button[aria-selected=true]{{background:#1d6095;color:white;border-color:#1d6095}}
.hub-grid{{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:9px}}
.hub-card{{position:relative;display:grid;gap:7px;align-content:center;min-height:105px;padding:11px 12px;border:1px solid #d2e2ee;border-radius:13px;background:#fff;color:#183d5c;text-decoration:none;box-sizing:border-box}}
.hub-card:hover,.hub-card:focus-visible{{border-color:#4383b7;background:#f1f8ff}}.hub-icon{{width:36px;height:36px;display:grid;place-items:center;background:#e9f3fb;color:#246699;border-radius:9px;font-weight:900;font-size:17px}}
.hub-card b{{font-size:14px}}.hub-card small{{font-size:12px;color:#60758a}}.hub-arrow{{position:absolute;right:15px;top:17px;color:#7e9db8}}
.hub-card:nth-child(7) .hub-icon{{background:#e3f5ea;color:#23764d}}
.hub [hidden]{{display:none!important}}.hub-archive{{padding:0}}.hub .cp-patient-documents{{margin:0!important}}
@media(max-width:900px){{.hub-grid{{grid-template-columns:repeat(3,minmax(0,1fr))}}}}@media(max-width:680px){{.hub-grid{{grid-template-columns:repeat(2,minmax(0,1fr))}}}}@media(max-width:550px){{.hub-grid{{grid-template-columns:1fr}}}}
</style><section class='hub' data-documents-center='1'><div class='hub-head'><div><small>ARCHIVO CLÍNICO · DOCUMENTOS</small><h1>{_e(_row_value(patient,'name'))}</h1><p>Crear, consultar e imprimir desde un único espacio.</p></div><a id='hc-hub-return' href='{_e(back)}'>← Volver a Historia</a></div>
<div class='hub-tabs' role='tablist'><button type='button' id='hub-create-tab' role='tab' aria-selected='true' aria-controls='hub-create'>Crear documento</button><button type='button' id='hub-archive-tab' role='tab' aria-selected='false' aria-controls='hub-archive'>Historial de documentos</button></div>
<div id='hub-create' role='tabpanel' class='hub-grid'>{tiles}</div>
<div id='hub-archive' role='tabpanel' class='hub-archive' hidden>{archive}</div></section>
<script>
(()=>{{
 const a=document.getElementById('hub-create-tab'),b=document.getElementById('hub-archive-tab');
 function tab(history){{a.setAttribute('aria-selected',String(!history));b.setAttribute('aria-selected',String(history));document.getElementById('hub-create').hidden=history;document.getElementById('hub-archive').hidden=!history;}}
 a.onclick=()=>tab(false);b.onclick=()=>tab(true);
 document.getElementById('hc-hub-return').onclick=ev=>{{if(window.parent!==window&&window.parent.historiaCloseClinicalOverlay){{ev.preventDefault();window.parent.historiaCloseClinicalOverlay();}}}};
}})();
</script>"""
        return HTMLResponse(_document_editor_shell(base, "Centro de documentos", body, "documentos"))

    @app.get("/documentos/libre/nuevo", response_class=HTMLResponse)
    def free_document_new(patient_id: str, encounter_id: str = "", queue_id: str = "", encounter_date: str = "", encounter_time: str = "", from_consultation: int = 0):
        from urllib.parse import urlencode
        with _connect(db_path) as conn:
            patient_id = _canonical_patient_id(conn, patient_id)
            patient = _patient(conn, patient_id)
            if not patient:
                return HTMLResponse("Paciente no encontrado.", status_code=404)
            if encounter_id:
                enc = _encounter(conn, encounter_id)
                if not enc or str(enc["patient_id"]) != patient_id:
                    return HTMLResponse("La consulta no pertenece a este paciente.", status_code=409)
        ctx = dict(patient_id=patient_id, encounter_id=encounter_id, queue_id=queue_id, encounter_date=encounter_date, encounter_time=encounter_time, from_consultation=bool(from_consultation))
        context_json = json.dumps(ctx, ensure_ascii=False).replace("<", "\\u003c")
        back = "/documentos/centro?" + urlencode(ctx | {"from_consultation": int(bool(from_consultation))})
        body = f"""{_styles()}<section class='docs-wrap' style='max-width:1250px;margin:auto'>
<div class='docs-head'><div><span class='eyebrow'>DOCUMENTO LIBRE</span><h1>{_e(_row_value(patient,'name'))}</h1><p>Redacte con el membrete oficial del consultorio. No se generará ningún diagnóstico automáticamente.</p></div></div>
<div class='docs-card'><div class='docs-fields'>
<label class='full'>Título del documento<input id='free-title' maxlength='100' placeholder='Ej. Indicaciones médicas' required></label>
<label>Fecha de emisión<input type='date' id='free-date' value='{date.today().isoformat()}'></label>
<label>Paciente<input readonly value='{_e(_row_value(patient,"name"))}'></label>
<label class='full'>Contenido<textarea id='free-body' rows='13' maxlength='30000' placeholder='Escriba aquí el contenido…' required></textarea></label>
</div><small>El logo, membrete y pie se incorporan al imprimir. Los textos largos se distribuyen en varias hojas.</small></div>
<div class='doc-actions'><button type='button' class='doc-primary' id='free-save'>Guardar</button><button type='button' class='doc-light' id='free-preview'>Vista previa</button><button type='button' class='doc-primary' id='free-print'>Guardar e imprimir</button><button type='button' class='doc-light' id='free-sign'>Firmar PDF</button><span id='free-state' class='doc-save-state'>Sin guardar</span><a class='doc-light' id='free-back' href='{_e(back)}'>← Documentos</a></div>
</section>{_inline_signature_activation_dialog()}
<script>
(()=>{{
const ctx={context_json};let saved=null, signed=false;
const fields=['free-title','free-date','free-body'];
const ids=['free-save','free-preview','free-print','free-sign'];
const state=document.getElementById('free-state');
const value=id=>document.getElementById(id).value;
async function persist(){{
 if(signed)return saved;
 const revision=window.historiaEditorRevision?.();
 const p={{...ctx,document_id:saved?.id||'',title:value('free-title'),issued_date:value('free-date'),body_text:value('free-body')}};
 const r=await fetch('/api/documentos/libre',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify(p)}});
 const d=await r.json().catch(()=>({{}}));if(!r.ok||!d.ok)throw Error(d.error||d.detail||'No se pudo guardar');
 saved=d;if(d.encounter_id)ctx.encounter_id=d.encounter_id;window.historiaEditorMarkSaved?.(revision);state.textContent='Guardado sin firma';
 if(window.parent!==window)window.parent.postMessage({{type:'clinical-document-saved',encounter_id:d.encounter_id||''}},location.origin);
 return d;
}}
async function sign(d){{
 if(signed)return true;
 const r=await fetch('/api/firma/documento/certificado/'+encodeURIComponent(d.id),{{cache:'no-store',headers:{{Accept:'application/pdf'}}}});
 if(!r.ok){{const problem=await r.json().catch(()=>({{}}));throw Error(problem.error||problem.detail||'No se pudo firmar; queda guardado sin firma');}}
 const pdf=await r.blob();if((await pdf.slice(0,5).text())!=='%PDF-')throw Error('La firma no devolvió PDF válido');
 signed=true;fields.forEach(id=>document.getElementById(id).readOnly=true);state.textContent='Firmado electrónicamente';return true;
}}
async function act(mode){{
 if(mode==='sign'&&!signed&&!(await window.historiaEnsureSignatureReady()))return false;
 const d=await persist();
 if(mode==='save')return true;
 if(mode==='preview'){{location.assign(signed?'/api/firma/original/certificado/'+encodeURIComponent(d.id):d.preview_url);return true;}}
 if(mode==='sign'){{await sign(d);location.assign('/api/firma/original/certificado/'+encodeURIComponent(d.id));return true;}}
 if(mode==='print'){{
   const r=await fetch('/api/firma/status',{{cache:'no-store'}});if(!r.ok)throw Error('No se pudo verificar el estado de firma.');
   const info=await r.json();
   if(info.configured&&info.unlocked)await sign(d);
   else state.textContent='Guardado sin firma electrónica';
   return await window.historiaNativePrint(signed?'/api/firma/original/certificado/'+encodeURIComponent(d.id):d.preview_url,'certificate');
 }}
}}
for(const [id,mode] of [['free-save','save'],['free-preview','preview'],['free-print','print'],['free-sign','sign']])document.getElementById(id).onclick=()=>window.historiaDocumentAction(mode,ids,'free-state',()=>act(mode));
document.getElementById('free-back').onclick=ev=>{{if(window.parent!==window&&window.parent.historiaReturnToDocuments){{ev.preventDefault();window.parent.historiaReturnToDocuments();}}}};
}})();
</script>"""
        return HTMLResponse(_document_editor_shell(base, "Documento libre", body, "documentos"))

    @app.post("/api/documentos/libre")
    async def free_document_save(request: Request):
        firma._require_local(request)
        p = await request.json()
        title = str(p.get("title") or "").strip()
        content = str(p.get("body_text") or "").replace("\r\n","\n").replace("\r","\n").strip()
        issued = str(p.get("issued_date") or "")
        if not title or len(title)>100 or not content or len(content)>30000:
            return JSONResponse({"ok":False,"error":"Ingrese un título (hasta 100 caracteres) y contenido (hasta 30 000)."}, status_code=400)
        try:
            date.fromisoformat(issued)
        except ValueError:
            return JSONResponse({"ok":False,"error":"Fecha inválida."},status_code=400)
        supplied_id = str(p.get("document_id") or "").strip()
        if supplied_id and not re.fullmatch(r"[A-Za-z0-9_-]{1,100}",supplied_id):
            return JSONResponse({"ok":False,"error":"Identificador inválido."},status_code=400)
        cid = supplied_id or _id()
        stamp = _now()
        with firma._FREE_DOCUMENT_LOCK, _connect(db_path) as conn:
            conn.execute("BEGIN IMMEDIATE")
            patient_id = _canonical_patient_id(conn, str(p.get("patient_id") or ""))
            if not _patient(conn,patient_id):
                return JSONResponse({"ok":False,"error":"Paciente no encontrado."},status_code=404)
            enc_id = str(p.get("encounter_id") or "")
            if enc_id:
                enc = _encounter(conn,enc_id)
                if not enc or str(enc["patient_id"]) != patient_id:
                    return JSONResponse({"ok":False,"error":"La consulta no pertenece al paciente."},status_code=409)
            existing = conn.execute("SELECT * FROM certificates WHERE id=?", (cid,)).fetchone()
            if supplied_id and not existing:
                return JSONResponse({"ok":False,"error":"Documento no encontrado."},status_code=404)
            if existing:
                if existing["deleted_at"] or existing["certificate_type"]!="document_free" or existing["patient_id"]!=patient_id or str(existing["encounter_id"] or "")!=enc_id:
                    return JSONResponse({"ok":False,"error":"No se puede modificar este documento."},status_code=409)
                if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='electronic_signatures'").fetchone() and conn.execute("SELECT 1 FROM electronic_signatures WHERE document_type='certificado' AND document_id=? LIMIT 1",(cid,)).fetchone():
                    return JSONResponse({"ok":False,"error":"Documento firmado: cree otro para corregirlo."},status_code=409)
            if not existing and not enc_id and p.get("from_consultation"):
                try:
                    enc_id, qid = ensure_document_encounter(conn,patient_id,"",str(p.get("queue_id") or ""),str(p.get("encounter_date") or ""),str(p.get("encounter_time") or ""),True)
                except ValueError as exc:
                    return JSONResponse({"ok":False,"error":str(exc)},status_code=409)
            issued_at=issued+"T"+datetime.now().strftime("%H:%M:%S")
            details=json.dumps({"version":1,"document_type":"document_free","title":title},ensure_ascii=False)
            if existing:
                conn.execute("UPDATE certificates SET issued_at=?,procedure_text=?,body_text=?,extra_json=?,updated_at=? WHERE id=?",
                             (issued_at,title,content,details,stamp,cid))
            else:
                conn.execute("""INSERT INTO certificates(id,patient_id,encounter_id,issued_at,diagnosis,cie10,additional_diagnosis,
                  additional_cie10,procedure_text,rest_days,rest_from,rest_to,body_text,certificate_no,certificate_type,extra_json,created_at,updated_at,deleted_at)
                  VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,NULL)""",
                  (cid,patient_id,enc_id or None,issued_at,"","","","",title,0,"","",content,"","document_free",details,stamp,stamp))
            conn.commit()
        return JSONResponse({"ok":True,"id":cid,"encounter_id":enc_id,"preview_url":f"/certificados/{cid}/vista"})

    @app.get("/recetas", response_class=HTMLResponse)
    def prescriptions_list(patient_id: str = ""):
        with _connect(db_path) as conn:
            args = []
            where = "WHERE COALESCE(r.deleted_at,'')=''"
            if patient_id:
                patient_id = _canonical_patient_id(conn, patient_id)
                where += " AND r.patient_id=?"
                args.append(patient_id)
            rows = conn.execute(
                f"""SELECT r.*,p.name,p.national_id
                    FROM prescriptions r
                    JOIN patients p ON p.id=r.patient_id
                    {where}
                    ORDER BY r.issued_at DESC LIMIT 300""",
                args,
            ).fetchall()
        body_rows = "".join(
            f"<tr><td>{_e(r['issued_at'][:16].replace('T',' '))}</td>"
            f"<td>{_e(r['name'])}</td><td>{_e(r['series_no'])}</td>"
            f"<td>{_e(r['diagnosis'])}</td>"
            f"<td><a href='/recetas/{_e(r['id'])}/vista' target='_blank'>Ver</a> · <a href='/recetas/{_e(r['id'])}/vista?print_now=1' target='_blank'>Reimprimir</a></td></tr>"
            for r in rows
        ) or "<tr><td colspan='5'>No hay recetas emitidas.</td></tr>"
        body = f"""
        {_styles()}
        <section class='docs-wrap'>
          <div class='docs-head'><div><span class='eyebrow'>DOCUMENTOS</span><h1>Recetas médicas</h1>
          <p>Recetas guardadas en la historia y sincronizadas con la nube.</p></div></div>
          <div class='docs-card'><table class='list-table'>
          <thead><tr><th>Fecha</th><th>Paciente</th><th>Serie</th><th>Diagnóstico</th><th></th></tr></thead>
          <tbody>{body_rows}</tbody></table></div>
        </section>"""
        return HTMLResponse(base("Recetas médicas", body, "recetas"))

    @app.get("/recetas/nueva", response_class=HTMLResponse)
    def prescription_new(patient_id: str, encounter_id: str = "", queue_id: str = "", encounter_date: str = "", encounter_time: str = "", from_consultation: int = 0):
        with _connect(db_path) as conn:
            patient_id = _canonical_patient_id(conn, patient_id)
            patient = _patient(conn, patient_id)
            if not patient:
                return HTMLResponse(base("Receta médica", "<p>Paciente no encontrado.</p>", "recetas"), status_code=404)
            encounter = _encounter(conn, encounter_id)
            settings = _settings(conn)
            series = _series(conn, settings)
        diagnosis = str((encounter["diagnosis"] if encounter else "") or "")
        issued = _now()
        body = f"""
        {_styles()}
        <section class='docs-wrap'>
          <div class='docs-head'><div><span class='eyebrow'>RECETA MÉDICA</span><h1>{_e(_row_value(patient, 'name'))}</h1>
          <p>La consulta permanece abierta. Los datos del paciente se llenan automáticamente.</p></div></div>
          <div class='docs-grid'>
            <div class='docs-card'>
              <h3>Datos del paciente</h3>
              <div class='docs-fields'>
                <label class='full'>Nombre<input value='{_e(_row_value(patient, 'name'))}' readonly></label>
                <label>Cédula<input value='{_e(_row_value(patient, 'national_id'))}' readonly></label>
                <label>Edad<input value='{_e(_age(_row_value(patient, 'birth_date')))}' readonly></label>
                <label>Sexo<input value='{_e(_row_value(patient, 'sex'))}' readonly></label>
                <label>Fecha<input id='rx-date' type='date' value='{date.today().isoformat()}'></label>
                <label>Diagnóstico<input id='rx-dx' value='{_e(diagnosis)}'></label>
                <label>CIE-10<input id='rx-cie'></label>
                <label>Serie No.<input id='rx-series' value='{_e(series)}'></label>
                <label>Alergias<select id='rx-allergy'><option>NO</option><option>SÍ</option></select></label>
                <label class='full'>Detalle alergias<input id='rx-allergy-detail'></label>
              </div>
            </div>
            <div class='docs-card'>
              <h3>Medicamentos / Indicaciones</h3>
              <p style='color:#64748b;font-size:12px;line-height:1.5'>Izquierda: nombre y presentación/cantidad. Derecha: nombre e indicaciones. Cada dato se escribe una sola vez.</p>
              <table class='med-table' id='med-table'><thead><tr><th>Nombre</th><th>Presentación y cantidad</th><th>Indicaciones</th></tr></thead><tbody>
                {''.join("<tr><td><input class='m-name' placeholder='Ej. AUGMENTIN BID' aria-label='Nombre del medicamento'></td><td><input class='m-presentation' placeholder='Ej. 875/125 MG TABLETAS X 20' aria-label='Presentación y cantidad'></td><td><input class='m-indications' placeholder='Ej. Tomar 1 tableta cada 12 horas' aria-label='Indicaciones'></td></tr>" for _ in range(4))}
              </tbody></table>
              <div class='doc-actions'><button class='doc-light' type='button' id='add-med'>Agregar medicamento</button></div>
              <label>Indicaciones adicionales<textarea id='rx-instructions'></textarea></label>
            </div>
          </div>
          <div class='doc-actions'>
            <button class='doc-primary' id='rx-save'>Guardar</button>
            <button class='doc-light' id='rx-preview'>Vista previa</button>
            <button class='doc-primary' id='rx-print'>Imprimir</button>
            <button class='doc-light' id='rx-pdf'>PDF firmado</button>
            <span class='doc-save-state' id='rx-state'>Sin guardar</span>
            <button class='doc-muted' onclick='window.historiaDocumentClose?window.historiaDocumentClose():window.close()'>Cancelar</button>
          </div>
        </section>
        <script>
        const patientId={json.dumps(patient_id)}, queueId={json.dumps(queue_id)}, encounterDate={json.dumps(encounter_date)}, encounterTime={json.dumps(encounter_time)}, fromConsultation={"true" if from_consultation else "false"};
        let encounterId={json.dumps(encounter_id)}, prescriptionId=null;
        function addRow(){{
          const tr=document.createElement('tr');
          tr.innerHTML="<td><input class='m-name' placeholder='Ej. AUGMENTIN BID' aria-label='Nombre del medicamento'></td><td><input class='m-presentation' placeholder='Ej. 875/125 MG TABLETAS X 20' aria-label='Presentación y cantidad'></td><td><input class='m-indications' placeholder='Ej. Tomar 1 tableta cada 12 horas' aria-label='Indicaciones'></td>";
          document.querySelector('#med-table tbody').appendChild(tr);
        }}
        document.getElementById('add-med').onclick=addRow;
        function items(){{
          return [...document.querySelectorAll('#med-table tbody tr')].map(tr=>({{
            medication:tr.querySelector('.m-name').value.trim(),
            presentation_quantity:tr.querySelector('.m-presentation').value.trim(),
            indications:tr.querySelector('.m-indications').value.trim()
          }})).filter(x=>x.medication);
        }}
        function notifyParent(encId){{
          try{{(window.opener&&!window.opener.closed?window.opener:(window.parent!==window?window.parent:null))?.postMessage({{type:'clinical-document-saved',encounter_id:encId||''}},location.origin)}}catch(_e){{}}
        }}
        async function saveRx(showNotice=false){{
          const revision=window.historiaEditorRevision?.();
          const payload={{
            prescription_id:prescriptionId,patient_id:patientId,encounter_id:encounterId,
            queue_id:queueId,encounter_date:encounterDate,encounter_time:encounterTime,from_consultation:fromConsultation,
            issued_date:document.getElementById('rx-date').value,
            series_no:document.getElementById('rx-series').value,diagnosis:document.getElementById('rx-dx').value,
            cie10:document.getElementById('rx-cie').value,allergies:document.getElementById('rx-allergy').value,
            allergies_detail:document.getElementById('rx-allergy-detail').value,items:items(),
            instructions:document.getElementById('rx-instructions').value
          }};
          const r=await fetch('/api/recetas',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify(payload)}});
          const j=await r.json().catch(()=>({{}}));
          if(!r.ok||!j.ok)throw new Error(j.error||'No se pudo guardar la receta');
          prescriptionId=j.id||prescriptionId;
          if(j.encounter_id)encounterId=j.encounter_id;
          notifyParent(encounterId);
          window.historiaEditorMarkSaved?.(revision);
          const state=document.getElementById('rx-state');
          if(state)state.textContent='Guardada';
          if(showNotice&&window.showAppToast)showAppToast('Receta guardada correctamente.','success');
          return j;
        }}
        async function openPreview(mode='preview'){{
          try{{
            const j=await saveRx(false);
            if(mode==='print'){{
              try{{
                const sr=await fetch('/api/firma/status?t='+Date.now(),{{cache:'no-store'}});
                if(sr.ok){{
                  const ss=await sr.json().catch(()=>({{}}));
                  if(ss.configured&&ss.unlocked){{
                    const signed=await fetch('/api/firma/documento/receta/'+encodeURIComponent(j.id),{{cache:'no-store'}});
                    if(!signed.ok&&window.showAppToast)showAppToast('La receta se imprimirá, pero no se pudo crear su PDF firmado.','error');
                  }}else if(ss.configured&&!ss.unlocked&&window.showAppToast){{
                    showAppToast('Firma electrónica bloqueada: se imprimirá normalmente sin generar el PDF firmado.','info');
                  }}
                }}
              }}catch(_sigError){{if(window.showAppToast)showAppToast('No se pudo archivar la copia firmada; la impresión continuará.','info')}}
              if(!window.historiaNativePrint)throw new Error('Reabra Historia Clínica para activar la impresión directa.');
              return await window.historiaNativePrint(j.preview_url,'recipe');
            }}
            if(mode==='pdf'){{
              const sr=await fetch('/api/firma/status?t='+Date.now(),{{cache:'no-store'}});
              const ss=await sr.json().catch(()=>({{}}));
              if(!sr.ok||!ss.configured)throw new Error('Configure la firma electrónica en Configuración > Firma electrónica.');
              if(!ss.unlocked)throw new Error('La firma electrónica está bloqueada. Abra Configuración > Firma electrónica e ingrese la contraseña.');
              window.open('/api/firma/documento/receta/'+encodeURIComponent(j.id),'_blank');
              return;
            }}
            window.open(j.preview_url,'_blank');
          }}catch(e){{alert(e.message);return false;}}
        }}
        document.getElementById('rx-save').onclick=()=>window.historiaDocumentAction('save',['rx-save','rx-preview','rx-print','rx-pdf'],'rx-state',()=>saveRx(true));
        document.getElementById('rx-preview').onclick=()=>window.historiaDocumentAction('preview',['rx-save','rx-preview','rx-print','rx-pdf'],'rx-state',()=>openPreview('preview'));
        document.getElementById('rx-print').onclick=()=>window.historiaDocumentAction('print',['rx-save','rx-preview','rx-print','rx-pdf'],'rx-state',()=>openPreview('print'));
        document.getElementById('rx-pdf').onclick=()=>window.historiaDocumentAction('sign',['rx-save','rx-preview','rx-print','rx-pdf'],'rx-state',()=>openPreview('pdf'));
        </script>"""
        return HTMLResponse(_document_editor_shell(base, "Receta médica", body, "recetas"))

    @app.post("/api/recetas")
    async def prescription_save(request: Request):
        payload = await request.json()
        patient_id = str(payload.get("patient_id") or "").strip()
        if not patient_id:
            return JSONResponse({"ok": False, "error": "patient_id requerido"}, status_code=400)
        stamp = _now()
        issued_date = str(payload.get("issued_date") or date.today().isoformat())
        issued_at = issued_date + "T" + datetime.now().strftime("%H:%M:%S")
        rid = str(payload.get("prescription_id") or "").strip() or _id()
        with _connect(db_path) as conn:
            patient_id = _canonical_patient_id(conn, patient_id)
            if not _patient(conn, patient_id):
                return JSONResponse({"ok": False, "error": "Paciente no encontrado"}, status_code=404)
            try:
                enc_id, qid = ensure_document_encounter(
                    conn, patient_id, str(payload.get("encounter_id") or ""),
                    str(payload.get("queue_id") or ""), str(payload.get("encounter_date") or ""),
                    str(payload.get("encounter_time") or ""), bool(payload.get("from_consultation")),
                )
            except ValueError as exc:
                return JSONResponse({"ok": False, "error": str(exc)}, status_code=409)
            current = conn.execute(
                "SELECT id,patient_id FROM prescriptions WHERE id=? AND COALESCE(deleted_at,'')=''",
                (rid,),
            ).fetchone()
            values = (
                patient_id, enc_id, issued_at, str(payload.get("series_no") or ""),
                str(payload.get("diagnosis") or "").upper(), str(payload.get("cie10") or "").upper(),
                str(payload.get("allergies") or "NO").upper(), str(payload.get("allergies_detail") or "").upper(),
                json.dumps(payload.get("items") or [], ensure_ascii=False),
                str(payload.get("instructions") or "").upper(), stamp,
            )
            if current:
                if str(current["patient_id"] or "") != patient_id:
                    return JSONResponse({"ok": False, "error": "La receta pertenece a otro paciente"}, status_code=409)
                conn.execute(
                    """UPDATE prescriptions SET patient_id=?,encounter_id=?,issued_at=?,series_no=?,diagnosis=?,cie10=?,
                       allergies=?,allergies_detail=?,items_json=?,instructions=?,updated_at=? WHERE id=?""",
                    values + (rid,),
                )
            else:
                conn.execute(
                    """INSERT INTO prescriptions(
                       id,patient_id,encounter_id,issued_at,series_no,diagnosis,cie10,allergies,
                       allergies_detail,items_json,instructions,created_at,updated_at,deleted_at
                       ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,NULL)""",
                    (rid,) + values[:-1] + (stamp, stamp),
                )
            mark_document_activity(conn, qid, patient_id, stamp)
            conn.commit()
        return JSONResponse({"ok": True, "id": rid, "encounter_id": enc_id, "preview_url": f"/recetas/{rid}/vista"})

    @app.get("/recetas/{rx_id}/vista", response_class=HTMLResponse)
    def prescription_preview(rx_id: str, print_now: int = 0, signature_space: int = 0):
        with _connect(db_path) as conn:
            row = conn.execute(
                """SELECT r.*,p.name,p.national_id,p.birth_date,p.sex
                   FROM prescriptions r JOIN patients p ON p.id=r.patient_id
                   WHERE r.id=?""",
                (rx_id,),
            ).fetchone()
            settings = _settings(conn)
        if not row:
            return HTMLResponse("Receta no encontrada", status_code=404)

        try:
            items = json.loads(row["items_json"] or "[]")
        except Exception:
            items = []

        # Los nombres de medicamentos se imprimen sin ordinales (ambas copias).
        meds = "".join(
            (
                "<div class='med-item'>"
                f"<div class='med-name'>{_e(str(x.get('medication') or '').upper())}</div>"
                "<div class='med-line'>"
                + " ".join(
                    part for part in (
                        _e(str(x.get("dose") or "").upper()),
                        _e(str(x.get("frequency") or "").upper()),
                        _e(str(x.get("duration") or "").upper()),
                    ) if part
                )
                + "</div></div>"
            )
            for x in items
        )
        if not meds:
            meds = "<div class='med-empty'>Sin medicamentos registrados.</div>"

        # Las recetas anteriores siguen imprimiéndose como se guardaron:
        # dos copias idénticas con su campo antiguo "dose".
        # Sólo los ítems nuevos llevan presentación e indicaciones separadas.
        split_prescription = any(
            isinstance(item, dict) and (
                "presentation_quantity" in item or "indications" in item
            )
            for item in items
        )
        left_meds = meds
        right_meds = meds
        paired_meds = ""
        medication_density = ""
        if split_prescription:
            # Sin numeración en ninguna mitad; se mantiene la cuadrícula alineada.
            # Una FILA por medicamento, con dos columnas que comparten altura.
            # Los nombres de ambos lados arrancan a la misma cota incluso
            # cuando la indicación o presentación ocupa varias líneas.
            pair_rows = []
            for item in items:
                if not isinstance(item, dict):
                    continue
                name = _e(str(item.get("medication") or "").strip().upper())
                if not name:
                    continue
                presentation = _e(str(item.get("presentation_quantity") or "").strip().upper())
                indications = _e(str(item.get("indications") or "").strip().upper())
                left_content = (
                    f"<div class='med-name'>{name}"
                    + (f" <span class='med-presentation'>{presentation}</span>"
                       if presentation else "")
                    + "</div>"
                )
                right_content = (
                    f"<div class='med-name'>{name}</div>"
                    + (f"<div class='med-line'>{indications}</div>"
                       if indications else "")
                )
                pair_rows.append(
                    "<div class='rx-med-pair'>"
                    f"<div class='med-item rx-med-left'>{left_content}</div>"
                    f"<div class='med-item rx-med-right'>{right_content}</div>"
                    "</div>"
                )
            paired_meds = "".join(pair_rows) or (
                "<div class='rx-med-pair'>"
                "<div class='med-empty'>Sin medicamentos registrados.</div>"
                "<div class='med-empty'>Sin medicamentos registrados.</div>"
                "</div>"
            )
            # Las copias mantienen cabeceras, marca de agua y pies originales.
            # Los medicamentos van en una única cuadrícula superpuesta al A4,
            # no en listas independientes dentro de cada copia.
            left_meds = ""
            right_meds = ""
            medication_count = len(pair_rows)
            medication_density = (
                " rx-med-many" if medication_count >= 8 else
                (" rx-med-medium" if medication_count >= 6 else "")
            )

        instructions = str(row["instructions"] or "").strip()
        allergy_detail = str(row["allergies_detail"] or "").strip()
        allergy = str(row["allergies"] or "NO").strip().upper()
        allergy_yes = "X" if allergy == "SI" else ""
        allergy_no = "X" if allergy != "SI" else ""

        issued_date = _date_short(row["issued_at"])
        series = str(row["series_no"] or "").strip()
        try:
            series = f"{int(series):05d}"
        except Exception:
            pass

        confirmed_footer = (
            "Dirección : Quevedo, san Camilo Av. José Joaquín de Olmedo y Panamá "
            "a 2 cuadras parque Bocachico<br><b>Telf: 0968840690</b>"
        )

        one = f"""
        <section class='rx-copy'>
          <div class='brand-box'>
            <img class='brand-logo' src='/static/doctor_logo.png' alt='Logo'>
            <div class='brand-copy'>
              <h1>DR. ARMANDO REVELO</h1>
              <h2>Cirujano Urólogo</h2>
              <div class='senescyt'>Reg. Senescyt: {_e(settings.get('senescyt_registration'))}</div>
              <div class='services'>Tratamientos especializados en riñones,<br>
              cálculos, vejiga, próstata, venéreas, impotencia,<br>
              infecciones recurrentes</div>
            </div>
          </div>

          <div class='patient-block'>
            <div class='field-row'><b>Fecha:</b><span>{_e(issued_date)}</span></div>
            <div class='field-row'><b>Nombre:</b><span>{_e(row['name'])}</span></div>
            <div class='triple'>
              <b>Sexo:</b><span>{_e(row['sex'])}</span>
              <b>Cédula:</b><span>{_e(row['national_id'])}</span>
              <b>Edad:</b><span>{_e(_age(row['birth_date']))}</span>
            </div>
            <div class='diagnosis-row'>
              <b>Diagnóstico:</b><span>{_e(row['diagnosis'])}</span>
              <b>CIE 10:</b><span>{_e(row['cie10'])}</span>
            </div>
            <div class='allergy-series'>
              <div class='allergy'><b>Alergias:</b>&nbsp; Sí <u>{allergy_yes or '&nbsp;&nbsp;&nbsp;'}</u>&nbsp; No <u>{allergy_no or '&nbsp;&nbsp;&nbsp;'}</u>
              {f"<small>{_e(allergy_detail.upper())}</small>" if allergy_detail else ""}</div>
              <div class='series'>Serie No: {_e(series)}</div>
            </div>
          </div>

          <div class='rp'>
            __RX_MEDICATIONS_PLACEHOLDER_1432__
            __RX_EXTRA_PLACEHOLDER_1432__
          </div>

          <img class='watermark' src='/static/doctor_logo.png' alt=''>
          <footer>
            {confirmed_footer}
            <svg class='bottom-stripe' viewBox='0 0 100 8' preserveAspectRatio='none' aria-hidden='true'>
              <path d='M0 4 C18 1,36 1,55 3 L55 8 L0 8 Z' fill='#45972f'></path>
              <path d='M55 3 C72 5,86 6,100 4 L100 8 L55 8 Z' fill='#1595c6'></path>
            </svg>
          </footer>
        </section>
        """

        # Sólo la vista HTML/PDF nueva separa las mitades; los PDFs PAdES
        # ya firmados no se regeneran ni se sobrescriben.
        extra_html = (
            f"<div class='extra'>{_e(instructions).replace(chr(10),'<br>')}</div>"
            if instructions else ""
        )
        left_copy = (
            one.replace("__RX_MEDICATIONS_PLACEHOLDER_1432__", left_meds)
               .replace("__RX_EXTRA_PLACEHOLDER_1432__", "" if split_prescription else extra_html)
        )
        right_copy = (
            one.replace("__RX_MEDICATIONS_PLACEHOLDER_1432__", right_meds)
               .replace("__RX_EXTRA_PLACEHOLDER_1432__", "" if split_prescription else extra_html)
        )
        if split_prescription:
            left_copy = left_copy.replace(
                "<section class='rx-copy'>",
                f"<section class='rx-copy rx-copy-v2{medication_density}'>", 1,
            )
            right_copy = right_copy.replace(
                "<section class='rx-copy'>",
                f"<section class='rx-copy rx-copy-v2{medication_density}'>", 1,
            )
        # Una capa común al ancho de ambas mitades garantiza una cuadrícula
        # con filas de altura compartida. No se usa JavaScript para imprimir.
        aligned_meds_html = (
            f"<div class='rx-paired-medications{medication_density}'>"
            + paired_meds
            + (f"<div class='rx-paired-extra'>{extra_html}</div>" if extra_html else "")
            + "</div>"
            if split_prescription else ""
        )

        # Sólo al generar el PDF para firma se reserva un espacio para QR y sello;
        # la vista e impresión ordinaria siguen exactamente como antes.
        sheet_class = "sheet rx-signed-preview" if signature_space else "sheet"
        html_doc = f"""<!doctype html>
<html>
<head>
<meta charset='utf-8'>
<meta name='viewport' content='width=device-width,initial-scale=1'>
<title>Receta médica · {_e(row['name'])}</title>
<style>
:root{{--blue:#1595c6;--green:#45972f;--ink:#172033;}}
*{{box-sizing:border-box}}
html,body{{margin:0;font-family:Arial,Helvetica,sans-serif;color:var(--ink)}}
body{{background:#dfe5ea;padding:14px}}
.toolbar{{width:210mm;max-width:100%;margin:0 auto 8px;display:flex;gap:8px;align-items:center;flex-wrap:wrap}}
.toolbar button{{border:0;border-radius:9px;background:#173b66;color:#fff;padding:10px 15px;font-weight:800;cursor:pointer}}
.toolbar span{{font-size:12px;color:#475569}}
.sheet{{
  width:210mm;height:297mm;margin:0 auto;background:white;display:grid;
  position:relative; /* ancla la cuadrícula compartida al A4, no a la ventana */
  /* A4 real: conservar izquierda segura (8 mm) y aprovechar 2 mm más
     de la mitad derecha. Margen exterior derecho 6 mm + 3,5 mm internos. */
  padding:0 6mm 0 8mm;grid-template-columns:97mm 99mm;
  overflow:hidden;box-shadow:0 8px 28px #0f172a2c;
}}
.rx-copy{{
  width:97mm;height:292mm;position:relative;overflow:hidden;padding:0 3.5mm;
  background:#fff;
}}
.rx-copy:last-child{{width:99mm}}
.rx-copy:first-child{{border-right:.25mm solid #e5e7eb}}
.brand-box{{
  height:36mm;border:1px solid #8fb3aa;border-radius:2.2mm;display:grid;
  grid-template-columns:19mm 1fr;align-items:center;gap:1.5mm;padding:2mm 2.4mm;
  position:absolute;top:4mm;left:3.5mm;right:3.5mm;overflow:hidden;background:#fff;
}}
.brand-box:before,.brand-box:after{{
  content:"";position:absolute;right:-11mm;width:42mm;height:6mm;border-radius:50%;
  transform:rotate(18deg);pointer-events:none
}}
.brand-box:before{{top:-.5mm;border-top:2.7mm solid var(--green)}}
.brand-box:after{{top:4.2mm;border-top:2.7mm solid var(--blue)}}
.brand-logo{{width:18mm;height:18mm;object-fit:contain;position:relative;z-index:2}}
.brand-copy{{text-align:center;position:relative;z-index:2;padding-right:2mm}}
.brand-copy h1{{margin:0;font-size:12.4pt;line-height:1;font-weight:900;letter-spacing:.1px}}
.brand-copy h2{{margin:.7mm 0 0;font-size:11.8pt;line-height:1;font-weight:900}}
.senescyt{{margin-top:1.1mm;font-family:Georgia,serif;font-size:8pt;font-weight:700}}
.services{{margin-top:.8mm;font-family:Georgia,serif;font-size:7.6pt;font-weight:700;line-height:1.08}}
.patient-block{{position:absolute;top:43mm;left:3.5mm;right:3.5mm;font-size:8.5pt}}
.field-row{{display:grid;grid-template-columns:auto 1fr;gap:1.2mm;align-items:end;margin:1.7mm 0}}
.field-row span{{border-bottom:.35mm solid #4b5563;min-height:4mm;padding:0 .6mm .4mm}}
.triple{{display:grid;grid-template-columns:auto 13mm auto 29mm auto 12mm;gap:1mm;align-items:end;margin:1.7mm 0}}
.triple span{{border-bottom:.35mm solid #4b5563;min-height:4mm;padding:0 .5mm .4mm;font-weight:700}}
.diagnosis-row{{display:grid;grid-template-columns:auto 1fr auto 15mm;gap:1mm;align-items:end;margin:1.7mm 0}}
.diagnosis-row span{{border-bottom:.35mm solid #4b5563;min-height:4mm;padding:0 .5mm .4mm;font-weight:700}}
.allergy-series{{display:flex;align-items:flex-end;justify-content:space-between;gap:2mm;margin-top:1.7mm}}
.allergy{{font-size:8.2pt;white-space:nowrap}}
.allergy u{{display:inline-block;min-width:5mm;text-align:center;text-decoration:none;border-bottom:.35mm solid #4b5563}}
.allergy small{{display:block;font-size:7pt;margin-top:.6mm;white-space:normal}}
.series{{color:#3c8daf;font-size:9.8pt;font-weight:900;white-space:nowrap}}
.rp-title{{position:absolute;top:73mm;left:3.5mm;font-family:Georgia,serif;font-size:14pt;font-weight:900;margin:0}}
.rp{{position:absolute;top:75mm;left:3.5mm;right:3.5mm;bottom:27mm;padding:0 1mm;font-size:9.4pt;line-height:1.3;z-index:2}}
.rx-copy-v2 .rp{{top:82mm}}
/* Lista V2: filas compartidas entre ambas mitades, medidas en A4 reales.
   La copia izquierda comienza en 12.5mm y la derecha en 109.5mm; ambas
   conservan el mismo ancho utilizable que los antiguos .rp (88/90mm). */
.rx-paired-medications{{
  position:absolute;top:82mm;bottom:32mm;left:12.5mm;right:10.5mm;
  display:flex;flex-direction:column;overflow:hidden;z-index:3;
  font-size:9.4pt;line-height:1.3;
}}
.rx-med-pair{{
  display:grid;grid-template-columns:88mm 90mm;column-gap:9mm;
  align-items:start;flex:none;margin-bottom:14mm;min-width:0;
  break-inside:avoid;page-break-inside:avoid;
}}
.rx-med-pair .med-item{{min-width:0;margin:0}}
/* Con 6+ medicamentos sólo se compacta el intervalo entre filas. */
.rx-paired-medications.rx-med-medium .rx-med-pair{{margin-bottom:10mm}}
.rx-paired-medications.rx-med-many .rx-med-pair{{margin-bottom:5mm}}
.rx-paired-extra{{width:90mm;margin-left:97mm;min-width:0}}
/* La firma PAdES protege el área inferior de la mitad izquierda. */
.rx-signed-preview .rx-paired-medications{{bottom:64mm}}
.rx-signed-preview .rx-copy:first-child .rp{{bottom:59mm}}
.med-item{{margin:0 0 2.8mm}}
.med-name{{font-weight:900;font-size:10.2pt;overflow-wrap:anywhere}}
.med-presentation{{font-weight:900}}
.med-line{{margin:.7mm 0 0 2mm;font-size:9.1pt}}
.med-empty{{color:#94a3b8;font-style:italic}}
.extra{{margin-top:2.5mm;padding-top:1.5mm;border-top:.25mm dashed #cbd5e1;white-space:pre-wrap}}
.watermark{{
  position:absolute;left:50%;top:57.5%;bottom:auto;
  transform:translate(-50%,-50%);
  width:52mm;height:auto;opacity:.13;filter:saturate(.85);pointer-events:none;
}}
footer{{
  position:absolute;left:3.5mm;right:3.5mm;bottom:8mm;text-align:center;
  font-family:Georgia,serif;font-size:6.3pt;font-weight:700;line-height:1.12;
}}
.bottom-stripe{{
  position:absolute;left:0;right:0;bottom:-5mm;width:100%;height:2.7mm;
  display:block;overflow:visible;
}}
@page{{size:A4 portrait;margin:0}}
@media print{{
  html,body{{width:210mm;height:297mm;background:#fff;padding:0}}
  .toolbar{{display:none!important}}
  .sheet{{width:210mm;height:297mm;margin:0 auto;padding:0 6mm 0 8mm;
    grid-template-columns:97mm 99mm;box-shadow:none}}
  .rx-copy:first-child{{border-right:none}}
}}
</style>
</head>
<body>
<div class='toolbar'>
  <button onclick='window.print()'>Imprimir / Guardar PDF</button>
  <span>{"A4 vertical · Izquierda: nombre y presentación/cantidad · Derecha: nombre e indicaciones" if split_prescription else "A4 vertical · 2 recetas iguales"} · escala 100 % · márgenes ninguno · sin encabezados/pies</span>
</div>
<main class='{sheet_class}'>{left_copy}{right_copy}{aligned_meds_html}</main>
{"<script>(()=>{let fired=false;const go=()=>{if(fired)return;fired=true;try{window.focus()}catch(_e){};setTimeout(()=>{try{window.print()}catch(_e){}},450)};if(document.readyState==='complete')go();else window.addEventListener('load',go,{once:true});window.addEventListener('pageshow',go,{once:true});})();</script>" if print_now else ""}
</body>
</html>"""
        return HTMLResponse(html_doc)


    @app.get("/certificados", response_class=HTMLResponse)
    def certificates_list(patient_id: str = ""):
        with _connect(db_path) as conn:
            args = []
            where = "WHERE COALESCE(c.deleted_at,'')='' AND COALESCE(c.certificate_type,'medical') NOT IN ('report_cystoscopy','report_ultrasound','document_free')"
            if patient_id:
                patient_id = _canonical_patient_id(conn, patient_id)
                where += " AND c.patient_id=?"
                args.append(patient_id)
            rows = conn.execute(
                f"""SELECT c.*,p.name,p.national_id
                    FROM certificates c JOIN patients p ON p.id=c.patient_id
                    {where} ORDER BY c.issued_at DESC LIMIT 300""", args,
            ).fetchall()
            # Las firmas PAdES ya emitidas tienen auditoría independiente:
            # la lista NUNCA ofrece Eliminar para esos certificados.
            signed_ids = set()
            if rows and conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='electronic_signatures'"
            ).fetchone():
                ids = [str(row["id"]) for row in rows]
                marks = ",".join("?" for _ in ids)
                signed_ids = {
                    str(v[0]) for v in conn.execute(
                        f"""SELECT DISTINCT document_id FROM electronic_signatures
                            WHERE document_type IN ('certificado','reposo')
                              AND document_id IN ({marks})""", ids,
                    ).fetchall()
                }
        body_rows = "".join(
            f"<tr><td>{_e(str(r['issued_at'] or '')[:16].replace('T',' '))}</td><td>{_e(r['name'])}</td>"
            f"<td>{'Reposo / aislamiento' if str(_row_value(r,'certificate_type','medical'))=='rest_isolation' else 'Certificado médico'}</td>"
            f"<td>{_e(r['diagnosis'])}</td><td>{_e(r['rest_days'])}</td>"
            f"<td class='doc-delete-actions'>"
            + (f"<span class='signed-lock' title='El PDF firmado original se conservará'>🔒 Firmado</span>" if str(r["id"]) in signed_ids else "")
            + f"<button type='button' class='document-delete-btn' data-cert-id='{_e(r['id'])}' data-signed='{'1' if str(r['id']) in signed_ids else '0'}'>🗑 Eliminar</button>"
            + f"<a href='{'/certificados/reposo/'+_e(r['id'])+'/vista' if str(_row_value(r,'certificate_type','medical'))=='rest_isolation' else '/certificados/'+_e(r['id'])+'/vista'}' target='_blank'>Ver</a>"
            + f"<a href='{'/certificados/reposo/'+_e(r['id'])+'/vista?print_now=1' if str(_row_value(r,'certificate_type','medical'))=='rest_isolation' else '/certificados/'+_e(r['id'])+'/vista?print_now=1'}' target='_blank'>Reimprimir</a></td></tr>"
            for r in rows
        ) or "<tr><td colspan='6'>No hay certificados emitidos.</td></tr>"
        body = f"""{_styles()}<section class='docs-wrap'><div class='docs-head'><div>
        <span class='eyebrow'>DOCUMENTOS</span><h1>Certificados médicos</h1>
        <p>Certificados guardados y sincronizados con la nube. Si elimina uno firmado se conservarán su PDF original y la constancia de firma.</p></div></div>
        <div class='docs-card document-list-card'>
        <table class='list-table document-list-table'><thead><tr><th>Fecha</th><th>Paciente</th><th>Tipo</th><th>Diagnóstico</th><th>Reposo</th><th>Acciones</th></tr></thead><tbody>{body_rows}</tbody></table></div></section>"""
        body += """<style>
.document-list-card{overflow-x:auto}
.document-list-table td.doc-delete-actions{min-width:195px;white-space:normal}
.doc-delete-actions{vertical-align:middle}
.doc-delete-actions a{display:inline-block;margin:3px 8px 3px 0}
.document-delete-btn{display:inline-flex;align-items:center;justify-content:center;
 margin:4px 9px 4px 0;padding:8px 11px;border:1px solid #cc8989;border-radius:7px;
 background:#fff0f0;color:#992b2b;font:inherit;font-size:13px;font-weight:800;cursor:pointer}
.document-delete-btn:hover{background:#ffe0e0}
.document-delete-btn:disabled{opacity:.5;cursor:wait}
.signed-lock{display:inline-block;color:#607485;font-size:12px;font-weight:800;margin-right:9px}
</style><script>
(function(){
 document.addEventListener('click',async function(ev){
  const button=ev.target.closest('.document-delete-btn');
  if(!button)return;
  const id=String(button.dataset.certId||'');
  if(!/^[a-zA-Z0-9_-]{1,100}$/.test(id))return;
  const row=button.closest('tr');
  const patient=String(row?.cells?.[1]?.textContent||'').trim();
  const study=String(row?.cells?.[2]?.textContent||'').trim();
  const isSigned=button.dataset.signed==='1';
  if(!confirm('¿Eliminar '+study+' de '+patient+'?\\n\\nEl documento desaparecerá de los listados, sin eliminar la historia ni la consulta.'+(isSigned?'\\n\\nESTÁ FIRMADO: conservará su PDF original y la constancia de firma.':'')))return;
  if(isSigned&&prompt('CONFIRMACIÓN DE DOCUMENTO FIRMADO\\nEscriba ELIMINAR para retirar este documento del listado.\\nEl PDF original se conservará.')!=='ELIMINAR')return;
  button.disabled=true;button.textContent='Eliminando…';
  try{
   const response=await fetch('/api/certificados/'+encodeURIComponent(id)+'/eliminar',{
    method:'POST',headers:{'X-Historia-Delete-Certificate':'1',...(isSigned?{'X-Historia-Confirm-Signed-Delete':'ELIMINAR'}:{})},cache:'no-store'
   });
   const data=await response.json().catch(()=>({}));
   if(!response.ok||!data.ok)throw Error(data.error||'No se pudo eliminar el certificado.');
   location.reload();
  }catch(err){
   alert(err.message||'No se pudo eliminar el certificado.');
   button.disabled=false;button.textContent='🗑 Eliminar';
  }
 });
})();
</script>"""
        return HTMLResponse(base("Certificados médicos", body, "certificados"))

    @app.post("/api/certificados/{cert_id}/eliminar")
    def delete_unsigned_certificate(cert_id: str, request: Request):
        """Eliminar certificados con/sin firma del listado (doble confirmación para firmados).

        La copia PAdES, la firma y su auditoría nunca se destruyen;
        el tombstone de sync_dirty impide reaparición desde Neon.
        """
        firma._require_local(request)
        if str(request.headers.get("x-historia-delete-certificate") or "") != "1":
            return JSONResponse({"ok":False,"error":"Acción de eliminación no autorizada."},status_code=403)
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", cert_id or ""):
            return JSONResponse({"ok":False,"error":"Identificador inválido."},status_code=400)
        with _connect(db_path) as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                """SELECT id,patient_id,certificate_type FROM certificates
                   WHERE id=? AND COALESCE(deleted_at,'')=''
                     AND COALESCE(certificate_type,'medical') IN ('medical','rest_isolation')
                   LIMIT 1""", (cert_id,),
            ).fetchone()
            if not row:
                return JSONResponse({"ok":False,"error":"Certificado no encontrado o ya eliminado."},status_code=404)
            has_table = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='electronic_signatures'"
            ).fetchone()
            signed = bool(has_table and conn.execute(
                """SELECT 1 FROM electronic_signatures
                   WHERE document_id=? AND document_type IN ('certificado','reposo')
                   LIMIT 1""", (cert_id,),
            ).fetchone())
            if signed and str(request.headers.get("x-historia-confirm-signed-delete") or "") != "ELIMINAR":
                return JSONResponse({"ok":False,"error":"Este documento firmado requiere confirmación reforzada. El PDF firmado se conservará."},status_code=409)
            deleted = conn.execute(
                """DELETE FROM certificates WHERE id=?
                   AND COALESCE(deleted_at,'')=''
                   AND COALESCE(certificate_type,'medical') IN ('medical','rest_isolation')""",
                (cert_id,),
            )
            if deleted.rowcount != 1:
                raise RuntimeError("No pudo verificarse la eliminación del certificado.")
            audit = context.get("audit")
            if callable(audit) and conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='audit_log'"
            ).fetchone():
                audit(conn, "delete_signed_certificate" if signed else "delete_unsigned_certificate", "certificate", cert_id, {
                    "document_type": str(row["certificate_type"]),
                    "patient_id": str(row["patient_id"]),
                    "signed": signed,
                    "signed_original_retained": signed,
                    "reason": "Eliminación individual confirmada",
                })
            conn.commit()
        return JSONResponse({"ok":True,"id":cert_id,"signed":signed,"original_retained":signed,"message":"Certificado retirado del listado. El PDF firmado original y su auditoría se conservaron." if signed else "Certificado sin firmar eliminado."})

    @app.get("/certificados/nuevo", response_class=HTMLResponse)
    def certificate_new(patient_id: str, encounter_id: str = "", queue_id: str = "", encounter_date: str = "", encounter_time: str = "", from_consultation: int = 0):
        with _connect(db_path) as conn:
            patient_id = _canonical_patient_id(conn, patient_id)
            patient = _patient(conn, patient_id)
            if not patient:
                return HTMLResponse(base("Certificado médico", "<p>Paciente no encontrado.</p>", "certificados"), status_code=404)
            encounter = _encounter(conn, encounter_id)
            settings = _settings(conn)
        dx = str((encounter["diagnosis"] if encounter else "") or "")
        today = date.today().isoformat()
        text = _certificate_body(patient, encounter, dx, "", "", "", "", 0, today, today, settings)
        body = f"""{_styles()}<section class='docs-wrap'><div class='docs-head'><div>
        <span class='eyebrow'>CERTIFICADO MÉDICO</span><h1>{_e(_row_value(patient, 'name'))}</h1>
        <p>El texto se genera con los datos de la atención y puede editarse antes de emitir.</p>
        <div class='doc-actions'><a class='doc-light' href='/certificados/reposo/nuevo?patient_id={_e(patient_id)}&encounter_id={_e(encounter_id)}&queue_id={_e(queue_id)}&encounter_date={_e(encounter_date)}&encounter_time={_e(encounter_time)}&from_consultation={1 if from_consultation else 0}'>Usar certificado de reposo / aislamiento</a></div></div></div>
        <div class='docs-grid'><div class='docs-card'><h3>Datos del paciente</h3><div class='docs-fields'>
        <label class='full'>Nombre<input value='{_e(_row_value(patient, 'name'))}' readonly></label>
        <label>Cédula<input value='{_e(_row_value(patient, 'national_id'))}' readonly></label>
        <label>Edad<input value='{_e(_age(_row_value(patient, 'birth_date')))}' readonly></label>
        <label>Sexo<input value='{_e(_row_value(patient, 'sex'))}' readonly></label>
        <label>Fecha de atención<input id='cert-date' type='date' value='{today}'></label>
        </div></div>
        <div class='docs-card'><h3>Detalles del certificado</h3><div class='docs-fields'>
        <label>Diagnóstico<input id='cert-dx' value='{_e(dx)}'></label><label>CIE-10<input id='cert-cie'></label>
        <div id='cert-extra-dx-list' class='full' style='display:grid;grid-template-columns:1fr 1fr;gap:12px'></div>
        <div class='full'><button type='button' class='doc-light' id='cert-add-dx' style='border:0;border-radius:9px;padding:9px 12px;font-weight:800;cursor:pointer'>+ Agregar diagnóstico adicional</button></div>
        <label class='full'>Procedimiento realizado<input id='cert-proc'></label>
        <label>Días de reposo<input id='cert-rest' type='number' min='0' value='0'></label>
        <label>Desde<input id='cert-from' type='date' value='{today}'></label><label>Hasta<input id='cert-to' type='date' value='{today}'></label>
        </div></div></div>
        <div class='docs-card'><label>Texto del certificado (se puede editar)<textarea id='cert-body' rows='12'>{_e(text)}</textarea></label></div>
        <div class='doc-actions'><button class='doc-primary' id='cert-save'>Guardar</button><button class='doc-light' id='cert-preview'>Vista previa</button><button class='doc-primary' id='cert-print'>Guardar e imprimir</button><button class='doc-light' id='cert-pdf'>PDF firmado</button><span class='doc-save-state' id='cert-state'>Sin guardar</span><button class='doc-muted' onclick='window.historiaDocumentClose?window.historiaDocumentClose():window.close()'>Cancelar</button></div>
        </section>
        {_inline_signature_activation_dialog()}
        <script>
        const patientId={json.dumps(patient_id)}, queueId={json.dumps(queue_id)}, encounterDate={json.dumps(encounter_date)}, encounterTime={json.dumps(encounter_time)}, fromConsultation={"true" if from_consultation else "false"};
        let encounterId={json.dumps(encounter_id)}, certificateId=null;
        const certBody=document.getElementById('cert-body');
        let certBodyManual=false, regenTimer=null, adjustingRest=false;

        function additionalDiagnoses(){{
          return Array.from(document.querySelectorAll('.cert-extra-dx-row')).map(row=>({{
            diagnosis:row.querySelector('.cert-extra-dx')?.value||'',
            cie10:row.querySelector('.cert-extra-cie')?.value||''
          }})).filter(x=>String(x.diagnosis||'').trim() || String(x.cie10||'').trim());
        }}

        function certPayload(){{
          const extras=additionalDiagnoses();
          return {{
            certificate_id:certificateId,patient_id:patientId,encounter_id:encounterId,queue_id:queueId,encounter_date:encounterDate,encounter_time:encounterTime,from_consultation:fromConsultation,issued_date:document.getElementById('cert-date').value,
            diagnosis:document.getElementById('cert-dx').value,cie10:document.getElementById('cert-cie').value,
            additional_diagnoses:extras,
            additional_diagnosis:extras[0]?.diagnosis||'',additional_cie10:extras[0]?.cie10||'',
            procedure_text:document.getElementById('cert-proc').value,rest_days:Number(document.getElementById('cert-rest').value||0),
            rest_from:document.getElementById('cert-from').value,rest_to:document.getElementById('cert-to').value
          }};
        }}

        function localIso(d){{
          const y=d.getFullYear(),m=String(d.getMonth()+1).padStart(2,'0'),day=String(d.getDate()).padStart(2,'0');
          return y+'-'+m+'-'+day;
        }}

        function recalcRestTo(){{
          if(adjustingRest)return;
          const days=Math.max(0,Number(document.getElementById('cert-rest').value||0));
          const from=document.getElementById('cert-from').value;
          if(!from)return;
          const d=new Date(from+'T12:00:00');
          if(Number.isNaN(d.getTime()))return;
          d.setDate(d.getDate()+Math.max(0,days-1));
          adjustingRest=true;
          document.getElementById('cert-to').value=localIso(d);
          adjustingRest=false;
        }}

        async function regenerateCertText(force=false){{
          if(certBodyManual && !force)return;
          try{{
            const r=await fetch('/api/certificados/texto',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify(certPayload())}});
            if(!r.ok)return;
            const j=await r.json();
            if(j && j.body_text){{
              certBody.value=j.body_text;
              certBodyManual=false;
            }}
          }}catch(_e){{}}
        }}

        function scheduleRegen(withRestCalc=false){{
          if(withRestCalc)recalcRestTo();
          clearTimeout(regenTimer);
          regenTimer=setTimeout(()=>regenerateCertText(false),120);
        }}

        certBody.addEventListener('input',()=>{{certBodyManual=true}});
        const addDxBtn=document.getElementById('cert-add-dx');
        const extraDxList=document.getElementById('cert-extra-dx-list');

        function addExtraDiagnosis(){{
          const row=document.createElement('div');
          row.className='cert-extra-dx-row';
          row.style.display='contents';

          const dxLabel=document.createElement('label');
          dxLabel.textContent='Diagnóstico adicional';
          const dxInput=document.createElement('input');
          dxInput.className='cert-extra-dx';
          dxLabel.appendChild(dxInput);

          const cieLabel=document.createElement('label');
          cieLabel.textContent='CIE-10 adicional';
          const cieInput=document.createElement('input');
          cieInput.className='cert-extra-cie';
          cieLabel.appendChild(cieInput);

          row.appendChild(dxLabel);
          row.appendChild(cieLabel);
          extraDxList.appendChild(row);

          [dxInput,cieInput].forEach(el=>{{
            el.addEventListener('input',()=>scheduleRegen(false));
            el.addEventListener('change',()=>scheduleRegen(false));
          }});
          dxInput.focus();
        }}

        addDxBtn?.addEventListener('click',addExtraDiagnosis);
        ['cert-dx','cert-cie','cert-proc','cert-date'].forEach(id=>{{
          document.getElementById(id)?.addEventListener('input',()=>scheduleRegen(false));
          document.getElementById(id)?.addEventListener('change',()=>scheduleRegen(false));
        }});
        document.getElementById('cert-rest')?.addEventListener('input',()=>scheduleRegen(true));
        document.getElementById('cert-rest')?.addEventListener('change',()=>scheduleRegen(true));
        document.getElementById('cert-from')?.addEventListener('change',()=>scheduleRegen(true));
        document.getElementById('cert-to')?.addEventListener('change',()=>scheduleRegen(false));

        function notifyCertParent(encId){{try{{(window.opener&&!window.opener.closed?window.opener:(window.parent!==window?window.parent:null))?.postMessage({{type:'clinical-document-saved',encounter_id:encId||''}},location.origin)}}catch(_e){{}}}}
        async function saveCert(showNotice=false){{
          const revision=window.historiaEditorRevision?.();
          const payload=certPayload();payload.body_text=certBody.value;
          const r=await fetch('/api/certificados',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify(payload)}});
          const j=await r.json().catch(()=>({{}}));
          if(!r.ok||!j.ok)throw new Error(j.error||'No se pudo guardar el certificado');
          certificateId=j.id||certificateId;if(j.encounter_id)encounterId=j.encounter_id;notifyCertParent(encounterId);
          window.historiaEditorMarkSaved?.(revision);
          const s=document.getElementById('cert-state');if(s)s.textContent='Guardado';
          if(showNotice&&window.showAppToast)showAppToast('Certificado guardado correctamente.','success');
          return j;
        }}
        async function openCert(mode='preview'){{
          try{{
            if(mode==='pdf' && !(await window.historiaEnsureSignatureReady()))return;
            const j=await saveCert(false);
            if(mode==='print'){{
              try{{
                const sr=await fetch('/api/firma/status?t='+Date.now(),{{cache:'no-store'}});
                if(sr.ok){{
                  const ss=await sr.json().catch(()=>({{}}));
                  if(ss.configured&&ss.unlocked){{
                    const signed=await fetch('/api/firma/documento/certificado/'+encodeURIComponent(j.id),{{cache:'no-store'}});
                    if(!signed.ok&&window.showAppToast)showAppToast('El certificado se imprimirá, pero no se pudo crear su PDF firmado.','error');
                  }}else if(ss.configured&&!ss.unlocked&&window.showAppToast){{
                    showAppToast('Firma electrónica bloqueada: se imprimirá normalmente sin generar el PDF firmado.','info');
                  }}
                }}
              }}catch(_sigError){{if(window.showAppToast)showAppToast('No se pudo archivar la copia firmada; la impresión continuará.','info')}}
              if(!window.historiaNativePrint)throw new Error('Reabra Historia Clínica para activar la impresión directa.');
              return await window.historiaNativePrint(j.preview_url,'certificate');
            }}
            if(mode==='pdf'){{
              const sr=await fetch('/api/firma/status?t='+Date.now(),{{cache:'no-store'}});
              const ss=await sr.json().catch(()=>({{}}));
              if(!sr.ok||!ss.configured)throw new Error('Configure la firma electrónica en Configuración > Firma electrónica.');
              if(!ss.unlocked)throw new Error('La firma electrónica está bloqueada. Abra Configuración > Firma electrónica e ingrese la contraseña.');
              window.open('/api/firma/documento/certificado/'+encodeURIComponent(j.id),'_blank');
              return;
            }}
            window.open(j.preview_url,'_blank');
          }}catch(e){{alert(e.message);return false;}}
        }}
        document.getElementById('cert-save').onclick=()=>window.historiaDocumentAction('save',['cert-save','cert-preview','cert-print','cert-pdf'],'cert-state',()=>saveCert(true));
        document.getElementById('cert-preview').onclick=()=>window.historiaDocumentAction('preview',['cert-save','cert-preview','cert-print','cert-pdf'],'cert-state',()=>openCert('preview'));
        document.getElementById('cert-print').onclick=()=>window.historiaDocumentAction('print',['cert-save','cert-preview','cert-print','cert-pdf'],'cert-state',()=>openCert('print'));
        document.getElementById('cert-pdf').onclick=()=>window.historiaDocumentAction('sign',['cert-save','cert-preview','cert-print','cert-pdf'],'cert-state',()=>openCert('pdf'));
        </script>"""
        return HTMLResponse(_document_editor_shell(base, "Certificado médico", body, "certificados"))

    @app.post("/api/certificados/texto")
    async def certificate_text(request: Request):
        p = await request.json()
        patient_id = str(p.get("patient_id") or "").strip()
        with _connect(db_path) as conn:
            patient_id = _canonical_patient_id(conn, patient_id)
            patient = _patient(conn, patient_id)
            if not patient:
                return JSONResponse({"ok": False, "error": "Paciente no encontrado"}, status_code=404)
            settings = _settings(conn)
            enc = _encounter(conn, str(p.get("encounter_id") or ""))
            rest_days = max(0, int(p.get("rest_days") or 0))
            extras = p.get("additional_diagnoses")
            if not isinstance(extras, list):
                extras = str(p.get("additional_diagnosis") or "")
            body_text = _certificate_body(
                patient, enc,
                str(p.get("diagnosis") or ""), str(p.get("cie10") or ""),
                extras, str(p.get("additional_cie10") or ""),
                str(p.get("procedure_text") or ""), rest_days,
                str(p.get("rest_from") or date.today().isoformat()),
                str(p.get("rest_to") or date.today().isoformat()), settings,
            )
        return JSONResponse({"ok": True, "body_text": body_text})


    @app.post("/api/certificados")
    async def certificate_save(request: Request):
        p = await request.json()
        patient_id = str(p.get("patient_id") or "").strip()
        stamp = _now()
        cid = str(p.get("certificate_id") or "").strip() or _id()
        with _connect(db_path) as conn:
            patient_id = _canonical_patient_id(conn, patient_id)
            patient = _patient(conn, patient_id)
            if not patient:
                return JSONResponse({"ok": False, "error": "Paciente no encontrado"}, status_code=404)
            try:
                enc_id, qid = ensure_document_encounter(
                    conn, patient_id, str(p.get("encounter_id") or ""), str(p.get("queue_id") or ""),
                    str(p.get("encounter_date") or ""), str(p.get("encounter_time") or ""), bool(p.get("from_consultation")),
                )
            except ValueError as exc:
                return JSONResponse({"ok": False, "error": str(exc)}, status_code=409)
            settings = _settings(conn)
            enc = _encounter(conn, enc_id)
            rest_days = max(0, int(p.get("rest_days") or 0))
            body_text = str(p.get("body_text") or "").strip()
            extras = p.get("additional_diagnoses")
            if not isinstance(extras, list):
                extras = []
                legacy_dx = str(p.get("additional_diagnosis") or "").strip()
                legacy_cie = str(p.get("additional_cie10") or "").strip()
                if legacy_dx or legacy_cie:
                    extras.append({"diagnosis": legacy_dx, "cie10": legacy_cie})
            if not body_text:
                body_text = _certificate_body(
                    patient, enc, str(p.get("diagnosis") or ""), str(p.get("cie10") or ""), extras, "",
                    str(p.get("procedure_text") or ""), rest_days,
                    str(p.get("rest_from") or date.today().isoformat()), str(p.get("rest_to") or date.today().isoformat()), settings,
                )
            stored_extra_dx = " | ".join(str(x.get("diagnosis") or "").strip().upper() for x in extras if isinstance(x, dict) and str(x.get("diagnosis") or "").strip())
            stored_extra_cie = " | ".join(str(x.get("cie10") or "").strip().upper() for x in extras if isinstance(x, dict) and str(x.get("cie10") or "").strip())
            issued_at = str(p.get("issued_date") or date.today().isoformat()) + "T" + datetime.now().strftime("%H:%M:%S")
            values = (
                patient_id,enc_id,issued_at,str(p.get("diagnosis") or "").upper(),str(p.get("cie10") or "").upper(),
                stored_extra_dx,stored_extra_cie,str(p.get("procedure_text") or "").upper(),rest_days,
                str(p.get("rest_from") or ""),str(p.get("rest_to") or ""),body_text.upper(),stamp,
            )
            current = conn.execute("SELECT id,patient_id,certificate_type FROM certificates WHERE id=? AND COALESCE(deleted_at,'')=''",(cid,)).fetchone()
            if current:
                if str(current["certificate_type"] or "medical") in ("report_cystoscopy", "report_ultrasound", "document_free"):
                    return JSONResponse({"ok": False, "error": "Este documento es un informe, no un certificado."}, status_code=409)
                if str(current["patient_id"] or "") != patient_id:
                    return JSONResponse({"ok": False, "error": "El certificado pertenece a otro paciente"}, status_code=409)
                conn.execute(
                    """UPDATE certificates SET patient_id=?,encounter_id=?,issued_at=?,diagnosis=?,cie10=?,additional_diagnosis=?,
                       additional_cie10=?,procedure_text=?,rest_days=?,rest_from=?,rest_to=?,body_text=?,updated_at=? WHERE id=?""",
                    values + (cid,),
                )
            else:
                conn.execute(
                    """INSERT INTO certificates(id,patient_id,encounter_id,issued_at,diagnosis,cie10,additional_diagnosis,
                       additional_cie10,procedure_text,rest_days,rest_from,rest_to,body_text,created_at,updated_at,deleted_at)
                       VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,NULL)""",
                    (cid,) + values[:-1] + (stamp,stamp),
                )
            mark_document_activity(conn,qid,patient_id,stamp)
            conn.commit()
        return JSONResponse({"ok": True, "id": cid, "encounter_id": enc_id, "preview_url": f"/certificados/{cid}/vista"})

    @app.get("/certificados/{cert_id}/vista", response_class=HTMLResponse)
    def certificate_preview(cert_id: str, print_now: int = 0):
        with _connect(db_path) as conn:
            row = conn.execute(
                """SELECT c.*,p.name,p.national_id,p.birth_date,p.sex
                   FROM certificates c JOIN patients p ON p.id=c.patient_id
                   WHERE c.id=?""",
                (cert_id,),
            ).fetchone()
            settings = _settings(conn)
        if not row or str(row["certificate_type"] or "medical") in ("report_cystoscopy", "report_ultrasound"):
            return HTMLResponse("Certificado no encontrado", status_code=404)

        is_free = str(row["certificate_type"] or "") == "document_free"
        if is_free and row["deleted_at"]:
            return HTMLResponse("Documento no disponible.",status_code=404)
        body_text = str(row["body_text"] or "").strip()
        rest_days = max(0, int(row["rest_days"] or 0))
        rest_from = str(row["rest_from"] or "")
        rest_to = str(row["rest_to"] or "")

        # Compatibilidad con certificados creados antes de v1.3.47:
        # si la fila sí tiene reposo pero el texto viejo no lo incluyó,
        # lo añadimos solo en la vista/impresión sin alterar la fila guardada.
        if rest_days > 0 and "TOTAL DE DÍAS CERTIFICADOS" not in body_text.upper():
            day_label = "DÍA" if rest_days == 1 else "DÍAS"
            body_text += (
                f"\n\nTOTAL DE DÍAS CERTIFICADOS: {rest_days} ({_number_words_es(rest_days)}) {day_label}"
                f"\nDESDE: {_certificate_rest_date(rest_from)}"
                f"\nHASTA: {_certificate_rest_date(rest_to)}"
            )

        issue_date = _date_natural_es(str(row["issued_at"] or ""))
        national_id = str(row["national_id"] or "").strip()
        body_html = _e(body_text) if is_free else _certificate_body_html(body_text, str(row["name"] or ""), national_id)
        document_title = str(row["procedure_text"] or "Documento libre") if is_free else "CERTIFICADO MÉDICO"
        confirmed_footer = (
            "Dirección: Quevedo, san Camilo Av. José Joaquín de Olmedo y Panamá a 2 cuadras parque Bocachico"
            "<br><b>Telf: 0968840690</b>"
        )

        page_html = f"""<!doctype html>
<html lang='es'>
<head>
<meta charset='utf-8'>
<meta name='viewport' content='width=device-width,initial-scale=1'>
<title>{_e(document_title)} · {_e(row['name'])}</title>
<style>
:root{{--blue:#1595c6;--green:#45972f;--navy:#173b66;--ink:#172033;}}
*{{box-sizing:border-box}}
html,body{{margin:0;font-family:Arial,Helvetica,sans-serif;color:var(--ink)}}
body{{background:#dfe5ea;padding:14px}}
.toolbar{{width:216mm;max-width:100%;margin:0 auto 8px;display:flex;gap:8px;align-items:center}}
.toolbar button{{border:0;border-radius:9px;background:var(--navy);color:#fff;padding:10px 15px;font-weight:800;cursor:pointer}}
.sheet{{
  width:216mm;min-height:279mm;margin:0 auto;background:#fff;position:relative;
  padding:8mm 14mm 19mm;overflow:hidden;box-shadow:0 8px 28px #0f172a2c;
}}
.brand-box{{
  min-height:53mm;border:1px solid #8fb3aa;border-radius:3mm;display:grid;
  grid-template-columns:28mm 1fr 20mm;align-items:center;gap:2mm;padding:2.8mm 4mm;
  position:relative;overflow:hidden;background:#fff;
}}
.brand-box:before,.brand-box:after{{
  content:"";position:absolute;right:-6mm;width:58mm;height:7mm;border-radius:50%;
  transform:rotate(16deg);pointer-events:none
}}
.brand-box:before{{top:-1mm;border-top:3mm solid var(--green)}}
.brand-box:after{{top:5mm;border-top:3mm solid var(--blue)}}
.brand-logo{{width:24mm;height:24mm;object-fit:contain;justify-self:center;position:relative;z-index:2}}
.brand-copy{{text-align:center;position:relative;z-index:2;padding:0 1mm}}
.brand-copy h1{{margin:0;font-size:17pt;line-height:1;font-weight:900;letter-spacing:.2px}}
.brand-copy h2{{margin:.8mm 0 0;font-size:14pt;line-height:1;font-weight:900}}
.credential-block{{margin-top:1.3mm;font-family:Arial,Helvetica,sans-serif;font-size:7.7pt;font-weight:700;line-height:1.16}}
.credential-block .center{{font-weight:900}}
.credential-block .address{{font-size:7.3pt}}
.services{{margin-top:1.2mm;font-family:Georgia,serif;font-size:8pt;font-weight:700;line-height:1.08}}
.cert-title{{margin:7mm 0 0;text-align:center;font-family:Georgia,serif;color:var(--navy);font-size:17pt;font-weight:900;letter-spacing:.4px}}
.issue-date{{text-align:right;font-size:11pt;margin:7mm 1mm 0}}
.body{{
  position:relative;z-index:2;margin-top:8mm;font-size:12.8pt;line-height:1.75;
  white-space:pre-wrap;text-align:justify;
}}
.patient-id{{font-size:10pt;color:#475569;margin-top:2mm;text-align:center}}
.sign{{
  position:relative;z-index:2;margin-top:16mm;width:78mm;
  font-size:10.8pt;line-height:1.28;
}}
.sign .atte{{font-weight:900;font-size:12pt;margin-bottom:14mm}}
.sign .doctor{{font-weight:900;font-size:11.5pt}}
.watermark{{
  position:absolute;left:50%;top:58%;transform:translate(-50%,-50%);
  width:72mm;height:auto;opacity:.10;filter:saturate(.85);pointer-events:none;z-index:1;
}}
footer{{
  position:absolute;left:14mm;right:14mm;bottom:7mm;text-align:center;
  font-family:Georgia,serif;font-size:7.4pt;font-weight:700;line-height:1.15;
}}
.bottom-stripe{{
  position:absolute;left:0;right:0;bottom:-4.5mm;width:100%;height:3mm;
  display:block;overflow:visible;
}}
@page{{size:A4 portrait;margin:0}}
@media print{{
  html,body{{width:210mm;height:297mm;background:#fff;padding:0}}
  .toolbar{{display:none!important}}
  .sheet{{width:210mm;min-height:297mm;height:297mm;margin:0;box-shadow:none}}
}}
</style>
</head>
<body>
<div class='toolbar'><button onclick='window.print()'>Imprimir / Guardar PDF</button></div>
<main class='sheet'>
  <div class='brand-box'>
    <img class='brand-logo' src='/static/doctor_logo.png' alt='Logo'>
    <div class='brand-copy'>
      <h1>DR. ARMANDO REVELO</h1>
      <h2>Cirujano Urólogo</h2>
      <div class='credential-block'>
        <div>REG. M.S.P. {_e(settings.get('msp_registration'))}</div>
        <div>Reg. Senescyt: {_e(settings.get('senescyt_registration'))}</div>
        <div>{_e(settings.get('society_membership'))}</div>
        <div class='center'>{_e(settings.get('center_name'))}</div>
        <div class='address'>{_e(settings.get('address'))}</div>
        <div>{_e(settings.get('phones'))}</div>
      </div>
      <div class='services'>Tratamientos especializados en riñones, cálculos, vejiga, próstata, venéreas,<br>impotencia, infecciones recurrentes</div>
    </div>
    <div></div>
  </div>

  <div class='cert-title'>{_e(document_title)}</div>
  <div class='issue-date'>Quevedo, {_e(issue_date)}</div>
  {f"<div class='patient-id'>C.I. N.º {_e(national_id)}</div>" if national_id else ""}

  <div class='body'>{body_html}</div>

  <div class='sign'>
    <div class='atte'>ATTE.</div>
    <div class='doctor'>{_e(settings.get('doctor_name'))}</div>
    <div>{_e(settings.get('specialty'))}</div>
    <div>MSP. {_e(settings.get('msp_registration'))}</div>
    <div>Reg. Senescyt: {_e(settings.get('senescyt_registration'))}</div>
    <div>{_e(settings.get('email'))}</div>
    <div>Teléfonos: {_e(settings.get('phones'))}</div>
  </div>

  <img class='watermark' src='/static/doctor_logo.png' alt=''>

  <footer>
    {confirmed_footer}
    <svg class='bottom-stripe' viewBox='0 0 100 8' preserveAspectRatio='none' aria-hidden='true'>
      <path d='M0 4 C18 1,36 1,55 3 L55 8 L0 8 Z' fill='#45972f'></path>
      <path d='M55 3 C72 5,86 6,100 4 L100 8 L55 8 Z' fill='#1595c6'></path>
    </svg>
  </footer>
</main>
{"<script>(()=>{let fired=false;const go=()=>{if(fired)return;fired=true;try{window.focus()}catch(_e){};setTimeout(()=>{try{window.print()}catch(_e){}},450)};if(document.readyState==='complete')go();else window.addEventListener('load',go,{once:true});window.addEventListener('pageshow',go,{once:true});})();</script>" if print_now else ""}
</body>
</html>"""
        if is_free:
            page_html = _paginate_free_document(page_html, body_text)
        return HTMLResponse(page_html)


    @app.get("/certificados/reposo/nuevo", response_class=HTMLResponse)
    def rest_certificate_new(patient_id: str, encounter_id: str = "", queue_id: str = "", encounter_date: str = "", encounter_time: str = "", from_consultation: int = 0):
        with _connect(db_path) as conn:
            patient_id = _canonical_patient_id(conn, patient_id)
            patient = _patient(conn, patient_id)
            if not patient:
                return HTMLResponse(base("Certificado de reposo", "<p>Paciente no encontrado.</p>", "certificados"), status_code=404)
            encounter = _encounter(conn, encounter_id)
            settings = _settings(conn)

        today = date.today().isoformat()
        dx = str((encounter["diagnosis"] if encounter else "") or "")
        clinical_note = str((encounter["clinical_note"] if encounter else "") or "")
        patient_address = str(_row_value(patient, "address") or "")
        patient_phone = str(_row_value(patient, "phone") or "")
        patient_email = str(_row_value(patient, "email") or "")
        national_id = str(_row_value(patient, "national_id") or "")
        history_no = str(_row_value(patient, "legacy_patient_id") or national_id or patient_id)
        establishment = f"{settings.get('center_name','Centro de Urología')} {settings.get('doctor_name','Dr. Armando Revelo')}".strip()

        body = f"""{_styles()}
        <section class='docs-wrap'>
          <div class='docs-head'><div>
            <span class='eyebrow'>CERTIFICADO DE REPOSO / AISLAMIENTO</span>
            <h1>{_e(_row_value(patient,'name'))}</h1>
            <p>Formato detallado para reposo médico. Los datos de la ficha se cargan automáticamente y pueden ajustarse antes de emitir.</p>
            <div class='doc-actions'><a class='doc-light' href='/certificados/nuevo?patient_id={_e(patient_id)}&encounter_id={_e(encounter_id)}&queue_id={_e(queue_id)}&encounter_date={_e(encounter_date)}&encounter_time={_e(encounter_time)}&from_consultation={1 if from_consultation else 0}'>Usar certificado médico normal</a></div>
          </div></div>

          <div class='docs-grid'>
            <div class='docs-card'>
              <h3>1.- Datos del establecimiento / usuario</h3>
              <div class='docs-fields'>
                <label class='full'>Establecimiento de salud<input id='rest-establishment' value='{_e(establishment)}'></label>
                <label>Lugar<input id='rest-place' value='Quevedo'></label>
                <label>Fecha de emisión<input id='rest-issued' type='date' value='{today}'></label>
                <label class='full'>Paciente<input value='{_e(_row_value(patient,"name"))}' readonly></label>
                <label>Institución / Empresa<input id='rest-institution' placeholder='Opcional'></label>
                <label>Puesto de trabajo<input id='rest-job' placeholder='Opcional'></label>
                <label>Cédula / Pasaporte<input value='{_e(national_id)}' readonly></label>
                <label>No. Historia Clínica<input id='rest-history' value='{_e(history_no)}'></label>
                <label class='full'>Dirección domiciliaria<input id='rest-address' value='{_e(patient_address)}'></label>
                <label>Teléfono<input id='rest-phone' value='{_e(patient_phone)}'></label>
                <label>Correo<input id='rest-email' value='{_e(patient_email)}'></label>
              </div>
            </div>

            <div class='docs-card'>
              <h3>2.- Motivo de aislamiento / enfermedad</h3>
              <div class='docs-fields'>
                <label>Diagnóstico<input id='rest-dx' value='{_e(dx)}'></label>
                <label>Código CIE-10<input id='rest-cie'></label>
                <div id='rest-extra-dx-list' class='full' style='display:grid;grid-template-columns:1fr 1fr;gap:12px'></div>
                <div class='full'><button type='button' class='doc-light' id='rest-add-dx' style='border:0;border-radius:9px;padding:9px 12px;font-weight:800;cursor:pointer'>+ Agregar diagnóstico adicional</button></div>
                <label class='full'>Descripción del motivo de reposo<input id='rest-reason' value='Se prescribe medicación pertinente y reposo médico domiciliario'></label>
                <label>Contingencia
                  <select id='rest-contingency'><option value=''>Seleccione…</option><option value='SI'>SI</option><option value='NO'>NO</option></select>
                </label>
                <label>Presenta síntomas
                  <select id='rest-symptoms'><option value=''>Seleccione…</option><option value='SI'>SI</option><option value='NO'>NO</option></select>
                </label>
                <label class='full'>Enfermedad / descripción clínica<textarea id='rest-disease' rows='5'>{_e(clinical_note)}</textarea></label>
                <label>Días de reposo<input id='rest-days' type='number' min='1' value='1'></label>
                <label>Desde<input id='rest-from' type='date' value='{today}'></label>
                <label>Hasta<input id='rest-to' type='date' value='{today}'></label>
              </div>
            </div>
          </div>

          <div class='doc-actions'>
            <button class='doc-primary' id='rest-save'>Guardar</button>
            <button class='doc-light' id='rest-preview'>Vista previa</button>
            <button class='doc-primary' id='rest-print'>Guardar e imprimir</button>
            <button class='doc-light' id='rest-pdf'>PDF firmado</button>
            <span class='doc-save-state' id='rest-state'>Sin guardar</span>
            <button class='doc-muted' type='button' onclick='window.historiaDocumentClose?window.historiaDocumentClose():window.close()'>Cancelar</button>
          </div>
        </section>
        {_inline_signature_activation_dialog()}
        <script>
        const patientId={json.dumps(patient_id)}, queueId={json.dumps(queue_id)}, encounterDate={json.dumps(encounter_date)}, encounterTime={json.dumps(encounter_time)}, fromConsultation={"true" if from_consultation else "false"};
        let encounterId={json.dumps(encounter_id)}, certificateId=null;
        function localIso(d){{
          const y=d.getFullYear(),m=String(d.getMonth()+1).padStart(2,'0'),day=String(d.getDate()).padStart(2,'0');
          return y+'-'+m+'-'+day;
        }}
        function recalcRestTo(){{
          const days=Math.max(1,Number(document.getElementById('rest-days').value||1));
          const raw=document.getElementById('rest-from').value;if(!raw)return;
          const d=new Date(raw+'T12:00:00');if(Number.isNaN(d.getTime()))return;
          d.setDate(d.getDate()+days-1);
          document.getElementById('rest-to').value=localIso(d);
        }}
        document.getElementById('rest-days').addEventListener('input',recalcRestTo);
        document.getElementById('rest-from').addEventListener('change',recalcRestTo);

        const restExtraList=document.getElementById('rest-extra-dx-list');
        document.getElementById('rest-add-dx').addEventListener('click',()=>{{
          const row=document.createElement('div');
          row.className='rest-extra-dx-row';
          row.style.display='contents';

          const dxLabel=document.createElement('label');
          dxLabel.textContent='Diagnóstico adicional';
          const dxInput=document.createElement('input');
          dxInput.className='rest-extra-dx';
          dxLabel.appendChild(dxInput);

          const cieLabel=document.createElement('label');
          cieLabel.textContent='CIE-10 adicional';
          const cieInput=document.createElement('input');
          cieInput.className='rest-extra-cie';
          cieLabel.appendChild(cieInput);

          row.appendChild(dxLabel);row.appendChild(cieLabel);restExtraList.appendChild(row);
          dxInput.focus();
        }});

        function restAdditionalDiagnoses(){{
          return Array.from(document.querySelectorAll('.rest-extra-dx-row')).map(row=>({{
            diagnosis:row.querySelector('.rest-extra-dx')?.value||'',
            cie10:row.querySelector('.rest-extra-cie')?.value||''
          }})).filter(x=>String(x.diagnosis||'').trim()||String(x.cie10||'').trim());
        }}

        function payload(){{
          return {{
            certificate_id:certificateId,patient_id:patientId,encounter_id:encounterId,queue_id:queueId,encounter_date:encounterDate,encounter_time:encounterTime,from_consultation:fromConsultation,
            issued_date:document.getElementById('rest-issued').value,
            establishment:document.getElementById('rest-establishment').value,
            place:document.getElementById('rest-place').value,
            institution:document.getElementById('rest-institution').value,
            job_title:document.getElementById('rest-job').value,
            history_no:document.getElementById('rest-history').value,
            address:document.getElementById('rest-address').value,
            phone:document.getElementById('rest-phone').value,
            email:document.getElementById('rest-email').value,
            diagnosis:document.getElementById('rest-dx').value,
            cie10:document.getElementById('rest-cie').value,
            additional_diagnoses:restAdditionalDiagnoses(),
            rest_reason:document.getElementById('rest-reason').value,
            contingency:document.getElementById('rest-contingency').value,
            symptoms:document.getElementById('rest-symptoms').value,
            disease_text:document.getElementById('rest-disease').value,
            rest_days:Number(document.getElementById('rest-days').value||1),
            rest_from:document.getElementById('rest-from').value,
            rest_to:document.getElementById('rest-to').value
          }};
        }}
        function notifyRestParent(encId){{try{{(window.opener&&!window.opener.closed?window.opener:(window.parent!==window?window.parent:null))?.postMessage({{type:'clinical-document-saved',encounter_id:encId||''}},location.origin)}}catch(_e){{}}}}
        async function saveRest(showNotice=false){{
          const revision=window.historiaEditorRevision?.();
          const data=payload();if(!data.contingency)throw new Error('Seleccione si existe contingencia.');if(!data.symptoms)throw new Error('Seleccione si el paciente presenta síntomas.');
          const r=await fetch('/api/certificados/reposo',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify(data)}});
          const j=await r.json().catch(()=>({{}}));if(!r.ok||!j.ok)throw new Error(j.error||'No se pudo guardar el certificado');
          certificateId=j.id||certificateId;if(j.encounter_id)encounterId=j.encounter_id;notifyRestParent(encounterId);
          window.historiaEditorMarkSaved?.(revision);
          const s=document.getElementById('rest-state');if(s)s.textContent='Guardado';
          if(showNotice&&window.showAppToast)showAppToast('Certificado guardado correctamente.','success');return j;
        }}
        async function openRest(mode='preview'){{
          try{{
            if(mode==='pdf' && !(await window.historiaEnsureSignatureReady()))return;
            const j=await saveRest(false);
            if(mode==='print'){{
              try{{
                const sr=await fetch('/api/firma/status?t='+Date.now(),{{cache:'no-store'}});
                if(sr.ok){{
                  const ss=await sr.json().catch(()=>({{}}));
                  if(ss.configured&&ss.unlocked){{
                    const signed=await fetch('/api/firma/documento/reposo/'+encodeURIComponent(j.id),{{cache:'no-store'}});
                    if(!signed.ok&&window.showAppToast)showAppToast('El certificado se imprimirá, pero no se pudo crear su PDF firmado.','error');
                  }}else if(ss.configured&&!ss.unlocked&&window.showAppToast){{
                    showAppToast('Firma electrónica bloqueada: se imprimirá normalmente sin generar el PDF firmado.','info');
                  }}
                }}
              }}catch(_sigError){{if(window.showAppToast)showAppToast('No se pudo archivar la copia firmada; la impresión continuará.','info')}}
              if(!window.historiaNativePrint)throw new Error('Reabra Historia Clínica para activar la impresión directa.');
              return await window.historiaNativePrint(j.preview_url,'certificate');
            }}
            if(mode==='pdf'){{
              const sr=await fetch('/api/firma/status?t='+Date.now(),{{cache:'no-store'}});
              const ss=await sr.json().catch(()=>({{}}));
              if(!sr.ok||!ss.configured)throw new Error('Configure la firma electrónica en Configuración > Firma electrónica.');
              if(!ss.unlocked)throw new Error('La firma electrónica está bloqueada. Abra Configuración > Firma electrónica e ingrese la contraseña.');
              window.open('/api/firma/documento/reposo/'+encodeURIComponent(j.id),'_blank');
              return;
            }}
            window.open(j.preview_url,'_blank');
          }}catch(e){{alert(e.message);return false;}}
        }}
        document.getElementById('rest-save').onclick=()=>window.historiaDocumentAction('save',['rest-save','rest-preview','rest-print','rest-pdf'],'rest-state',()=>saveRest(true));
        document.getElementById('rest-preview').onclick=()=>window.historiaDocumentAction('preview',['rest-save','rest-preview','rest-print','rest-pdf'],'rest-state',()=>openRest('preview'));
        document.getElementById('rest-print').onclick=()=>window.historiaDocumentAction('print',['rest-save','rest-preview','rest-print','rest-pdf'],'rest-state',()=>openRest('print'));
        document.getElementById('rest-pdf').onclick=()=>window.historiaDocumentAction('sign',['rest-save','rest-preview','rest-print','rest-pdf'],'rest-state',()=>openRest('pdf'));
        </script>"""
        return HTMLResponse(_document_editor_shell(base, "Certificado de reposo / aislamiento", body, "certificados"))


    @app.post("/api/certificados/reposo")
    async def rest_certificate_save(request: Request):
        p = await request.json()
        patient_id = str(p.get("patient_id") or "").strip()
        stamp = _now()
        cid = str(p.get("certificate_id") or "").strip() or _id()
        with _connect(db_path) as conn:
            patient_id = _canonical_patient_id(conn, patient_id)
            patient = _patient(conn, patient_id)
            if not patient:
                return JSONResponse({"ok": False, "error": "Paciente no encontrado"}, status_code=404)
            try:
                enc_id,qid=ensure_document_encounter(conn,patient_id,str(p.get("encounter_id") or ""),str(p.get("queue_id") or ""),str(p.get("encounter_date") or ""),str(p.get("encounter_time") or ""),bool(p.get("from_consultation")))
            except ValueError as exc:
                return JSONResponse({"ok": False, "error": str(exc)}, status_code=409)
            rest_days=max(1,int(p.get("rest_days") or 1));contingency=str(p.get("contingency") or "").strip().upper();symptoms=str(p.get("symptoms") or "").strip().upper()
            if contingency not in {"SI","NO"}:return JSONResponse({"ok":False,"error":"Seleccione si existe contingencia."},status_code=400)
            if symptoms not in {"SI","NO"}:return JSONResponse({"ok":False,"error":"Seleccione si el paciente presenta síntomas."},status_code=400)
            extras=p.get("additional_diagnoses");extras=extras if isinstance(extras,list) else []
            extras=[{"diagnosis":str(x.get("diagnosis") or "").strip().upper(),"cie10":str(x.get("cie10") or "").strip().upper()} for x in extras if isinstance(x,dict) and (str(x.get("diagnosis") or "").strip() or str(x.get("cie10") or "").strip())]
            issued_at=str(p.get("issued_date") or date.today().isoformat())+"T"+datetime.now().strftime("%H:%M:%S")
            extra={"establishment":str(p.get("establishment") or ""),"place":str(p.get("place") or "Quevedo"),"institution":str(p.get("institution") or ""),"job_title":str(p.get("job_title") or ""),"history_no":str(p.get("history_no") or ""),"address":str(p.get("address") or ""),"phone":str(p.get("phone") or ""),"email":str(p.get("email") or ""),"rest_reason":str(p.get("rest_reason") or ""),"contingency":contingency,"symptoms":symptoms,"disease_text":str(p.get("disease_text") or ""),"additional_diagnoses":extras}
            body_text=str(extra["disease_text"] or p.get("diagnosis") or "").strip().upper();stored_extra_dx=" | ".join(x["diagnosis"] for x in extras if x["diagnosis"]);stored_extra_cie=" | ".join(x["cie10"] for x in extras if x["cie10"])
            values=(patient_id,enc_id,issued_at,str(p.get("diagnosis") or "").upper(),str(p.get("cie10") or "").upper(),stored_extra_dx,stored_extra_cie,str(extra["rest_reason"] or "").upper(),rest_days,str(p.get("rest_from") or ""),str(p.get("rest_to") or ""),body_text,"rest_isolation",json.dumps(extra,ensure_ascii=False),stamp)
            current=conn.execute("SELECT id,patient_id,certificate_type FROM certificates WHERE id=? AND COALESCE(deleted_at,'')=''",(cid,)).fetchone()
            if current:
                if str(current["certificate_type"] or "medical") != "rest_isolation":
                    return JSONResponse({"ok":False,"error":"El documento no es un certificado de reposo."},status_code=409)
                if str(current["patient_id"] or "")!=patient_id:return JSONResponse({"ok":False,"error":"El certificado pertenece a otro paciente"},status_code=409)
                conn.execute("""UPDATE certificates SET patient_id=?,encounter_id=?,issued_at=?,diagnosis=?,cie10=?,additional_diagnosis=?,additional_cie10=?,procedure_text=?,rest_days=?,rest_from=?,rest_to=?,body_text=?,certificate_type=?,extra_json=?,updated_at=? WHERE id=?""",values+(cid,))
            else:
                conn.execute("""INSERT INTO certificates(id,patient_id,encounter_id,issued_at,diagnosis,cie10,additional_diagnosis,additional_cie10,procedure_text,rest_days,rest_from,rest_to,body_text,certificate_type,extra_json,created_at,updated_at,deleted_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,NULL)""",(cid,)+values[:-1]+(stamp,stamp))
            mark_document_activity(conn,qid,patient_id,stamp);conn.commit()
        return JSONResponse({"ok":True,"id":cid,"encounter_id":enc_id,"preview_url":f"/certificados/reposo/{cid}/vista"})

    @app.get("/certificados/reposo/{cert_id}/vista", response_class=HTMLResponse)
    def rest_certificate_preview(cert_id: str, print_now: int = 0):
        with _connect(db_path) as conn:
            row = conn.execute(
                """SELECT c.*,p.name,p.national_id,p.legacy_patient_id
                   FROM certificates c JOIN patients p ON p.id=c.patient_id
                   WHERE c.id=?""",
                (cert_id,),
            ).fetchone()
            settings = _settings(conn)
        if not row or str(row["certificate_type"] or "medical") != "rest_isolation":
            return HTMLResponse("Certificado no encontrado", status_code=404)

        try:
            extra = json.loads(str(_row_value(row, "extra_json", "{}") or "{}"))
            if not isinstance(extra, dict):
                extra = {}
        except Exception:
            extra = {}

        issued = str(row["issued_at"] or "")[:10]
        rest_from = str(row["rest_from"] or "")
        rest_to = str(row["rest_to"] or "")
        rest_days = max(1, int(row["rest_days"] or 1))
        name = str(row["name"] or "")
        national_id = str(row["national_id"] or "")
        history_no = str(extra.get("history_no") or _row_value(row,"legacy_patient_id") or national_id or "")
        contingency = str(extra.get("contingency") or "").upper()
        symptoms = str(extra.get("symptoms") or "").upper()
        disease = str(extra.get("disease_text") or row["body_text"] or "")
        reason = str(extra.get("rest_reason") or row["procedure_text"] or "")

        diagnoses = []
        primary_dx = str(row["diagnosis"] or "").strip().upper()
        primary_cie = str(row["cie10"] or "").strip().upper()
        if primary_dx or primary_cie:
            diagnoses.append({"diagnosis": primary_dx, "cie10": primary_cie})
        for item in extra.get("additional_diagnoses") or []:
            if isinstance(item, dict):
                dxv = str(item.get("diagnosis") or "").strip().upper()
                ciev = str(item.get("cie10") or "").strip().upper()
                if dxv or ciev:
                    diagnoses.append({"diagnosis": dxv, "cie10": ciev})
        diagnoses_html = "".join(
            f"<div class='diagnosis-line'><b>Diagnóstico {i}:</b> {_e(item['diagnosis'])}"
            + (f" <span><b>CIE-10:</b> {_e(item['cie10'])}</span>" if item['cie10'] else "")
            + "</div>"
            for i,item in enumerate(diagnoses,1)
        ) or "<div class='diagnosis-line'><b>Diagnóstico:</b> Sin diagnóstico registrado</div>"

        yes_box = "<span class='box'>X</span>"
        no_box = "<span class='box'>&nbsp;</span>"
        symptoms_yes = yes_box if symptoms == "SI" else no_box
        symptoms_no = yes_box if symptoms != "SI" else no_box

        return HTMLResponse(f"""<!doctype html>
<html lang='es'>
<head>
<meta charset='utf-8'>
<meta name='viewport' content='width=device-width,initial-scale=1'>
<title>Certificado de reposo · {_e(name)}</title>
<style>
*{{box-sizing:border-box}}
html,body{{margin:0;font-family:Arial,Helvetica,sans-serif;color:#111}}
body{{background:#e8edf1;padding:14px}}
.toolbar{{width:210mm;max-width:100%;margin:0 auto 8px}}
.toolbar button{{border:0;border-radius:8px;background:#173b66;color:#fff;padding:10px 15px;font-weight:800;cursor:pointer}}
.sheet{{width:210mm;height:297mm;min-height:297mm;margin:0 auto;background:#fff;padding:6mm 12mm 58mm;box-shadow:0 8px 28px #0f172a22;position:relative;overflow:hidden}}
.brand-box{{height:34mm;border:1px solid #8fb3aa;border-radius:3mm;display:grid;grid-template-columns:24mm 1fr 24mm;align-items:center;gap:2mm;padding:1.7mm 3.5mm;position:relative;overflow:hidden;z-index:2;background:#fff}}
.brand-box:before,.brand-box:after{{content:"";position:absolute;right:-7mm;width:52mm;height:6mm;border-radius:50%;transform:rotate(16deg)}}
.brand-box:before{{top:-1mm;border-top:2.6mm solid #45972f}}.brand-box:after{{top:5mm;border-top:2.6mm solid #1595c6}}
.brand-logo{{width:19mm;height:19mm;object-fit:contain;justify-self:center;z-index:2}}
.brand-copy{{text-align:center;z-index:2;line-height:1.05}}.brand-copy h1{{margin:0;font-size:14.5pt;font-weight:900}}.brand-copy h2{{margin:.4mm 0;font-size:11.5pt}}
.brand-meta{{font-size:6.7pt;font-weight:700;line-height:1.1}}
.title{{text-align:center;font-size:12.7pt;font-weight:900;margin:3.5mm 0 3mm;color:#173b66}}
.section-title{{font-weight:900;font-size:10.3pt;margin:3mm 0 2mm;border-bottom:.45mm solid #111;padding-bottom:1mm}}
.row{{display:grid;grid-template-columns:1fr 1fr;gap:7mm;margin:1.8mm 0;font-size:10.2pt}}
.line{{margin:1.6mm 0;font-size:10pt;line-height:1.28}}
.line b,.row b{{font-weight:900}}
.diagnosis-line{{margin:1.5mm 0;font-size:10pt;line-height:1.28}}.diagnosis-line span{{margin-left:4mm}}
.box{{display:inline-grid;place-items:center;width:6.5mm;height:6.5mm;border:.35mm solid #333;margin:0 1.2mm;font-weight:900}}
.disease-box{{display:grid;grid-template-columns:auto 1fr;gap:3mm;align-items:start;margin:2mm 0}}
.disease-text{{border:.35mm solid #555;min-height:18mm;padding:2.4mm;white-space:pre-wrap;font-size:9.8pt;line-height:1.25}}
.rest-line{{display:grid;grid-template-columns:42mm 1fr;gap:4mm;align-items:end;margin:3.2mm 0;font-size:10.2pt}}
.rest-value{{border-bottom:.45mm solid #111;padding:0 2mm .8mm;text-align:center;font-weight:700}}
.hint{{font-size:7.1pt;text-align:center;margin-top:.5mm}}
.signature-area{{position:absolute;left:50%;transform:translateX(-50%);bottom:21mm;width:88mm;text-align:center;font-size:8.9pt;color:#1f2937;page-break-inside:avoid;break-inside:avoid;z-index:2}}
.signature-space{{height:22mm}}.signature-line{{border-top:.45mm solid #111;margin-bottom:1.5mm}}
.signature-area .doctor{{font-weight:900;font-size:10pt}}.signature-label{{margin-top:1mm;font-weight:800;font-size:8pt}}
.footer{{position:absolute;left:12mm;right:12mm;bottom:4.5mm;border-top:.4mm solid #173b66;padding-top:1.5mm;font-size:7.1pt;text-align:center;color:#334155;page-break-inside:avoid;break-inside:avoid;z-index:2}}
.watermark{{position:absolute;left:50%;top:57%;transform:translate(-50%,-50%);width:70mm;height:auto;opacity:.075;filter:saturate(.85);pointer-events:none;z-index:0}}
.section-title,.row,.line,.diagnosis-line,.disease-box,.rest-line{{position:relative;z-index:2}}
@page{{size:A4 portrait;margin:0}}
@media print{{
  html,body{{width:210mm;height:297mm;background:#fff;padding:0}}
  .toolbar{{display:none}}
  .sheet{{margin:0;box-shadow:none;width:210mm;height:297mm;min-height:297mm;padding:5.5mm 12mm 58mm}}
  .signature-area,.footer{{page-break-inside:avoid;break-inside:avoid}}
}}
</style>
</head>
<body>
<div class='toolbar'><button onclick='window.print()'>Imprimir / Guardar PDF</button></div>
<main class='sheet'>
  <div class='brand-box'>
    <img class='brand-logo' src='/static/doctor_logo.png' alt='Logo'>
    <div class='brand-copy'>
      <h1>DR. ARMANDO REVELO</h1>
      <h2>Cirujano Urólogo</h2>
      <div class='brand-meta'>
        MSP. {_e(settings.get("msp_registration"))} · Reg. Senescyt: {_e(settings.get("senescyt_registration"))}<br>
        {_e(settings.get("center_name"))} · {_e(settings.get("phones"))}
      </div>
    </div>
    <div></div>
  </div>
  <div class='title'>CERTIFICADO MÉDICO DE REPOSO / AISLAMIENTO</div>

  <div class='section-title'>1.- DATOS DEL ESTABLECIMIENTO / USUARIO</div>
  <div class='line'><b>Establecimiento de salud:</b> {_e(extra.get("establishment") or settings.get("center_name"))}</div>
  <div class='row'><div><b>Lugar:</b> {_e(extra.get("place") or "Quevedo")}</div><div><b>Fecha de Emisión ({_e(_date_short_two_year(issued))}):</b></div></div>
  <div class='line'><b>Certifico que:</b> {_e(name.upper())}</div>
  <div class='line'><b>Institución / Empresa:</b> {_e(str(extra.get("institution") or "").upper())}</div>
  <div class='line'><b>Puesto de Trabajo:</b> {_e(str(extra.get("job_title") or "").upper())}</div>
  <div class='line'><b>No. Cédula de Identidad / Pasaporte:</b> {_e(national_id)}</div>
  <div class='line'><b>No. Historia Clínica:</b> {_e(history_no)}</div>
  <div class='line'><b>Dirección domiciliaria:</b> {_e(str(extra.get("address") or "").upper())}</div>
  <div class='row'><div><b>Teléfono:</b> {_e(extra.get("phone") or "")}</div><div><b>Correo:</b> {_e(extra.get("email") or "")}</div></div>

  <div class='section-title'>2.- MOTIVO DE AISLAMIENTO / ENFERMEDAD</div>
  {diagnoses_html}
  <div class='line'><b>DESCRIPCIÓN DEL MOTIVO DE REPOSO:</b> {_e(reason)}</div>
  <div class='line'><b>CONTINGENCIA:</b> {_e(contingency)}</div>
  <div class='line'><b>Presenta síntomas (marcar x):</b>&nbsp; SI {symptoms_yes} NO {symptoms_no}</div>
  <div class='disease-box'><div><b>Enfermedad (marcar x):</b> <span class='box'>X</span></div><div class='disease-text'>{_e(disease)}</div></div>

  <div class='rest-line'><b>Total, de días certificados:</b><div><div class='rest-value'>{rest_days} ({_e(_number_words_es(rest_days))}) {'DÍA' if rest_days==1 else 'DÍAS'}</div><div class='hint'>(En números y letras)</div></div></div>
  <div class='rest-line'><b>Desde ({_e(_date_short_two_year(rest_from))}):</b><div><div class='rest-value'>{_e(_certificate_rest_date(rest_from))}</div><div class='hint'>(En números y letras)</div></div></div>
  <div class='rest-line'><b>Hasta ({_e(_date_short_two_year(rest_to))}):</b><div><div class='rest-value'>{_e(_certificate_rest_date(rest_to))}</div><div class='hint'>(En números y letras)</div></div></div>

  <img class='watermark' src='/static/doctor_logo.png' alt=''>
  <div class='signature-area'>
    <div class='signature-space'></div>
    <div class='signature-line'></div>
    <div class='doctor'>{_e(settings.get("doctor_name"))}</div>
    <div>{_e(settings.get("specialty"))}</div>
    <div class='signature-label'>FIRMA Y SELLO DEL MÉDICO</div>
  </div>

  <div class='footer'>
    {_e(settings.get("address"))} · {_e(settings.get("phones"))} · {_e(settings.get("email"))}
  </div>
</main>
{"<script>(()=>{let fired=false;const go=()=>{if(fired)return;fired=true;try{window.focus()}catch(_e){};setTimeout(()=>{try{window.print()}catch(_e){}},450)};if(document.readyState==='complete')go();else window.addEventListener('load',go,{once:true});window.addEventListener('pageshow',go,{once:true});})();</script>" if print_now else ""}
</body>
</html>""")


    @app.get("/configuracion", response_class=HTMLResponse)
    def configuration():
        with _connect(db_path) as conn:
            shared = _settings(conn)
            local = _local_settings(conn)
        sync = get_sync_status(data_dir) if get_sync_status else {}
        emergency_now_active = str(sync.get("cloud_endpoint_id") or "") == "ep-noisy-paper-arf28291"
        fields = [
            ("doctor_name","Nombre del médico"),("specialty","Especialidad"),
            ("msp_registration","Registro M.S.P."),("senescyt_registration","Registro Senescyt"),
            ("society_membership","Sociedad profesional"),("center_name","Centro / consultorio"),
            ("address","Dirección"),("phones","Teléfonos"),("email","Correo"),
            ("services_line","Línea de servicios"),("prescription_series_start","Serie inicial de recetas"),
            ("prescription_footer","Pie de receta"),("certificate_closing","Cierre del certificado"),
        ]
        shared_html = "".join(
            f"<label class='{'full' if k in {'address','services_line','prescription_footer','certificate_closing'} else ''}'>{_e(label)}"
            f"<input name='{_e(k)}' value='{_e(shared.get(k,''))}'></label>"
            for k,label in fields
        )
        body = f"""{_styles()}<section class='docs-wrap'><div class='docs-head'><div><span class='eyebrow'>CONFIGURACIÓN</span><h1>Historia Clínica</h1><p>Los datos y plantillas compartidos viajan por Neon. Las impresoras son locales de cada PC.</p></div></div>
        <div class='config-nav'><a href='#consultorio'>Datos del consultorio</a><a href='#usuarios'>Usuarios</a><a href='#impresoras'>Impresoras</a><a href='#avisos'>Avisos sonoros</a><a href='#estado'>Estado y conexión</a><a href='#neon'>Neon: Oficial y Respaldo</a><a href='#herramientas'>Herramientas técnicas</a><a href='#otros'>Otros ajustes</a></div>
        <form id='shared-form' class='docs-card'><h2 id='consultorio'>Datos del consultorio / plantillas</h2><div class='docs-fields'>{shared_html}</div><div class='doc-actions'><button class='doc-primary'>Guardar configuración compartida</button></div></form>
        <section class='docs-card'><h2 id='usuarios'>Usuarios</h2><p><b>Dr. Armando Revelo</b> · Usuario clínico principal. Esta actualización no agrega pantalla de login.</p></section>
        <form id='local-form' class='docs-card'><h2 id='impresoras'>Impresoras de esta PC</h2><div class='docs-fields'><label>Recetas<input name='prescription_printer' value='{_e(local.get('prescription_printer'))}'></label><label>Certificados<input name='certificate_printer' value='{_e(local.get('certificate_printer'))}'></label></div><div class='doc-actions'><button class='doc-primary'>Guardar en esta PC</button></div></form>
        <section class='docs-card hc-chime-settings' id='avisos'>
          <h2>🔔 Avisos sonoros de pacientes</h2>
          <p>Suena una sola vez al llegar una <b>consulta</b> o <b>revisión de exámenes</b>.
             Los procedimientos nunca producen sonido. Esta preferencia se guarda solo en esta PC.</p>
          <div class='hc-chime-grid'>
            <label class='hc-chime-toggle'><input type='checkbox' id='cfg-chime-enabled' checked>
              <span>Activar avisos de nuevos pacientes</span></label>
            <label class='hc-chime-select'>Tipo de sonido
              <select id='cfg-chime-sound'>
                <option value='soft'>Campanilla suave · 2 tonos</option>
                <option value='short'>Aviso corto · 2 tonos</option>
              </select>
            </label>
            <label class='hc-chime-range'>Volumen de la campanilla
              <span class='hc-chime-volume'>
                <input type='range' id='cfg-chime-volume' min='0' max='100' step='5' value='40'>
                <output id='cfg-chime-volume-value'>40%</output>
              </span>
            </label>
          </div>
          <div class='doc-actions hc-chime-actions'>
            <button type='button' class='doc-primary' id='cfg-chime-save'>Guardar avisos</button>
            <button type='button' class='config-tool-btn hc-chime-test' id='cfg-chime-test'>🔊 Probar sonido</button>
            <small id='cfg-chime-status' role='status' aria-live='polite'>Comprobando sonido local…</small>
          </div>
        </section>
        <section class='docs-card' id='estado'>
          <h2>Estado y conexión</h2>
          <p>Información técnica de la nube y del enlace privado con Recepción.</p>
          <div class='config-status-grid'>
            <div class='config-status-item' id='cfg-cloud-card'><span class='mark' id='cfg-cloud-mark'>✓</span><span><b>Nube</b><small id='cfg-cloud-text'>{_e(sync.get('message') or sync.get('state') or 'Comprobando…')}</small></span></div>
            <div class='config-status-item pending' id='cfg-lan-card'><span class='mark' id='cfg-lan-mark'>•</span><span><b>LAN</b><small id='cfg-lan-text'>Comprobando enlace con Recepción…</small></span></div>
            <div class='config-status-item'><span class='mark'>✓</span><span><b>Base local</b><small>Activa y disponible en esta PC.</small></span></div>
            <div class='config-status-item'><span class='mark'>✓</span><span><b>Sincronización</b><small id='cfg-sync-meta'>Pendientes: {_e(sync.get('pending',0))} · Última: {_e(sync.get('last_sync','') or 'Sin registro')}</small></span></div>
          </div>
          <div class='doc-actions'><button type='button' class='doc-primary' id='cfg-sync-now'>Sincronizar ahora</button></div>
        </section>

        <section class='docs-card' id='neon'>
          <h2>Neon · Oficial y Respaldo</h2>
          <p>Conexiones de Historia Clínica. El respaldo se mantiene bloqueado hasta copiar y verificar todas las historias.</p>
          <div class='config-status-grid'>
            <div class='config-status-item' id='cfg-neon-official'>
              <span class='mark'>✓</span>
              <span><b>Neon Oficial · {'Anterior' if emergency_now_active else 'Seleccionado'}</b><small>Historia Clínica principal · sincronización habitual</small></span>
            </div>
            <div class='config-status-item pending' id='cfg-neon-backup'>
              <span class='mark'>•</span>
              <span><b>Neon Respaldo · {'Activo' if emergency_now_active else 'Disponible tras verificar'}</b><small>Proyecto de emergencia verificado desde la copia local de la PC</small></span>
            </div>
          </div>
          <div class='doc-actions'>
            <a class='config-tool-btn' href='/configuracion/neon/copiar' style='display:inline-block;text-decoration:none;margin-right:10px'>
              <b>Copiar todos los datos desde esta PC</b>
              <small>Respaldo SQLite y PDF firmados hacia Neon de emergencia. El Oficial sigue activo.</small>
            </a>
            <a class='config-tool-btn' href='/configuracion/neon/activar' style='display:inline-block;text-decoration:none;margin-right:10px'>
              <b>Activar Neon de emergencia verificado</b>
              <small>Comprobar el respaldo y preparar el cambio de nube. Necesita reiniciar Historia al finalizar.</small>
            </a>
            <a class='config-tool-btn' href='/configuracion/neon' style='display:inline-block;text-decoration:none'>
              <b>Ver estado de Oficial y Respaldo</b>
              <small>Comprobar pacientes, consultas, recetas y cambios pendientes de esta PC.</small>
            </a>
          </div>
          <p><small>El respaldo se activa únicamente tras verificar la copia y reiniciar Historia. Los cambios recientes se reenvían desde SQLite local.</small></p>
        </section>

        <section class='docs-card' id='herramientas'>
          <h2>Herramientas técnicas</h2>
          <p>Estas opciones son para mantenimiento del programa y normalmente no hacen falta durante una consulta.</p>
          <div class='config-tool-grid'>
            <button type='button' class='config-tool-btn' id='cfg-repair-shortcut'><b>Crear / reparar acceso directo</b><small>Corrige el icono de Windows y el acceso de la barra de tareas.</small></button>
            <button type='button' class='config-tool-btn' id='cfg-repair-lan'><b>Activar / reparar enlace LAN</b><small>Habilita la comunicación privada con la PC de Recepción.</small></button>
            <button type='button' class='config-tool-btn' id='cfg-open-folder'><b>Abrir carpeta del programa</b><small>Acceso técnico a los archivos locales de Historia Clínica.</small></button>
          </div>
        </section>
        <section class='docs-card'>
          <h2>Firma electrónica</h2>
          <p>Certificado P12/PFX exclusivo de esta PC. Puede autorizar recordar la contraseña cifrada para su usuario Windows; nunca se sincroniza con Neón.</p>
          <button type='button' class='config-tool-btn' onclick="location.href='/firma-electronica'">
            <b>Configurar firma electrónica</b>
            <small>Seleccionar certificado, desbloquear la firma y revisar su estado.</small>
          </button>
        </section>
        <section class='docs-card'><h2 id='otros'>Otros ajustes</h2><p>Las actualizaciones oficiales son obligatorias. La base local y .env permanecen protegidos por el launcher.</p></section>
        </section>
        <script>
        async function submitForm(form,url){{form.addEventListener('submit',async e=>{{e.preventDefault();const data=Object.fromEntries(new FormData(form).entries());const r=await fetch(url,{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify(data)}});const j=await r.json();alert(j.ok?'Guardado correctamente':(j.error||'No se pudo guardar'));}})}}
        submitForm(document.getElementById('shared-form'),'/api/configuracion/compartida');
        submitForm(document.getElementById('local-form'),'/api/configuracion/local');

        function cfgNotify(message,type='success'){{
          if(typeof showAppToast==='function')showAppToast(message,type);
          else alert(message);
        }}
        function cfgSetState(card,mark,text,state,message){{
          if(!card||!mark||!text)return;
          card.classList.remove('pending','error');
          if(state==='pending')card.classList.add('pending');
          if(state==='error')card.classList.add('error');
          mark.textContent=state==='error'?'!':(state==='pending'?'•':'✓');
          text.textContent=message||'';
        }}
        async function cfgRefreshStatus(){{
          try{{
            const r=await fetch('/api/sync/status?t='+Date.now(),{{cache:'no-store'}});
            if(r.ok){{
              const s=await r.json();
              const card=document.getElementById('cfg-cloud-card'),mark=document.getElementById('cfg-cloud-mark'),txt=document.getElementById('cfg-cloud-text');
              const ok=s.state==='synced'&&s.online;
              const err=s.state==='offline';
              cfgSetState(card,mark,txt,err?'error':(ok?'ok':'pending'),s.message||(ok?'Sincronizada':'Sincronizando…'));
              const meta=document.getElementById('cfg-sync-meta');
              if(meta)meta.textContent='Pendientes: '+Number(s.pending||0).toLocaleString('es-EC')+' · Última: '+(s.last_sync||'Sin registro');
            }}
          }}catch(_e){{}}
          try{{
            const r=await fetch('/api/lan/status?t='+Date.now(),{{cache:'no-store'}});
            if(r.ok){{
              const s=await r.json();
              const card=document.getElementById('cfg-lan-card'),mark=document.getElementById('cfg-lan-mark'),txt=document.getElementById('cfg-lan-text');
              if(!s.ok)cfgSetState(card,mark,txt,'error',s.last_error||'No se pudo iniciar la LAN');
              else if(s.last_reception_seen)cfgSetState(card,mark,txt,'ok','Recepción conectada');
              else cfgSetState(card,mark,txt,'pending',s.firewall_rule===false?'Servicio activo · falta permiso de Windows':'Servicio activo · esperando Recepción');
            }}
          }}catch(_e){{}}
        }}
        async function cfgAction(id,url,success){{
          const btn=document.getElementById(id);if(!btn)return;
          btn.addEventListener('click',async()=>{{
            const old=btn.innerHTML;btn.disabled=true;
            try{{
              const r=await fetch(url,{{method:'POST',cache:'no-store'}});
              const d=await r.json();
              if(!r.ok||!d.ok)throw new Error(d.message||d.error||'No se pudo completar la acción');
              cfgNotify(d.message||success,'success');
              setTimeout(cfgRefreshStatus,500);
            }}catch(err){{cfgNotify(err.message||String(err),'error')}}
            finally{{btn.disabled=false;btn.innerHTML=old}}
          }});
        }}
        // Configuración local del sonido. La prueba no modifica la cola ni la TV.
        const cfgChimeEnabled=document.getElementById('cfg-chime-enabled');
        const cfgChimeVolume=document.getElementById('cfg-chime-volume');
        const cfgChimeOutput=document.getElementById('cfg-chime-volume-value');
        const cfgChimeSound=document.getElementById('cfg-chime-sound');
        const cfgChimeStatus=document.getElementById('cfg-chime-status');
        const cfgChimeSave=document.getElementById('cfg-chime-save');
        const cfgChimeTest=document.getElementById('cfg-chime-test');
        cfgChimeVolume?.addEventListener('input',()=>{{cfgChimeOutput.textContent=cfgChimeVolume.value+'%'}});
        const cfgChimeHeaders={{'Content-Type':'application/json','X-Historia-Queue-Chime':'1'}};
        function cfgChimeErrorText(value){{
          if(typeof value==='string')return value;
          if(Array.isArray(value))return value.map(cfgChimeErrorText).filter(Boolean).join('; ');
          if(value && typeof value==='object'){{
            return cfgChimeErrorText(value.msg||value.message||value.detail||value.error)
              ||'Windows devolvió una respuesta de error.';
          }}
          return 'No fue posible reproducir el sonido.';
        }}
        async function cfgChimeReadResponse(r){{
          let d={{}};
          try{{d=await r.json()}}catch(_e){{}}
          if(!r.ok||!d.ok){{
            const reason=cfgChimeErrorText(d.message||d.detail||d.error);
            throw new Error(reason+' (HTTP '+r.status+')');
          }}
          return d;
        }}
        async function cfgSaveChime(){{
          const payload={{enabled:!!cfgChimeEnabled.checked,
            volume:Number(cfgChimeVolume.value),sound:cfgChimeSound.value}};
          const r=await fetch('/api/queue/chime',{{method:'POST',headers:cfgChimeHeaders,
            body:JSON.stringify(payload),cache:'no-store'}});
          const d=await cfgChimeReadResponse(r);
          cfgChimeStatus.textContent='Guardado solo en esta PC.';
          return d;
        }}
        async function cfgLoadChime(){{
          try{{
            const r=await fetch('/api/queue/chime',{{cache:'no-store'}});
            if(!r.ok)throw new Error('No disponible');
            const d=await r.json();
            cfgChimeEnabled.checked=d.enabled!==false;
            cfgChimeVolume.value=String(d.volume??40);
            cfgChimeSound.value=d.sound||'soft';
            cfgChimeOutput.textContent=cfgChimeVolume.value+'%';
            cfgChimeStatus.textContent=d.available
              ? 'Campanilla local de Windows. Ajuste el sonido y pruebe el volumen.'
              : 'La reproducción requiere Windows en la PC del doctor.';
          }}catch(_e){{cfgChimeStatus.textContent='No se pudo cargar la configuración del sonido.'}}
        }}
        cfgChimeSave?.addEventListener('click',async()=>{{
          cfgChimeSave.disabled=true;
          try{{await cfgSaveChime();cfgNotify('Avisos sonoros guardados','success')}}
          catch(err){{cfgNotify(err.message||String(err),'error')}}
          finally{{cfgChimeSave.disabled=false}}
        }});
        cfgChimeTest?.addEventListener('click',async()=>{{
          cfgChimeTest.disabled=true;
          try{{
            await cfgSaveChime();
            const r=await fetch('/api/queue/chime/test',{{
              method:'POST',headers:cfgChimeHeaders,body:'{{}}',cache:'no-store'
            }});
            const d=await cfgChimeReadResponse(r);
            cfgChimeStatus.textContent='Audio enviado a Windows ('+
              (d.method==='wav'?'archivo WAV':'memoria')+
              '). Si no lo escucha, compruebe el dispositivo de salida.';
          }}catch(err){{
            const message=cfgChimeErrorText(err?.message||err);
            cfgChimeStatus.textContent=message;
            cfgNotify(message,'error');
          }}
          finally{{cfgChimeTest.disabled=false}}
        }});
        cfgLoadChime();
        cfgAction('cfg-sync-now','/api/sync/now','Sincronización solicitada');
        cfgAction('cfg-repair-shortcut','/api/system/shortcut','Acceso directo reparado');
        cfgAction('cfg-repair-lan','/api/system/lan-firewall','Permiso LAN solicitado');
        cfgAction('cfg-open-folder','/api/system/open-folder','Carpeta abierta');
        cfgRefreshStatus();
        setInterval(cfgRefreshStatus,5000);
        </script>"""
        return HTMLResponse(base("Configuración", body, "configuracion"))

    @app.post("/api/configuracion/compartida")
    async def configuration_shared_save(request: Request):
        payload = await request.json()
        stamp = _now()
        allowed = set(SHARED_DEFAULTS)
        with _connect(db_path) as conn:
            for key, value in payload.items():
                if key not in allowed:
                    continue
                conn.execute(
                    """INSERT INTO clinic_settings(setting_key,setting_value,updated_at,deleted_at)
                       VALUES(?,?,?,NULL)
                       ON CONFLICT(setting_key) DO UPDATE SET
                         setting_value=excluded.setting_value,
                         updated_at=excluded.updated_at,
                         deleted_at=NULL""",
                    (key, str(value or ""), stamp),
                )
            conn.commit()
        return JSONResponse({"ok": True})

    @app.post("/api/configuracion/local")
    async def configuration_local_save(request: Request):
        payload = await request.json()
        stamp = _now()
        allowed = set(LOCAL_DEFAULTS)
        with _connect(db_path) as conn:
            for key, value in payload.items():
                if key not in allowed:
                    continue
                conn.execute(
                    """INSERT INTO local_settings(setting_key,setting_value,updated_at)
                       VALUES(?,?,?)
                       ON CONFLICT(setting_key) DO UPDATE SET
                         setting_value=excluded.setting_value,
                         updated_at=excluded.updated_at""",
                    (key, str(value or ""), stamp),
                )
            conn.commit()
        return JSONResponse({"ok": True})
