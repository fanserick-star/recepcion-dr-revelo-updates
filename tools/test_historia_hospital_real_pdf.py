"""Exercise the same PDF generator and logo used on the doctor's PC."""
import ast
import base64
import io
import sys
from pathlib import Path

from pypdf import PdfReader

APP = Path(__file__).resolve().parents[1] / "historia-clinica" / "app"
sys.path.insert(0, str(APP))

from material_hospital_pdf import hospital_pdf

source = ast.parse((APP / "documentos_clinicos.py").read_text(encoding="utf-8-sig"))
logo_b64 = next(ast.literal_eval(n.value) for n in source.body
                if isinstance(n, ast.Assign)
                and any(isinstance(t, ast.Name) and t.id == "_OFFICIAL_DOCTOR_LOGO_B64" for t in n.targets))
logo = base64.b64decode(logo_b64, validate=True)

for kind, title, signature in (
    ("hospitalizacion", "HOJA DIARIA DE HOSPITALIZACIÓN", "Firma y sello del médico"),
    ("kardex", "KÁRDEX DE ENFERMERÍA", "Firma del médico tratante"),
):
    payload = hospital_pdf(kind, logo=logo)
    assert payload.startswith(b"%PDF-")
    assert payload == hospital_pdf(kind, logo=logo), "PDF must be deterministic"
    reader = PdfReader(io.BytesIO(payload))
    assert len(reader.pages) == 1, kind
    page = reader.pages[0]
    assert abs(float(page.mediabox.width) - 595.276) < 1
    assert abs(float(page.mediabox.height) - 841.89) < 1
    text = page.extract_text()
    assert title in text, (kind, text)
    assert "Firma de enfermería / responsable" in text and signature in text
    assert "Formato interno complementario" not in text
    assert len(page.images) >= 1, "Official logo must be included"
    print("HOSPITAL_REAL_PDF_OK", kind, len(payload))
