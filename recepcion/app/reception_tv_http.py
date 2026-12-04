from __future__ import annotations

import hashlib
import json
import re
import secrets
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler

from reception_tv_common import (
    CONTROL_PATH,
    DISPLAY_PATH,
    LOGO_FULL,
    LOGO_ICON,
    VIDEOS_DIR,
    _DING,
    _SILENCE,
    _allowed_lan,
    _clean_name,
    _is_loopback,
    _is_video_name,
)
from reception_tv_voice_selector import inject_control, inject_display
from reception_tv_speech import turn_voice_wav, surnames_for_queue, VOICE_TEST_SAMPLES, test_turn_voice_wav, amplify_call_wav



def _tv_capability_report(data: dict, remote_ip: str) -> dict | None:
    """Bounded, allow-listed diagnostic only. No patient or turn data."""
    source = data.get("capabilities")
    if not isinstance(source, dict):
        return None
    caps = {}
    for key in ("android", "webview", "fully_version"):
        value = source.get(key)
        caps[key] = value[:80] if isinstance(value, str) else ""
    for key in ("native_bridge", "native_tts", "native_volume", "native_brightness", "browser_tts"):
        caps[key] = source.get(key) is True
    for key in ("h264", "vp9", "av1"):
        value = source.get(key)
        caps[key] = value if value in ("maybe", "probably") else ""
    for key in ("width", "height", "viewport_width", "viewport_height", "pixel_ratio"):
        value = source.get(key)
        limit = 10 if key == "pixel_ratio" else 16384
        caps[key] = value if type(value) in (int, float) and 0 < value <= limit else 0
    voices = data.get("voices")
    voices = [v for v in voices[:64] if isinstance(v, dict)] if isinstance(voices, list) else []
    return {"capabilities": caps, "remote_ip": remote_ip,
            "voice_count": len(voices),
            "spanish_voice_count": sum(isinstance(v.get("lang"), str) and v["lang"].lower().startswith("es") for v in voices)}



NATIVE_LAB_PAGE = r"""<!doctype html><html lang="es"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Prueba nativa Google TV</title><style>body{background:#f4f8fb;color:#163b53;font:24px Arial;text-align:center;padding:8vh 5vw}h1{font-size:42px}p{line-height:1.5}</style><h1>Google TV · Pruebas nativas</h1><p>Modo de prueba, sin llamados reales ni publicidad.</p><p id="status">Conectando…</p><p>Al finalizar, desactiva la interfaz PLUS y regresa a /TV.</p><script>
(()=> {
 const token="__SESSION__", status=document.getElementById('status');
 let voices=[], message='Interfaz no disponible', busy=false, originalVolume=null;
 const api=()=>window.fully;
 function has(name){try{return !!api()&&typeof api()[name]==='function'}catch(_){return false}}
 function show(text){message=text;status.textContent=text}
 function clean(v){return typeof v==='string'&&/^[A-Za-z0-9_.-]{2,100}$/.test(v)?v:''}
 window.nativeInfo=function(raw){
   try{
     const info=typeof raw==='string'?JSON.parse(raw):raw, out=new Set();
     function walk(node,depth,inVoices){
       if(depth>6||out.size>=64||!node)return;
       if(typeof node==='string'){if(inVoices&&clean(node))out.add(node);return}
       if(Array.isArray(node)){node.slice(0,128).forEach(x=>walk(x,depth+1,inVoices));return}
       if(typeof node==='object'){
         if(inVoices&&clean(node.name))out.add(node.name);
         Object.keys(node).slice(0,128).forEach(k=>{if(/voices/i.test(k))walk(node[k],depth+1,true);else if(typeof node[k]==='object')walk(node[k],depth+1,inVoices)});
       }
     }
     walk(info,0,false);voices=[...out];show('Motor inicializado · '+voices.length+' voces enumeradas');
   }catch(_){show('Motor responde; formato de inventario no reconocido')}
 };
 window.nativeSpeechDone=()=>show('Motor notificó fin de la prueba; confirma que se escuchó');
 window.nativeSpeechError=()=>show('Motor informó un error de síntesis');
 try{
   if(has('getAudioVolume'))originalVolume=api().getAudioVolume(3);
   if(has('bind')){
     api().bind('ttsInitSuccess','window.nativeInfo("$info");');
     api().bind('ttsUtteranceDone','window.nativeSpeechDone();');
     api().bind('ttsUtteranceError','window.nativeSpeechError();');
   }
   if(has('initTts')){show('Inicializando motor de voz…');api().initTts()}
   else if(has('textToSpeech'))show('Interfaz de voz detectada; lista no disponible');
 }catch(_){show('No se pudo inicializar la interfaz nativa')}
 function execute(cmd){
   try{
     if(cmd.action==='speak'&&has('textToSpeech')){
       show('Prueba de voz solicitada; escucha la TV');
       api().textToSpeech('Esta es una prueba de voz del consultorio. Bienvenidos.',cmd.value);
     }else if(cmd.action==='volume'&&has('setAudioVolume')&&originalVolume!==null){
       api().setAudioVolume(cmd.value,3);show('Volumen solicitado: '+cmd.value+' %; verifica en la TV');
     }else if(cmd.action==='brightness'&&has('setScreenBrightness')){
       api().setScreenBrightness(Math.round(cmd.value*255/100));show('Brillo solicitado: '+cmd.value+' %; verifica en la TV');
     }else if(cmd.action==='restore'){
       if(has('setAudioVolume')&&originalVolume!==null)api().setAudioVolume(originalVolume,3);
       if(has('setScreenBrightness'))api().setScreenBrightness(-1);
       show('Restauración solicitada: volumen inicial y brillo predeterminado');
     }else show('La función no está disponible o no se pudo leer el volumen inicial');
   }catch(_){show('La interfaz rechazó la operación; revisa permisos')}
 }
 async function poll(){
   if(busy)return;busy=true;
   try{
     const r=await fetch('/api/tv/native/poll',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({token,voices,message,bridge:has('textToSpeech')})});
     if(!r.ok){show('Sesión terminada. Desactiva PLUS y vuelve a /TV.');clearInterval(timer);return}
     const d=await r.json();if(d.command)execute(d.command);
   }catch(_){status.textContent='Sin conexión local; reconectando…'}finally{busy=false}
 }
 const timer=setInterval(poll,1500);poll();
})();
</script></html>"""


def build_handler(service):
    class Handler(BaseHTTPRequestHandler):
        server_version = "DrReveloTV/1.2"

        def log_message(self, _format, *_args):
            return

        def _remote_ip(self) -> str:
            return str(self.client_address[0] if self.client_address else "")

        def _require_lan(self) -> bool:
            if _allowed_lan(self._remote_ip()):
                return True
            self._send_text(403, "Acceso disponible solo desde la red local")
            return False

        def _require_control(self) -> bool:
            if _is_loopback(self._remote_ip()):
                return True
            self._send_text(403, "El panel de control solo está disponible en la PC de Recepción")
            return False

        def _send(self, status: int, data: bytes, ctype: str, cache: str = "no-store") -> None:
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", cache)
            if urllib.parse.urlsplit(self.path).path == "/TV-NATIVA":
                self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; frame-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            try:
                self.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def _send_json(self, status: int, payload: dict) -> None:
            data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            self._send(status, data, "application/json; charset=utf-8")

        def _send_text(self, status: int, text: str) -> None:
            self._send(status, str(text).encode("utf-8"), "text/plain; charset=utf-8")

        def _json_body(self) -> dict:
            length = max(0, min(2_000_000, int(self.headers.get("Content-Length") or 0)))
            raw = self.rfile.read(length) if length else b"{}"
            try:
                value = json.loads(raw.decode("utf-8"))
                return value if isinstance(value, dict) else {}
            except Exception:
                return {}

        def do_GET(self):
            if not self._require_lan():
                return
            parts = urllib.parse.urlsplit(self.path)
            path = parts.path
            query = urllib.parse.parse_qs(parts.query)
            if path in {"/", "/control"}:
                if not self._require_control():
                    return
                if not CONTROL_PATH.is_file():
                    return self._send_text(503, "Panel TV no instalado")
                return self._send(200, inject_control(CONTROL_PATH.read_bytes()), "text/html; charset=utf-8")
            if path in {"/TV-APK", "/TV-APK/download", "/TV-APK/manifest", "/api/tv/apk/status"}:
                apk = DISPLAY_PATH.with_name("dr-revelo-tv.apk")
                # Only the exact launcher-distributed pilot is accepted.
                # Never accept a package uploaded from the LAN.
                payload = None
                try:
                    if apk.is_file() and not apk.is_symlink() and 0 < apk.stat().st_size <= 20_000_000:
                        candidate = apk.read_bytes()
                        if len(candidate) <= 20_000_000 and hashlib.sha256(candidate).hexdigest() == "35856baf424075698e2016b5f6a3c47a23b61dfcb1ed88543a2a74e2c6ebcb29":
                            payload = candidate
                except OSError:
                    pass
                apk_version_code, apk_version_name = 11, "0.3.8"
                if path == "/TV-APK/manifest":
                    return self._send_json(200, {"available": payload is not None,
                        "version_code": apk_version_code, "version_name": apk_version_name,
                        "sha256": hashlib.sha256(payload).hexdigest() if payload else "",
                        "bytes": len(payload) if payload else 0})
                if path == "/api/tv/apk/status":
                    if not self._require_control():
                        return
                    with service.lock:
                        info = getattr(service, "_tv_apk_info", {})
                        installed = info.get("version", "") if time.monotonic() - info.get("seen", -1000) < 8 else ""
                    return self._send_json(200, {"available": payload is not None, "installed_version": installed, "version_name": apk_version_name,
                        "sha256": hashlib.sha256(payload).hexdigest() if payload else "",
                        "bytes": len(payload) if payload else 0})
                if path == "/TV-APK/download":
                    if payload is None:
                        return self._send_text(404, "APK de prueba no disponible")
                    return self._send(200, payload, "application/vnd.android.package-archive")
                detail = ("<p>Paquete de prueba. Confirma manualmente la instalación.</p>"
                          "<a href='/TV-APK/download' download='dr-revelo-tv.apk'>Descargar APK</a>"
                          "<p>SHA-256: " + hashlib.sha256(payload).hexdigest() + "</p>") if payload else "<p>APK no disponible o dañado. Comprueba la actualización de Recepción.</p>"
                page = "<!doctype html><html lang='es'><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>Dr. Revelo TV</title><style>body{font:22px Arial;color:#173b59;background:#f5f9fd;padding:5vw;overflow-wrap:anywhere}a{display:inline-block;padding:16px;background:#2469bd;color:white;border-radius:9px}</style><h1>Dr. Revelo TV</h1>" + detail + "<p>Instala solo el archivo que verificó Recepción. Cierra Fully Kiosk antes de probar.</p></html>"
                return self._send(200, page.encode("utf-8"), "text/html; charset=utf-8")
            if path == "/TV-NATIVA":
                if _is_loopback(self._remote_ip()):
                    return self._send_text(403, "Abre esta página solo en el televisor")
                with service.lock:
                    if service.live.get("mode") != "idle" or service.live.get("waiting_count"):
                        return self._send_text(409, "Pruebas solo con sala sin turnos activos")
                    token = secrets.token_hex(24)
                    service._native_lab = {"token": token, "ip": self._remote_ip(),
                        "expires": time.monotonic() + 600, "seen": 0, "voices": [],
                        "message": "Esperando TV", "bridge": False, "pending": None}
                return self._send(200, NATIVE_LAB_PAGE.replace("__SESSION__", token).encode("utf-8"), "text/html; charset=utf-8")
            if path == "/api/tv/native/status":
                if not self._require_control():
                    return
                now = time.monotonic()
                with service.lock:
                    lab = getattr(service, "_native_lab", {})
                    active = bool(lab and now < lab["expires"] and now - lab["seen"] < 8)
                    result = {"active": active, "message": lab.get("message", "") if active else "",
                              "voices": list(lab.get("voices", [])) if active else [],
                              "voice_count": len(lab.get("voices", [])) if active else 0}
                return self._send_json(200, result)
            if path in {"/TV", "/TV-PRUEBAS"}:
                if not DISPLAY_PATH.is_file():
                    return self._send_text(503, "Pantalla TV no instalada")
                return self._send(200, inject_display(DISPLAY_PATH.read_bytes()), "text/html; charset=utf-8")
            if path == "/api/tv/discovery":
                return self._send_json(200, {"service": "dr-revelo-tv", "installation_id": service.config["tv_installation_id"]})
            if path == "/api/display-state":
                if query.get("tv") == ["1"]:
                    ua = self.headers.get("User-Agent", "")
                    marker = "DrReveloTV/"
                    if marker in ua:
                        version = ua.split(marker, 1)[1].split(" ", 1)[0]
                        if 0 < len(version) <= 20 and all(c.isdigit() or c == "." for c in version):
                            with service.lock:
                                service._tv_apk_info = {"version": version, "seen": time.monotonic()}
                            if not _is_loopback(self._remote_ip()):
                                service.record_tv_presentation(self.headers.get("X-TV-Presentation", ""), self.headers.get("X-TV-Installation", ""), version)
                return self._send_json(200, service.display_snapshot(touch_tv=query.get("tv") == ["1"]))
            if path == "/api/tv/presentation-status":
                if not self._require_control():
                    return
                return self._send_json(200, service.tv_presentation_status())
            if path == "/api/live-state":
                return self._send_json(200, service.live_snapshot())
            if path == "/api/test-state":
                return self._send_json(200, service.test_snapshot())
            if path == "/api/tv/capabilities":
                if not self._require_control():
                    return
                with service.lock:
                    report = getattr(service, "_tv_compatibility_report", None)
                if not report:
                    return self._send_json(200, {"capabilities": None, "fresh": False})
                age = max(0, int(time.monotonic() - report[0]))
                return self._send_json(200, {**report[1], "age_seconds": age, "fresh": age <= 35})
            if path == "/api/tv/native-voice-lab":
                if not self._require_control():
                    return
                return self._send_json(200, service.native_voice_settings())
            if path == "/api/tv/audio-diagnostic":
                if not self._require_control():
                    return
                return self._send_json(200, service.audio_diagnostic())
            if path == "/api/tv/call-audio":
                if not self._require_control():
                    return
                return self._send_json(200, service.call_audio_settings())
            if path == "/api/voice-settings":
                if not self._require_control():
                    return
                return self._send_json(200, service.voice_settings())
            if path == "/api/videos":
                return self._send_json(200, service.video_config())
            if path == "/api/status":
                return self._send_json(200, service.status())
            if path == "/ding.wav":
                # Deliberately silent: older Cached Fully WebViews may autoplay
                # this legacy audio when a page restarts. Only /api/verified-ding.wav
                # can now produce a patient-call bell.
                service.record_old_bell_request()
                return self._send(200, _SILENCE, "audio/wav", "no-store")
            if path == "/api/verified-ding.wav":
                try:
                    event = int((query.get("event") or ["0"])[0])
                except (ValueError, TypeError):
                    event = 0
                mode = str((query.get("mode") or [""])[0])[:10]
                boot = str((query.get("boot") or [""])[0])[:64]
                call_token = str((query.get("call") or [""])[0])[:180]
                allowed = service.authorize_bell(
                    mode=mode, event=event, doctor_token=call_token,
                    boot=boot, remote_ip=self._remote_ip(),
                )
                return self._send(
                    200, amplify_call_wav(_DING, service.call_audio_settings()["bell"]) if allowed else _SILENCE,
                    "audio/wav", "no-store",
                )
            if path == "/api/bell-diagnostics":
                if not self._require_control():
                    return
                return self._send_json(200, service.bell_diagnostics())
            if path == "/audio-unlock.wav":
                # Zero-volume priming is strictly separate from the patient bell.
                return self._send(200, _SILENCE, "audio/wav", "no-store")
            if path == "/api/tv/test-voice.wav":
                try:
                    turn = int((query.get("turn") or ["0"])[0])
                    event = int((query.get("event") or ["0"])[0])
                except (TypeError, ValueError):
                    return self._send_text(400, "Prueba inválida")
                with service.lock:
                    valid = (
                        service._display_mode() == "test"
                        and 1 <= turn <= 999
                        and event > 0
                        and int(service.test.get("event_id") or 0) == event
                        and int(service.test.get("turn") or 0) == turn
                        and service.test.get("mode") == "calling"
                        and service.test.get("sound") is True
                        and time.time() < service.test_bell_until
                    )
                    voice = service._voice_config()
                if not valid:
                    return self._send_text(409, "Prueba caducada")
                audio = test_turn_voice_wav(turn, voice["windows_voice_name"], voice["rate"], voice["pitch"])
                if audio is None:
                    return self._send_text(503, "Voz de prueba no disponible")
                audio = amplify_call_wav(audio, service.call_audio_settings()["voice"], normalize_voice=True, broadcast_voice=True)
                service.measure_native_reference(audio, event)
                return self._send(200, audio, "audio/wav", "no-store")
            if path == "/api/turn-voice.wav":
                try:
                    turn = int((query.get("turn") or ["0"])[0])
                except (ValueError, TypeError):
                    return self._send_text(400, "Número de turno inválido")
                if not 1 <= turn <= 999:
                    return self._send_text(400, "Número de turno fuera de rango")
                review = (query.get("review") or ["0"])[0] == "1"
                requested_event = (query.get("event") or [""])[0]
                sample_test = (query.get("sample_test") or ["0"])[0]
                sample_surnames = ""
                if sample_test != "0":
                    # Sample IDs and text never enter the public TV snapshot or
                    # URL. The server resolves an active, recent, exact test.
                    if not sample_test.isdigit() or int(sample_test) < 1:
                        return self._send_text(400, "Identificador de prueba inválido")
                    with service.lock:
                        valid = (
                            int(sample_test) == int(service.voice_test_id)
                            and int(service.voice_test_turn) == turn
                            and 0 <= time.time() - service.voice_test_started_epoch <= 25
                        )
                        if valid:
                            sample_surnames = VOICE_TEST_SAMPLES.get(service.voice_test_sample_key, "")
                    if not sample_surnames:
                        return self._send_text(409, "La prueba de apellidos ya expiró")
                # The public TV receives only turn numbers and event counters, never
                # patient names. Resolve surnames exclusively inside Reception,
                # for the exact live calling event and original Historia queue ID.
                with service.lock:
                    voice = service._voice_config()
                    live = service.live
                    may_announce = (
                        voice.get("announce_surnames") is True
                        and service._display_mode() == "live"
                        and live.get("mode") == "calling"
                        and not live.get("sound_test")
                        and str(requested_event).isdigit()
                        and int(requested_event) > 0
                        and int(requested_event) == int(live.get("event_id") or 0)
                        and int(live.get("turn") or 0) == turn
                    )
                    queue_id = ""
                    if may_announce:
                        held_id = str(getattr(service, "_doctor_held_queue_id", "") or "")
                        held_until = float(getattr(service, "_doctor_hold_until", 0) or 0)
                        held_turn = getattr(service, "_doctor_held_turn", None)
                        if held_id and held_until > time.time() and held_turn == turn:
                            queue_id = held_id
                        else:
                            queue_id = str(
                                live.get("called_queue_id") or live.get("current_queue_id") or ""
                            )
                surnames = sample_surnames or (surnames_for_queue(queue_id) if queue_id else "")
                audio = turn_voice_wav(
                    turn, review,
                    voice_name=voice["windows_voice_name"],
                    rate=voice["rate"],
                    pitch=voice["pitch"],
                    surnames=surnames,
                )
                if audio is None:
                    return self._send_text(503, "La voz del equipo de Recepción no está disponible")
                return self._send(200, amplify_call_wav(audio, service.call_audio_settings()["voice"], normalize_voice=True, broadcast_voice=True), "audio/wav", "no-store")
            if path == "/assets/logo-full.png":
                if LOGO_FULL.is_file():
                    return self._send(200, LOGO_FULL.read_bytes(), "image/png", "public, max-age=3600")
                return self._send_text(404, "Logo no encontrado")
            if path == "/assets/logo-icon.png":
                if LOGO_ICON.is_file():
                    return self._send(200, LOGO_ICON.read_bytes(), "image/png", "public, max-age=3600")
                return self._send_text(404, "Icono no encontrado")
            if path.startswith("/media/"):
                return service._serve_media(self, path[len("/media/"):])
            return self._send_text(404, "No encontrado")

        def do_POST(self):
            if not self._require_lan():
                return
            parts = urllib.parse.urlsplit(self.path)
            path = parts.path
            query = urllib.parse.parse_qs(parts.query)

            if path == "/api/tv/native/poll":
                if not self.headers.get("Content-Type", "").startswith("application/json"):
                    return self._send_json(415, {"ok": False})
                data = self._json_body()
                now = time.monotonic()
                with service.lock:
                    lab = getattr(service, "_native_lab", {})
                    token = data.get("token")
                    valid = bool(lab and now < lab["expires"] and lab["ip"] == self._remote_ip()
                                 and isinstance(token, str) and re.fullmatch(r"[0-9a-f]{48}", token)
                                 and secrets.compare_digest(token, lab["token"]))
                    if valid:
                        raw = data.get("voices")
                        lab["voices"] = [v for v in raw[:64] if isinstance(v, str) and re.fullmatch(r"[A-Za-z0-9_.-]{2,100}", v)] if isinstance(raw, list) else []
                        lab["seen"] = now
                        lab["bridge"] = data.get("bridge") is True
                        lab["message"] = str(data.get("message") or "")[:180]
                        command = lab.pop("pending", None)
                        if command and now >= command["expires"]:
                            command = None
                        if not lab["bridge"]:
                            command = None
                if not valid:
                    return self._send_json(403, {"ok": False})
                return self._send_json(200, {"command": command})

            if path == "/api/tv/audio-diagnostic":
                if _is_loopback(self._remote_ip()) or not self.headers.get("Content-Type", "").startswith("application/json"):
                    return self._send_json(403, {"ok": False})
                if not 0 < int(self.headers.get("Content-Length") or 0) <= 4096:
                    return self._send_json(400, {"ok": False})
                return self._send_json(200, service.record_audio_diagnostic(self._json_body()))
            if path == "/api/tv/private-voice":
                if _is_loopback(self._remote_ip()) or not self.headers.get("Content-Type", "").startswith("application/json"):
                    return self._send_json(403, {"ok": False})
                try:
                    if not 0 < int(self.headers.get("Content-Length") or 0) <= 4096:
                        return self._send_json(400, {"ok": False})
                    from reception_tv_private_voice import private_voice
                    result = private_voice(service, self._json_body())
                    return self._send_json(200 if result else 403, result or {"ok": False})
                except Exception:
                    return self._send_json(403, {"ok": False})
            if path in ("/api/tv/native-voice-inventory", "/api/tv/native-voice-result"):
                if _is_loopback(self._remote_ip()) or not self.headers.get("Content-Type", "").startswith("application/json"):
                    return self._send_json(403, {"ok": False})
                if not 0 < int(self.headers.get("Content-Length") or 0) <= 32768:
                    return self._send_json(400, {"ok": False})
                data = self._json_body()
                return self._send_json(200, service.native_voice_inventory(data) if path.endswith("inventory") else service.record_native_voice_result(data))
            # Informe de voces desde la TV, sin modificar estados clínicos.
            # No modifica turnos, pacientes ni estados clínicos.
            if path == "/api/tv/voices":
                try:
                    data = self._json_body()
                    # Reuse existing LAN heartbeat; never modify call or voice settings.
                    # Ignore control-PC browser diagnostics so it cannot replace the TV report.
                    if not _is_loopback(self._remote_ip()):
                        report = _tv_capability_report(data, self._remote_ip())
                        if report is not None:
                            with service.lock:
                                service._tv_compatibility_report = (time.monotonic(), report)
                    return self._send_json(200, service.report_tv_voices(data))
                except Exception as exc:
                    return self._send_json(400, {"ok": False, "error": str(exc)[:180]})

            if not self._require_control():
                return
            try:
                if path == "/api/tv/native/command":
                    if not self.headers.get("Content-Type", "").startswith("application/json"):
                        return self._send_json(415, {"ok": False, "error": "JSON requerido"})
                    data = self._json_body()
                    action, value = data.get("action"), data.get("value")
                    now = time.monotonic()
                    with service.lock:
                        lab = getattr(service, "_native_lab", {})
                        if not lab or now >= lab["expires"] or now - lab["seen"] >= 8 or not lab["bridge"]:
                            raise ValueError("Abre la sesión de prueba nativa con PLUS activo")
                        if action == "speak":
                            if not isinstance(value, str) or value not in ["es_EC", "es_US", "es_MX", "es_ES", *lab["voices"]]:
                                raise ValueError("Voz no enumerada")
                        elif action == "volume":
                            if type(value) is not int or not 10 <= value <= 80:
                                raise ValueError("Volumen permitido: 10–80")
                        elif action == "brightness":
                            if type(value) is not int or not 25 <= value <= 100:
                                raise ValueError("Brillo permitido: 25–100")
                        elif action == "restore":
                            value = 0
                        else:
                            raise ValueError("Operación no permitida")
                        if lab.get("pending") and now < lab["pending"]["expires"]:
                            raise ValueError("Hay una orden pendiente")
                        lab["pending"] = {"action": action, "value": value, "expires": now + 6}
                    return self._send_json(200, {"ok": True})
                if path == "/api/tv/presentation":
                    return self._send_json(200, service.set_tv_presentation(self._json_body().get("mode")))
                if path == "/api/display-mode":
                    data = self._json_body()
                    return self._send_json(200, service.set_display_mode(data.get("mode")))
                if path == "/api/test/set":
                    data = self._json_body()
                    if str(data.get("action") or "") == "finish":
                        return self._send_json(200, service.finish_test())
                    return self._send_json(200, service.set_test(data))
                if path == "/api/live/recall":
                    return self._send_json(200, service.recall_live())
                if path == "/api/live/test-sound":
                    return self._send_json(200, service.test_sound_live())
                if path == "/api/tv/native-voice-lab":
                    if not self.headers.get("Content-Type", "").startswith("application/json"):
                        return self._send_json(415, {"ok": False})
                    return self._send_json(200, service.set_native_voice(self._json_body()))
                if path == "/api/tv/call-audio":
                    return self._send_json(200, service.set_call_audio(self._json_body()))
                if path == "/api/voice/settings":
                    return self._send_json(200, service.set_voice_settings(self._json_body()))
                if path == "/api/voice/test":
                    return self._send_json(200, service.trigger_voice_test(self._json_body()))
                if path == "/api/videos/settings":
                    data = self._json_body()
                    with service.lock:
                        if "enabled" in data:
                            service.config["videos_enabled"] = bool(data.get("enabled"))
                        if "volume" in data:
                            service.config["video_volume"] = max(
                                0.0, min(1.0, float(data.get("volume") or 0))
                            )
                        if "source" in data:
                            source = str(data.get("source") or "").strip().lower()
                            if source not in {"local", "youtube"}:
                                raise ValueError("Fuente de publicidad inválida")
                            service.config["media_source"] = source
                        if "youtube_url" in data:
                            raw_url = str(data.get("youtube_url") or "").strip()[:500]
                            if raw_url and not service._youtube_video_id(raw_url):
                                raise ValueError(
                                    "Pegue un enlace válido de YouTube (watch, youtu.be, Shorts o Live)."
                                )
                            service.config["youtube_url"] = raw_url
                        service._save_config()
                    return self._send_json(200, {"ok": True, **service.video_config()})
                if path == "/api/videos/upload":
                    name = urllib.parse.unquote((query.get("filename") or [""])[0])
                    return self._send_json(200, service._save_upload(self, name))
                if path == "/api/videos/delete":
                    name = _clean_name(urllib.parse.unquote((query.get("filename") or [""])[0]))
                    target = VIDEOS_DIR / name
                    if target.is_file() and _is_video_name(name):
                        target.unlink()
                    with service.lock:
                        service.config["video_order"] = [
                            x for x in service.config.get("video_order", []) if x != name
                        ]
                        service._save_config()
                    return self._send_json(200, {"ok": True})
                if path == "/api/videos/move":
                    data = self._json_body()
                    name = _clean_name(data.get("name"))
                    direction = -1 if int(data.get("direction") or 0) < 0 else 1
                    with service.lock:
                        order = [x["name"] for x in service.video_items()]
                        if name in order:
                            idx = order.index(name)
                            new = idx + direction
                            if 0 <= new < len(order):
                                order[idx], order[new] = order[new], order[idx]
                                service.config["video_order"] = order
                                service._save_config()
                    return self._send_json(200, {"ok": True})
                if path == "/api/firewall/repair":
                    return self._send_json(200, service.firewall_repair())
            except ValueError as exc:
                return self._send_json(400, {"ok": False, "error": str(exc)})
            except Exception as exc:
                return self._send_json(
                    500,
                    {"ok": False, "error": f"{type(exc).__name__}: {str(exc)[:180]}"},
                )
            return self._send_text(404, "No encontrado")

    return Handler
