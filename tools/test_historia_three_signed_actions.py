"""Regression: every clinical issuer uses one archived signed original for three actions."""
import ast
from pathlib import Path
root=Path(__file__).resolve().parents[1]/"historia-clinica/app"
d=(root/"documentos_clinicos.py").read_text(encoding="utf-8")
r=(root/"informes_clinicos.py").read_text(encoding="utf-8")
s=(root/"firma_electronica.py").read_text(encoding="utf-8")
for src in (d,r,s):ast.parse(src)
for prefix,fn,kind,save in [('rx','openPreview','receta','saveRx'),('cert','openCert','certificado','saveCert'),('rest','openRest','reposo','saveRest')]:
    section=d.split("async function "+fn+"(mode='preview')",1)[1].split("document.getElementById('"+prefix+"-save').onclick=",1)[0]
    assert section.index("await "+save+"(false)")<section.index("historiaSignedDocument")<section.index("historiaNativePrint(url,")
    assert "historiaSignedDocument('"+kind+"',j.id)" in section and "window.open(url,'_blank')" in section
    assert "id='"+prefix+"-pdf'" not in d
    assert save+"Cache?.key===cacheKey" in d
    assert "'"+prefix+"-state',()=>"+fn+"('save')" in d
assert "id='free-sign'" not in d and "historiaSignedDocument('certificado',d.id)" in d
assert "id='report-sign'" not in r and "historiaSignedDocument('informe',data.id)" in r
assert "historiaNativePrint(url,'certificate')" in r
assert "if(r.status===423)" in d and "await pdf.slice(0,5).text()" in d
assert "with _DOCUMENT_SIGN_LOCK, _FREE_DOCUMENT_LOCK:" in s
assert "if is_free or kind == \"informe\":" in s
assert "secrets.compare_digest(fingerprint.read_text" in s
assert s.index("secrets.compare_digest(fingerprint.read_text")<s.index("meta = _sign_pdf(root, temp_pdf")
assert "return signed_original_readonly(request, kind, doc_id)" in s
assert 'final_pdf.with_suffix(".content.sha256").write_text(content_hash' in s
assert "SigSeedSubFilter.PADES" in s
print("HISTORIA_THREE_ACTIONS_SIGNED_ORIGINAL_NO_DUPLICATE_OK")
