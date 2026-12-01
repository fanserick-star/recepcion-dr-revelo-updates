"""Test native TV lab with isolated synthetic handlers, no LAN, no patients."""
import ast
import json
import re
import secrets
import subprocess
import threading
import time
import urllib.parse
from pathlib import Path
from types import SimpleNamespace
from http.server import BaseHTTPRequestHandler

ROOT = Path(__file__).resolve().parents[1] / "recepcion/app"
source = (ROOT / "reception_tv_http.py").read_text(encoding="utf-8")
tree = ast.parse(source)
nodes = [n for n in tree.body if (isinstance(n, ast.FunctionDef) and n.name == "build_handler")
         or (isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "NATIVE_LAB_PAGE" for t in n.targets))]
ns = dict(json=json, re=re, secrets=secrets, time=time, urllib=urllib, BaseHTTPRequestHandler=BaseHTTPRequestHandler,
          _allowed_lan=lambda ip: True, _is_loopback=lambda ip: ip=="127.0.0.1")
exec(compile(ast.Module(body=nodes, type_ignores=[]), "<native test>", "exec"), ns)
service = SimpleNamespace(lock=threading.RLock(), live={"mode":"idle","waiting_count":0})
Handler = ns["build_handler"](service)
def call(path, ip, data=None):
    h = Handler.__new__(Handler)
    h.path = path
    h.client_address = (ip, 1234)
    h.headers = {"Content-Type":"application/json"}
    h._json_body = lambda: data
    output=[]
    h._send = lambda status, body, ctype, cache="no-store": output.append((status,body))
    (h.do_POST if data is not None else h.do_GET)()
    status, body = output[0]
    try: body=json.loads(body)
    except (ValueError,TypeError): pass
    return status,body
tv="192.168.1.47"
pc="127.0.0.1"
assert call("/TV-NATIVA",pc)[0]==403
service.live["waiting_count"]=1
assert call("/TV-NATIVA",tv)[0]==409
service.live["waiting_count"]=0
status,page=call("/TV-NATIVA",tv)
assert status==200 and b"<iframe" not in page and b"https://" not in page
token=service._native_lab["token"]
assert call("/api/tv/native/status",tv)[0]==403
assert call("/api/tv/native/poll",tv,{"token":"invalid"})[0]==403
data={"token":token,"bridge":True,"voices":["es-us-x-test", "invalid text"],"message":"test"}
assert call("/api/tv/native/poll",tv,data)==(200,{"command":None})
assert call("/api/tv/native/command",tv,{"action":"speak","value":"es_EC"})[0]==403
assert call("/api/tv/native/command",pc,{"action":"speak","value":"unlisted"})[0]==400
assert call("/api/tv/native/command",pc,{"action":"volume","value":0})[0]==400
assert call("/api/tv/native/command",pc,{"action":"speak","value":"es_EC"})[0]==200
assert call("/api/tv/native/poll",tv,data)[1]["command"]["action"]=="speak"
assert call("/api/tv/native/poll",tv,data)==(200,{"command":None})
assert call("/api/tv/native/status",pc)[1]["voices"]==["es-us-x-test"]
service._native_lab["expires"]=0
assert call("/api/tv/native/poll",tv,data)[0]==403
for js in re.findall(r"<script[^>]*>(.*?)</script>", ns["NATIVE_LAB_PAGE"], re.S):
    subprocess.run(["node","--check","-"],input=js,text=True,check=True)
assert "frame-src 'none'" in source
print("TV NATIVE LAB ISOLATION OK")
