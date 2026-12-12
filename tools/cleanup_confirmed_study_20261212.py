"""One-off removal of an operator-confirmed temporary study. No clinical contents read."""
import ast, hashlib, hmac, os, re, urllib.request, urllib.parse, xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

ROOT="clinical-temp/studies/"
TARGETS={"fbb681cf37e24f88e228c8cb70c0f92993ff1b4c7fd67f87034a4f518e0c382a"}
BUCKET="dr-revelo-clinical-2026"
cfg={k:os.environ.get(k,"") for k in ("CLINICAL_R2_ACCOUNT_ID","CLINICAL_R2_ACCESS_KEY_ID","CLINICAL_R2_SECRET_ACCESS_KEY")}
assert all(cfg.values()) and re.fullmatch(r"[a-fA-F0-9]{32}",cfg["CLINICAL_R2_ACCOUNT_ID"])
cfg["CLINICAL_R2_BUCKET"]=BUCKET
source=ast.parse(Path("recepcion/app/clinical_delivery.py").read_text(encoding="utf-8"))
names={"_r2_url","_r2_list_request"}
nodes=[n for n in source.body if isinstance(n,ast.FunctionDef) and n.name in names]
assert {n.name for n in nodes}==names
ns=dict(globals(),_clinical_settings=lambda:cfg)
exec(compile(ast.Module(body=nodes,type_ignores=[]),"isolated_r2_signers","exec"),ns)

def listing(prefix, delimiter=None):
    token=None
    seen=set()
    for _ in range(100):
        q={"list-type":"2","max-keys":"1000","prefix":prefix}
        if delimiter:q["delimiter"]=delimiter
        if token:q["continuation-token"]=token
        with urllib.request.urlopen(ns["_r2_list_request"](q),timeout=25) as response:
            raw=response.read(4*1024*1024+1)
        if len(raw)>4*1024*1024:raise ValueError("oversized listing")
        r=ET.fromstring(raw)
        n="{http://s3.amazonaws.com/doc/2006-03-01/}" if r.tag.startswith("{") else ""
        if r.tag!=n+"ListBucketResult":raise ValueError("invalid listing")
        for e in r.findall(n+"CommonPrefixes"):
            yield "prefix",e.findtext(n+"Prefix",""),0
        for e in r.findall(n+"Contents"):
            yield "object",e.findtext(n+"Key",""),int(e.findtext(n+"Size","-1"))
        truncated=r.findtext(n+"IsTruncated","").lower()
        if truncated=="false":return
        token=r.findtext(n+"NextContinuationToken","")
        if truncated!="true" or not token or token in seen:raise ValueError("incomplete listing")
        seen.add(token)
    raise ValueError("listing limit")

def run():
    selected=[]
    for kind,key,_ in listing(ROOT,"/"):
        if kind=="prefix" and key.startswith(ROOT):
            slug=key[len(ROOT):].removesuffix("/")
            if re.fullmatch(r"[A-Za-z0-9_-]{43}",slug) and hashlib.sha256(slug.encode()).hexdigest() in TARGETS:
                selected.append(ROOT+slug+"/")
    if len(selected)>len(TARGETS):raise ValueError("duplicate target")
    total=0;size=0
    for prefix in selected:
        objects=list(listing(prefix))
        for kind,key,n in objects:
            if kind!="object" or not key.startswith(prefix) or not re.fullmatch(r"(?:manifest\.json|[A-Za-z0-9_-]{43})",key[len(prefix):]) or n<0:
                raise ValueError("unexpected object; no deletion")
        for _,key,n in sorted(objects,key=lambda e:not e[1].endswith("/manifest.json")):
            req=urllib.request.Request(ns["_r2_url"]("DELETE",key,180),method="DELETE")
            with urllib.request.urlopen(req,timeout=30) as response:
                if response.status not in (200,202,204):raise RuntimeError("delete not confirmed")
            total+=1;size+=n
        if list(listing(prefix)):raise RuntimeError("objects remain")
    print("R2_EXACT_STUDY_CLEANUP_VERIFIED matched=%d deleted=%d bytes=%d"%(len(selected),total,size))
if __name__=="__main__":
    try:run()
    except Exception as exc:
        print("R2_CLEANUP_NOT_CONFIRMED: "+type(exc).__name__)
        raise SystemExit(1) from None
