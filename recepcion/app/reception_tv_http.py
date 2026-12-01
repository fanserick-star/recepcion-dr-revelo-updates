from __future__ import annotations

import json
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
from reception_tv_speech import turn_voice_wav, surnames_for_queue, VOICE_TEST_SAMPLES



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
            if path in {"/TV", "/TV-PRUEBAS"}:
                if not DISPLAY_PATH.is_file():
                    return self._send_text(503, "Pantalla TV no instalada")
                return self._send(200, inject_display(DISPLAY_PATH.read_bytes()), "text/html; charset=utf-8")
            if path == "/api/display-state":
                return self._send_json(200, service.display_snapshot(touch_tv=query.get("tv") == ["1"]))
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
                    200, _DING if allowed else _SILENCE,
                    "audio/wav", "no-store",
                )
            if path == "/api/bell-diagnostics":
                if not self._require_control():
                    return
                return self._send_json(200, service.bell_diagnostics())
            if path == "/audio-unlock.wav":
                # Zero-volume priming is strictly separate from the patient bell.
                return self._send(200, _SILENCE, "audio/wav", "no-store")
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
                return self._send(200, audio, "audio/wav", "no-store")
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

            # Única escritura permitida desde la TV: informar las voces que su navegador ofrece.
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
