"""Local progress accounting, authorization key and stage regressions."""
import ast,threading,time
from pathlib import Path
root=Path(__file__).resolve().parents[1]
runtime=(root/"recepcion/app/clinical_study_delivery.py").read_text(encoding="utf-8")
sender=(root/"recepcion/app/clinical_study_delivery_send.py").read_text(encoding="utf-8")
js=(root/"recepcion/app/static/clinical_delivery.js").read_text(encoding="utf-8")
ast.parse(sender)
nodes=[n for n in ast.parse(runtime).body if isinstance(n,ast.FunctionDef) and n.name.startswith("_progress_")]
ns={"threading":threading,"time":time,"_PROGRESS":{},"_PROGRESS_LOCK":threading.Lock()}
exec(compile(ast.Module(body=nodes,type_ignores=[]),"progress","exec"),ns)
key=("operator",1,"study","a"*32)
assert ns["_progress_start"](key)
assert not ns["_progress_start"](key)
assert ns["_progress_read"](("other",1,"study","a"*32)) is None
ns["_progress_update"](key,stage="subiendo",total_bytes=1000,sent_bytes=400,verified_bytes=200,started=time.monotonic()-2)
snap=ns["_progress_read"](key)
assert snap["sent_bytes"]==400 and snap["verified_bytes"]==200 and snap["total_bytes"]==1000
assert snap["eta_seconds"] is not None
ns["_progress_update"](key,stage="confirmando",sent_bytes=1000)
assert ns["_progress_read"](key)["verified_bytes"]==200
ns["_progress_update"](key,stage="whatsapp",verified_bytes=1000)
ns["_progress_update"](key,stage="aceptado",done=True)
ns["_progress_update"](key,stage="error")
assert ns["_progress_read"](key)["stage"]=="aceptado"
assert 'progress_callback=transfer' in sender
assert 'verified_bytes=sent,sent_bytes=sent' in sender
assert 'progress(stage="whatsapp",sent_bytes=sizes,verified_bytes=sizes)' in sender
assert 'progress_id:job' in js and 'window.clearInterval(timer)' in js
assert 'verified_bytes' in js and 'Math.floor(sent*100/total)' in js
print("STUDY_UPLOAD_REAL_BYTES_LOCAL_PROGRESS_VERIFIED_OK")
