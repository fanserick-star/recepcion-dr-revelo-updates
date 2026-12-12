import importlib.util, pathlib, tempfile
spec=importlib.util.spec_from_file_location("recovery",pathlib.Path(__file__).with_name("recovery.py"))
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
with tempfile.TemporaryDirectory() as t:
    root=pathlib.Path(t)
    assert m.safe_path(root,"static/app.js")==root/"static/app.js"
    for x in ("../data/a","data/a",".env","C:/bad","static/CON","x\\y","static/a."):
        try:m.safe_path(root,x)
        except m.Stop:pass
        else:raise AssertionError(x)
print("RECOVERY_SAFE_PATHS_OK")

# Read-only diagnostics never call the emission or dispatch endpoints.
src=pathlib.Path(m.__file__).read_text(encoding="utf-8")
assert "/plataforma/api/v2/facturas?limite=1" in src
assert "/clinical/study/status" in src and "?fields=id" in src
assert "/clinical/study/dispatch" not in src and "emit_invoice(" not in src
assert "NoRedirect" in src
print("RECOVERY_READONLY_DIAGNOSTIC_CONTRACT_OK")
