"""Recovery Center preview. No patient API writes or invoice/message dispatch."""
import os, sys, json, hashlib, pathlib, tempfile, shutil, subprocess, urllib.request, urllib.parse, threading, queue, time, ssl, re, base64, hmac, ast, tkinter as tk
from datetime import datetime, timezone
from tkinter import messagebox, filedialog
ROOT=pathlib.Path(os.environ.get("ProgramData",r"C:\ProgramData"))/"DrReveloRuntime"
RAW="https://raw.githubusercontent.com/fanserick-star/recepcion-dr-revelo-updates/main/"
GITHUB="https://github.com/fanserick-star/recepcion-dr-revelo-updates/releases/download/"
ENROLL="https://dr-revelo-enrollment.drrevelo.workers.dev"
WA="https://dr-revelo-whatsapp-cloud.drrevelo.workers.dev"
PRODUCTS={
 "rec":(pathlib.Path(r"C:\Recepcion Dr Revelo"),"launcher-v1/","recepcion-dr-revelo","recepcion-launcher-dr-revelo","Recepción","RecepcionLauncher.exe"),
 "hist":(pathlib.Path(r"C:\Historia Clinica Dr Revelo"),"historia-clinica/launcher-v1/","historia-clinica-dr-revelo","historia-launcher-dr-revelo","Historia Clínica","HistoriaClinicaLauncher.exe")}
PACKAGES={"rec":["fastapi>=0.110,<1","uvicorn>=0.30,<1","SQLAlchemy>=2,<2.1","python-dotenv>=1,<2","pg8000>=1.31,<2","python-multipart>=0.0.20,<1","pythonnet>=3,<4","pywebview>=5,<7"],"hist":["fastapi>=0.110,<1","uvicorn>=0.30,<1","pg8000>=1.31,<2","pywebview>=5,<7","python-dotenv>=1,<2","python-multipart>=0.0.20,<1","pythonnet>=3,<4"]}
class Stop(Exception):pass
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
def fetch_config(role,log,approval):
    # Require scoped protocol before requesting any private material.
    health=get(ENROLL+"/health")
    if health.get("role_scoped_version")!=3 or not health.get("configured"):raise Stop("Activación V3 aún no habilitada; no se descargaron credenciales")
    from cryptography.hazmat.primitives.asymmetric import rsa,padding
    from cryptography.hazmat.primitives import hashes,padding as pad
    from cryptography.hazmat.primitives.ciphers import Cipher,algorithms,modes
    key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
    pub=key.public_key().public_numbers()
    enc=lambda n:base64.urlsafe_b64encode(n.to_bytes((n.bit_length()+7)//8,"big")).decode().rstrip("=")
    ticket=get(ENROLL+"/enroll",{"pc":os.environ.get("COMPUTERNAME","PC"),"role":role,"public_key":{"n":enc(pub.n),"e":enc(pub.e)}})
    if not re.fullmatch(r"[0-9a-f]{16}",ticket.get("ticket","")) or not re.fullmatch(r"\d{6}",ticket.get("code","")):raise Stop("Ticket inválido")
    approval(ticket["ticket"],ticket["code"])
    deadline=time.monotonic()+880
    while time.monotonic()<deadline:
        p=get(ENROLL+"/poll",{"ticket":ticket["ticket"],"token":ticket["token"]})
        if p.get("status")=="approved":break
        if p.get("status")!="pending":raise Stop("Activación no disponible")
        time.sleep(3)
    else:raise Stop("Autorización vencida")
    if p.get("ticket")!=ticket["ticket"] or p.get("format")!="DRRV2-RSAOAEP256-AESCBC-HMAC256":raise Stop("Formato de autorización inválido")
    dec=lambda s:base64.b64decode(s,validate=True)
    material=key.decrypt(dec(p["wrapped_key"]),padding.OAEP(mgf=padding.MGF1(hashes.SHA256()),algorithm=hashes.SHA256(),label=None))
    signed="|".join(p[k] for k in ("ticket","wrapped_key","iv","ciphertext")).encode()
    if len(material)!=64 or not hmac.compare_digest(hmac.digest(material[32:],signed,"sha256"),dec(p["mac"])):raise Stop("Autorización no íntegra")
    decryptor=Cipher(algorithms.AES(material[:32]),modes.CBC(dec(p["iv"]))).decryptor()
    unpad=pad.PKCS7(128).unpadder();plain=unpad.update(decryptor.update(dec(p["ciphertext"]))+decryptor.finalize())+unpad.finalize()
    lines=plain.decode().splitlines()
    if not lines or lines[0]!="DR_REVELO_CONFIG_V2":raise Stop("Configuración inválida")
    result={"rec":{},"hist":{}};section=None
    for line in lines[1:]:
        if line in ("[RECEPTION]","[HISTORIA]"):section="rec" if line=="[RECEPTION]" else "hist"
        elif line and section:
            k,v=line.split("=",1)
            if not re.fullmatch(r"[A-Z][A-Z0-9_]*",k) or not v or "\x00" in v:raise Stop("Configuración inválida")
            result[section][k]=v
    if role!="both" and result["hist" if role=="rec" else "rec"]:raise Stop("El servidor devolvió permisos de otra estación")
    return result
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
    if not config.get("HISTORIA_DATABASE_URL") or (role=="rec" and not config.get("DATABASE_URL")):raise Stop("Faltan conexiones privadas")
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
            (stage/".env").write_text("".join(k+"="+v+"\n" for k,v in config.items()),encoding="utf-8")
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
    if not cfg:log("PENDIENTE · configuración privada");return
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
    log("PENDIENTE · verificación física de impresión, TV, certificado y WebView2.")
    log("PENDIENTE · respaldo de originales, certificado, sincronización real y LAN; no se declaran recuperados.")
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
    win=tk.Tk();win.title("Consultorio Dr. Armando Revelo · Recuperación 3.0");win.geometry("820x710");win.minsize(700,620);win.configure(bg="#f0f5f8")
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
    def approve(ticket,code):events.put(("approve",(ticket,code)))
    def start(mode):
        nonlocal busy
        if busy:return
        if mode=="backup":
            p=filedialog.askdirectory(title="Seleccionar carpeta de respaldo (solo lectura)")
            if not p:return
        else:p=None
        if mode in ("rec","hist","both") and not messagebox.askokcancel("Instalar","Solo se instalará en carpetas nuevas. La activación requiere autorización administrativa. ¿Continuar?"):return
        if mode=="repair" and not messagebox.askokcancel("Reparar","Cierra ambos programas antes de reparar sus launchers. No se reemplazarán bases. ¿Continuar?"):return
        busy=True
        def job():
            try:
                if mode in ("rec","hist","both"):
                    roles=("rec","hist") if mode=="both" else (mode,)
                    if any(PRODUCTS[r][0].exists() for r in roles):raise Stop("Ya hay una carpeta de instalación. Usa Reparar.")
                    cfg=fetch_config(mode,log,approve)
                    for r in roles:setup(r,cfg[r],log);probe(r,log)
                elif mode=="repair":
                    for r in PRODUCTS:
                        if PRODUCTS[r][0].exists():repair(r,log);probe(r,log)
                elif mode=="backup":verify_backup(pathlib.Path(p),log)
                else:
                    for r in PRODUCTS:probe(r,log)
                log("Proceso terminado. Revisa los estados pendientes antes de utilizar el consultorio.")
            except Stop as e:log("DETENIDO · "+str(e))
            except Exception as e:log("DETENIDO · "+type(e).__name__+" (detalle privado omitido)")
            finally:events.put(("done",None))
        threading.Thread(target=job,daemon=True).start()
    options=[("Instalar Recepción","PC de secretaría","rec"),("Instalar Historia Clínica","PC del doctor","hist"),("Instalar ambos","Instalación completa","both"),("Reparar instalación","Conserva bases y configuración","repair"),("Verificar respaldo","Solo lectura · restauración pendiente","backup"),("Diagnóstico integral","Comprueba conexiones","diag")]
    buttons=[]
    for i,(title,desc,mode) in enumerate(options):
        b=tk.Button(cards,text=title+"\n"+desc,font=("Segoe UI",11),bg="white",fg="#173b54",activebackground="#d8eeef",relief="flat",bd=0,pady=12,command=lambda m=mode:start(m));b.grid(row=i//2,column=i%2,sticky="ew",padx=5,pady=5);buttons.append(b)
    output.pack(fill="both",expand=True,padx=27,pady=14)
    tk.Label(win,text="PREVISUALIZACIÓN V3 · No habilita servicios sin verificar",bg="#f0f5f8",fg="#8b602c").pack(pady=(0,12))
    def poll():
        nonlocal busy
        while not events.empty():
            kind,data=events.get()
            if kind=="log":output.configure(state="normal");output.insert("end",data+"\n");output.see("end");output.configure(state="disabled")
            elif kind=="approve":
                import webbrowser
                ticket,code=data;webbrowser.open(ENROLL+"/approve?ticket="+ticket)
                messagebox.showinfo("Autorizar computadora","Código de autorización: "+code+"\nConfirma este código en la página administrativa.")
            elif kind=="done":busy=False
        for b in buttons:b.configure(state="disabled" if busy else "normal")
        win.after(150,poll)
    def close():
        if busy:messagebox.showwarning("Proceso activo","No cierres el centro durante una instalación.")
        else:win.destroy()
    win.protocol("WM_DELETE_WINDOW",close);poll();win.mainloop()
if __name__=="__main__":main()
