"""Synthetic originals only, expired/active ledger and operation-binding contract."""
from pathlib import Path
from types import SimpleNamespace
import sys,tempfile,threading,datetime
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"recepcion/app"))
import clinical_study_delivery_send as s
class HTTP(Exception):
    def __init__(self,status_code,detail):self.status_code,self.detail=status_code,detail
with tempfile.TemporaryDirectory() as td:
    root=Path(td);d=SimpleNamespace(AUDIT_DB=root/"audit.sqlite",core=SimpleNamespace(HTTPException=HTTP))
    v=root/"video.mp4";v.write_bytes(b"synthetic video");p=root/"photo.png";p.write_bytes(b"synthetic photo")
    files=[{"kind":"video","size":v.stat().st_size,"path":v,"name":"video.mp4"},{"kind":"png","size":p.stat().st_size,"path":p,"name":"photo.png"}]
    manifest=s.prepare_manifest("Cistoscopia","2026-12-19",files,1800000000,direct=True)["manifest"]
    assert [f["kind"] for f in manifest["files"]]==["video","png"]
    assert sum(f["size"] for f in manifest["files"])==v.stat().st_size+p.stat().st_size
    until=(datetime.datetime.now(datetime.timezone.utc)+datetime.timedelta(days=7)).isoformat()
    s.reserve(d,1,"study","slug",until,"code")
    assert s.previous_attempt(d,1,"study")["access_code"]=="code"
    assert s.previous_attempt(d,2,"study") is None
    try:s.reserve(d,1,"study","another",until,"code2")
    except HTTP as e:assert e.status_code==409
    else:raise AssertionError("duplicate")
    s.set_attempt(d,1,"study","accepted")
    assert s.previous_attempt(d,1,"study")["status"]=="accepted"
    s.clear_attempt(d,1,"study");assert s.previous_attempt(d,1,"study") is None
    past=(datetime.datetime.now(datetime.timezone.utc)-datetime.timedelta(days=1)).isoformat()
    s.reserve(d,1,"study","old",past,"oldcode");assert s.previous_attempt(d,1,"study") is None
print("STUDY_ORIGINALS_LEDGER_RECOVERY_NO_LIVE_DATA_OK")

# Isolated simulation with a sparse 1.2 GB file. No network or patient data.
import clinical_study_delivery_send as s
from types import SimpleNamespace as N
from unittest.mock import MagicMock
from threading import Lock
from datetime import timezone
from pathlib import Path
import json
d=MagicMock()
d.TZ=timezone.utc
d._MUTEX=Lock()
d._BUSY=set()
d._R2_TOTAL_BUDGET=9000000000
d._R2_VIDEO_BUDGET=8000000000
d._r2_bucket_bytes.return_value=0
d._guard.return_value=d._phone.return_value='test'
s.worker_ready=lambda *_:True
s.previous_attempt=lambda *_:None
s.worker_request=lambda *_:dict(approved=True,header_ready=True,accepted_by_meta=True,message_id='TEST')
s.reserve=s.set_attempt=lambda *_:None
uploads=[]
def store(path,key,mime,**kw):
 uploads.append((mime,path.stat().st_size))
 if mime=='application/json':
  assert [f['kind'] for f in json.loads(path.read_text())['files']]==['video','jpg','receta']
d._upload_r2=store
files=[dict(kind=k,id=i,size=n) for i,(k,n) in enumerate([('video',1200000000),('jpg',50000),('receta',40000)])]
data=dict(study_id='study',title='Cistoscopia',performed_at='2026-12-19T10:00:00Z',files=files,problems=[])
def sources(d,pid,snap,temp):
 for f in files:
  f['path']=temp/f['kind']
  with f['path'].open('wb') as out:out.truncate(f['size'])
 return files
s.source_files=sources
assert s.deliver(d,1,'study',N(nombre='TEST'),N(),{},lambda *_:data,s.selection_digest(data))['accepted']
assert len(uploads)==4 and sum(x[1] for x in uploads)<1200092000
print(uploads)
