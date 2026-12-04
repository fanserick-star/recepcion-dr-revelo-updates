"""Mode status is a fresh TV report, never an optimistic UI state."""
from pathlib import Path
import ast
import threading
from types import SimpleNamespace
import uuid
root=Path(__file__).resolve().parents[1]
source=(root/"recepcion/app/reception_tv_service.py").read_text()
tree=ast.parse(source)
cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=="TVTurnService")
clock=SimpleNamespace(now=100.0)
env={"time":SimpleNamespace(monotonic=lambda:clock.now),"uuid":uuid}
funcs=[n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name in ("record_tv_presentation","tv_presentation_status","set_tv_presentation")]
exec(compile(ast.Module(body=funcs,type_ignores=[]),"<presentation>","exec"),env)
class Fake:
    def __init__(self):
        self.lock=threading.RLock()
        self.config={"tv_installation_id":"a"*32}
for n in funcs:setattr(Fake,n.name,env[n.name])
s=Fake()
assert not s.tv_presentation_status()["fresh"]
d=s.set_tv_presentation("television")
assert d["pending"]=="television" and not d["active"]
s.record_tv_presentation("advertising","a"*32,"0.3.9")
assert s.tv_presentation_status()["active"]=="advertising"
assert s.tv_presentation_status()["pending"]=="television"
s.record_tv_presentation("television","b"*32,"0.3.9")
assert s.tv_presentation_status()["pending"]=="television"
s.record_tv_presentation("television","a"*32,"0.3.9")
assert s.tv_presentation_status()["active"]=="television" and not s.tv_presentation_status()["pending"]
clock.now+=9
assert not s.tv_presentation_status()["fresh"] and not s.tv_presentation_status()["active"]
s.set_tv_presentation("advertising")
clock.now+=16
assert s.tv_presentation_status()["expired"]
assert not s.tv_presentation_status()["active"]
java=root/"tv-android/src/ec/drrevelo/tv"
assert 'displayReady?"advertising":""' in (java/"MainActivity.java").read_text()
assert 'badgeVisible?"television":""' in (java/"OverlayService.java").read_text()
assert 'X-TV-Installation' in (java/"TvCommands.java").read_text()
html=(root/"recepcion/app/tv_control.html").read_text()
assert 'id="connectionAddress"' in html and 'id="installationId"' in html
assert 'id="modeAdvertising"' in html and 'id="modeTelevision"' in html
assert 'btn.classList.toggle(\'is-active\',active)' in html
assert 'id="technicalPanel"' in html and 'id="recoveryPanel"' in html
assert 'id="voiceSettingsHost"' in html
assert 'Experimental · solo turnos de prueba' not in html
assert 'function nativeLab(){' not in (root/"recepcion/app/reception_tv_voice_selector.py").read_text()
print("TV_PRESENTATION_CONFIRMED_STATUS_AND_DASHBOARD_OK")
