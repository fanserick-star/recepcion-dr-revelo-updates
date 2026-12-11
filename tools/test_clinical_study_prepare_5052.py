"""Offline guard and inventory contract for study preparation."""
import ast
from pathlib import Path
root=Path(__file__).resolve().parents[1]
runtime=(root/"recepcion/app/clinical_study_delivery.py").read_text(encoding="utf-8")
js=(root/"recepcion/app/static/clinical_delivery.js").read_text(encoding="utf-8")
tree=ast.parse(runtime)
assert 'm.clinical_patient_id=?' in runtime and 'study_id=? AND clinical_patient_id=?' in runtime
assert 'catalog.get((kind,did))' in runtime and 'delivery._documents(pid,refresh=True)' in runtime
assert 'data["ready"]=False' in runtime
assert 'known_minimum=2*total+images_bytes' in runtime
assert 'raise core.HTTPException(503,' in runtime
for prohibited in ('_upload_r2(', '_send_template(', '_issue_clinical_capability(', 'zipfile.ZipFile(', 'urlopen('):
    assert prohibited not in runtime
assert 'Enviar estudio al paciente' in js
assert "addButton(footer,'Enviar por WhatsApp',()=>{},true)" in js
assert 'study/'+ "'+safeId(study.id)+'" + '/prepare' in js
print("STUDY_DELIVERY_PREPARE_READ_ONLY_AND_SEND_LOCKED_OK")
