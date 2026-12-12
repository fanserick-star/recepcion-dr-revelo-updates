"""Verify exact approved forms, A4, selectable text, no logos, no dependencies."""
import io
import sys
from pathlib import Path
from pypdf import PdfReader

APP = Path(__file__).resolve().parents[1] / "historia-clinica" / "app"
sys.path.insert(0, str(APP))
from material_hospital_pdf import hospital_pdf

expected = {
    "hospitalizacion": ["HOJA DE HOSPITALIZACIÓN", "IDENTIFICACIÓN DEL REGISTRO", "DATOS DEL PACIENTE", "EVOLUCIÓN CLÍNICA DEL DÍA", "SIGNOS VITALES", "BALANCE HÍDRICO", "TRATAMIENTO / INDICACIONES MÉDICAS", "PROCEDIMIENTOS Y CUIDADOS DE ENFERMERÍA", "MEDICACIÓN ADMINISTRADA", "NOVEDADES / EVENTOS RELEVANTES", "Diagnóstico de ingreso", "Egresos (mL)"],
    "kardex": ["KÁRDEX DE ENFERMERÍA", "IDENTIFICACIÓN DEL REGISTRO", "DATOS DEL PACIENTE", "RESUMEN DE INDICACIONES", "MEDICAMENTOS Y ADMINISTRACIÓN", "PROCEDIMIENTOS Y CUIDADOS DE ENFERMERÍA", "NOVEDADES / INCIDENTES", "CONTROL Y SEGUIMIENTO", "Alergias", "Cuidados especiales", "Respuesta al tratamiento"],
}
for kind, sections in expected.items():
    payload = hospital_pdf(kind)
    assert payload.startswith(b"%PDF-")
    assert payload == hospital_pdf(kind, logo=b"unused"), "No logo may affect PDF"
    reader = PdfReader(io.BytesIO(payload))
    assert len(reader.pages) == 1, kind
    page = reader.pages[0]
    assert abs(float(page.mediabox.width) - 595.276) < 1
    assert abs(float(page.mediabox.height) - 841.89) < 1
    text = page.extract_text()
    for label in sections + ["DR. ARMANDO REVELO", "Firma de enfermería / responsable", "Firma del médico tratante"]:
        assert label in text, (kind, label, text)
    assert "Formato interno complementario" not in text
    assert "/XObject" not in page["/Resources"]
    assert not page.images
    fonts = page["/Resources"]["/Font"]
    assert fonts["/F1"]["/BaseFont"] == "/Times-Roman"
    assert fonts["/F2"]["/BaseFont"] == "/Times-Bold"
    print("HOSPITAL_REAL_PDF_OK", kind, len(payload))
