"""Offline regression for the diagnostic, without clinical services or real calls."""
import ast
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "recepcion" / "app"
http = (ROOT / "reception_tv_http.py").read_text(encoding="utf-8")
voice = (ROOT / "reception_tv_voice_selector.py").read_text(encoding="utf-8")
tree = ast.parse(http)
ast.parse(voice)
helper = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_tv_capability_report")
scope = {}
exec(compile(ast.Module(body=[helper], type_ignores=[]), "<diagnostic>", "exec"), scope)
report = scope["_tv_capability_report"]
assert report({}, "192.168.1.20") is None
r = report({"capabilities": {"android": "14", "native_tts": True, "width": 1920, "height": 1080,
    "h264": "probably", "av1": "unexpected", "pixel_ratio": 100, "patient": "never retain"},
    "voices": [{"lang": "es-EC", "name": "not retained"}, {"lang": "en-US"}],
    "patient": "never retain"}, "192.168.1.20")
assert r["capabilities"]["android"] == "14"
assert r["capabilities"]["native_tts"] is True
assert r["capabilities"]["av1"] == "" and r["capabilities"]["pixel_ratio"] == 0
assert r["voice_count"] == 2 and r["spanish_voice_count"] == 1
assert "patient" not in str(r) and "not retained" not in str(r)
assert 'if path == "/api/tv/capabilities":\n                if not self._require_control():' in http
assert "service.report_tv_voices(data)" in http
assert "capabilities:tvCapabilities()" in voice
# Compile both injected scripts, then exercise only the read-only detector.
import re
for js in re.findall(r"<script[^>]*>(.*?)</script>", voice, re.S):
    subprocess.run(["node", "--check", "-"], input=js, text=True, check=True)
detector = voice.split("  function tvCapabilities(){", 1)[1].split("  function reportVoices(){", 1)[0]
js = "function tvCapabilities(){" + detector + """
const navigator={userAgent:"Android 14 Chrome/131.0.1"};
const screen={width:1920,height:1080};
const document={createElement:()=>({canPlayType:()=>"maybe"})};
const window={devicePixelRatio:1,innerWidth:1920,innerHeight:1080};
const assert=require("node:assert/strict");
const basic=tvCapabilities();
assert.equal(basic.android,"14");
assert.equal(basic.native_tts,false);
window.fully={getAndroidVersion:()=>"14",getFullyVersion:()=>"1.61",getWebviewVersion:()=>"131",textToSpeech:()=>{throw Error("must never speak")}};
const native=tvCapabilities();
assert.equal(native.native_tts,true);
assert.equal(native.fully_version,"1.61");
"""
subprocess.run(["node", "-"], input=js, text=True, check=True)
print("TV COMPATIBILITY DIAGNOSTIC OK")
