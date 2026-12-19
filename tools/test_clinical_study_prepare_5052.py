"""Offline study inventory and manual dispatch contract."""
import ast
from pathlib import Path
root=Path(__file__).resolve().parents[1]
runtime=(root/"recepcion/app/clinical_study_delivery.py").read_text(encoding="utf-8")
sender=(root/"recepcion/app/clinical_study_delivery_send.py").read_text(encoding="utf-8")
js=(root/"recepcion/app/static/clinical_delivery.js").read_text(encoding="utf-8")
ast.parse(runtime);ast.parse(sender)
assert 'm.clinical_patient_id=?' in runtime and 'study_id=? AND clinical_patient_id=?' in runtime
assert 'catalog.get((kind,did))' in runtime and 'delivery._documents(pid,refresh=True)' in runtime
assert '"known_bytes":total' in runtime and 'data.known_bytes' in js
assert 'minimum_with_zips' not in runtime+js and 'add_zips' not in sender
assert '_entrega_estudio_clinico_v2' in runtime
assert 'worker_ready(delivery)' in runtime and 'return deliver(delivery' in runtime
assert 'identity_confirmed=payload.get("identity_confirmed") is True' in runtime
assert 'consent_confirmed=payload.get("consent_confirmed") is True' in runtime
assert 'check.get("approved") is True and check.get("header_ready") is True' in sender
assert sender.index('check=worker_request')<sender.index('d._upload_r2(f["path"]')
assert 'd._delete_benchmark_r2(key)' in sender and 'if not dispatch_started:' in sender
assert 'previous_attempt(d,pid,sid)' in sender and 'access_code TEXT' in sender
assert 'Enviar estudio al paciente' in js and 'selection_digest:data.selection_digest' in js
print("STUDY_DELIVERY_MANUAL_VERIFIED_PATIENT_HEADER_CAPACITY_OK")
