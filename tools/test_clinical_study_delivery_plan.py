import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"recepcion/app"))
from clinical_study_delivery_plan import prepare_manifest,template_components
import hashlib
p=prepare_manifest("Cistoscopia","2026-12-10",[{"kind":"video","size":400},{"kind":"receta","size":100}],1800000000)
m=p["manifest"]
assert m["expires_epoch"]==1800604800
assert m["access_digest"]==hashlib.sha256((m["slug"]+"|"+p["access_code"]).encode()).hexdigest()
assert p["access_code"] not in str(m)
assert all(f["key"]=="clinical-temp/studies/"+m["slug"]+"/"+f["id"] for f in m["files"])
t=template_components("PACIENTE DE PRUEBA","17/12/2026",m["slug"],"123456789")
assert t["language"]["code"]=="es_EC"
assert t["name"]=="_entrega_estudio_clinico_v2"
assert t["components"][0]["parameters"][0]["image"]["id"]=="123456789"
assert len(t["components"][1]["parameters"])==2
assert t["components"][2]["parameters"][0]["text"]==m["slug"]
direct=prepare_manifest("Cistoscopia","2026-12-10",[{"kind":"video","size":400}],1800000000,direct=True)
assert direct["manifest"]["version"]==2 and direct["manifest"]["access_mode"]=="direct"
assert "access_digest" not in direct["manifest"] and direct["access_code"]==""
assert len(direct["manifest"]["slug"])==43 and direct["manifest"]["slug"]!=m["slug"]
print("STUDY MANIFEST AND META TEMPLATE CONTRACT OK")
for archive in ("zip","fotos"):
    try:
        prepare_manifest("Cistoscopia","2026-12-10",[{"kind":archive,"size":100}],1800000000)
    except ValueError:
        pass
    else:
        raise AssertionError("No se permiten paquetes en entregas nuevas")
