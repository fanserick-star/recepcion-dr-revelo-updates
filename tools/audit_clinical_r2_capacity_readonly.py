"""Read-only R2 aggregate inventory. No object downloads, keys or patient metadata printed."""
import ast,hashlib,hmac,json,os,urllib.request,urllib.parse,urllib.error
import xml.etree.ElementTree as ET
from datetime import datetime,timezone,timedelta
from pathlib import Path

def main():
    cfg={k:os.environ.get(k,"").strip() for k in ("CLINICAL_R2_ACCOUNT_ID","CLINICAL_R2_ACCESS_KEY_ID","CLINICAL_R2_SECRET_ACCESS_KEY")}
    if not all(cfg.values()):raise RuntimeError("CREDENTIALS_UNAVAILABLE")
    cfg["CLINICAL_R2_BUCKET"]="dr-revelo-clinical-2026"
    source=Path("recepcion/app/clinical_delivery.py").read_text(encoding="utf-8")
    node=next(n for n in ast.parse(source).body if isinstance(n,ast.FunctionDef) and n.name=="_r2_list_request")
    scope={"_clinical_settings":lambda:cfg,"datetime":datetime,"timezone":timezone,"hashlib":hashlib,"hmac":hmac,"urllib":urllib}
    exec(compile(ast.Module(body=[node],type_ignores=[]),"r2_get_only","exec"),scope)
    count=total=old=oldbytes=0
    categories={}
    token=None;seen=set()
    now=datetime.now(timezone.utc)
    for _ in range(100):
        q={"list-type":"2","max-keys":"1000"}
        if token:q["continuation-token"]=token
        req=scope["_r2_list_request"](q)
        if req.get_method()!="GET":raise RuntimeError("NON_READ_ONLY_REQUEST")
        with urllib.request.urlopen(req,timeout=25) as r:raw=r.read(4*1024*1024+1)
        if len(raw)>4*1024*1024:raise RuntimeError("LIST_TOO_LARGE")
        root=ET.fromstring(raw)
        ns="{http://s3.amazonaws.com/doc/2006-03-01/}"
        if root.tag not in (ns+"ListBucketResult","ListBucketResult"):raise RuntimeError("INVALID_LIST")
        prefix=ns if root.tag.startswith(ns) else ""
        for item in root.findall(prefix+"Contents"):
            key=item.findtext(prefix+"Key","")
            size=int(item.findtext(prefix+"Size","-1"))
            if size<0:raise RuntimeError("INVALID_SIZE")
            age=datetime.fromisoformat(item.findtext(prefix+"LastModified","").replace("Z","+00:00"))
            group=("links" if key.startswith("clinical-temp/short-links/") else "studies" if key.startswith("clinical-temp/studies/") else "tests" if key.startswith(("clinical-temp/self-test/","clinical-temp/speed-test/")) else "videos" if key.lower().endswith(".mp4") else "pdfs" if key.lower().endswith(".pdf") else "other")
            cat=categories.setdefault(group,{"count":0,"bytes":0})
            cat["count"]+=1;cat["bytes"]+=size
            count+=1;total+=size
            if key.startswith("clinical-temp/") and now-age>timedelta(days=7):old+=1;oldbytes+=size
        truncated=root.findtext(prefix+"IsTruncated","").lower()
        if truncated=="false":break
        if truncated!="true":raise RuntimeError("INCOMPLETE_LIST")
        token=root.findtext(prefix+"NextContinuationToken","")
        if not token or token in seen:raise RuntimeError("INVALID_CURSOR")
        seen.add(token)
    else:raise RuntimeError("PAGINATION_LIMIT")
    print("R2_AGGREGATE="+json.dumps({"as_of":now.isoformat(),"count":count,"bytes":total,"older_than_7d_count":old,"older_than_7d_bytes":oldbytes,"categories":categories},sort_keys=True))
    token=os.environ.get("CLOUDFLARE_R2_API_TOKEN","").strip()
    if token:
        url="https://api.cloudflare.com/client/v4/accounts/"+cfg["CLINICAL_R2_ACCOUNT_ID"]+"/r2/buckets/"+cfg["CLINICAL_R2_BUCKET"]+"/lifecycle"
        try:
            with urllib.request.urlopen(urllib.request.Request(url,method="GET",headers={"Authorization":"Bearer "+token}),timeout=15) as r: result=json.load(r)
            rules=(result.get("result") or {}).get("rules") or []
            valid=any(x.get("enabled") is True and (x.get("conditions") or {}).get("prefix")=="clinical-temp/" and ((x.get("deleteObjectsTransition") or {}).get("condition") or {}).get("type")=="Age" and ((x.get("deleteObjectsTransition") or {}).get("condition") or {}).get("maxAge")==604800 for x in rules)
            print("R2_LIFECYCLE_7D="+str(valid and result.get("success") is True).lower())
        except Exception:print("R2_LIFECYCLE_7D=unverified")
    else:print("R2_LIFECYCLE_7D=unverified")

if __name__=="__main__":
    try:main()
    except urllib.error.HTTPError as exc:
        print("R2_AUDIT_FAILED_HTTP_"+str(exc.code));raise SystemExit(1) from None
    except Exception:
        print("R2_AUDIT_FAILED_NO_COMPLETE_LIST");raise SystemExit(1) from None
