"""Offline synthetic tests of bucket capacity. No cloud credentials or patient data."""
import ast
import io
import tempfile
import threading
from pathlib import Path
from types import SimpleNamespace
from urllib import request
ROOT=Path(__file__).resolve().parents[1]
src=(ROOT/"recepcion/app/clinical_delivery.py").read_text(encoding="utf-8")
nodes={n.name:n for n in ast.parse(src).body if isinstance(n,ast.FunctionDef)}
class HTTPError(Exception):
    def __init__(self,code,detail): self.status_code,self.detail=code,detail
calls=[]
pages=[]
def fake_request(query):
    calls.append(query)
    return request.Request("https://invalid.example/")
def fake_open(*a,**k): return io.BytesIO(pages.pop(0))
ns={"Path":Path,"threading":threading,"_R2_UPLOAD_LOCK":threading.Lock(),
    "_R2_VIDEO_BUDGET":8_000_000_000,"_R2_TOTAL_BUDGET":9_000_000_000,
    "core":SimpleNamespace(HTTPException=HTTPError),
    "_r2_list_request":fake_request,"urllib":SimpleNamespace(request=SimpleNamespace(Request=request.Request,urlopen=fake_open))}
exec(compile(ast.Module(body=[nodes["_r2_bucket_bytes"],nodes["_guarded_r2_upload"]],type_ignores=[]),"guard","exec"),ns)
def page(size,truncated="false",token=""):
    return ('<ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/"><Contents><Size>'+str(size)+'</Size></Contents><IsTruncated>'+truncated+'</IsTruncated><NextContinuationToken>'+token+'</NextContinuationToken></ListBucketResult>').encode()
pages.extend([page(3,"true","next"),page(4)])
assert ns["_r2_bucket_bytes"]()==7 and calls[-1]["continuation-token"]=="next"
uploads=[]
wrapped=ns["_guarded_r2_upload"](lambda *a:uploads.append(a))
with tempfile.TemporaryDirectory() as td:
    f=Path(td)/"video.mp4";f.write_bytes(b"test")
    pages.append(page(7_999_999_996));wrapped(f,"key","video/mp4")
    assert len(uploads)==1
    for existing,kind,code in [(7_999_999_997,"video/mp4",507),(8_999_999_997,"application/pdf",507)]:
        pages.append(page(existing))
        try: wrapped(f,"key",kind)
        except HTTPError as e: assert e.status_code==code
        else: raise AssertionError("Over quota")
    pages.append(b"<Error/>")
    try: wrapped(f,"key","video/mp4")
    except HTTPError as e: assert e.status_code==503
    else: raise AssertionError("Must fail closed")
    pages.append(page(8_500_000_000));wrapped(f,"key","application/pdf")
    assert len(uploads)==2
assert "_upload_r2 = _guarded_r2_upload(_upload_r2)" in src
print("R2_CAPACITY_PAGINATION_AND_FAIL_CLOSED_OK")
