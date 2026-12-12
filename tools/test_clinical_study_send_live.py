"""Synthetic local ZIP, expired/active ledger and operation-binding contract."""
from pathlib import Path
from types import SimpleNamespace
import sys,tempfile,threading,zipfile,datetime
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"recepcion/app"))
import clinical_study_delivery_send as s
class HTTP(Exception):
    def __init__(self,status_code,detail):self.status_code,self.detail=status_code,detail
with tempfile.TemporaryDirectory() as td:
    root=Path(td);d=SimpleNamespace(AUDIT_DB=root/"audit.sqlite",core=SimpleNamespace(HTTPException=HTTP))
    v=root/"video.mp4";v.write_bytes(b"synthetic video");p=root/"photo.png";p.write_bytes(b"synthetic photo")
    files=[{"kind":"video","size":v.stat().st_size,"path":v,"name":"video.mp4"},{"kind":"png","size":p.stat().st_size,"path":p,"name":"photo.png"}]
    zipped=s.add_zips(d,files,root);assert [x["kind"] for x in zipped]==["video","png","zip","fotos"]
    with zipfile.ZipFile(root/"zip.zip") as z:assert z.read("video.mp4")==v.read_bytes() and z.read("photo.png")==p.read_bytes()
    with zipfile.ZipFile(root/"fotos.zip") as z:assert z.namelist()==["photo.png"]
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
print("STUDY_LOCAL_ZIPS_LEDGER_RECOVERY_NO_LIVE_DATA_OK")
