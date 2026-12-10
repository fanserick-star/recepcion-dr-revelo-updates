"""Synthetic-only playback grant, range, and patient isolation checks."""
import ast
import asyncio
import re
import secrets
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from fastapi import HTTPException
from fastapi.responses import FileResponse, StreamingResponse, Response

root=Path(__file__).resolve().parents[1]
source=(root/"recepcion/app/clinical_video_library.py").read_text()
js=(root/"recepcion/app/static/clinical_delivery.js").read_text()
names={"_playback_identity","_playback_grant","_playback_patient","_local_mp4_response"}
tree=ast.parse(source)
nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in names]
assert len(nodes)==len(names)
ns=dict(re=re,secrets=secrets,time=time,core=SimpleNamespace(HTTPException=HTTPException),_PLAYBACK_LOCK=threading.Lock(),_PLAYBACK_GRANTS={},_PLAYBACK_TTL=1200,FileResponse=FileResponse,StreamingResponse=StreamingResponse,Response=Response)
exec(compile(ast.Module(body=nodes,type_ignores=[]),"local_playback","exec"),ns)
req=SimpleNamespace(cookies={"rp_session":"fake-session"})
user=SimpleNamespace(id=1,username="synthetic")
grant=ns["_playback_grant"](1,"video-A","patient-A",req,user)
assert ns["_playback_patient"](1,"video-A",grant,req,user)=="patient-A"
for pid,vid,r,u in [(2,"video-A",req,user),(1,"video-B",req,user),(1,"video-A",SimpleNamespace(cookies={"rp_session":"other"}),user),(1,"video-A",req,SimpleNamespace(id=2,username="other"))]:
    try:
        ns["_playback_patient"](pid,vid,grant,r,u)
    except HTTPException as exc:
        assert exc.status_code==403
    else:
        raise AssertionError("Cross-patient/session grant accepted")
with tempfile.TemporaryDirectory() as folder:
    path=Path(folder)/"synthetic.mp4"
    payload=bytes(range(256))*16
    path.write_bytes(payload)
    async def read(response):
        return b"".join([x async for x in response.body_iterator])
    for header,expected in [("bytes=10-29",payload[10:30]),("bytes=4000-",payload[4000:]),("bytes=-10",payload[-10:])]:
        response=ns["_local_mp4_response"](path,header)
        assert response.status_code==206
        assert int(response.headers["content-length"])==len(expected)
        assert asyncio.run(read(response))==expected
    assert ns["_local_mp4_response"](path,"bytes=99999-").status_code==416
    assert path.read_bytes()==payload
assert "api(base+'/authorize',{method:'POST'})" in js
assert "player.src=base+'?token='" in js
print("LOCAL PLAYBACK GRANT RANGE PRIVACY OK")
