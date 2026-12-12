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
