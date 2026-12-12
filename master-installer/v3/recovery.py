"""Recovery Center preview. No patient API writes or invoice/message dispatch."""
import os, sys, json, hashlib, pathlib, tempfile, shutil, subprocess, urllib.request, urllib.parse, threading, queue, time, ssl, re, base64, hmac, ast, tkinter as tk
from datetime import datetime, timezone
from tkinter import messagebox, filedialog
ROOT=pathlib.Path(os.environ.get("ProgramData",r"C:\ProgramData"))/"DrReveloRuntime"
RAW="https://raw.githubusercontent.com/fanserick-star/recepcion-dr-revelo-updates/main/"
GITHUB="https://github.com/fanserick-star/recepcion-dr-revelo-updates/releases/download/"
WA="https://dr-revelo-whatsapp-cloud.drrevelo.workers.dev"
PRODUCTS={
 "rec":(pathlib.Path(r"C:\Recepcion Dr Revelo"),"launcher-v1/","recepcion-dr-revelo","recepcion-launcher-dr-revelo","Recepción","RecepcionLauncher.exe"),
 "hist":(pathlib.Path(r"C:\Historia Clinica Dr Revelo"),"historia-clinica/launcher-v1/","historia-clinica-dr-revelo","historia-launcher-dr-revelo","Historia Clínica","HistoriaClinicaLauncher.exe")}
PACKAGES={"rec":["fastapi>=0.110,<1","uvicorn>=0.30,<1","SQLAlchemy>=2,<2.1","python-dotenv>=1,<2","pg8000>=1.31,<2","python-multipart>=0.0.20,<1","pythonnet>=3,<4","pywebview>=5,<7"],"hist":["fastapi>=0.110,<1","uvicorn>=0.30,<1","pg8000>=1.31,<2","pywebview>=5,<7","python-dotenv>=1,<2","python-multipart>=0.0.20,<1","pythonnet>=3,<4"]}
class Stop(Exception):pass
# Possession grants access. Base64 + SHA256 detects damage, not malicious tampering.
PRIVATE_FILES={"rec":"RECEPCION_PRIVADA.drrevelo","hist":"HISTORIA_PRIVADA.drrevelo"}
PRIVATE_DIR=pathlib.Path(os.environ.get("DR_REVELO_PACKAGE_DIR",str(pathlib.Path(__file__).parent)))
ALLOWED_PRIVATE={"rec":set("DATABASE_URL HISTORIA_DATABASE_URL HISTORIA_OFFICIAL_DATABASE_URL HISTORIA_EMERGENCY_DATABASE_URL HISTORIA_NEON_TARGET HISTORIA_LAN_HOST HISTORIA_LAN_SECRET CLINICAL_DELIVERY_LAN_SECRET AZUR_BASE_URL AZUR_API_KEY AZUR_READ_API_KEY AZUR_TIPO_IVA AZUR_FORMA_PAGO MOBILE_DOCTOR_TOKEN MOBILE_RECEPTION_TOKEN AGENDA_CLOUD_BASE_URL CLINICAL_R2_ACCOUNT_ID CLINICAL_R2_BUCKET CLINICAL_R2_ACCESS_KEY_ID CLINICAL_R2_SECRET_ACCESS_KEY CLINICAL_R2_7_DAY_LIFECYCLE_CONFIRMED CLINICAL_DELIVERY_LIVE_ENABLED WHATSAPP_GRAPH_VERSION WHATSAPP_PHONE_NUMBER_ID WHATSAPP_ACCESS_TOKEN WHATSAPP_CLINICAL_ACCESS_TOKEN WHATSAPP_TEST_PHONE WHATSAPP_CLINICAL_DOCUMENT_TEMPLATE WHATSAPP_CLINICAL_VIDEO_TEMPLATE WHATSAPP_CLINICAL_LANGUAGE WHATSAPP_CLINICAL_TEMPLATES_APPROVED WHATSAPP_TEMPLATE_LANGUAGE WHATSAPP_LANGUAGE_CITA_AGENDADA WHATSAPP_LANGUAGE_RECORDATORIO_CITA WHATSAPP_LANGUAGE_RECORDATORIO_HOY WHATSAPP_HEADER_IMAGE_ID WHATSAPP_TEMPLATE_CITA_AGENDADA WHATSAPP_TEMPLATE_RECORDATORIO_CITA WHATSAPP_TEMPLATE_RECORDATORIO_HOY WHATSAPP_TEMPLATE_RECORDATORIO_CITA_LOGO WHATSAPP_RECORDATORIO_CITA_LOGO_ENABLED WHATSAPP_PREVIOUS_DAY_TIME WHATSAPP_TODAY_HOURS_BEFORE WHATSAPP_POLL_SECONDS WHATSAPP_AUTO_CITA_AGENDADA WHATSAPP_AUTO_RECORDATORIO_CITA WHATSAPP_AUTO_RECORDATORIO_HOY WHATSAPP_APPROVED_CITA_AGENDADA WHATSAPP_APPROVED_RECORDATORIO_CITA WHATSAPP_APPROVED_RECORDATORIO_HOY WHATSAPP_CLOUD_MODE WHATSAPP_ENABLED".split()),"hist":set("HISTORIA_DATABASE_URL HISTORIA_OFFICIAL_DATABASE_URL HISTORIA_EMERGENCY_DATABASE_URL HISTORIA_NEON_TARGET HISTORIA_SYNC_ENABLED HISTORIA_LAN_SECRET CLINICAL_DELIVERY_LAN_SECRET".split())}

def url_allowed(url, prefix):
    if not isinstance(url,str) or not url.startswith(prefix) or any(c in url for c in ("\r","\n","\\")):raise Stop("Origen de descarga no autorizado")
def get(url, body=None, timeout=25):
    req=urllib.request.Request(url, data=None if body is None else json.dumps(body).encode(),headers={"User-Agent":"DrReveloRecovery/3.0","Cache-Control":"no-cache","Content-Type":"application/json"})
    with urllib.request.urlopen(req,timeout=timeout) as r:return json.loads(r.read(2*1024*1024))
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):return None
def authenticated_get(url,headers):
    if urllib.parse.urlsplit(url).scheme!="https":raise Stop("Se requiere HTTPS")
    req=urllib.request.Request(url,headers=headers,method="GET")
    with urllib.request.build_opener(NoRedirect()).open(req,timeout=20) as r:
        raw=r.read(2*1024*1024+1)
        if len(raw)>2*1024*1024:raise Stop("Respuesta excede el límite")
        return json.loads(raw)
def download(url,path,digest,prefix):
    url_allowed(url,prefix)
    if not re.fullmatch(r"[0-9a-f]{64}",str(digest)):raise Stop("SHA-256 ausente o inválido")
    path.parent.mkdir(parents=True,exist_ok=True)
    h=hashlib.sha256()
    with urllib.request.urlopen(url,timeout=120) as r,path.open("xb") as f:
        while b:=r.read(1024*1024):h.update(b);f.write(b)
    if not hmac.compare_digest(h.hexdigest(),digest):raise Stop("SHA-256 no coincide")
def safe_path(root,name):
    if not isinstance(name,str) or not re.fullmatch(r"[A-Za-z0-9_. /-]+",name):raise Stop("Ruta de canal inválida")
    parts=name.split("/")
    if any(x in ("",".","..") or x.endswith(("."," ")) or re.match(r"(?i)^(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\.|$)",x) for x in parts):raise Stop("Ruta de canal insegura")
    if parts[0].lower() in {".env",".venv","data","backups","backup","logs"}:raise Stop("Ruta privada protegida")
    return root.joinpath(*parts)
def env_read(path):
    out={}
    if path.is_file():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k,v=line.split("=",1);out[k.strip()]=v.strip().strip('"').strip("'")
    return out
def run(args):
    result=subprocess.run([str(x) for x in args],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=900)
    if result.returncode not in (0,3010):raise Stop("Un instalador o dependencia devolvió un error")
def destination(value, expected):
    p=urllib.parse.urlsplit(value)
    if p.scheme not in ("postgres","postgresql") or not p.hostname or not p.hostname.endswith(".neon.tech") or not p.username or not p.password or not p.path.strip("/"):raise Stop("Conexión Neon inválida")
    if not any(p.hostname.split(".")[0] in (ep,ep+"-pooler") for ep in expected):raise Stop("Neon no corresponde al proyecto esperado")
def validated_config(role,config):
    if role not in ALLOWED_PRIVATE or not isinstance(config,dict) or not config or set(config)-ALLOWED_PRIVATE[role]:raise Stop("Configuración privada incompatible")
    for k,v in config.items():
        if not isinstance(v,str) or not v or len(v)>16000 or any(c in v for c in ("\x00","\r","\n")) or "\u0024{" in v:raise Stop("Valor privado incompatible")
    history=("ep-sweet-mud-arlsk7qa","ep-noisy-paper-arf28291")
    destination(config.get("HISTORIA_DATABASE_URL",""),history)
    if role=="rec":destination(config.get("DATABASE_URL",""),("ep-shiny-scene-a66ta52d",))
    if config.get("HISTORIA_OFFICIAL_DATABASE_URL"):destination(config["HISTORIA_OFFICIAL_DATABASE_URL"],history[:1])
    if config.get("HISTORIA_EMERGENCY_DATABASE_URL"):destination(config["HISTORIA_EMERGENCY_DATABASE_URL"],history[1:])
    return dict(config)
def capture_config(role,source):
    from dotenv import dotenv_values
    if not source.is_file():raise Stop("No se encontró el .env local de "+PRODUCTS[role][4])
    parsed=dotenv_values(source,interpolate=False,encoding="utf-8-sig")
    config={k:v for k,v in parsed.items() if k in ALLOWED_PRIVATE[role] and v}
    return validated_config(role,config)
def create_private(role,folder,source=None):
    source=source or PRODUCTS[role][0]/".env"
    config=capture_config(role,source)
    content=json.dumps({"schema":1,"product":"dr-revelo-private-config","role":role,"config":config},sort_keys=True,ensure_ascii=False,separators=(",",":")).encode("utf-8")
    envelope=json.dumps({"payload":base64.b64encode(content).decode(),"sha256":hashlib.sha256(content).hexdigest()},separators=(",",":")).encode()
    target=folder/PRIVATE_FILES[role]
    if target.exists():raise Stop("Ya existe el paquete privado de esta estación; utiliza una carpeta nueva")
    with target.open("xb") as f:f.write(envelope);f.flush();os.fsync(f.fileno())
    return target
def read_private(role,folder):
    path=folder/PRIVATE_FILES[role]
    if not path.is_file() or path.stat().st_size>512*1024:raise Stop("Paquete privado ausente o inválido")
    try:
        envelope=json.loads(path.read_bytes())
        content=base64.b64decode(envelope["payload"],validate=True)
        if not hmac.compare_digest(hashlib.sha256(content).hexdigest(),envelope["sha256"]):raise Stop("Paquete privado dañado")
        obj=json.loads(content)
        if obj.get("schema")!=1 or obj.get("role")!=role or obj.get("product")!="dr-revelo-private-config":raise Stop("Paquete privado de otra estación")
        return validated_config(role,obj["config"])
    except Stop:raise
    except Exception:raise Stop("Paquete privado ilegible") from None
def private_config_for(roles,folder):
    present=[(folder/PRIVATE_FILES[r]).is_file() for r in roles]
    if any(present) and not all(present):raise Stop("Falta el paquete privado de una estación. No se instaló nada.")
    if not any(present):return {r:{} for r in roles}
    return {r:read_private(r,folder) for r in roles}
def install_env(config):
    cfg=dict(config)
    if "DATABASE_URL" in cfg:cfg.update(WHATSAPP_ENABLED="0",WHATSAPP_CLOUD_MODE="1",AZUR_LIVE_EMISSION="0")
    if "DATABASE_URL" not in cfg and cfg:cfg["HISTORIA_SYNC_ENABLED"]="1"
    def quote(v):return '"'+v.replace("\\","\\\\").replace('"','\\"')+'"'
    return "".join(k+"="+quote(v)+"\n" for k,v in sorted(cfg.items()))
def channels(role):
    root,folder,product,launcher_product,label,exe=PRODUCTS[role]
    app=get(RAW+folder+"app-channel.json");launcher=get(RAW+folder+"launcher-channel.json")
    if app.get("product")!=product or launcher.get("product")!=launcher_product:raise Stop("Canal oficial incompatible")
    v=lambda x:tuple(map(int,x.split(".")))
    if v(launcher["latestVersion"])<v(app["minimumLauncher"]):raise Stop("Launcher no compatible")
    if not app.get("files") or len(app["files"])>2000:raise Stop("Manifiesto inválido")
    return app,launcher
def setup(role,config,log):
    root,folder,product,lp,label,exe=PRODUCTS[role]
    if root.exists():raise Stop(label+": la carpeta ya existe. Usa Reparar; no se sobrescriben datos.")
    app,launcher=channels(role)
    if config:validated_config(role,config)
    if not config:log(label+" · modalidad pública, sin conexión privada")
    log(label+" · descargando "+app["appVersion"])
    stage=pathlib.Path(tempfile.mkdtemp(prefix="DrRevelo-stage-",dir=root.parent))
    committed=False
    try:
        seen=set()
        for entry in app["files"]:
            name=entry["path"];dst=safe_path(stage,name)
            if name.lower() in seen:raise Stop("Ruta duplicada")
            seen.add(name.lower())
            download(entry["url"],dst,entry["sha256"],RAW.rsplit("main/",1)[0])
        if not (stage/"app.py").is_file():raise Stop("Falta app.py")
        # Install environment at final location: Windows venvs are not portable.
        with tempfile.TemporaryDirectory() as tmp:
            installer=pathlib.Path(tmp)/"launcher.exe"
            download(launcher["installerUrl"],installer,launcher["installerSha256"],GITHUB)
            if config:(stage/".env").write_text(install_env(config),encoding="utf-8")
            stage.rename(root);committed=True
            run([sys.executable,"-m","venv",root/".venv"])
            python=root/".venv/Scripts/python.exe"
            run([python,"-m","pip","install","--disable-pip-version-check",*PACKAGES[role]])
            if (root/"requirements.txt").is_file():run([python,"-m","pip","install","-r",root/"requirements.txt"])
            run([python,"-m","pip","check"])
            run([installer,"/VERYSILENT","/SUPPRESSMSGBOXES","/NORESTART","/SP-"])
        log(label+" · archivos instalados; diagnóstico siguiente")
    finally:
        if not committed:shutil.rmtree(stage,ignore_errors=True)
        # After commit never remove a tree that might contain user data.
def repair(role,log):
    root,folder,product,lp,label,exe=PRODUCTS[role]
    if not (root/"app.py").is_file():raise Stop("No hay instalación base válida; no se sobrescribe una carpeta incompleta")
    _,launcher=channels(role)
    with tempfile.TemporaryDirectory() as tmp:
        f=pathlib.Path(tmp)/"launcher.exe";download(launcher["installerUrl"],f,launcher["installerSha256"],GITHUB)
        run([f,"/VERYSILENT","/SUPPRESSMSGBOXES","/NORESTART","/SP-"])
    log(label+" · launcher reparado; actualización de la aplicación se delega al launcher oficial.")
def probe(role,log):
    root,_,_,_,label,_=PRODUCTS[role];cfg=env_read(root/".env")
    log("— "+label+" —")
    if not cfg:log("PENDIENTE · configuración privada (no abrir para uso clínico)");return
    python=root/".venv/Scripts/python.exe"
    def check(name,fn):
        try:log(("OK" if fn() else "PENDIENTE")+" · "+name)
        except Exception:log("NO VERIFICADO · "+name)
    def sql(key):
        u=cfg.get(key)
        if not u or not python.is_file():return False
        p=urllib.parse.urlsplit(u)
        if not p.hostname or not p.hostname.endswith(".neon.tech"):return False
        code="import os,ssl,urllib.parse;from pg8000 import dbapi;p=urllib.parse.urlsplit(os.environ['DR_TEST']);c=dbapi.connect(user=urllib.parse.unquote(p.username),password=urllib.parse.unquote(p.password),host=p.hostname,port=p.port or 5432,database=p.path[1:],ssl_context=ssl.create_default_context(),timeout=12);q=c.cursor();q.execute('SELECT 1');assert q.fetchone()[0]==1;c.close()"
        return subprocess.run([str(python),"-c",code],env={**os.environ,"DR_TEST":u},stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=25).returncode==0
    if role=="rec":
        check("Neon Recepción",lambda:sql("DATABASE_URL"))
        check("Neon puente Historia",lambda:sql("HISTORIA_DATABASE_URL"))
        check("WhatsApp portal (disponibilidad, no envío)",lambda:get(WA+"/clinical/study/status").get("enabled") is True)
        def r2():
            needed=("CLINICAL_R2_ACCOUNT_ID","CLINICAL_R2_BUCKET","CLINICAL_R2_ACCESS_KEY_ID","CLINICAL_R2_SECRET_ACCESS_KEY")
            if not all(cfg.get(k) for k in needed) or cfg["CLINICAL_R2_BUCKET"]!="dr-revelo-clinical-2026" or not re.fullmatch(r"[a-fA-F0-9]{32}",cfg["CLINICAL_R2_ACCOUNT_ID"]):return False
            host=cfg["CLINICAL_R2_ACCOUNT_ID"]+".r2.cloudflarestorage.com"
            path="/"+cfg["CLINICAL_R2_BUCKET"];qs="list-type=2&max-keys=1"
            stamp=datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ");day=stamp[:8];scope=day+"/auto/s3/aws4_request"
            payload=hashlib.sha256(b"").hexdigest()
            signed="host;x-amz-content-sha256;x-amz-date"
            canonical=f"GET\n{path}\n{qs}\nhost:{host}\nx-amz-content-sha256:{payload}\nx-amz-date:{stamp}\n\n{signed}\n{payload}"
            to_sign=f"AWS4-HMAC-SHA256\n{stamp}\n{scope}\n{hashlib.sha256(canonical.encode()).hexdigest()}"
            sign=lambda k,v:hmac.digest(k,v.encode(),"sha256")
            key=sign(sign(sign(sign(("AWS4"+cfg["CLINICAL_R2_SECRET_ACCESS_KEY"]).encode(),day),"auto"),"s3"),"aws4_request")
            sig=hmac.new(key,to_sign.encode(),hashlib.sha256).hexdigest()
            auth=f"AWS4-HMAC-SHA256 Credential={cfg['CLINICAL_R2_ACCESS_KEY_ID']}/{scope}, SignedHeaders={signed}, Signature={sig}"
            request=urllib.request.Request("https://"+host+path+"?"+qs,headers={"Host":host,"x-amz-date":stamp,"x-amz-content-sha256":payload,"Authorization":auth},method="GET")
            with urllib.request.build_opener(NoRedirect()).open(request,timeout=20) as response:return response.status==200
        check("Cloudflare R2 (listado privado)",r2)
        def agenda():
            url=cfg.get("AGENDA_CLOUD_BASE_URL") or "https://fanserick-star.github.io/recepcion-dr-revelo-updates/"
            if not url.startswith("https://"):return False
            with urllib.request.urlopen(url,timeout=12) as res:return res.status==200
        check("Agenda web (disponibilidad)",agenda)
        def azur():
            key=cfg.get("AZUR_READ_API_KEY","");base=cfg.get("AZUR_BASE_URL","").rstrip("/")
            p=urllib.parse.urlsplit(base)
            if not key or p.scheme!="https" or not p.hostname or p.username or p.password or p.query or p.fragment:return False
            # Same fixed read-only resource used by Reception. Response is never logged or saved.
            base=urllib.parse.urlunsplit((p.scheme,p.netloc,"","",""))
            result=authenticated_get(base+"/plataforma/api/v2/facturas?limite=1",{"X-Api-Key":key,"Accept":"application/json"})
            return result.get("ok") is True and isinstance(result.get("datos"),(dict,list))
        check("AZUR consulta autenticada (sin emitir)",azur)
        def meta():
            token=cfg.get("WHATSAPP_CLINICAL_ACCESS_TOKEN","");phone=cfg.get("WHATSAPP_PHONE_NUMBER_ID","");version=cfg.get("WHATSAPP_GRAPH_VERSION","")
            if not token or not re.fullmatch(r"[0-9]{8,32}",phone) or not re.fullmatch(r"v[0-9]{2,3}\.[0-9]+",version):return False
            x=authenticated_get("https://graph.facebook.com/"+version+"/"+phone+"?fields=id",{"Authorization":"Bearer "+token})
            return x.get("id")==phone
        check("Meta WhatsApp (credencial y número, sin enviar)",meta)
        log("PENDIENTE · aprobación de plantillas y confirmación de entrega real.")
    else:check("Neon Historia Clínica",lambda:sql("HISTORIA_DATABASE_URL"))
    for k,label2 in (("HISTORIA_OFFICIAL_DATABASE_URL","Neon Historia oficial"),("HISTORIA_EMERGENCY_DATABASE_URL","Neon Historia emergencia")):
        if cfg.get(k):check(label2,lambda k=k:sql(k))
        else:log("PENDIENTE · "+label2+" no configurado para esta estación")
    check("VLC instalado",lambda:bool(shutil.which("vlc") or pathlib.Path(r"C:\Program Files\VideoLAN\VLC\vlc.exe").is_file() or pathlib.Path(r"C:\Program Files (x86)\VideoLAN\VLC\vlc.exe").is_file()))
    check("FFmpeg disponible en PATH",lambda:bool(shutil.which("ffmpeg")))
    log("PENDIENTE · verificación física de impresión, TV y WebView2.")
    if role=="hist":log("MANUAL · El doctor instala su certificado original y contraseña desde Firma electrónica.")
    log("PENDIENTE · respaldo de originales, sincronización real y LAN; no se declaran recuperados.")
TV_LOCAL="http://127.0.0.1:8899"
def tv_get(path):
    # Never proxy local TV requests; only read the documented local endpoints.
    if path not in ("/api/status","/api/tv/discovery","/TV-APK/manifest","/api/tv/apk/status","/api/tv/presentation-status"):raise Stop("Consulta TV no permitida")
    with urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect()).open(TV_LOCAL+path,timeout=5) as r:
        return json.loads(r.read(65536))
def tv_addresses(value):
    import ipaddress
    p=urllib.parse.urlsplit(value)
    if p.scheme!="http" or p.port!=8899 or p.path!="/TV" or p.username or p.password or p.query or p.fragment:raise Stop("Dirección TV inválida")
    ip=ipaddress.IPv4Address(p.hostname or "")
    if not any(ip in ipaddress.ip_network(n) for n in ("10.0.0.0/8","172.16.0.0/12","192.168.0.0/16")):raise Stop("Recepción no tiene dirección LAN privada utilizable")
    base="http://"+str(ip)+":8899"
    return base+"/TV",base+"/TV-APK"
def tv_install_info():
    discovery=tv_get("/api/tv/discovery");status=tv_get("/api/status")
    if discovery.get("service")!="dr-revelo-tv" or status.get("ok") is not True:raise Stop("Abre Recepción y activa la pantalla TV antes de continuar")
    display,apk=tv_addresses(status["tv_url"])
    out={"display":display,"apk":apk,"apk_ok":False,"version":"","fresh":False,"seen":bool(status.get("tv_online"))}
    try:
        manifest=tv_get("/TV-APK/manifest")
        installed=PRODUCTS["rec"][0]/"dr-revelo-tv.apk"
        if manifest.get("available") is True and installed.is_file() and 0<installed.stat().st_size<=20_000_000:
            digest=hashlib.sha256(installed.read_bytes()).hexdigest()
            app,_=channels("rec")
            entries=[x for x in app["files"] if x.get("path")=="dr-revelo-tv.apk"]
            if len(entries)==1 and digest==manifest.get("sha256")==entries[0].get("sha256"):
                out.update(apk_ok=True,version=str(manifest.get("version_name","")),digest=digest)
        report=tv_get("/api/tv/apk/status")
        out["fresh"]=bool(report.get("installed_version"))
        out["reported_version"]=str(report.get("installed_version",""))
    except Exception:pass
    return out
def tv_export_apk(folder,info):
    if not info.get("apk_ok"):raise Stop("APK sin verificación del canal oficial")
    src=PRODUCTS["rec"][0]/"dr-revelo-tv.apk"
    if src.stat().st_size>20_000_000:raise Stop("APK demasiado grande")
    data=src.read_bytes()
    if hashlib.sha256(data).hexdigest()!=info["digest"]:raise Stop("El APK cambió; vuelve a comprobar")
    dest=folder/"dr-revelo-tv.apk"
    if dest.exists():raise Stop("Ya existe un APK en la carpeta; elige otra")
    with dest.open("xb") as f:f.write(data)
    return dest
def verify_backup(path,log):
    import sqlite3
    files=list(path.rglob("*.db"))+list(path.rglob("*.sqlite"))+list(path.rglob("*.sqlite3"))
    if not files:raise Stop("No se encontraron bases SQLite en el respaldo seleccionado")
    for i,f in enumerate(files[:100],1):
        with sqlite3.connect(f.resolve().as_uri()+"?mode=ro",uri=True,timeout=5) as db:
            result=db.execute("PRAGMA quick_check").fetchall()
        log(("OK" if result==[("ok",)] else "REVISAR")+" · base "+str(i))
    log("Verificación sin restaurar: falta manifiesto cifrado y política de reconciliación para restauración automática.")
def main():
    win=tk.Tk();win.title("Consultorio Dr. Armando Revelo · Recuperación 3.0");win.geometry("820x800");win.minsize(700,700);win.configure(bg="#f0f5f8")
    events=queue.Queue();busy=False
    tk.Label(win,text="CENTRO DE INSTALACIÓN Y RECUPERACIÓN",font=("Segoe UI",10,"bold"),fg="#247b83",bg="#f0f5f8").pack(pady=(18,2))
    tk.Label(win,text="Consultorio Dr. Armando Revelo",font=("Segoe UI",22,"bold"),fg="#173b54",bg="#f0f5f8").pack()
    tk.Label(win,text="Instalación segura · canales oficiales · diagnóstico sin operaciones clínicas",font=("Segoe UI",10),bg="#f0f5f8",fg="#526b7b").pack(pady=(2,14))
    cards=tk.Frame(win,bg="#f0f5f8");cards.pack(fill="x",padx=22);cards.columnconfigure((0,1),weight=1)
    output=tk.Text(win,height=10,bg="white",fg="#173b54",font=("Consolas",10),relief="flat",wrap="word",state="disabled")
    def log(msg):
        events.put(("log",msg))
        try:
            logs=ROOT/"logs";logs.mkdir(parents=True,exist_ok=True)
            with (logs/"recovery-v3-status.log").open("a",encoding="utf-8") as f:f.write(datetime.now().isoformat(timespec="seconds")+" "+msg+"\n")
        except OSError:pass
    def package_state():return any((PRIVATE_DIR/f).exists() for f in PRIVATE_FILES.values())
    def start(mode):
        nonlocal busy
        if busy:return
        if mode=="backup":
            p=filedialog.askdirectory(title="Seleccionar carpeta de respaldo (solo lectura)")
            if not p:return
        elif mode=="private":
            if not messagebox.askokcancel("Preparar paquete privado","Copia las configuraciones locales al medio que elijas. Quien obtenga estos archivos podrá recuperar las credenciales sin contraseña. Usa un medio privado fuera de carpetas sincronizadas y no los compartas. No se copian pacientes ni estudios. ¿Continuar?"):return
            p=filedialog.askdirectory(title="Seleccionar medio privado de recuperación")
            if not p:return
        else:p=None
        if mode in ("rec","hist","both") and not package_state():
            if not messagebox.askokcancel("Instalación pública","No hay paquetes privados junto al EXE. Se instalarán los programas sin credenciales; no quedarán listos para uso clínico. ¿Continuar?"):return
        if mode=="repair" and not messagebox.askokcancel("Reparar","Cierra ambos programas antes de reparar sus launchers. No se reemplazarán bases. ¿Continuar?"):return
        busy=True
        def job():
            try:
                if mode in ("rec","hist","both"):
                    roles=("rec","hist") if mode=="both" else (mode,)
                    if any(PRODUCTS[r][0].exists() for r in roles):raise Stop("Ya hay una carpeta de instalación. Usa Reparar.")
                    cfg=private_config_for(roles,PRIVATE_DIR)
                    if not any(cfg.values()) and package_state():raise Stop("No se encontró el paquete de la estación elegida")
                    log("Configuración privada local detectada; sin códigos ni activación remota." if any(cfg.values()) else "Instalación pública: sin credenciales.")
                    for r in roles:setup(r,cfg[r],log);probe(r,log)
                elif mode=="repair":
                    for r in PRODUCTS:
                        if PRODUCTS[r][0].exists():repair(r,log);probe(r,log)
                elif mode=="private":
                    available=[r for r in PRODUCTS if (PRODUCTS[r][0]/".env").is_file()]
                    if not available:raise Stop("No hay configuración local para preparar")
                    for r in available:
                        create_private(r,pathlib.Path(p))
                        log("Paquete privado creado · "+PRODUCTS[r][4])
                    log("Guarda los paquetes junto al EXE en tu medio privado. No se subieron a Internet.")
                elif mode=="tv":
                    if not PRODUCTS["rec"][0].is_dir():raise Stop("Instala Recepción primero")
                    info=tv_install_info()
                    events.put(("tv",info))
                    log("OK · servicio TV de Recepción localizado; instalación física de la nueva pantalla pendiente")
                elif mode=="backup":verify_backup(pathlib.Path(p),log)
                else:
                    for r in PRODUCTS:probe(r,log)
                log("Proceso terminado. Revisa los estados pendientes antes de utilizar el consultorio.")
            except Stop as e:log("DETENIDO · "+str(e))
            except Exception as e:log("DETENIDO · "+type(e).__name__+" (detalle privado omitido)")
            finally:events.put(("done",None))
        threading.Thread(target=job,daemon=True).start()
    options=[("Instalar Recepción","PC de secretaría","rec"),("Instalar Historia Clínica","PC del doctor","hist"),("Instalar ambos","Instalación completa","both"),("Reparar instalación","Conserva bases y configuración","repair"),("Verificar respaldo","Solo lectura · restauración pendiente","backup"),("Diagnóstico integral","Comprueba conexiones","diag"),("Preparar paquete privado","Desde una PC autorizada · sin códigos","private"),("Instalar o cambiar TV","Android / Google TV o navegador","tv")]
    buttons=[]
    for i,(title,desc,mode) in enumerate(options):
        b=tk.Button(cards,text=title+"\n"+desc,font=("Segoe UI",11),bg="white",fg="#173b54",activebackground="#d8eeef",relief="flat",bd=0,pady=12,command=lambda m=mode:start(m));b.grid(row=i//2,column=i%2,sticky="ew",padx=5,pady=5);buttons.append(b)
    output.pack(fill="both",expand=True,padx=27,pady=14)
    tk.Label(win,text="PREVISUALIZACIÓN V3 · No habilita servicios sin verificar",bg="#f0f5f8",fg="#8b602c").pack(pady=(0,12))
    def tv_window(info):
        dialog=tk.Toplevel(win);dialog.title("Instalar o cambiar televisor");dialog.geometry("710x550");dialog.configure(bg="#f0f5f8")
        dialog.transient(win)
        tk.Label(dialog,text="Conectar una pantalla nueva",font=("Segoe UI",19,"bold"),fg="#173b54",bg="#f0f5f8").pack(pady=(18,8))
        def label(t):tk.Label(dialog,text=t,wraplength=650,justify="left",fg="#173b54",bg="#f0f5f8",font=("Segoe UI",10)).pack(anchor="w",padx=22,pady=5)
        def urlbox(value):
            frame=tk.Frame(dialog,bg="#f0f5f8");frame.pack(fill="x",padx=22,pady=3)
            var=tk.StringVar(value=value);tk.Entry(frame,textvariable=var,state="readonly",font=("Consolas",11)).pack(side="left",fill="x",expand=True)
            def copy():dialog.clipboard_clear();dialog.clipboard_append(value);dialog.update()
            tk.Button(frame,text="Copiar",command=copy).pack(side="right",padx=5)
        label("1. Cierra la aplicación de la TV anterior. Conecta la nueva TV a la misma red privada que Recepción. No hace falta usar la marca anterior.")
        label("2. Android TV / Google TV: abre la dirección de instalación en el navegador o utiliza un USB.")
        if info.get("apk_ok"):
            urlbox(info["apk"]);label("APK piloto verificado · versión "+info["version"]+". Confirma la instalación en la TV; vuelve a desactivar fuentes desconocidas.")
            def export():
                folder=filedialog.askdirectory(parent=dialog,title="Elegir USB o carpeta de la APK")
                if folder:
                    try:tv_export_apk(pathlib.Path(folder),info);messagebox.showinfo("APK","APK verificada copiada. Instálala en la TV.",parent=dialog)
                    except Exception:messagebox.showerror("APK","No se pudo copiar sin sobrescribir; vuelve a verificar o elige otra carpeta.",parent=dialog)
            tk.Button(dialog,text="Copiar APK verificada a USB",command=export).pack(anchor="w",padx=22)
        else:label("APK no verificada en el canal oficial. Actualiza Recepción o utiliza el navegador.")
        label("3. Abre Dr. Revelo TV e introduce la dirección de Recepción. En otras Smart TV utiliza un navegador compatible; si no existe, un dispositivo Android TV externo.")
        urlbox(info["display"])
        label("4. En Recepción, comprueba conexión, publicidad, volumen, voz y campana en modo de pruebas sin pacientes. La reproducción nativa o la superposición dependen del televisor.")
        status=tk.StringVar(value="Estado: "+("hay una pantalla conectada; no se ha identificado cuál" if info.get("seen") else "esperando conexión"))
        tk.Label(dialog,textvariable=status,wraplength=650,fg="#247b83",bg="#f0f5f8").pack(pady=7)
        def check():
            try:
                st=tv_get("/api/status");apk=tv_get("/api/tv/apk/status")
                status.set("Estado: "+("pantalla detectada" if st.get("tv_online") else "sin pantalla detectada")+(" · APK "+str(apk.get("installed_version")) if apk.get("installed_version") else "")+"; confirma físicamente que es la nueva TV.")
            except Exception:status.set("Recepción no responde. Revisa red y panel de TV.")
        tk.Button(dialog,text="Comprobar conexión",command=check).pack()
        tk.Button(dialog,text="Cerrar",command=dialog.destroy).pack(pady=8)
    def poll():
        nonlocal busy
        while not events.empty():
            kind,data=events.get()
            if kind=="log":output.configure(state="normal");output.insert("end",data+"\n");output.see("end");output.configure(state="disabled")
            elif kind=="tv":tv_window(data)
            elif kind=="done":busy=False
        for b in buttons:b.configure(state="disabled" if busy else "normal")
        win.after(150,poll)
    def close():
        if busy:messagebox.showwarning("Proceso activo","No cierres el centro durante una instalación.")
        else:win.destroy()
    win.protocol("WM_DELETE_WINDOW",close);poll();win.mainloop()
if __name__=="__main__":main()
