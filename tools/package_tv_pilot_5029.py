"""Package the exact signed TV pilot into the normal Reception launcher channel."""
import hashlib
import json
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "recepcion/app"
SHA = "f5f2d276888711d237a74d8097d66a8e415b600fb5ef82e2c9e152a5335b7b5e"
NAME = "dr-revelo-tv.apk"

def replace(path, old, new):
    text = path.read_text(encoding="utf-8")
    assert text.count(old) == 1, (str(path), old)
    path.write_text(text.replace(old, new), encoding="utf-8")

def main():
    source = Path(sys.argv[1])
    apk = source.read_bytes()
    assert hashlib.sha256(apk).hexdigest() == SHA, "unexpected APK hash"
    with zipfile.ZipFile(source) as z:
        assert {"AndroidManifest.xml", "classes.dex"}.issubset(z.namelist())
        assert z.testzip() is None
    version = APP / "recepcion-version.json"
    assert json.loads(version.read_text())["version"] == "5.0.28", "unexpected base version"
    (APP / NAME).write_bytes(apk)
    http = APP / "reception_tv_http.py"
    replace(http, "    DATA_DIR,\n", "")
    replace(http, '                apk = DATA_DIR / "dr-revelo-tv.apk"', '                apk = DISPLAY_PATH.with_name("dr-revelo-tv.apk")')
    replace(http, "                # Pilot package is staged by a local administrator only, never uploaded\n                # from the LAN. Refuse links and oversized/invalid package files.", "                # Only the exact launcher-distributed pilot is accepted.\n                # Never accept a package uploaded from the LAN.")
    replace(http, 'candidate.startswith(b"PK\\x03\\x04"):', 'hashlib.sha256(candidate).hexdigest() == "' + SHA + '":')
    replace(http, "Recepción aún no ha preparado un APK verificado.", "APK no disponible o dañado. Comprueba la actualización de Recepción.")
    html = APP / "tv_control.html"
    replace(html, "Instala desde la misma red local. Primero verifica la firma del paquete y copia dr-revelo-tv.apk a la carpeta data/tv_turnos de Recepción.", "La actualización de Recepción incluye automáticamente el APK firmado de prueba. Descárgalo desde el televisor por la red local.")
    replace(html, "Sin paquete preparado", "APK no disponible: comprueba la actualización")
    replace(APP / "static/index.html", "El control original funciona aquí, dentro de Recepción. Las pruebas siguen separadas de los turnos reales y la TV Box conserva su dirección actual.", "Administra la pantalla Google TV y su publicidad desde Recepción. Las pruebas siguen separadas de los turnos reales.")
    index = APP / "static/index.html"
    index.write_text(index.read_text(encoding="utf-8").replace("5.0.28", "5.0.29"), encoding="utf-8")
    manifest_path = APP / "update_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    for key in ("version", "app_version", "runtime_version"):
        assert manifest[key] == "5.0.28"
        manifest[key] = "5.0.29"
    for key in ("copy", "required_dependencies"):
        assert NAME not in manifest[key]
        manifest[key].append(NAME)
    manifest["notes"]["previous_version"] = "5.0.28"
    manifest["notes"]["purpose"] = "Recepción 5.0.29: incluye APK piloto Android TV por LAN, sin instalación automática."
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    version.write_text('{\n  "version": "5.0.29"\n}\n', encoding="utf-8")
    channel = ROOT / "launcher-v1/app-channel-source.json"
    doc = json.loads(channel.read_text(encoding="utf-8"))
    doc["notes"] = "TV: incluye APK piloto firmado en el launcher, descarga LAN sin copiar archivos. Fully Kiosk permanece como respaldo; instalación en Google TV requiere confirmación. Sin cambios clínicos ni Neon."
    channel.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    compile(http.read_text(encoding="utf-8"), str(http), "exec")
    assert hashlib.sha256((APP / NAME).read_bytes()).hexdigest() == SHA
    print("PACKAGED", NAME, len(apk), SHA)

if __name__ == "__main__":
    main()
