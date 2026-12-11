"""Synthetic-only playback grant, range, and patient isolation checks."""
import ast
import asyncio
import hashlib
import hmac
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
names={"_playback_identity","_playback_grant","_playback_patient","_local_mp4_response","_verified_playback_original","_compat_key","_compat_command"}
tree=ast.parse(source)
nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in names]
assert len(nodes)==len(names)
ns=dict(re=re,secrets=secrets,time=time,hashlib=hashlib,hmac=hmac,MAX_VIDEO=2*1024**3,core=SimpleNamespace(HTTPException=HTTPException),_PLAYBACK_LOCK=threading.Lock(),_PLAYBACK_GRANTS={},_PLAYBACK_TTL=1200,FileResponse=FileResponse,StreamingResponse=StreamingResponse,Response=Response)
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
    # Use a synthetic video ID and verify both authorization and byte integrity.
    vid="a"*32
    authorized=ns["_playback_grant"](1,vid,"patient-A",req,user)
    row={"sha256":hashlib.sha256(payload).hexdigest()}
    ns.update(_require_reception_loopback=lambda request:None,
              _row_by_id=lambda video_id,clinical_id:row,
              _local_file=lambda item:path)
    verify=ns["_verified_playback_original"]
    assert verify(1,vid,authorized,req,user)==path
    for bad_pid,bad_token in [(2,authorized),(1,"")]:
        try:verify(bad_pid,vid,bad_token,req,user)
        except HTTPException as exc:assert exc.status_code==403
        else:raise AssertionError("Unauthorized original access")
    path.write_bytes(b"x"+payload[1:])
    try:verify(1,vid,authorized,req,user)
    except HTTPException as exc:assert exc.status_code==409
    else:raise AssertionError("Modified original passed hash check")
    assert path.read_bytes()==b"x"+payload[1:]
assert "api(base+'/authorize',{method:'POST'})" in js
assert "player.src=base+'?token='" in js
print("LOCAL PLAYBACK GRANT RANGE PRIVACY OK")

assert 'os.startfile(str(source),"open")' in source
assert "Abrir en reproductor de Windows" in js
assert "Comprobar archivo guardado" in js
assert "total != self.size" in source

assert "class _UsbImportStream" in source and "self.progress(total,self.size" in source
assert "beforeunload" in js and "importWithProgress" in js
assert "def _change_media_archive" in source and "Papelera de videos e imágenes" in js
assert "Eliminar video" in js and "Eliminar imagen" in js and "document-visibility" not in js

assert 'Eliminar definitivamente' in js and 'def _purge_trashed_media' in source
assert 'ELIMINAR DEFINITIVAMENTE' in js and 'ELIMINAR DEFINITIVAMENTE' in source

cmd=ns["_compat_command"]("ffmpeg",Path("source.mp4"),Path("copy.mp4"),"remux")
assert cmd[cmd.index("-c")+1]=="copy" and cmd[-1]=="copy.mp4"
assert cmd[cmd.index("-protocol_whitelist")+1]=="file"
advanced=ns["_compat_command"]("ffmpeg",Path("source.mp4"),Path("copy.mp4"),"software")
assert advanced[advanced.index("-c:v")+1]=="libx264" and advanced[advanced.index("-pix_fmt")+1]=="yuv420p"
assert "-xerror" in advanced and "-fs" in advanced
assert ns["_compat_key"]("one")!=ns["_compat_key"]("two")
assert "Modo compatible" in js and "Compatibilidad avanzada" in js
assert 'def serve_compatible_playback' in source and 'def prepare_compatible_playback' in source

# Synthetic-only VLC discovery and argument vector, no clinical data or DLL loaded.
import importlib.util
vlc_path=root/"recepcion/app/clinical_vlc_player.py"
spec=importlib.util.spec_from_file_location("clinical_vlc_test",vlc_path)
vlc=importlib.util.module_from_spec(spec)
spec.loader.exec_module(vlc)
with tempfile.TemporaryDirectory() as directory:
    fake=Path(directory)/"VLC"
    fake.mkdir()
    assert vlc.locate_vlc([fake]) is None
    (fake/"libvlc.dll").touch()
    (fake/"libvlccore.dll").touch()
    (fake/"plugins").mkdir()
    assert vlc.locate_vlc([fake])==fake.resolve()
    cmd=vlc.native_command("pythonw.exe","player.py",fake,Path(directory)/"video with space.mp4",123)
    assert len(cmd)==5 and cmd[-1]=="123" and cmd[-2].endswith("video with space.mp4")
assert 'def open_reception_playback_vlc' in source and 'Reproducir con VLC' in js
assert 'libvlc_media_player_set_hwnd' in vlc_path.read_text(encoding="utf-8")
assert '--avcodec-hw=none' in vlc_path.read_text(encoding="utf-8")
assert vlc_path.read_bytes()==(root/"historia-clinica/app/clinical_vlc_player.py").read_bytes()

import zipfile
with tempfile.TemporaryDirectory() as directory:
    folder=Path(directory);archive=folder/"synthetic.zip";stage=folder/"stage";stage.mkdir()
    prefix="vlc-"+vlc.VLC_VERSION
    with zipfile.ZipFile(archive,"w") as package:
        for name in ("libvlc.dll","libvlccore.dll","plugins/example.dll"):
            package.writestr(prefix+"/"+name,b"synthetic")
    extracted=vlc.extract_portable(archive,stage,lambda *args:None)
    assert vlc.locate_vlc([extracted])==extracted.resolve()
    assert not vlc.portable_ready(extracted)
    (extracted/".verified-package").write_text(vlc.VLC_SHA256,encoding="ascii")
    assert vlc.portable_ready(extracted)
    with zipfile.ZipFile(archive,"w") as package:package.writestr(prefix+"/../../escape.dll",b"bad")
    try:vlc.extract_portable(archive,stage,lambda *args:None)
    except RuntimeError:pass
    else:raise AssertionError("ZIP traversal accepted")
    assert not (folder/"escape.dll").exists()
assert vlc.VLC_URL.startswith("https://download.videolan.org/") and len(vlc.VLC_SHA256)==64
assert "Preparando motor VLC automáticamente" in js

# Inline handoff: opaque, expiring, single-use local capability.
with tempfile.TemporaryDirectory() as directory:
    from pathlib import Path
    root=Path(directory)
    original=root/"test.mp4"
    original.write_bytes(b"synthetic")
    old_root,old_ready=vlc.portable_root,vlc.portable_ready
    vlc.portable_root=lambda:root
    vlc.portable_ready=lambda p:True
    try:
        handoff=vlc.inline_ticket(original)
        assert handoff["available"] and "path" not in handoff
        assert vlc.consume_inline_ticket(handoff["ticket"])["path"]==str(original.resolve())
        try:vlc.consume_inline_ticket(handoff["ticket"])
        except RuntimeError:pass
        else:raise AssertionError("Inline ticket replay accepted")
    finally:vlc.portable_root,vlc.portable_ready=old_root,old_ready
assert "clinical-vlc-inline" in js and "inline_ticket" in source

assert "Preparando video…" in js
assert "enableHtml5Stage" in js
assert "style.setProperty('display','none','important')" in js
