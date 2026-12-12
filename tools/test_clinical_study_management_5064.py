import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"recepcion/app"))
import clinical_study_delivery_send as send

class HttpError(Exception):
    def __init__(self,status,detail): self.status_code=status

with TemporaryDirectory() as tmp:
    slug="a"*43
    prefix="clinical-temp/studies/"+slug+"/"
    keys=[prefix+"manifest.json",prefix+"b"*43]
    deleted=[]
    def remove(key):
        deleted.append(key)
        keys.remove(key)
    d=SimpleNamespace(AUDIT_DB=Path(tmp)/"audit.sqlite",core=SimpleNamespace(HTTPException=HttpError),_delete_benchmark_r2=remove)
    send.reserve(d,1,"study",slug,"2099-01-01T00:00:00+00:00","code")
    with patch.object(send,"_study_r2_keys",side_effect=lambda *args:list(keys)):
        assert send.revoke_attempt(d,2,"study")==0
        assert send.revoke_attempt(d,1,"study")==2
    assert deleted==[prefix+"manifest.json",prefix+"b"*43]
    assert send.previous_attempt(d,1,"study") is None
    send.reserve(d,1,"study",slug,"2099-01-01T00:00:00+00:00","code")
    with patch.object(send,"_study_r2_keys",side_effect=OSError):
        try:send.revoke_attempt(d,1,"study")
        except HttpError as exc:assert exc.status_code==503
        else:raise AssertionError("Expected fail closed")
    assert send.previous_attempt(d,1,"study") is not None
print("STUDY_MANAGEMENT_SAFE_REVOCATION_OK")
