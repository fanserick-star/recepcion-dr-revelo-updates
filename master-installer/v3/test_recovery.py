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

with tempfile.TemporaryDirectory() as t:
    root=pathlib.Path(t)
    source=root/"synthetic.env"
    source.write_text("DATABASE_URL=postgresql://fake:dummy@ep-shiny-scene-a66ta52d.neon.tech/db\nHISTORIA_DATABASE_URL=postgresql://bridge:dummy@ep-sweet-mud-arlsk7qa.neon.tech/db\nAZUR_API_KEY=TEST_ONLY\nUNRELATED_SECRET=NOT_EXPORTED\n",encoding="utf-8")
    assert m.private_config_for(("rec","hist"),root)=={"rec":{},"hist":{}}
    target=m.create_private("rec",root,source)
    cfg=m.read_private("rec",root)
    assert cfg["AZUR_API_KEY"]=="TEST_ONLY" and "UNRELATED_SECRET" not in cfg
    assert m.private_config_for(("rec",),root)["rec"]==cfg
    assert 'AZUR_LIVE_EMISSION="0"' in m.install_env(cfg)
    assert 'WHATSAPP_ENABLED="0"' in m.install_env(cfg)
    try:m.private_config_for(("rec","hist"),root)
    except m.Stop:pass
    else:raise AssertionError("partial installation")
    try:m.create_private("rec",root,source)
    except m.Stop:pass
    else:raise AssertionError("overwrite")
    target.write_text("damaged",encoding="utf-8")
    try:m.read_private("rec",root)
    except m.Stop:pass
    else:raise AssertionError("tamper/damage")
assert "def fetch_config(" not in src and "/enroll" not in src and "/poll" not in src
print("PRIVATE_PACKAGE_ROUNDTRIP_AND_NO_REMOTE_ACTIVATION_OK")

assert m.tv_addresses("http://192.168.1.10:8899/TV")==("http://192.168.1.10:8899/TV","http://192.168.1.10:8899/TV-APK")
for bad in ("http://127.0.0.1:8899/TV","http://8.8.8.8:8899/TV","http://192.168.1.2:9999/TV","http://192.168.1.2:8899/TV?tv=1"):
    try:m.tv_addresses(bad)
    except (m.Stop,ValueError):pass
    else:raise AssertionError("unsafe TV URL")
try:m.tv_get("/api/firewall/repair")
except m.Stop:pass
else:raise AssertionError("TV mutation route")
assert "clave_firma_windows.dpapi" not in src
print("TV_PRIVATE_LAN_READONLY_AND_MANUAL_SIGNATURE_OK")
