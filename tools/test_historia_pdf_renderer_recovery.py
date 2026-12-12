"""Synthetic regression: failed Edge, Chrome fallback, local-only HTML."""
import ast
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from types import SimpleNamespace
import os,shutil,subprocess,threading,time,tempfile
from urllib.parse import urlsplit
root=Path(__file__).resolve().parents[1]
src=(root/"historia-clinica/app/firma_electronica.py").read_text(encoding="utf-8")
names={"_pdf_browser_candidates","_validate_local_preview","_valid_rendered_pdf","_render_pdf_from_url","_render_report_pdf_with_reflow"}
nodes=[n for n in ast.parse(src).body if isinstance(n,ast.FunctionDef) and n.name in names]
scope=dict(Path=Path,os=os,shutil=shutil,subprocess=subprocess,time=time,tempfile=tempfile,urlsplit=urlsplit,_RENDER_LOCK=threading.Lock())
exec(compile(ast.Module(body=nodes,type_ignores=[]),"render_test","exec"),scope)
for bad in ["https://example.invalid/recetas/test/vista","http://127.0.0.1:8001/api/firma/documento/receta/x","http://localhost/recetas/x/vista#x"]:
    try:scope["_validate_local_preview"](bad)
    except RuntimeError:pass
    else:raise AssertionError("unsafe preview accepted")
with TemporaryDirectory() as temp:
    base=Path(temp);out=base/"unsigned.pdf";out.write_bytes(b"old")
    scope["_validate_local_preview"]=lambda url:None
    scope["_pdf_browser_candidates"]=lambda:[("Edge",Path("edge.exe")),("Chrome",Path("chrome.exe"))]
    scope["_pdf_page_count"]=lambda path:1
    tries=[];tick=[0]
    def advance():
        tick[0]+=5
        return tick[0]
    def fake(cmd,**kwargs):
        candidate=Path(next(x.split("=",1)[1] for x in cmd if x.startswith("--print-to-pdf=")))
        profile=next(x for x in cmd if x.startswith("--user-data-dir="))
        assert not candidate.exists()
        tries.append((cmd[0],profile))
        if len(tries)==1:raise subprocess.TimeoutExpired(cmd,35)
        if len(tries)==2:candidate.write_bytes(b"HTML error"*100)
        else:candidate.write_bytes(b"%PDF-1.4\n"+b"x"*900+b"\n%%EOF\n")
        return SimpleNamespace(returncode=0)
    with patch.object(subprocess,"run",side_effect=fake),patch.object(time,"monotonic",side_effect=advance):
        scope["_render_pdf_from_url"]("http://localhost/recetas/test/vista",out)
    assert [x[0] for x in tries]==["edge.exe","edge.exe","chrome.exe"]
    assert len({x[1] for x in tries})==3
    assert out.read_bytes().startswith(b"%PDF-")
    original=out.read_bytes()
    def render(url,dest):
        if "compact=1" in url:raise RuntimeError("renderer failed")
        dest.write_bytes(original)
    scope["_render_pdf_from_url"]=render
    scope["_pdf_page_count"]=lambda path:2
    assert scope["_render_report_pdf_with_reflow"]("http://localhost/informes/test/vista",out)==2
    assert out.read_bytes()==original
assert 'SigSeedSubFilter.PADES' in src
assert 'return signed_original_readonly(request, kind, doc_id)' in src
assert 'return signing_error(request,str(exc),500)' in src
print("HISTORIA_PDF_EDGE_RECOVERY_CHROME_FALLBACK_ORIGINAL_PRESERVED_OK")
