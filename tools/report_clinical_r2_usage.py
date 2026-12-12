"""Read-only R2 usage accounting: list sizes, never read content or log keys."""
import ast, hashlib, hmac, os, re, urllib.request, urllib.parse
from datetime import datetime, timezone
from pathlib import Path
cfg={k:os.environ.get(k,"") for k in ("CLINICAL_R2_ACCOUNT_ID","CLINICAL_R2_ACCESS_KEY_ID","CLINICAL_R2_SECRET_ACCESS_KEY")}
assert all(cfg.values()) and re.fullmatch(r"[a-fA-F0-9]{32}",cfg["CLINICAL_R2_ACCOUNT_ID"])
cfg["CLINICAL_R2_BUCKET"]="dr-revelo-clinical-2026"
tree=ast.parse(Path("recepcion/app/clinical_delivery.py").read_text(encoding="utf-8"))
names={"_r2_list_request","_r2_bucket_bytes"}
nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in names]
assert {n.name for n in nodes}==names
ns=dict(globals(),_clinical_settings=lambda:cfg)
exec(compile(ast.Module(body=nodes,type_ignores=[]),"read_only_accounting","exec"),ns)
try:
    used=ns["_r2_bucket_bytes"]()
    assert isinstance(used,int) and used>=0
    print("R2_USAGE_VERIFIED bytes_used=%d"%used)
except Exception as e:
    print("R2_USAGE_FAILED "+type(e).__name__)
    raise SystemExit(1) from None
