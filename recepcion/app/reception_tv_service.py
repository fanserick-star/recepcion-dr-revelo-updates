from __future__ import annotations

import threading
import time
import uuid
from http.server import ThreadingHTTPServer

import historia_lan_transport
from reception_tv_speech import call_volume_percent
from reception_tv_common import APP_VERSION, DATA_DIR, PORT, VIDEOS_DIR, _epoch, _lan_ip, _now_iso
from reception_tv_media import TVMediaMixin


class TVTurnService(TVMediaMixin):
    def __init__(self):
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        VIDEOS_DIR.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.httpd = None
        self.http_thread = None
        self.poll_thread = None
        self.stop_event = threading.Event()
        self.started_at = ""
        self.start_error = ""
        self.history_error = ""
        self.last_history_seen_epoch = 0.0
        self.last_tv_seen_epoch = 0.0
        self.history_initialized = False
        # New random identity on each Reception TV server launch. The physical TV
        # uses this to reset its counters silently after a restart or reload.
        self.tv_boot_id = uuid.uuid4().hex
        self.bell_seen = {}  # (mode, event, remote IP): first authorized delivery
        self.bell_audit = []  # last 100 bell requests, no patient names or identifiers
        self.test_bell_until = 0.0
        self.config = self._load_config()
        if not self.config.get("tv_installation_id"):
            self.config["tv_installation_id"] = uuid.uuid4().hex
            self._save_config()
        self.live = {
            "mode": "idle",
            "turn": None,
            "waiting_count": 0,
            "next_waiting_turn": None,
            "next_waiting_queue_id": "",
            "event_id": 0,
            "doctor_call_event_id": "",
            "doctor_call_event_seq": 0,
            "sound": True,
            "sound_test": False,
            "current_queue_id": "",
            "called_queue_id": "",
            "call_before_attending_id": "",
            "history_online": False,
            "history_host": "",
            "history_last_seen": "",
            "attention_started_epoch": 0.0,
            "calling_started_epoch": 0.0,
            "last_change": _now_iso(),
        }
        self.test = {
            "mode": "idle",
            "turn": 1,
            "waiting_count": 0,
            "event_id": 0,
            "sound": True,
            "sound_test": False,
            "attention_started_epoch": 0.0,
            "last_change": _now_iso(),
        }

    def authorize_bell(self, *, mode: str, event: int, doctor_token: str,
                       boot: str, remote_ip: str) -> bool:
        """A real bell is served at most once per event to each TV IP.

        Prevents stale-page autoplay, media restore, delayed requests, cached
        URLs and duplicate WebViews from producing unsolicited public chimes.
        Voice synthesis and real doctor calls remain independent of the bell.
        """
        now = _epoch()
        reason = "permitido"
        with self.lock:
            state = self.live if mode == "live" else self.test
            if boot != self.tv_boot_id or not boot:
                reason = "sesion_antigua"
            elif mode not in ("live", "test") or self._display_mode() != mode:
                reason = "modo_incorrecto"
            elif event < 1 or event != int(state.get("event_id") or 0):
                reason = "evento_antiguo"
            elif state.get("sound") is not True:
                reason = "sonido_desactivado"
            elif mode == "live":
                expected = str(state.get("doctor_call_event_id") or "")
                if not expected or doctor_token != expected:
                    reason = "llamado_no_verificado"
                elif event != int(state.get("doctor_call_event_seq") or 0):
                    reason = "contador_sin_llamado_nuevo"
                elif not state.get("history_online") or state.get("mode") != "calling":
                    reason = "sin_llamado_en_vivo"
                elif now >= float(getattr(self, "_doctor_hold_until", 0.0) or 0.0):
                    reason = "llamado_caducado"
            elif now >= self.test_bell_until or not (
                state.get("mode") == "calling" and state.get("turn")
            ) and not state.get("sound_test"):
                reason = "prueba_caducada"
            key = (mode, int(event), str(remote_ip))
            if reason == "permitido" and key in self.bell_seen:
                reason = "duplicado_bloqueado"
            if reason == "permitido":
                self.bell_seen[key] = now
            self.bell_audit.append({
                "at": _now_iso(), "event": int(event), "mode": mode,
                "status": "autorizado" if reason == "permitido" else "silenciado",
                "reason": reason,
            })
            if len(self.bell_audit) > 100:
                self.bell_audit = self.bell_audit[-100:]
            if len(self.bell_seen) > 500:
                self.bell_seen = {k: t for k, t in self.bell_seen.items() if now - t < 120}
            return reason == "permitido"

    def record_old_bell_request(self) -> None:
        """Old cached TV pages must receive silence, not the patient-call sound."""
        with self.lock:
            self.bell_audit.append({
                "at": _now_iso(), "event": 0, "mode": "legacy",
                "status": "silenciado", "reason": "pagina_antigua",
            })
            self.bell_audit = self.bell_audit[-100:]

    def bell_diagnostics(self) -> dict:
        with self.lock:
            return {
                "version": APP_VERSION, "boot": self.tv_boot_id[:8],
                "events": list(reversed(self.bell_audit[-25:])),
                "legacy_sound_disabled": True,
            }

    def _tv_online(self) -> bool:
        return bool(self.last_tv_seen_epoch and _epoch() - self.last_tv_seen_epoch < 8)

    def _display_mode(self) -> str:
        mode = str(self.config.get("display_mode") or "live").strip().lower()
        return mode if mode in {"live", "test"} else "live"

    def live_snapshot(self, *, touch_tv: bool = False) -> dict:
        if touch_tv:
            self.last_tv_seen_epoch = _epoch()
        with self.lock:
            out = dict(self.live)
            out["history_online"] = bool(
                out.get("history_online") and (_epoch() - self.last_history_seen_epoch) < 12
            )
            out["history_age_seconds"] = (
                max(0.0, _epoch() - self.last_history_seen_epoch)
                if self.last_history_seen_epoch
                else None
            )
            out["tv_online"] = self._tv_online()
            out["advertising"] = self._advertising_allowed(out)
            out["video_count"] = len(self.video_items())
            out["server_port"] = PORT
            out["tv_url"] = f"http://{_lan_ip()}:{PORT}/TV"
            out["control_url"] = f"http://127.0.0.1:{PORT}/control"
            out["version"] = APP_VERSION
            out["tv_boot_id"] = self.tv_boot_id
            out["procedures_excluded"] = True
            out["display_mode"] = self._display_mode()
            return out

    def test_snapshot(self, *, touch_tv: bool = False) -> dict:
        if touch_tv:
            self.last_tv_seen_epoch = _epoch()
        with self.lock:
            out = dict(self.test)
            out["advertising"] = self._advertising_allowed(out)
            out["tv_online"] = self._tv_online()
            out["video_count"] = len(self.video_items())
            out["server_port"] = PORT
            out["tv_url"] = f"http://{_lan_ip()}:{PORT}/TV"
            out["version"] = APP_VERSION
            out["tv_boot_id"] = self.tv_boot_id
            out["display_mode"] = self._display_mode()
            out["next_waiting_turn"] = (
                int(out.get("turn") or 1)
                if out.get("mode") == "idle" and int(out.get("waiting_count") or 0) > 0
                else None
            )
            return out

    def display_snapshot(self, *, touch_tv: bool = False) -> dict:
        if touch_tv:
            self.last_tv_seen_epoch = _epoch()
        mode = self._display_mode()
        out = self.test_snapshot() if mode == "test" else self.live_snapshot()
        out["display_mode"] = mode
        out["test_mode"] = mode == "test"
        with self.lock:
            out["tv_installation_id"] = self.config["tv_installation_id"]
            out["call_audio"] = self.call_audio_settings()
            out["native_voice"] = {"scan": getattr(self, "_native_voice_scan", ""), "id": self.config.get("native_voice_id", ""), "test_id": self.config.get("native_voice_test", ""), "live": self.config.get("native_voice_live", False), "surnames": self.config.get("voice_announce_surnames", False), "rate": self.config.get("voice_rate", .9), "pitch": self.config.get("voice_pitch", 1.0)}
            command = getattr(self, "_tv_presentation_command", {})
            out["tv_presentation_command"] = dict(command) if time.monotonic() < command.get("expires", 0) else {}
        return out

    def native_voice_inventory(self, data: dict) -> dict:
        with self.lock:
            if data.get("installation_id") != self.config["tv_installation_id"]:
                return {"ok": False}
            items = data.get("voices")
            clean = []
            for v in items[:64] if isinstance(items, list) else []:
                if not isinstance(v, dict):
                    continue
                row = {k: str(v.get(k) or "")[:240] for k in ("id", "engine", "voice", "locale")}
                if not row["id"] or not row["locale"].lower().startswith("es") or row["id"] != row["engine"] + "|" + row["voice"]:
                    continue
                row["quality"] = v.get("quality") if type(v.get("quality")) is int else 0
                row["usable"] = v.get("usable", True) is True
                row["network"] = v.get("network") is True
                row["missing"] = v.get("missing") is True
                clean.append(row)
            raw_engines = data.get("engines")
            engines = []
            for item in raw_engines[:8] if isinstance(raw_engines, list) else []:
                if not isinstance(item, dict):
                    continue
                e = {k: str(item.get(k) or "")[:160] for k in ("engine", "status", "error")}
                for k in ("init_code", "spanish_support", "total", "spanish", "offline", "network", "missing"):
                    if type(item.get(k)) is int:
                        e[k] = max(-10, min(10000, item[k]))
                engines.append(e)
            self._native_voice_report = {"phase": str(data.get("phase") or "complete")[:40], "apk": str(data.get("apk") or "")[:20], "engines": engines, "scan": str(data.get("scan") or "")[:64]}
            self._native_voice_inventory = clean
            self._native_voice_seen = time.monotonic()
            return {"ok": True}

    def native_voice_settings(self) -> dict:
        with self.lock:
            from reception_tv_private_voice import crypto_available
            return {"voices": getattr(self, "_native_voice_inventory", []),
                    "private_crypto": crypto_available(), "private_key_configured": bool(self.config.get("native_voice_key")),
                    "report": getattr(self, "_native_voice_report", None),
                    "scan": getattr(self, "_native_voice_scan", ""),
                    "fresh": time.monotonic() - getattr(self, "_native_voice_seen", -1000) < 90,
                    "id": self.config.get("native_voice_id", ""),
                    "test_id": self.config.get("native_voice_test", ""),
                    "live": self.config.get("native_voice_live", False),
                    "surnames": self.config.get("voice_announce_surnames", False),
                    "result": getattr(self, "_native_voice_result", None)}

    def set_native_voice(self, data: dict) -> dict:
        with self.lock:
            if data.get("action") == "pair":
                import secrets
                from reception_tv_private_voice import crypto_available
                if not crypto_available():
                    raise ValueError("Cifrado no disponible en Recepción; se conserva la voz Windows local")
                self.config["native_voice_key"] = secrets.token_hex(16)
                self._save_config()
                return {"ok": True, "pairing_code": self.config["native_voice_key"]}
            if data.get("action") == "unpair":
                self.config["native_voice_key"] = ""
                self._save_config()
                return self.native_voice_settings()
            if data.get("action") == "scan":
                import uuid
                self._native_voice_scan = uuid.uuid4().hex
                return self.native_voice_settings()
            valid = {v["id"] for v in getattr(self, "_native_voice_inventory", []) if v.get("usable", True)}
            chosen = str(data.get("id") or "")
            if chosen and (chosen not in valid or not self.native_voice_settings()["fresh"]):
                raise ValueError("Abre el modo TV con ventana para detectar las voces instaladas")
            if data.get("action") == "test":
                self.config["native_voice_test"] = chosen
                self._native_voice_result = None
            elif data.get("action") == "live":
                self.config["native_voice_id"] = chosen
                self.config["native_voice_live"] = bool(chosen)
            else:
                raise ValueError("Acción inválida")
            self._save_config()
            return self.native_voice_settings()

    def measure_native_reference(self, audio: bytes, event: int) -> None:
        import io, wave, array, math, sys
        try:
            with wave.open(io.BytesIO(audio), "rb") as w:
                if w.getsampwidth() != 2:
                    return
                samples = array.array("h", w.readframes(w.getnframes()))
            if sys.byteorder != "little":
                samples.byteswap()
            peak = max((abs(x) for x in samples), default=0)
            if not peak:
                return
            rms = math.sqrt(sum(x*x for x in samples)/len(samples))
            with self.lock:
                if self._display_mode() == "test" and self.test.get("event_id") == event:
                    self._native_voice_reference = {"rms_dbfs": round(20*math.log10(rms/32768), 1), "peak_dbfs": round(20*math.log10(peak/32768), 1)}
        except Exception:
            pass

    def record_native_voice_result(self, data: dict) -> dict:
        with self.lock:
            if self._display_mode() != "test" or data.get("installation_id") != self.config["tv_installation_id"]:
                return {"ok": False}
            status = data.get("status")
            if status not in ("native", "windows", "fallback", "muted"):
                return {"ok": False}
            result = {"status": status, "at": _now_iso()}
            source = data if status == "native" else getattr(self, "_native_voice_reference", {}) if status == "windows" else {}
            for key in ("rms_dbfs", "peak_dbfs"):
                value = source.get(key)
                if type(value) in (int, float) and -120 <= value <= 0:
                    result[key] = round(value, 1)
            self._native_voice_result = result
            return {"ok": True}

    def record_audio_diagnostic(self, data: dict) -> dict:
        # Only a bounded technical report, never names, turns or audio.
        reasons = {"normal", "ok", "no_manager", "fixed_volume", "restore_pending",
                   "media_at_min", "journal_failed", "media_unchanged", "streams_linked",
                   "alarm_unchanged", "media_changed_with_alarm", "security_exception",
                   "audio_exception"}
        reason = data.get("reason")
        if not isinstance(reason, str) or reason not in reasons:
            return {"ok": False}
        with self.lock:
            if self._display_mode() != "test" or data.get("installation_id") != self.config["tv_installation_id"]:
                return {"ok": False}
            report = {"reason": reason, "at": _now_iso()}
            for key in ("sdk", "music_before", "music_after", "music_max", "alarm_before",
                        "alarm_after", "alarm_max", "music_target", "alarm_target", "focus",
                        "focus_duck", "restored_music", "restored_alarm", "output_type"):
                value = data.get(key)
                if type(value) is int and -1 <= value <= 1000:
                    report[key] = value
            for key in ("fixed", "music_active", "independent"):
                if type(data.get(key)) is bool:
                    report[key] = data[key]
            self._audio_diagnostic = report
            return {"ok": True}

    def audio_diagnostic(self) -> dict:
        with self.lock:
            return {"report": getattr(self, "_audio_diagnostic", None)}

    def call_audio_settings(self) -> dict:
        with self.lock:
            return {"voice": call_volume_percent(self.config.get("call_voice_volume"), 150),
                    "bell": call_volume_percent(self.config.get("call_bell_volume"), 100)}

    def set_call_audio(self, data: dict) -> dict:
        with self.lock:
            current = self.call_audio_settings()
            self.config["call_voice_volume"] = call_volume_percent(data.get("voice"), current["voice"])
            self.config["call_bell_volume"] = call_volume_percent(data.get("bell"), current["bell"])
            self._save_config()
            return {"ok": True, **self.call_audio_settings()}

    def record_tv_presentation(self, mode: str, installation: str, version: str) -> None:
        if mode not in {"advertising", "television"} or installation != self.config["tv_installation_id"]:
            return
        with self.lock:
            now = time.monotonic()
            self._tv_presentation_report = {"mode": mode, "seen": now, "version": version}
            cmd = getattr(self, "_tv_presentation_command", {})
            if cmd.get("mode") == mode and now < cmd.get("expires", 0):
                self._tv_presentation_confirmed = cmd.get("id")

    def tv_presentation_status(self) -> dict:
        with self.lock:
            now = time.monotonic()
            report = getattr(self, "_tv_presentation_report", {})
            cmd = getattr(self, "_tv_presentation_command", {})
            fresh = now - report.get("seen", -1000) < 8
            confirmed = bool(cmd.get("id") and cmd.get("id") == getattr(self, "_tv_presentation_confirmed", None))
            pending = bool(cmd.get("id") and not confirmed and now < cmd.get("expires", 0))
            expired = bool(cmd.get("id") and not confirmed and not pending)
            return {"active": report.get("mode", "") if fresh else "", "last_mode": report.get("mode", ""),
                    "fresh": fresh, "pending": cmd.get("mode", "") if pending else "",
                    "expired": expired, "requested": cmd.get("mode", ""),
                    "version": report.get("version", "") if fresh else "",
                    "installation_id": self.config["tv_installation_id"]}

    def set_tv_presentation(self, value: object) -> dict:
        mode = str(value or "").strip().lower()
        if mode not in {"advertising", "television"}:
            raise ValueError("Modo TV inválido")
        with self.lock:
            self._tv_presentation_command = {"id": uuid.uuid4().hex, "mode": mode, "expires": time.monotonic() + 15}
        return {"ok": True, "mode": mode, **self.tv_presentation_status()}

    def set_display_mode(self, value: object) -> dict:
        mode = str(value or "").strip().lower()
        if mode not in {"live", "test"}:
            raise ValueError("Modo de pantalla inválido")
        with self.lock:
            self.config["display_mode"] = mode
            self._save_config()
        return self.display_snapshot()

    def _history_state(self) -> dict:
        # LAN discovery has one authority: historia_lan_transport's monitor.
        state = historia_lan_transport._snapshot()
        host = str(state.get("lan_host") or "")
        token = str(state.get("token") or "")
        if not state.get("lan_online") or not host or not token:
            raise RuntimeError("Historia no respondió en la red local")
        try:
            result = historia_lan_transport._http_json(
                host,
                "/tv-state",
                token=token,
                timeout=1.15,
            )
        except Exception as exc:
            historia_lan_transport._set_state(
                lan_online=False, token="", token_host="",
                lan_last_error=f"TV: {type(exc).__name__}: {str(exc)[:120]}",
            )
            raise
        if not result.get("ok"):
            raise RuntimeError(str(result.get("error") or "Historia rechazó el estado de TV"))
        result["host"] = host
        return result

    def _recent_status(self, payload: dict, queue_id: str) -> str:
        if not queue_id:
            return ""
        for item in payload.get("recent") or []:
            if str(item.get("queue_id") or "") == str(queue_id):
                return str(item.get("status") or "")
        return ""

    def apply_history(self, payload: dict) -> None:
        """Mirror clinical queue status without ever requesting a public call.

        Only ClinicTVTurnService._consume_doctor_call (the explicit doctor button)
        may increment the live call event. Opening/saving/completing/cancelling a
        consultation never creates a bell, voice announcement, or automatic next call.
        """
        now = _epoch()
        current = payload.get("current") if isinstance(payload.get("current"), dict) else None
        waiting = [x for x in (payload.get("waiting") or []) if isinstance(x, dict)]
        waiting = [x for x in waiting if x.get("turn") not in (None, "")]
        with self.lock:
            prev_current_id = str(self.live.get("current_queue_id") or "")
            self.live["history_online"] = True
            self.live["history_host"] = str(payload.get("host") or "")
            self.live["history_last_seen"] = _now_iso()
            self.live["waiting_count"] = len(waiting)
            self.live["next_waiting_turn"] = int(waiting[0]["turn"]) if waiting else None
            self.live["next_waiting_queue_id"] = str(waiting[0].get("queue_id") or "") if waiting else ""
            self.last_history_seen_epoch = now
            self.history_error = ""
            self.history_initialized = True

            if current and current.get("turn") not in (None, ""):
                current_id = str(current.get("queue_id") or "")
                newly_opened = prev_current_id != current_id
                self.live["turn"] = int(current["turn"])
                self.live["current_queue_id"] = current_id
                self.live["called_queue_id"] = ""
                self.live["call_before_attending_id"] = ""
                changed = self.live.get("mode") != "attending" or newly_opened
                self.live["mode"] = "attending"
                self.live["calling_started_epoch"] = 0.0
                self.live["sound_test"] = False
                if changed:
                    self.live["attention_started_epoch"] = now
                    self.live["last_change"] = _now_iso()
                elif not self.live.get("attention_started_epoch"):
                    self.live["attention_started_epoch"] = now
                return

            # No consultation currently open: waiting turns remain visible as
            # "PRÓXIMO TURNO", but none is called until the doctor explicitly asks.
            changed = (
                self.live.get("mode") != "idle"
                or self.live.get("current_queue_id")
                or self.live.get("turn") is not None
            )
            self.live["mode"] = "idle"
            self.live["turn"] = None
            self.live["current_queue_id"] = ""
            self.live["called_queue_id"] = ""
            self.live["call_before_attending_id"] = ""
            self.live["calling_started_epoch"] = 0.0
            self.live["attention_started_epoch"] = 0.0
            self.live["sound_test"] = False
            if changed:
                self.live["last_change"] = _now_iso()

    def mark_history_offline(self, exc: Exception) -> None:
        with self.lock:
            self.live["history_online"] = False
            self.history_error = f"{type(exc).__name__}: {str(exc)[:160]}"

    def poll_loop(self) -> None:
        delay = 0.9
        while not self.stop_event.wait(delay):
            try:
                self.apply_history(self._history_state())
                delay = 0.9
            except Exception as exc:
                self.mark_history_offline(exc)
                delay = 3.0

    def set_test(self, data: dict) -> dict:
        with self.lock:
            mode = str(data.get("mode") or self.test.get("mode") or "idle")
            if mode not in {"idle", "calling", "attending"}:
                mode = "idle"
            turn = max(1, min(999, int(data.get("turn") or self.test.get("turn") or 1)))
            waiting = max(
                0,
                min(
                    99,
                    int(
                        data.get("waiting_count")
                        if data.get("waiting_count") is not None
                        else self.test.get("waiting_count") or 0
                    ),
                ),
            )
            changed = mode != self.test.get("mode") or turn != self.test.get("turn")
            self.test["mode"] = mode
            self.test["turn"] = turn
            self.test["waiting_count"] = waiting
            self.test["sound"] = bool(data.get("sound", self.test.get("sound", True)))
            self.test["sound_test"] = bool(data.get("sound_test", False))
            if changed or mode == "calling" or self.test["sound_test"]:
                self.test["event_id"] = int(self.test.get("event_id") or 0) + 1
                self.test["last_change"] = _now_iso()
                self.test_bell_until = _epoch() + 15
            if mode == "attending" and (changed or not self.test.get("attention_started_epoch")):
                self.test["attention_started_epoch"] = _epoch()
            elif mode != "attending":
                self.test["attention_started_epoch"] = 0.0
            return self.test_snapshot()

    def finish_test(self) -> dict:
        with self.lock:
            turn = int(self.test.get("turn") or 1)
            waiting = int(self.test.get("waiting_count") or 0)
        if waiting > 0:
            # Simulated completion must match production: show next turn, do not call.
            return self.set_test(
                {"mode": "idle", "turn": turn + 1, "waiting_count": waiting - 1, "sound": True}
            )
        return self.set_test({"mode": "idle", "turn": turn, "waiting_count": 0, "sound": True})

    def recall_live(self) -> dict:
        raise ValueError("Para llamar o repetir un turno, use Llamar desde Historia Clínica")

    def test_sound_live(self) -> dict:
        raise ValueError("La prueba de voz está en TV > Voz de llamado; no genera llamados reales")

    def start(self) -> None:
        with self.lock:
            if self.httpd is not None:
                return
            try:
                from reception_tv_http import build_handler

                server = ThreadingHTTPServer(("0.0.0.0", PORT), build_handler(self))
                server.daemon_threads = True
                server.allow_reuse_address = True
                self.httpd = server
                self.started_at = _now_iso()
                self.start_error = ""
            except OSError as exc:
                self.start_error = f"Puerto {PORT} ocupado o no disponible: {exc}"
                self.httpd = None
                return
            except Exception as exc:
                self.start_error = f"{type(exc).__name__}: {str(exc)[:180]}"
                self.httpd = None
                return

        self.http_thread = threading.Thread(
            target=self.httpd.serve_forever,
            daemon=True,
            name="reception-tv-http",
        )
        self.http_thread.start()
        self.poll_thread = threading.Thread(
            target=self.poll_loop,
            daemon=True,
            name="reception-tv-history-poll",
        )
        self.poll_thread.start()

    def status(self) -> dict:
        live = self.live_snapshot()
        return {
            "ok": self.httpd is not None,
            "started_at": self.started_at,
            "error": self.start_error,
            "port": PORT,
            "tv_url": live["tv_url"],
            "control_url": live["control_url"],
            "history_online": live["history_online"],
            "history_host": live.get("history_host") or "",
            "history_error": self.history_error,
            "tv_online": live["tv_online"],
            "mode": live.get("mode"),
            "turn": live.get("turn"),
            "waiting_count": live.get("waiting_count"),
            "next_waiting_turn": live.get("next_waiting_turn"),
            "advertising": live.get("advertising"),
            "display_mode": self._display_mode(),
            "version": APP_VERSION,
        }
