"""Synthetic 1.4.37 on-disk video-cache safety and 8MB Wi-Fi diagnostic.

No actual patient video, personal data, Neon database, cloud service, real LAN
or Windows firewall access.
"""
from __future__ import annotations
import hashlib
import importlib.util
import io
import json
import tempfile
import time
import sys
import types
from pathlib import Path
from types import SimpleNamespace

# Canonical-source CI runs before runtime requirements are installed.
# Stub the three FastAPI types in this isolated test only.
class HTTPException(Exception):
    def __init__(self,status_code,detail):
        self.status_code=status_code
        self.detail=detail
        super().__init__(detail)
fake_fastapi=types.ModuleType("fastapi")
fake_fastapi.HTTPException=HTTPException
fake_fastapi.Request=object
fake_responses=types.ModuleType("fastapi.responses")
fake_responses.FileResponse=lambda path,**kw:SimpleNamespace(path=path,headers=kw.get("headers",{}))
fake_responses.JSONResponse=lambda *args,**kw:SimpleNamespace(args=args,kwargs=kw)
sys.modules["fastapi"]=fake_fastapi
sys.modules["fastapi.responses"]=fake_responses

ROOT=Path(__file__).resolve().parents[1]
path=ROOT/"historia-clinica/app/clinical_video_cache.py"
spec=importlib.util.spec_from_file_location("clinical_video_cache_synthetic_test",path)
module=importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

def wait(cache,pid,vid):
    for _ in range(150):
        result=cache.snapshot(pid,vid)
        if result["state"] in {"ready","error"}:
            return result
        time.sleep(.01)
    raise AssertionError("Synthetic cache worker failed to finish")

with tempfile.TemporaryDirectory(prefix="safe_video_cache_local_") as d:
    data=Path(d)
    mp4=(b"\x00\x00\x00\x18ftypisom"+b"SYNTHETIC_MP4_NOT_A_PATIENT_FILE_"*600)
    checksum=hashlib.sha256(mp4).hexdigest()
    speed=b"\0"*(8*1024*1024)
    wrong_hash=False
    def url(action,patient,video,route):
        return f"{action}:{patient}:{video}"
    class MockResponse(io.BytesIO):
        def __init__(self,payload,media):
            super().__init__(payload)
            self.status=200
            self.headers={"Content-Type":media,"Content-Length":str(len(payload))}
        def __enter__(self):return self
        def __exit__(self,*ignored):self.close()
    def fetch(url,timeout=0,headers=None):
        nonlocal_fingerprint=hashlib.sha256(b"wrong-original").hexdigest() if wrong_hash else checksum
        if url.startswith("catalog:"):
            return MockResponse(json.dumps({"ok":True,"videos":[{
                "id":"test-video-1","size_bytes":len(mp4),"sha256":nonlocal_fingerprint
            }]}).encode(),"application/json")
        if url.startswith("stream:"):
            return MockResponse(mp4,"video/mp4")
        if url.startswith("speed:"):
            return MockResponse(speed,"application/octet-stream")
        raise RuntimeError("Unrecognized synthetic URL")
    cache=module.LocalVideoCache(data,url,fetch)
    cache.initialize()
    assert cache.directory.exists()
    assert cache.snapshot("patient-A","test-video-1")["state"]=="not_started"
    first=cache.begin("patient-A","test-video-1")
    assert first["state"] in {"downloading","ready"}
    done=wait(cache,"patient-A","test-video-1")
    assert done["state"]=="ready",done
    file=cache.playable("patient-A","test-video-1").path
    assert Path(file).read_bytes()==mp4
    assert cache.verified_native_path("patient-A","test-video-1")==Path(file)
    try:cache.verified_native_path("patient-B","test-video-1")
    except HTTPException as e:assert e.status_code==409
    else:raise AssertionError("Cross-patient native playback accepted")
    Path(file).write_bytes(b"x"+mp4[1:])
    try:cache.verified_native_path("patient-A","test-video-1")
    except HTTPException as e:assert e.status_code==409
    else:raise AssertionError("Corrupt native playback accepted")
    Path(file).write_bytes(mp4)
    assert "patient-A" not in str(file) and "test-video-1" not in str(file)
    assert list(cache.directory.glob("*.part"))==[]
    assert cache.begin("patient-A","test-video-1")["state"]=="ready"
    assert len(list(cache.directory.glob("*.mp4")))==1
    try:cache.playable("patient-B","test-video-1")
    except HTTPException as e:assert e.status_code==409
    else:raise AssertionError("Cross-patient local video leaked")
    try:cache.begin("patient-A","different-video")
    except HTTPException as e:assert e.status_code==404
    else:raise AssertionError("Unlinked remote video was downloadable")
    diagnostic=cache.diagnostic()
    assert diagnostic["ok"] and diagnostic["test_bytes"]==8*1024*1024
    assert diagnostic["megabytes_per_second"]>0
    # Reject a corrupted copy even if its received byte count is correct.
    wrong_hash=True
    cache.begin("patient-B","test-video-1")
    corrupted=wait(cache,"patient-B","test-video-1")
    assert corrupted["state"]=="error"
    assert not (cache.directory/(cache._key("patient-B","test-video-1")+".mp4")).exists()
    wrong_hash=False
    # Clear cached clinical content after an app restart.
    restarted=module.LocalVideoCache(data,url,fetch)
    restarted.initialize()
    assert not list(restarted.directory.glob("*.mp4"))
    assert not list(restarted.directory.glob("*.part"))
    restarted.shutdown()

root=ROOT/"historia-clinica/app"
code=(root/"clinical_video_library.py").read_text(encoding="utf-8")
front=(root/"static/clinical_video_library.js").read_text(encoding="utf-8")
assert "clinical_video_cache.install(app, root, _url, _fetch, _local_only, _existing_patient)" in code
assert "def cache_play(" in path.read_text(encoding="utf-8")
assert "existing_patient(patient_id)" in path.read_text(encoding="utf-8")
assert "sha256" in path.read_text(encoding="utf-8")
assert "url+'/play/'" in front
assert "Medir velocidad LAN" not in front
assert "Preparar video para reproducir sin cortes" not in front
assert "video_cache_local" in path.read_text(encoding="utf-8")
assert "clinical_video_library.js?v=1.4.99" in (root/"patient_document_panel.py").read_text(encoding="utf-8")
print("HISTORIA_VIDEO_1437_VERIFIED_TEMP_CACHE_NO_CLOUD_SPEED_8MB_PATIENT_ISOLATION_OK")

assert 'def open_video_windows' in path.read_text(encoding="utf-8")
assert 'os.startfile(str(path),"open")' in path.read_text(encoding="utf-8")
assert 'Abrir en Windows' in front and 'openVerifiedWindows' in front

assert 'def open_video_vlc' in path.read_text(encoding="utf-8")
assert 'Reproducir con VLC' in front and "'/open-vlc'" in front

assert "Preparando motor VLC automáticamente" in front

assert "anchor.dataset.clinicalVlcSurface" in front
assert "player.style.display='none'" in front
assert "player._inlineActive" in front
assert "anchor.getBoundingClientRect()" in front
assert "++misses>=4" in front
assert "owner&&!owner.open" in front

assert "Preparando video…" in front
assert "enableHtml5Stage" in front
assert "style.setProperty('display','none','important')" in front

# Streaming grants are single-use at handoff, scoped to one patient/video,
# revocable, expire and never expose patient identifiers in the native URL.
clock=[100.]
grants=module.NativeStreamGrants(lambda:clock[0])
ticket=grants.issue("patient-A","video-A",123456,"engine")
assert "path" not in ticket and "stream_path" not in ticket
stream=grants.consume(ticket["ticket"])
assert grants.consume(ticket["ticket"]) is None
token=stream["stream_path"].rsplit("/",1)[-1]
assert grants.lookup(token)==("patient-A","video-A",123456)
assert "patient-A" not in stream["stream_path"]
grants.revoke(token)
assert not grants.valid(token)
expired=grants.issue("patient-A","video-A",123456,"engine")
clock[0]+=31
assert grants.consume(expired["ticket"]) is None
new=grants.consume(grants.issue("patient-B","video-B",456789,"engine")["ticket"])
clock[0]+=7201
assert not grants.valid(new["stream_path"].rsplit("/",1)[-1])
assert "'/stream-vlc'" in front and "Copia completa" in front
assert front.index("request('/stream-vlc','POST')")<front.index("request('/prepare','POST')")
assert 'capability=token,expected_size=size' in code
assert 'cache.native_streams.valid(capability)' in code
print("HISTORIA_NATIVE_STREAM_CAPABILITIES_OK")

# Recovery module is importable without starting downloads or changing data.
import importlib.util
recovery_path=ROOT/"historia-clinica/app/launcher_recovery.py"
spec2=importlib.util.spec_from_file_location("launcher_recovery_test",recovery_path)
recover=importlib.util.module_from_spec(spec2);spec2.loader.exec_module(recover)
with tempfile.TemporaryDirectory() as d:
    fake=Path(d)/"fixture.exe";fake.write_bytes(b"not an executable")
    assert recover.checked_file(fake,len(b"not an executable"),hashlib.sha256(b"not an executable").hexdigest())
    assert not recover.checked_file(fake,1,"0"*64)
    rec=recover.LauncherRecovery(d)
    assert rec.status()["state"]=="idle"
    try:rec.install()
    except RuntimeError:pass
    else:raise AssertionError("unverified recovery install allowed")
assert "Actualizar launcher" in front
assert "recovery_guard" in path.read_text(encoding="utf-8")
assert "WaitForSingleObject(handle,180000)" in recovery_path.read_text(encoding="utf-8")
assert len(recover.ASSETS)==2 and all(len(v[1])==64 for v in recover.ASSETS.values())
print("HISTORIA_LAUNCHER_RECOVERY_PINNED_ASSETS_AND_OPT_IN_OK")

assert 'cp-vlc-stage-anchor' in front and 'photoNavigation' in front
