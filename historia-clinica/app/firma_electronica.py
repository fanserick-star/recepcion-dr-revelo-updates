from __future__ import annotations

# Firma PAdES local. El usuario puede optar por guardar la clave solo cifrada con DPAPI de Windows.

import ctypes
from ctypes import wintypes
import hashlib
import json
import os
import secrets
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import quote, urlencode, urlsplit

from fastapi import HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse


_LOCK = threading.RLock()
_FREE_DOCUMENT_LOCK = threading.RLock()
_DEPENDENCY_LOCK = threading.Lock()
_REMEMBER_LOCK = threading.RLock()
_AUTOUNLOCK_DISABLED = False  # tras error o bloqueo manual; se restablece al reiniciar
_SESSION = {
    "passphrase": None,
    "expires_at": 0.0,
    "subject": "",
    "serial": "",
    "not_before": "",
    "not_after": "",
}
_DEFAULT_SESSION_SECONDS = 8 * 60 * 60
_STAMP_BORDER_WIDTH = 0
_VERIFICATION_PAGE_URL = "https://fanserick-star.github.io/recepcion-dr-revelo-updates/verificar.html"


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _is_local_request(request: Request) -> bool:
    host = str(getattr(getattr(request, "client", None), "host", "") or "").strip().lower()
    return host in {"127.0.0.1", "::1", "localhost"}


def _require_local(request: Request) -> None:
    if not _is_local_request(request):
        raise HTTPException(status_code=403, detail="La firma electrónica solo se administra desde esta PC.")
    # Las URLs de PDF firmado usan GET por compatibilidad con el visor. Evitar
    # que una web externa provoque una firma mediante imagen/enlace cross-site.
    # El WebView2 propio funciona con peticiones same-origin.
    site = str(request.headers.get("sec-fetch-site") or "").strip().lower()
    if site == "cross-site":
        raise HTTPException(status_code=403, detail="La firma debe activarse desde Historia Clínica.")
    origin = str(request.headers.get("origin") or "").strip()
    if origin:
        source, target = urlsplit(origin), urlsplit(str(request.base_url))
        if (source.scheme, source.netloc) != (target.scheme, target.netloc):
            raise HTTPException(status_code=403, detail="Origen no autorizado para administrar la firma.")


def _paths(root: Path) -> dict[str, Path]:
    root = Path(root)
    firma_dir = root / "data" / "firma_electronica"
    signed_dir = root / "data" / "documentos_firmados"
    return {
        "firma_dir": firma_dir,
        "signed_dir": signed_dir,
        "config": firma_dir / "config.json",
        "certificate": firma_dir / "certificado_doctor.p12",
    }


def _load_config(root: Path) -> dict:
    paths = _paths(root)
    defaults = {
        "certificate_path": str(paths["certificate"]),
        "doctor_name": "Dr. Armando Revelo",
        "enabled": True,
    }
    try:
        data = json.loads(paths["config"].read_text(encoding="utf-8"))
        if isinstance(data, dict):
            defaults.update(data)
    except Exception:
        pass
    return defaults


def _save_config(root: Path, config: dict) -> None:
    paths = _paths(root)
    paths["firma_dir"].mkdir(parents=True, exist_ok=True)
    safe = {
        "certificate_path": str(config.get("certificate_path") or paths["certificate"]),
        "doctor_name": str(config.get("doctor_name") or "Dr. Armando Revelo"),
        "enabled": bool(config.get("enabled", True)),
        "updated_at": _now_iso(),
    }
    tmp = paths["config"].with_suffix(".tmp")
    tmp.write_text(json.dumps(safe, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, paths["config"])


def _certificate_path(root: Path) -> Path:
    config = _load_config(root)
    raw = str(config.get("certificate_path") or "").strip()
    return Path(raw) if raw else _paths(root)["certificate"]


def _session_clear() -> None:
    with _LOCK:
        _SESSION["passphrase"] = None
        _SESSION["expires_at"] = 0.0
        _SESSION["subject"] = ""
        _SESSION["serial"] = ""
        _SESSION["not_before"] = ""
        _SESSION["not_after"] = ""


def _block_remembered_session() -> None:
    """Bloquear ahora aunque exista DPAPI: no restaurar hasta reiniciar o activar manualmente."""
    global _AUTOUNLOCK_DISABLED
    with _REMEMBER_LOCK:
        _AUTOUNLOCK_DISABLED = True
        _session_clear()


def _session_passphrase() -> bytes | None:
    with _LOCK:
        if not _SESSION.get("passphrase"):
            return None
        if time.time() >= float(_SESSION.get("expires_at") or 0):
            _session_clear()
            return None
        value = _SESSION.get("passphrase")
        return bytes(value) if isinstance(value, (bytes, bytearray)) else None


def _certificate_validity_iso(cert, attr: str, asn1_key: str) -> str:
    """Lee una fecha X.509 tanto si la librería devuelve datetime como ASN.1."""
    value = None
    try:
        value = getattr(cert, attr)
    except Exception:
        value = None
    try:
        value = getattr(value, "native", value)
    except Exception:
        pass
    if value is None:
        try:
            value = cert["tbs_certificate"]["validity"][asn1_key].native
        except Exception:
            value = None
    if value is None:
        return ""
    try:
        return value.isoformat()
    except Exception:
        return str(value).strip()


# No se utiliza almacenamiento de navegador, Neon, .env, ni DPAPI de equipo.
# DPAPI con contexto de usuario de Windows: solo el MISMO usuario puede descifrar.
# Riesgo residual: cualquier proceso ejecutándose bajo ese usuario de Windows
# puede potencialmente reutilizar la credencial. Bloquee Windows al ausentarse.
_SAVED_SECRET_MAGIC = b"HISTORIA_DOCTOR_DPAPI_V1\x00"


def _remember_file(root: Path) -> Path:
    return _paths(root)["firma_dir"] / "clave_firma_windows.dpapi"


def _can_remember() -> bool:
    return os.name == "nt"


def _dpapi_crypt(value: bytes, entropy: bytes, *, decrypt: bool) -> bytes:
    """Win32 CryptProtectData/CryptUnprotectData; alcance CURRENT_USER.

    CRYPTPROTECT_LOCAL_MACHINE nunca se utiliza. Entropía ligada a los bytes
    del certificado .p12 para impedir reutilizar la clave con otro archivo.
    """
    if not _can_remember():
        raise RuntimeError("Recordar la firma solo está disponible en Windows.")
    if not value or not entropy:
        raise ValueError("No se puede proteger una credencial vacía.")
    class DATA_BLOB(ctypes.Structure):
        _fields_ = [
            ("cbData", wintypes.DWORD),
            ("pbData", ctypes.POINTER(ctypes.c_ubyte)),
        ]
    def blob(data: bytes):
        buf = ctypes.create_string_buffer(data)
        result = DATA_BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_ubyte)))
        return result, buf

    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    # Signature: BOOL CryptProtectData(DATA_BLOB*, LPCWSTR, DATA_BLOB*,
    #                                  PVOID, CRYPTPROTECT_PROMPTSTRUCT*, DWORD, DATA_BLOB*)
    # CryptUnprotectData takes LPWSTR* as the second argument.
    function = crypt32.CryptUnprotectData if decrypt else crypt32.CryptProtectData
    function.argtypes = [
        ctypes.POINTER(DATA_BLOB), ctypes.c_void_p, ctypes.POINTER(DATA_BLOB),
        ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(DATA_BLOB)
    ]
    function.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p
    input_blob, input_buffer = blob(value)
    entropy_blob, entropy_buffer = blob(entropy)
    output_blob = DATA_BLOB()
    # Flag 0x1: CRYPTPROTECT_UI_FORBIDDEN (no emergent dialogs).
    if not function(ctypes.byref(input_blob), None, ctypes.byref(entropy_blob),
                    None, None, 0x1, ctypes.byref(output_blob)):
        raise OSError(ctypes.get_last_error(), "Windows no pudo proteger o recuperar la clave de firma.")
    try:
        return ctypes.string_at(output_blob.pbData, output_blob.cbData)
    finally:
        kernel32.LocalFree(ctypes.cast(output_blob.pbData, ctypes.c_void_p))


def _certificate_entropy(root: Path) -> bytes:
    path = _certificate_path(root)
    if not path.is_file():
        raise FileNotFoundError("El certificado de firma no está configurado.")
    return hashlib.sha256(path.read_bytes()).digest()


def _save_remembered_secret(root: Path, password: bytes) -> None:
    """Opt-in explícito. El archivo escrito contiene SOLO ciphertext DPAPI."""
    if not _can_remember():
        raise RuntimeError("Solo puede recordar la firma en una PC con Windows.")
    with _REMEMBER_LOCK:
        encrypted = _dpapi_crypt(password, _certificate_entropy(root), decrypt=False)
        target = _remember_file(root)
        target.parent.mkdir(parents=True, exist_ok=True)
        temp = target.with_name(target.name + "." + secrets.token_hex(8) + ".tmp")
        try:
            with temp.open("xb") as file:
                file.write(_SAVED_SECRET_MAGIC + encrypted)
                file.flush()
                os.fsync(file.fileno())
            os.replace(temp, target)
        finally:
            temp.unlink(missing_ok=True)
        global _AUTOUNLOCK_DISABLED
        _AUTOUNLOCK_DISABLED = False


def _forget_remembered_secret(root: Path) -> None:
    """Desactiva el auto desbloqueo y elimina la única copia DPAPI local."""
    global _AUTOUNLOCK_DISABLED
    with _REMEMBER_LOCK:
        _AUTOUNLOCK_DISABLED = True
        _remember_file(root).unlink(missing_ok=True)


def _try_restore_remembered(root: Path) -> bool:
    """Desbloqueo al abrir/consultar, sin guardar clave legible ni salir al navegador."""
    global _AUTOUNLOCK_DISABLED
    if _session_passphrase() is not None:
        return True
    if not _can_remember():
        return False
    with _REMEMBER_LOCK:
        if _AUTOUNLOCK_DISABLED:
            return False
        try:
            saved = _remember_file(root)
            if not saved.is_file():
                return False
            raw = saved.read_bytes()
            if not raw.startswith(_SAVED_SECRET_MAGIC) or len(raw) < len(_SAVED_SECRET_MAGIC) + 20:
                raise ValueError("Credencial protegida incompleta.")
            secret = _dpapi_crypt(raw[len(_SAVED_SECRET_MAGIC):], _certificate_entropy(root), decrypt=True)
            # La firma solo queda activa si la clave realmente abre el P12 actual.
            _unlock(root, secret.decode("utf-8"), _DEFAULT_SESSION_SECONDS)
            return True
        except Exception:
            # Si cambió el certificado/usuario Windows, vuelve al modo manual.
            # No mostrar ni registrar contraseñas ni excepciones sensibles.
            _AUTOUNLOCK_DISABLED = True
            _session_clear()
            return False


def _certificate_metadata(signer) -> dict:
    cert = getattr(signer, "signing_cert", None)
    if cert is None:
        return {"subject": "", "serial": "", "not_before": "", "not_after": ""}
    try:
        subject = str(cert.subject.human_friendly or "")
    except Exception:
        subject = ""
    try:
        serial = str(cert.serial_number)
    except Exception:
        serial = ""
    return {
        "subject": subject,
        "serial": serial,
        "not_before": _certificate_validity_iso(cert, "not_valid_before", "not_before"),
        "not_after": _certificate_validity_iso(cert, "not_valid_after", "not_after"),
    }


def _certificate_legal_name(signer, fallback: str = "") -> str:
    """Nombre del firmante tal como consta en el certificado, sin títulos profesionales."""
    cert = getattr(signer, "signing_cert", None)
    if cert is not None:
        try:
            native = cert.subject.native or {}
            common_name = native.get("common_name") if isinstance(native, dict) else None
            if isinstance(common_name, (list, tuple)):
                common_name = common_name[0] if common_name else ""
            value = str(common_name or "").strip()
            if value:
                return value.upper()
        except Exception:
            pass

    value = str(fallback or "").strip()
    for prefix in ("DR. ", "DR ", "DRA. ", "DRA "):
        if value.upper().startswith(prefix):
            value = value[len(prefix):].strip()
            break
    return value.upper()


def _ensure_pyhanko() -> None:
    """Garantiza los componentes de firma PAdES y QR dentro del venv de Historia.

    El launcher 1.0.8 actualiza requirements.txt pero no instala dependencias
    nuevas. Si falta pyHanko o qrcode, se reparan silenciosamente dentro del
    mismo venv. No interviene el certificado ni la contraseña.
    """

    def ready() -> bool:
        try:
            import pyhanko  # noqa: F401
            import qrcode  # noqa: F401
            return True
        except Exception:
            return False

    if ready():
        return

    with _DEPENDENCY_LOCK:
        if ready():
            return

        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "pip",
                "install",
                "--disable-pip-version-check",
                "--no-input",
                "--upgrade-strategy",
                "only-if-needed",
                "pyHanko==0.37.0",
                "qrcode==8.2",
            ],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=240,
            check=False,
            creationflags=flags,
        )
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout or b"").decode(
                "utf-8", errors="replace"
            ).strip()
            tail = "\n".join(detail.splitlines()[-4:]) if detail else ""
            raise RuntimeError(
                "No se pudieron instalar automáticamente los componentes de firma electrónica."
                + (("\n" + tail) if tail else "")
            )

        if not ready():
            raise RuntimeError(
                "Los componentes de firma electrónica se instalaron, pero Python todavía no pudo cargarlos."
            )


def _load_signer(root: Path, passphrase: bytes | None = None):
    _ensure_pyhanko()
    try:
        from pyhanko.sign import signers
    except Exception as exc:
        raise RuntimeError(
            "No se pudo cargar el componente de firma electrónica después de repararlo."
        ) from exc
    cert_path = _certificate_path(root)
    if not cert_path.is_file():
        raise FileNotFoundError("No hay un certificado electrónico configurado en esta PC.")
    signer = signers.SimpleSigner.load_pkcs12(
        pfx_file=str(cert_path),
        passphrase=passphrase,
    )
    if signer is None:
        raise ValueError("No se pudo abrir el certificado. Verifique el archivo y la contraseña.")
    return signer


def _unlock(root: Path, password: str, ttl_seconds: int = _DEFAULT_SESSION_SECONDS) -> dict:
    raw = str(password or "")
    if not raw:
        raise ValueError("Ingrese la contraseña del certificado electrónico.")
    passphrase = raw.encode("utf-8")
    signer = _load_signer(root, passphrase)
    meta = _certificate_metadata(signer)
    ttl = max(15 * 60, min(int(ttl_seconds or _DEFAULT_SESSION_SECONDS), 12 * 60 * 60))
    with _LOCK:
        _SESSION["passphrase"] = passphrase
        _SESSION["expires_at"] = time.time() + ttl
        _SESSION["subject"] = meta["subject"]
        _SESSION["serial"] = meta["serial"]
        _SESSION["not_before"] = meta["not_before"]
        _SESSION["not_after"] = meta["not_after"]
    return meta


def _status(root: Path) -> dict:
    _try_restore_remembered(root)
    cert_path = _certificate_path(root)
    passphrase = _session_passphrase()
    with _LOCK:
        expires_at = float(_SESSION.get("expires_at") or 0)
        meta = {
            "subject": str(_SESSION.get("subject") or ""),
            "serial": str(_SESSION.get("serial") or ""),
            "not_before": str(_SESSION.get("not_before") or ""),
            "not_after": str(_SESSION.get("not_after") or ""),
        }
    return {
        "configured": cert_path.is_file(),
        "remember_supported": _can_remember(),
        "remembered": _can_remember() and _remember_file(root).is_file(),
        "unlocked": passphrase is not None,
        "certificate_name": cert_path.name if cert_path.is_file() else "",
        "certificate_path": str(cert_path) if cert_path.is_file() else "",
        "expires_in_seconds": max(0, int(expires_at - time.time())) if passphrase else 0,
        **meta,
    }


def _select_certificate_windows() -> str:
    if os.name != "nt":
        raise RuntimeError("La selección automática del certificado está disponible solo en Windows.")
    ps = r"""
Add-Type -AssemblyName System.Windows.Forms
$dlg = New-Object System.Windows.Forms.OpenFileDialog
$dlg.Filter = 'Certificado PKCS#12 (*.p12;*.pfx)|*.p12;*.pfx|Todos los archivos (*.*)|*.*'
$dlg.Title = 'Seleccione la firma electrónica del doctor'
$dlg.Multiselect = $false
if ($dlg.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK) {
  [Console]::OutputEncoding = [System.Text.Encoding]::UTF8
  Write-Output $dlg.FileName
}
"""
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    proc = subprocess.run(
        ["powershell.exe", "-NoProfile", "-STA", "-Command", ps],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
        creationflags=flags,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError((proc.stderr or "No se pudo abrir el selector de certificados.").strip())
    return (proc.stdout or "").strip().splitlines()[-1].strip() if (proc.stdout or "").strip() else ""


def _install_certificate(root: Path, source: Path) -> Path:
    source = Path(source)
    if not source.is_file() or source.suffix.lower() not in {".p12", ".pfx"}:
        raise ValueError("Seleccione un certificado .p12 o .pfx válido.")
    paths = _paths(root)
    paths["firma_dir"].mkdir(parents=True, exist_ok=True)
    target = paths["certificate"]
    tmp = target.with_suffix(target.suffix + ".tmp")
    shutil.copy2(source, tmp)
    os.replace(tmp, target)
    config = _load_config(root)
    config["certificate_path"] = str(target)
    _save_config(root, config)
    _forget_remembered_secret(root)  # cambio de P12: invalida clave anterior
    _session_clear()
    return target


def _find_edge() -> Path:
    candidates = []
    for env_name in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA"):
        base = os.environ.get(env_name)
        if not base:
            continue
        candidates.extend([
            Path(base) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
            Path(base) / "Microsoft" / "Edge Beta" / "Application" / "msedge.exe",
        ])
    for path in candidates:
        if path.is_file():
            return path
    found = shutil.which("msedge") or shutil.which("msedge.exe")
    if found:
        return Path(found)
    raise FileNotFoundError("Microsoft Edge no está disponible para generar el PDF firmado.")


def _pdf_browser_candidates():
    """Prefer Edge, then an installed Chromium alternative."""
    candidates = []
    try:
        candidates.append(("Edge", _find_edge()))
    except FileNotFoundError:
        pass
    for env_name in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
        base = os.environ.get(env_name)
        if base:
            candidates.append(("Edge", Path(base) / "Microsoft" / "Edge" / "Application" / "msedge.exe"))
            candidates.append(("Chrome", Path(base) / "Google" / "Chrome" / "Application" / "chrome.exe"))
    for name, exe in (("Edge", "msedge"), ("Chrome", "chrome.exe"),
                      ("Chrome", "google-chrome"), ("Chromium", "chromium"),
                      ("Chromium", "chromium-browser")):
        found = shutil.which(exe)
        if found:
            candidates.append((name, Path(found)))
    seen = set()
    for name, path in candidates:
        key = os.path.normcase(str(path.resolve()))
        if path.is_file() and key not in seen:
            seen.add(key)
            yield name, path


def _validate_local_preview(url: str) -> str:
    """Reject missing, redirected or non-clinical pages before PAdES."""
    import re
    import urllib.request
    u = urlsplit(url)
    if (u.scheme != "http" or u.hostname not in {"127.0.0.1", "::1", "localhost"}
            or u.username or u.password or u.fragment
            or not re.fullmatch(r"/(?:recetas|informes|certificados(?:/reposo)?)/[A-Za-z0-9_-]{1,100}/vista", u.path)):
        raise RuntimeError("La vista del documento no es una ruta clínica local válida.")
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            return None
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    try:
        with opener.open(urllib.request.Request(url, headers={"Cache-Control": "no-store", "Accept": "text/html"}), timeout=10) as response:
            if response.status != 200 or response.headers.get_content_type() != "text/html":
                raise ValueError("invalid response")
            raw = response.read(16*1024*1024+1)
            if len(raw) > 16*1024*1024:
                raise ValueError("preview too large")
            html = raw.decode("utf-8", errors="replace")
            if not re.search(r"<(?:main|div|article|section)\b[^>]*\bclass\s*=\s*['\"][^'\"]*\bsheet\b", html, re.I):
                raise ValueError("document sheet missing")
            return hashlib.sha256(raw).hexdigest()
    except Exception:
        raise RuntimeError("No se pudo cargar la vista clínica original. El documento no fue firmado.") from None


def _valid_rendered_pdf(path: Path) -> bool:
    try:
        if not path.is_file() or path.stat().st_size <= 500:
            return False
        with path.open("rb") as f:
            if f.read(5) != b"%PDF-":
                return False
            f.seek(max(0, path.stat().st_size-4096))
            if b"%%EOF" not in f.read():
                return False
        return _pdf_page_count(path) > 0
    except Exception:
        return False


_RENDER_LOCK = threading.Lock()
_DOCUMENT_SIGN_LOCK = threading.RLock()


def _render_pdf_from_url(url: str, output: Path) -> None:
    # A separate non-existing output and profile on every attempt avoids
    # Windows Chromium profile locks and pre-existing output collisions.
    _validate_local_preview(url)
    output.parent.mkdir(parents=True, exist_ok=True)
    browsers = list(_pdf_browser_candidates())
    if not browsers:
        raise RuntimeError("No se encontró Edge ni Chrome para generar el PDF. El documento sigue guardado.")
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    attempts = []
    with _RENDER_LOCK:
        for name, browser in browsers[:3]:
            for headless in ("--headless=new", "--headless"):
                with tempfile.TemporaryDirectory(prefix="historia_pdf_", ignore_cleanup_errors=True) as directory:
                    work = Path(directory)
                    profile = work / "profile"
                    candidate = work / "document.pdf"
                    cmd = [
                        str(browser), headless, "--disable-gpu", "--no-first-run",
                        "--no-default-browser-check", "--disable-extensions",
                        "--disable-background-networking", "--disable-sync",
                        "--no-pdf-header-footer", "--print-to-pdf-no-header",
                        "--virtual-time-budget=3000",
                        f"--user-data-dir={profile}", f"--print-to-pdf={candidate}", url,
                    ]
                    try:
                        proc = subprocess.run(cmd, stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            timeout=35, check=False, creationflags=flags)
                        reason = "sin PDF válido" if proc.returncode == 0 else "salida " + str(proc.returncode)
                    except subprocess.TimeoutExpired:
                        reason = "tiempo agotado"
                    except OSError:
                        attempts.append(name + ": no pudo iniciarse")
                        continue
                    deadline = time.monotonic() + 4
                    while True:
                        if _valid_rendered_pdf(candidate):
                            _validate_local_preview(url)
                            shutil.copyfile(candidate, output)
                            return
                        if time.monotonic() >= deadline:
                            break
                        time.sleep(.2)
                    attempts.append(name + ": " + reason)
    raise RuntimeError("No se pudo generar el PDF para la firma electrónica. El documento permanece guardado sin una nueva firma. "
                       + " | ".join(attempts) + ". Cierra y vuelve a abrir Historia Clínica; comprueba Edge o Chrome si persiste.")


def _pdf_page_count(path: Path) -> int:
    """Contar hojas físicas ANTES de sellar, con pyHanko ya instalado.

    Leer el /Count del árbol PDF evita dependencias nuevas en la PC antigua.
    """
    from pyhanko.pdf_utils.reader import PdfFileReader

    with path.open("rb") as pdf:
        reader = PdfFileReader(pdf)
        pages = reader.root["/Pages"]
        if hasattr(pages, "get_object"):
            pages = pages.get_object()
        count = int(pages["/Count"])
    if count < 1:
        raise ValueError("Edge generó un PDF sin páginas válidas.")
    return count


def _render_report_pdf_with_reflow(preview_url: str, output: Path) -> int:
    """Reintentar un informe paginado con márgenes compactos sin reducir letra.

    Nunca elimina hojas ni recorta texto. Para informes genuinamente extensos,
    conserva todas las páginas y el sello va en la última como antes.
    """
    _render_pdf_from_url(preview_url, output)
    pages = _pdf_page_count(output)
    if pages == 1:
        return pages
    compact = output.with_name(output.stem + "_compact" + output.suffix)
    try:
        separator = "&" if "?" in preview_url else "?"
        try:
            _render_pdf_from_url(preview_url + separator + "compact=1", compact)
            compact_pages = _pdf_page_count(compact)
        except (RuntimeError, OSError, ValueError):
            # Keep the complete, previously validated original PDF.
            return pages
        if compact_pages <= pages:
            os.replace(compact, output)
            return compact_pages
        return pages
    finally:
        compact.unlink(missing_ok=True)


def _verification_code(source_pdf: Path, kind: str, doc_id: str, certificate_serial: str) -> str:
    digest = hashlib.sha256()
    digest.update(source_pdf.read_bytes())
    digest.update(str(kind or "").encode("utf-8"))
    digest.update(str(doc_id or "").encode("utf-8"))
    digest.update(str(certificate_serial or "").encode("utf-8"))
    raw = digest.hexdigest().upper()[:16]
    return "-".join(raw[i:i + 4] for i in range(0, len(raw), 4))


def _signature_stamp_box(kind: str) -> tuple[int, int, int, int]:
    # A4 portrait ~= 595 x 842 pt.
    # Recetas: sello dentro de la mitad izquierda, separado de las
    # direcciones, QR antiguo y franja del pie (origen PDF A4).
    # x 30..273 pt cabe entre los márgenes seguros de la copia izquierda.
    k = str(kind or "").strip().lower()
    if k == "receta":
        return (30, 81, 273, 151)
    if k == "informe":
        # Informe A4: bloque más legible en el primer folio, a la derecha de
        # los datos del médico y sin invadir el pie de página.
        return (335, 110, 570, 182)
    # Certificados: usa el espacio inferior derecho, fuera del bloque de firma física.
    return (425, 68, 575, 138)


def _compact_cert_date(value: object) -> str:
    raw = str(value or "").strip()
    if not raw:
        return ""
    digits = "".join(ch for ch in raw[:10] if ch.isdigit())
    return digits[:8]


def _signature_qr_payload(
    kind: str,
    code: str,
    signed_at: datetime,
    certificate_meta: dict,
) -> str:
    # URL pública deliberadamente libre de datos clínicos o del paciente.
    kind_code = {
        "receta": "R",
        "certificado": "C",
        "reposo": "A",
        "informe": "D",
    }.get(str(kind or "").strip().lower(), "D")
    params = {
        "v": "1",
        "c": str(code or ""),
        "t": kind_code,
        "f": signed_at.strftime("%Y%m%dT%H%M%S"),
        "i": _compact_cert_date(certificate_meta.get("not_before")),
        "e": _compact_cert_date(certificate_meta.get("not_after")),
    }
    return _VERIFICATION_PAGE_URL + "?" + urlencode(params)


def _sign_pdf(
    root: Path,
    source_pdf: Path,
    signed_pdf: Path,
    doctor_name: str,
    kind: str,
    doc_id: str,
) -> dict:
    passphrase = _session_passphrase()
    if passphrase is None:
        raise PermissionError("La firma electrónica está bloqueada. Ingrese la contraseña en Configuración.")
    signer = _load_signer(root, passphrase)
    meta = _certificate_metadata(signer)
    try:
        from pyhanko import stamp
        from pyhanko.pdf_utils import text
        from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
        from pyhanko.sign import fields, signers
        from pyhanko.sign.fields import SigSeedSubFilter
    except Exception as exc:
        raise RuntimeError("No se pudo cargar el componente PAdES de firma electrónica.") from exc

    signed_at = datetime.now()
    verification_code = _verification_code(
        source_pdf,
        kind,
        doc_id,
        str(meta.get("serial") or ""),
    )
    qr_payload = _signature_qr_payload(
        kind,
        verification_code,
        signed_at,
        meta,
    )
    display_name = _certificate_legal_name(
        signer,
        str(doctor_name or "Armando Revelo"),
    )

    signature_meta = signers.PdfSignatureMetadata(
        field_name="FirmaElectronicaDoctor",
        md_algorithm="sha256",
        subfilter=SigSeedSubFilter.PADES,
        reason="Documento clínico emitido por el consultorio",
        location="Quevedo, Ecuador",
        name=display_name,
    )
    stamp_style = stamp.QRStampStyle(
        border_width=_STAMP_BORDER_WIDTH,
        stamp_text=(
            "FIRMADO ELECTRONICAMENTE\n"
            "%(signer)s\n"
            "Codigo: %(code)s\n"
            "%(ts)s"
        ),
        timestamp_format="%d/%m/%Y %H:%M",
        text_box_style=text.TextBoxStyle(font_size=(7 if kind in {"informe", "receta"} else 6)),
        qr_inner_size=(50 if kind == "receta" else (46 if kind == "informe" else 38)),
    )
    field_spec = fields.SigFieldSpec(
        "FirmaElectronicaDoctor",
        on_page=-1,
        box=_signature_stamp_box(kind),
    )
    signed_pdf.parent.mkdir(parents=True, exist_ok=True)
    with source_pdf.open("rb") as inf, signed_pdf.open("wb") as outf:
        writer = IncrementalPdfFileWriter(inf)
        signers.PdfSigner(
            signature_meta=signature_meta,
            signer=signer,
            stamp_style=stamp_style,
            new_field_spec=field_spec,
        ).sign_pdf(
            writer,
            output=outf,
            appearance_text_params={
                "url": qr_payload,
                "code": verification_code,
                "signer": display_name,
            },
        )
    if not signed_pdf.is_file() or signed_pdf.stat().st_size <= source_pdf.stat().st_size:
        raise RuntimeError("No se pudo completar la firma criptográfica del PDF.")
    meta["verification_code"] = verification_code
    return meta


def _safe_doc_id(value: str) -> str:
    raw = str(value or "").strip()
    if not raw or len(raw) > 100 or any(ch not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_" for ch in raw):
        raise ValueError("Identificador de documento inválido.")
    return raw


def _ensure_audit_schema(db_path: Path) -> None:
    conn = sqlite3.connect(db_path, timeout=15)
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS electronic_signatures(
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              document_type TEXT NOT NULL,
              document_id TEXT NOT NULL,
              signed_at TEXT NOT NULL,
              certificate_subject TEXT,
              certificate_serial TEXT,
              pdf_sha256 TEXT NOT NULL,
              relative_path TEXT NOT NULL
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_electronic_signatures_doc ON electronic_signatures(document_type,document_id,signed_at DESC)"
        )
        conn.commit()
    finally:
        conn.close()


def _document_exists(db_path: Path, kind: str, doc_id: str) -> bool:
    conn = sqlite3.connect(db_path, timeout=15)
    try:
        if kind == "receta":
            row = conn.execute(
                "SELECT 1 FROM prescriptions WHERE id=? AND COALESCE(deleted_at,'')='' LIMIT 1",
                (doc_id,),
            ).fetchone()
        elif kind == "informe":
            row = conn.execute(
                """SELECT 1 FROM certificates
                   WHERE id=? AND COALESCE(deleted_at,'')=''
                     AND certificate_type IN ('report_cystoscopy','report_ultrasound')
                   LIMIT 1""",
                (doc_id,),
            ).fetchone()
        elif kind == "reposo":
            row = conn.execute(
                """SELECT 1 FROM certificates
                   WHERE id=? AND COALESCE(deleted_at,'')=''
                     AND COALESCE(certificate_type,'medical')='rest_isolation'
                   LIMIT 1""",
                (doc_id,),
            ).fetchone()
        else:
            row = conn.execute(
                """SELECT 1 FROM certificates
                   WHERE id=? AND COALESCE(deleted_at,'')=''
                     AND COALESCE(certificate_type,'medical') NOT IN ('rest_isolation','report_cystoscopy','report_ultrasound')
                   LIMIT 1""",
                (doc_id,),
            ).fetchone()
        return bool(row)
    finally:
        conn.close()


def _audit_signature(db_path: Path, root: Path, kind: str, doc_id: str, pdf_path: Path, meta: dict) -> None:
    digest = hashlib.sha256(pdf_path.read_bytes()).hexdigest()
    try:
        relative = str(pdf_path.relative_to(root))
    except Exception:
        relative = str(pdf_path)
    conn = sqlite3.connect(db_path, timeout=15)
    try:
        conn.execute(
            """INSERT INTO electronic_signatures(
                 document_type,document_id,signed_at,certificate_subject,certificate_serial,pdf_sha256,relative_path
               ) VALUES(?,?,?,?,?,?,?)""",
            (
                kind,
                doc_id,
                _now_iso(),
                str(meta.get("subject") or ""),
                str(meta.get("serial") or ""),
                digest,
                relative,
            ),
        )
        conn.commit()
    finally:
        conn.close()


def _page_html(base, status: dict) -> str:
    configured = bool(status.get("configured"))
    unlocked = bool(status.get("unlocked"))
    state_title = "Lista para firmar" if unlocked else ("Certificado configurado · bloqueado" if configured else "Sin configurar")
    state_detail = (
        "La firma está activa en esta sesión. Windows puede recordar la contraseña cifrada con autorización."
        if unlocked
        else "La clave nunca se guarda en texto legible, Neon ni archivos .env."
    )
    cert_detail = (
        "Archivo: " + str(status.get("certificate_name") or "")
        if configured
        else "Seleccione el archivo .p12 o .pfx del doctor."
    )
    body = f"""
<section class='page-head'>
  <span class='eyebrow'>SEGURIDAD LOCAL</span>
  <h1>Firma electrónica</h1>
  <p class='muted'>Firma PAdES para recetas, certificados e informes. El certificado permanece en esta PC.</p>
</section>
<section class='panel' style='max-width:900px;margin:0 auto;padding:18px'>
  <div style='display:grid;grid-template-columns:1fr 1fr;gap:14px'>
    <div style='border:1px solid #d8e1ea;border-radius:14px;padding:16px'>
      <strong style='display:block;font-size:16px'>{state_title}</strong>
      <span style='display:block;color:#64748b;margin-top:5px'>{state_detail}</span>
      <div id='firma-cert' style='margin-top:12px;font-size:13px;color:#334155'>{cert_detail}</div>
      <button id='firma-select' class='secondary' style='margin-top:12px'>Seleccionar certificado</button>
    </div>
    <div style='border:1px solid #d8e1ea;border-radius:14px;padding:16px'>
      <label style='display:block;font-weight:800'>Contraseña del certificado
        <input id='firma-password' type='password' autocomplete='off' style='width:100%;margin-top:7px'>
      </label>
      <label style='display:flex;gap:8px;align-items:flex-start;margin-top:12px;font-size:14px'>
        <input id='firma-remember' type='checkbox' style='width:19px;height:19px;flex:none;margin:1px 0'>
        <span>Recordar firma para los próximos inicios de Historia Clínica en esta PC</span>
      </label>
      <small style='display:block;color:#64748b;margin-top:8px;line-height:1.5'>Con su autorización, Windows cifra la contraseña exclusivamente para el usuario actual. No se envía a Neón. Quien tenga acceso a la sesión de Windows puede utilizar la firma: bloquee el equipo cuando se ausente.</small>
      <div style='display:flex;gap:8px;flex-wrap:wrap;margin-top:12px'>
        <button id='firma-unlock' class='primary'>Activar firma</button>
        <button id='firma-lock' class='secondary'>Bloquear hasta volver a iniciar</button>
        <button id='firma-forget' class='secondary' style='color:#a02929'>Olvidar clave guardada</button>
      </div>
      <small style='display:block;color:#64748b;margin-top:10px'>La sesión dura hasta 8 horas. Si autoriza Recordar, se restaura al reiniciar o al expirar. Firmar un documento siempre requiere pulsar su botón.</small>
    </div>
  </div>
  <div id='firma-result' style='margin-top:14px;border-radius:12px;padding:12px;background:#f8fafc;color:#334155'>Cargando estado…</div>
</section>
"""
    body += """
<script>
async function firmaStatus(){
  const r=await fetch('/api/firma/status?t='+Date.now(),{cache:'no-store'}); const s=await r.json();
  const box=document.getElementById('firma-result');
  const mins=Math.max(0,Math.ceil(Number(s.expires_in_seconds||0)/60));
  box.textContent=(s.unlocked?'Firma activa · '+mins+' min restantes':(s.configured?'Certificado configurado, firma bloqueada':'Firma sin configurar'))+
    (s.remembered?' · Recordar protegido en Windows':' · Sin clave recordada');
  document.getElementById('firma-remember').disabled=!s.remember_supported;
  document.getElementById('firma-remember').checked=!!s.remembered;
  document.getElementById('firma-forget').disabled=!s.remembered;
}
document.getElementById('firma-select').onclick=async()=>{
  const r=await fetch('/api/firma/seleccionar-certificado',{method:'POST'}); const j=await r.json();
  if(!r.ok||!j.ok)alert(j.error||'No se pudo seleccionar el certificado'); else firmaStatus();
};
document.getElementById('firma-unlock').onclick=async()=>{
  const password=document.getElementById('firma-password').value;
  const remember=document.getElementById('firma-remember').checked;
  const r=await fetch('/api/firma/desbloquear',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({password,remember})}); const j=await r.json();
  document.getElementById('firma-password').value='';
  if(!r.ok||!j.ok)alert(j.error||'No se pudo activar la firma'); else firmaStatus();
};
document.getElementById('firma-lock').onclick=async()=>{await fetch('/api/firma/bloquear',{method:'POST'}); firmaStatus();};
document.getElementById('firma-forget').onclick=async()=>{
 if(!confirm('¿Olvidar la clave protegida de Windows y bloquear la firma? Deberá escribir la contraseña la próxima vez.'))return;
 await fetch('/api/firma/olvidar',{method:'POST'}); firmaStatus();
};
firmaStatus();
</script>
"""
    return base("Firma electrónica", body, "configuracion")

def install(app, context: dict) -> None:
    root = Path(context["ROOT"])
    db_path = Path(context["DB_PATH"])
    base = context["base"]
    doctor_name = str(context.get("DOCTOR_NAME") or "Dr. Armando Revelo")
    _paths(root)["firma_dir"].mkdir(parents=True, exist_ok=True)
    _paths(root)["signed_dir"].mkdir(parents=True, exist_ok=True)
    _ensure_audit_schema(db_path)
    # Intentar restaurar la clave protegida al abrir el programa sin pedirla.
    _try_restore_remembered(root)

    @app.get("/firma-electronica", response_class=HTMLResponse)
    def firma_page(request: Request):
        _require_local(request)
        return HTMLResponse(_page_html(base, _status(root)))

    @app.get("/api/firma/status")
    def firma_status(request: Request):
        _require_local(request)
        return JSONResponse({"ok": True, **_status(root)})

    @app.post("/api/firma/seleccionar-certificado")
    def firma_select(request: Request):
        _require_local(request)
        try:
            selected = _select_certificate_windows()
            if not selected:
                return JSONResponse({"ok": False, "error": "Selección cancelada."}, status_code=400)
            target = _install_certificate(root, Path(selected))
            return JSONResponse({"ok": True, "certificate_name": target.name})
        except Exception as exc:
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)

    @app.post("/api/firma/desbloquear")
    async def firma_unlock(request: Request):
        _require_local(request)
        try:
            payload = await request.json()
            password = str(payload.get("password") or "")
            remember = payload.get("remember") is True
            if remember and not _can_remember():
                return JSONResponse({"ok": False, "error": "Recordar la clave solo está disponible en Windows."}, status_code=400)
            meta = _unlock(root, password, _DEFAULT_SESSION_SECONDS)
            if remember:
                try:
                    _save_remembered_secret(root, password.encode("utf-8"))
                except Exception:
                    return JSONResponse({"ok": False, "error": "Firma desbloqueada, pero Windows no pudo guardar la credencial protegida. Revise los permisos de la PC."}, status_code=409)
            elif _remember_file(root).exists():
                _forget_remembered_secret(root)
            return JSONResponse({"ok": True, **meta, **_status(root)})
        except Exception as exc:
            _session_clear()
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)

    @app.post("/api/firma/bloquear")
    def firma_lock(request: Request):
        _require_local(request)
        _block_remembered_session()
        return JSONResponse({"ok": True})

    @app.post("/api/firma/olvidar")
    def firma_forget(request: Request):
        _require_local(request)
        _forget_remembered_secret(root)
        _session_clear()
        return JSONResponse({"ok": True, **_status(root)})

    @app.get("/api/firma/original/{kind}/{doc_id}")
    def signed_original_readonly(request: Request, kind: str, doc_id: str):
        """Sólo lectura: no recrea, no firma, no pide clave, no altera pacientes.

        Enlaces de la ficha individual usan este visor para recetas,
        certificados (incluido reposo) e informes con firma registrada.
        """
        _require_local(request)
        kind = str(kind or "").strip().lower()
        if kind not in {"receta", "certificado", "reposo", "informe"}:
            raise HTTPException(status_code=404, detail="Tipo de documento desconocido.")
        try:
            doc_id = _safe_doc_id(doc_id)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if not _document_exists(db_path, kind, doc_id):
            raise HTTPException(status_code=404, detail="Documento no disponible en esta ficha.")
        with sqlite3.connect(db_path, timeout=15) as conn:
            conn.row_factory = sqlite3.Row
            signed = conn.execute(
                """SELECT relative_path,pdf_sha256 FROM electronic_signatures
                   WHERE document_type=? AND document_id=?
                   ORDER BY id DESC LIMIT 1""",
                (kind, doc_id),
            ).fetchone()
        if not signed:
            raise HTTPException(status_code=404, detail="Este documento no tiene PDF firmado.")
        archive_dir = _paths(root)["signed_dir"].resolve()
        pdf_path = (root / str(signed["relative_path"] or "")).resolve()
        if not pdf_path.is_relative_to(archive_dir) or not pdf_path.is_file():
            raise HTTPException(status_code=404, detail="El PDF firmado original no está disponible en esta computadora.")
        digest = hashlib.sha256(pdf_path.read_bytes()).hexdigest()
        if not secrets.compare_digest(digest, str(signed["pdf_sha256"] or "")):
            raise HTTPException(status_code=409, detail="La huella del PDF firmado no coincide. No se modificó el documento.")
        filename = {
            "receta": "Receta_firmada.pdf",
            "certificado": "Certificado_firmado.pdf",
            "reposo": "Reposo_firmado.pdf",
            "informe": "Informe_firmado.pdf",
        }[kind]
        return FileResponse(
            pdf_path, media_type="application/pdf", filename=filename,
            content_disposition_type="inline",
            headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
        )

    def signing_error(request, message, status):
        if request.headers.get("sec-fetch-mode") == "navigate" or "text/html" in request.headers.get("accept", ""):
            from html import escape
            return HTMLResponse(
                "<!doctype html><html lang='es'><meta charset='utf-8'><title>No se pudo firmar</title>"
                "<body style='font:16px Arial;background:#f3f7fa;color:#234257;padding:36px'>"
                "<main style='max-width:680px;margin:auto;background:white;border:1px solid #cbdce6;border-radius:14px;padding:24px'>"
                "<h2>No se pudo generar el documento firmado</h2><p>" + escape(message) + "</p>"
                "<p>El documento original sigue guardado. No se ha reemplazado ninguna firma previa.</p></main></body></html>",
                status_code=status,headers={"Cache-Control":"no-store"})
        return JSONResponse({"ok":False,"error":message},status_code=status,headers={"Cache-Control":"no-store"})

    @app.get("/api/firma/documento/{kind}/{doc_id}")
    def firma_document(request: Request, kind: str, doc_id: str):
        _require_local(request)
        kind = str(kind or "").strip().lower()
        if kind not in {"receta", "certificado", "reposo", "informe"}:
            raise HTTPException(status_code=404, detail="Tipo de documento no soportado.")
        try:
            doc_id = _safe_doc_id(doc_id)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if not _document_exists(db_path, kind, doc_id):
            raise HTTPException(status_code=404, detail="Documento no encontrado.")
        with _DOCUMENT_SIGN_LOCK, _FREE_DOCUMENT_LOCK:
            with sqlite3.connect(db_path, timeout=15) as conn:
                is_free = kind == "certificado" and bool(conn.execute(
                    "SELECT 1 FROM certificates WHERE id=? AND certificate_type='document_free'", (doc_id,)
                ).fetchone())
            if is_free or kind == "informe":
                with sqlite3.connect(db_path, timeout=15) as conn:
                    original = conn.execute("SELECT 1 FROM electronic_signatures WHERE document_type=? AND document_id=? LIMIT 1",(kind,doc_id)).fetchone()
                if original:
                    return signed_original_readonly(request, kind, doc_id)
                if not _document_exists(db_path, kind, doc_id):
                    raise HTTPException(status_code=404, detail="Documento no disponible.")
            if kind == "receta":
                # Reservar zona del sello sólo en el PDF PAdES: la impresión
                # ordinaria y los PDF ya firmados no cambian.
                preview_path = f"/recetas/{quote(doc_id)}/vista?signature_space=1"
            elif kind == "reposo":
                preview_path = f"/certificados/reposo/{quote(doc_id)}/vista"
            elif kind == "informe":
                preview_path = f"/informes/{quote(doc_id)}/vista"
            else:
                preview_path = f"/certificados/{quote(doc_id)}/vista"
            base_url = str(request.base_url).rstrip("/")
            preview_url = base_url + preview_path
            try:
                content_hash = _validate_local_preview(preview_url)
                with sqlite3.connect(db_path, timeout=15) as conn:
                    latest = conn.execute(
                        "SELECT relative_path FROM electronic_signatures WHERE document_type=? AND document_id=? ORDER BY id DESC LIMIT 1",
                        (kind, doc_id)).fetchone()
                if latest:
                    old_pdf = (root / str(latest[0])).resolve()
                    if old_pdf.is_relative_to(_paths(root)["signed_dir"].resolve()):
                        fingerprint = old_pdf.with_suffix(".content.sha256")
                        if fingerprint.is_file() and secrets.compare_digest(fingerprint.read_text(encoding="ascii").strip(),content_hash):
                            return signed_original_readonly(request, kind, doc_id)
            except HTTPException:
                raise
            except Exception as exc:
                return signing_error(request,str(exc),500)
            if not _try_restore_remembered(root):
                return signing_error(request,"Firma electrónica bloqueada. Abra Configuración > Firma electrónica e ingrese la contraseña.",423)
            now = datetime.now()
            dest_dir = _paths(root)["signed_dir"] / now.strftime("%Y") / now.strftime("%m")
            final_pdf = dest_dir / f"{kind}_{doc_id}_{now.strftime('%Y%m%d_%H%M%S_%f')}_firmado.pdf"
            temp_fd, temp_name = tempfile.mkstemp(prefix="historia_unsigned_", suffix=".pdf")
            os.close(temp_fd)
            temp_pdf = Path(temp_name)
            try:
                if kind == "informe":
                    # Corrige el caso donde solo el pie se escapaba a otra hoja:
                    # Edge puede paginar diferente de la vista HTML de Windows.
                    _render_report_pdf_with_reflow(preview_url, temp_pdf)
                else:
                    _render_pdf_from_url(preview_url, temp_pdf)
                if not _document_exists(db_path,kind,doc_id) or _validate_local_preview(preview_url)!=content_hash:
                    raise RuntimeError("El documento cambió durante la preparación. Revíselo y vuelva a firmar.")
                meta = _sign_pdf(root, temp_pdf, final_pdf, doctor_name, kind, doc_id)
                if _validate_local_preview(preview_url)!=content_hash:
                    raise RuntimeError("El documento cambió durante la firma. No se archivó esta copia.")
                final_pdf.with_suffix(".content.sha256").write_text(content_hash,encoding="ascii")
                _audit_signature(db_path, root, kind, doc_id, final_pdf, meta)
            except PermissionError as exc:
                final_pdf.unlink(missing_ok=True)
                final_pdf.with_suffix(".content.sha256").unlink(missing_ok=True)
                return signing_error(request,str(exc),423)
            except Exception as exc:
                final_pdf.unlink(missing_ok=True)
                final_pdf.with_suffix(".content.sha256").unlink(missing_ok=True)
                return signing_error(request,str(exc),500)
            finally:
                try:
                    temp_pdf.unlink(missing_ok=True)
                except Exception:
                    pass

            filename = (
                "Receta_firmada.pdf"
                if kind == "receta"
                else ("Informe_firmado.pdf" if kind == "informe" else ("Certificado_reposo_firmado.pdf" if kind == "reposo" else "Certificado_firmado.pdf"))
            )
            return FileResponse(
                final_pdf,
                media_type="application/pdf",
                filename=filename,
                headers={"Cache-Control": "no-store"},
                content_disposition_type="inline",
            )
