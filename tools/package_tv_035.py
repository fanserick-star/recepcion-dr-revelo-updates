"""Publish only a permanently signed APK after CI verification."""
import hashlib,json,re,sys,zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
APP=ROOT/"recepcion/app"
def change(p,old,new):
    s=p.read_text(encoding="utf-8")
    assert s.count(old)==1,(p,old)
    p.write_text(s.replace(old,new),encoding="utf-8")
def main():
    apk=Path(sys.argv[1])
    payload=apk.read_bytes()
    assert 0<len(payload)<=20_000_000
    with zipfile.ZipFile(apk) as z:
        assert {"AndroidManifest.xml","classes.dex"}.issubset(z.namelist()) and z.testzip() is None
    sha=hashlib.sha256(payload).hexdigest()
    version=APP/"recepcion-version.json"
    assert json.loads(version.read_text())["version"]=="5.0.35","Review current release before packaging"
    http=APP/"reception_tv_http.py"
    change(http,"b5ea10085bcd14df29a563818a1d1d9ac270f72a599af50e5deac6dd33f90f47",sha)
    change(http,'apk_version_code, apk_version_name = 7, "0.3.4"','apk_version_code, apk_version_name = 8, "0.3.5"')
    compile(http.read_text(encoding="utf-8"),str(http),"exec")
    (APP/"dr-revelo-tv.apk").write_bytes(payload)
    version.write_text(json.dumps({"version":"5.0.36"},indent=2)+"\n",encoding="utf-8")
    p=APP/"update_manifest.json";m=json.loads(p.read_text(encoding="utf-8"))
    for k in ("version","app_version","runtime_version"):
        assert m[k]=="5.0.35";m[k]="5.0.36"
    m["notes"]["previous_version"]="5.0.35"
    m["notes"]["purpose"]="TV 0.3.5: compresión dinámica de voz y diagnóstico avanzado de audio."
    p.write_text(json.dumps(m,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    p=APP/"static/index.html";p.write_text(p.read_text(encoding="utf-8").replace("5.0.35","5.0.36"),encoding="utf-8")
    p=ROOT/"launcher-v1/app-channel-source.json";m=json.loads(p.read_text(encoding="utf-8"))
    m["notes"]="TV 0.3.5: voz comprimida con limitador y diagnóstico de canales, prioridad y restauración. Google TV puede exigir confirmación. Sin cambios clínicos ni Neon."
    p.write_text(json.dumps(m,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
if __name__=="__main__":main()
