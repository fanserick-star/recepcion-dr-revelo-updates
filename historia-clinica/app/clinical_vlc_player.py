"""Private native clinical video player using installed LibVLC 3.x.
No clinical URLs, cloud upload, transcoding, or third-party Python package.
The caller must verify patient ownership and original bytes before opening.
"""
from __future__ import annotations

import ctypes
import hashlib
import os
import shutil
import stat
import tempfile
import urllib.request
import urllib.parse
import zipfile
from pathlib import Path
import subprocess
import sys
import threading

_LOCK = threading.Lock()
_CHILD = None
VLC_VERSION = "3.0.24"
VLC_ZIP = "vlc-3.0.24-win64.zip"
VLC_SHA256 = "fcf30850371ad10c9373cc4f0f4501e7dee49e3e9ae9f20c72fb2661a1ca6323"
VLC_BYTES = 82765861
VLC_URL = "https://download.videolan.org/pub/videolan/vlc/3.0.24/win64/" + VLC_ZIP
VLC_FALLBACK = "https://download.videolan.org/pub/videolan/vlc/last/win64/" + VLC_ZIP
MAX_EXPANDED = 350 * 1024**2

def portable_root():
    local=os.environ.get("LOCALAPPDATA")
    if not local:
        raise RuntimeError("Windows no proporciona una carpeta local para instalar el motor")
    return Path(local)/"DrRevelo"/"ClinicalVLC"/VLC_VERSION/("vlc-"+VLC_VERSION)

def portable_ready(root):
    try:
        return (root/".verified-package").read_text(encoding="ascii").strip()==VLC_SHA256 and locate_vlc([root]) is not None
    except OSError:
        return False

class OfficialRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        u=urllib.parse.urlsplit(newurl)
        if u.scheme!="https" or u.hostname not in {"download.videolan.org","downloads.videolan.org","ftp.videolan.org"} or u.username or u.password:
            raise RuntimeError("El servidor redirigió la descarga fuera de VideoLAN")
        return super().redirect_request(req,fp,code,msg,headers,newurl)

def fetch_portable(archive,progress):
    opener=urllib.request.build_opener(OfficialRedirect())
    for url in (VLC_URL,VLC_FALLBACK):
        try:
            response=opener.open(urllib.request.Request(url,headers={"User-Agent":"DrRevelo-ClinicalVLC/1.0","Accept-Encoding":"identity"}),timeout=30)
        except (OSError,RuntimeError):
            if url==VLC_FALLBACK:
                raise RuntimeError("No se pudo conectar con la descarga oficial de VideoLAN") from None
            continue
        digest=hashlib.sha256()
        count=0
        with response, archive.open("wb") as target:
            expected=response.headers.get("Content-Length")
            if expected and int(expected)!=VLC_BYTES:
                raise RuntimeError("El tamaño del paquete oficial no coincide")
            while True:
                block=response.read(256*1024)
                if not block:
                    break
                count+=len(block)
                if count>VLC_BYTES:
                    raise RuntimeError("La descarga supera el tamaño esperado")
                digest.update(block)
                target.write(block)
                progress("Descargando motor VLC",count,VLC_BYTES)
            target.flush()
            os.fsync(target.fileno())
        if count!=VLC_BYTES or digest.hexdigest()!=VLC_SHA256:
            raise RuntimeError("El paquete descargado no supera SHA-256. No se ejecutará.")
        return
    raise RuntimeError("Descarga oficial no disponible")

def extract_portable(archive,staging,progress):
    prefix="vlc-"+VLC_VERSION
    seen=set()
    with zipfile.ZipFile(archive) as package:
        entries=package.infolist()
        total=sum(x.file_size for x in entries)
        if len(entries)>4000 or total>MAX_EXPANDED:
            raise RuntimeError("El paquete VLC supera los límites de extracción")
        done=0
        for entry in entries:
            name=entry.filename
            parts=name.rstrip("/").split("/")
            if (not parts or parts[0]!=prefix or any(not x or x in {".",".."} or
                any(c in x for c in ('\\',':','\x00')) or x.endswith((" ",".")) for x in parts)
                or stat.S_ISLNK(entry.external_attr >> 16)):
                raise RuntimeError("Ruta no permitida dentro del paquete VLC")
            key="/".join(parts).casefold()
            if key in seen:
                raise RuntimeError("Ruta duplicada dentro del paquete VLC")
            seen.add(key)
            dest=staging.joinpath(*parts)
            if not dest.resolve().is_relative_to(staging.resolve()):
                raise RuntimeError("Ruta de extracción inválida")
            if entry.is_dir():
                dest.mkdir(parents=True,exist_ok=True)
                continue
            dest.parent.mkdir(parents=True,exist_ok=True)
            with package.open(entry) as src,dest.open("xb") as out:
                while True:
                    block=src.read(256*1024)
                    if not block:
                        break
                    done+=len(block)
                    if done>total or done>MAX_EXPANDED:
                        raise RuntimeError("Paquete VLC excede tamaño declarado")
                    out.write(block)
                    progress("Verificando y preparando motor VLC",done,total)
    if locate_vlc([staging/prefix]) is None:
        raise RuntimeError("El paquete no contiene las bibliotecas requeridas")
    return staging/prefix

def ensure_portable(progress):
    root=portable_root()
    if portable_ready(root):
        return root
    root.parent.mkdir(parents=True,exist_ok=True)
    if root.exists():
        raise RuntimeError("El motor portátil existente está incompleto. No se sobrescribirá automáticamente.")
    if shutil.disk_usage(root.parent).free < 450*1024**2:
        raise RuntimeError("Libera al menos 450 MB en la PC para descargar el motor VLC")
    with tempfile.TemporaryDirectory(prefix="vlc-stage-",dir=root.parent) as directory:
        staging=Path(directory)
        archive=staging/"engine.zip"
        fetch_portable(archive,progress)
        ready=extract_portable(archive,staging,progress)
        (ready/".verified-package").write_text(VLC_SHA256,encoding="ascii")
        try:
            ready.rename(root)
        except OSError:
            if not portable_ready(root):
                raise
    if not portable_ready(root):
        raise RuntimeError("No se pudo comprobar el motor portátil instalado")
    return root

def install_with_window(parent_pid):
    import tkinter as tk
    from tkinter import ttk
    from queue import Queue,Empty
    window=tk.Tk()
    window.title("Dr. Revelo · Preparando motor VLC")
    window.geometry("480x190")
    window.resizable(False,False)
    tk.Label(window,text="Preparación automática del reproductor",font=("Segoe UI",14,"bold")).pack(pady=(16,8))
    label=tk.StringVar(value="Conectando con VideoLAN…")
    tk.Label(window,textvariable=label,wraplength=440).pack(pady=5)
    bar=ttk.Progressbar(window,maximum=100,length=420)
    bar.pack(pady=10)
    tk.Label(window,text="Solo se descarga el motor. No se envían archivos clínicos.").pack()
    events=Queue(maxsize=8)
    cancel=threading.Event()
    result={}
    kernel=ctypes.WinDLL("kernel32",use_last_error=True)
    P,I=ctypes.c_void_p,ctypes.c_int
    handle=bind(kernel,"OpenProcess",P,ctypes.c_uint,I,ctypes.c_uint)(0x00100000,0,parent_pid)
    wait=bind(kernel,"WaitForSingleObject",ctypes.c_uint,P,ctypes.c_uint)
    close_handle=bind(kernel,"CloseHandle",I,P)
    if not handle:
        window.destroy()
        raise RuntimeError("El programa clínico ya no está abierto")
    def progress(stage,done,total):
        if cancel.is_set():
            raise RuntimeError("Descarga cancelada")
        try:events.put_nowait((stage,done,total))
        except Exception:pass
    def worker():
        try:result["root"]=ensure_portable(progress)
        except Exception as e:result["error"]=str(e) if isinstance(e,RuntimeError) else "No se pudo descargar o preparar el motor VLC"
        finally:result["done"]=True
    def stop():
        cancel.set()
        label.set("Cancelando de forma segura…")
    window.protocol("WM_DELETE_WINDOW",stop)
    thread=threading.Thread(target=worker,daemon=True)
    thread.start()
    def poll():
        if wait(handle,0)!=0x102:
            cancel.set()
        try:
            while True:
                stage,done,total=events.get_nowait()
                pct=int(100*done/max(total,1))
                bar["value"]=pct
                label.set(stage+" · "+str(pct)+"%")
        except Empty:pass
        if result.get("done"):
            window.destroy()
        else:window.after(150,poll)
    poll()
    try:window.mainloop()
    finally:close_handle(handle)
    if cancel.is_set():
        raise RuntimeError("Preparación cancelada")
    if "error" in result:
        raise RuntimeError(result["error"])
    return result["root"]

def locate_vlc(roots=None):
    if roots is None:
        if os.name != "nt":
            return None
        roots = [Path(v)/"VideoLAN"/"VLC" for v in
                 (os.environ.get("ProgramW6432"), os.environ.get("ProgramFiles"),
                  os.environ.get("ProgramFiles(x86)")) if v]
    for root in roots:
        root = Path(root).resolve()
        if (root/"libvlc.dll").is_file() and (root/"libvlccore.dll").is_file() and (root/"plugins").is_dir():
            return root
    return None


# Single-use capability. The original path is not sent to the web interface.
_INLINE_LOCK=threading.Lock()
_INLINE_TICKETS={}

def inline_ticket(source):
    import secrets
    import time
    root=portable_root()
    engine=root if portable_ready(root) else locate_vlc()
    if engine is None:
        return {"ok":True,"available":False}
    source=Path(source).resolve(strict=True)
    if source.suffix.lower()!=".mp4" or not source.is_file():
        raise RuntimeError("Original local no disponible")
    token=secrets.token_hex(32)
    with _INLINE_LOCK:
        now=time.monotonic()
        for key,value in list(_INLINE_TICKETS.items()):
            if value[0]<now:_INLINE_TICKETS.pop(key,None)
        while len(_INLINE_TICKETS)>=16:_INLINE_TICKETS.pop(next(iter(_INLINE_TICKETS)))
        _INLINE_TICKETS[token]=(now+30,str(source),str(engine))
    return {"ok":True,"available":True,"ticket":token}

def consume_inline_ticket(token):
    import time
    import re
    if not re.fullmatch(r"[0-9a-f]{64}",token or ""):
        raise RuntimeError("Autorización inválida")
    with _INLINE_LOCK:
        value=_INLINE_TICKETS.pop(token,None)
    if not value or value[0]<time.monotonic():
        raise RuntimeError("Autorización vencida")
    return {"path":value[1],"engine":value[2]}

def native_command(python, script, root, source, parent_pid):
    return [str(python), str(script), str(root), str(source), str(parent_pid)]

def launch_verified(source):
    """Start an isolated player process; caller already checked source SHA256."""
    global _CHILD
    source = Path(source).resolve(strict=True)
    if not source.is_file() or source.suffix.lower() != ".mp4":
        raise RuntimeError("Original MP4 local inválido")
    if os.name!="nt" or ctypes.sizeof(ctypes.c_void_p)!=8:
        raise RuntimeError("El motor portátil requiere Windows y Python de 64 bits")
    portable=portable_root()
    root=portable if portable_ready(portable) else locate_vlc()
    # No admin install, no network access until the user explicitly opens VLC.
    with _LOCK:
        if _CHILD is not None and _CHILD.poll() is None:
            raise RuntimeError("Cierra la ventana VLC anterior antes de abrir otro video.")
        env = dict(os.environ)
        # Restrict VLC to the installed local plugin directory.
        env.pop("VLC_PLUGIN_PATH",None)
        if root is not None:
            env["VLC_PLUGIN_PATH"]=str(root/"plugins")
        _CHILD = subprocess.Popen(
            native_command(sys.executable, Path(__file__).resolve(), root or "AUTO", source, os.getpid()),
            cwd=str(Path(__file__).resolve().parent), env=env, stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            shell=False, creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    return {"ok": True, "engine": "libvlc", "started": True, "installing":root is None}

def bind(dll, name, result, *args):
    fn = getattr(dll,name)
    fn.restype = result
    fn.argtypes = list(args)
    return fn

def run_player(root, source, parent_pid):
    import tkinter as tk
    from tkinter import ttk, messagebox
    window = tk.Tk()
    window.title("Dr. Revelo · Reproductor clínico VLC")
    window.geometry("1040x720")
    window.minsize(640,440)
    window.configure(bg="#122337")
    window.protocol("WM_DELETE_WINDOW",window.destroy)
    dll_dir = os.add_dll_directory(str(root))
    lib = instance = media = player = None
    parent_handle = None
    try:
        lib = ctypes.CDLL(str(root/"libvlc.dll"))
        P,I,T,F,C = ctypes.c_void_p,ctypes.c_int,ctypes.c_longlong,ctypes.c_float,ctypes.c_char_p
        get_version=bind(lib,"libvlc_get_version",C)
        if not get_version().startswith(b"3."):
            raise RuntimeError("Se requiere LibVLC 3.x de la misma arquitectura que Python")
        new=bind(lib,"libvlc_new",P,I,ctypes.POINTER(C))
        release=bind(lib,"libvlc_release",None,P)
        new_media=bind(lib,"libvlc_media_new_path",P,P,C)
        release_media=bind(lib,"libvlc_media_release",None,P)
        new_player=bind(lib,"libvlc_media_player_new_from_media",P,P)
        release_player=bind(lib,"libvlc_media_player_release",None,P)
        set_hwnd=bind(lib,"libvlc_media_player_set_hwnd",None,P,P)
        play=bind(lib,"libvlc_media_player_play",I,P)
        pause=bind(lib,"libvlc_media_player_set_pause",None,P,I)
        stop=bind(lib,"libvlc_media_player_stop",None,P)
        state=bind(lib,"libvlc_media_player_get_state",I,P)
        length=bind(lib,"libvlc_media_player_get_length",T,P)
        get_time=bind(lib,"libvlc_media_player_get_time",T,P)
        set_time=bind(lib,"libvlc_media_player_set_time",None,P,T)
        volume=bind(lib,"libvlc_audio_set_volume",I,P,I)
        rate=bind(lib,"libvlc_media_player_set_rate",I,P,F)
        args=[b"--ignore-config",b"--no-metadata-network-access",b"--no-video-title-show",
              b"--avcodec-hw=none",b"--no-sub-autodetect-file",b"--quiet"]
        instance=new(len(args),(C*len(args))(*args))
        if not instance:
            raise RuntimeError("No se pudo inicializar LibVLC")
        media=new_media(instance,str(source).encode("utf-8"))
        if not media:
            raise RuntimeError("No se pudo abrir el MP4 original")
        player=new_player(media)
        if not player:
            raise RuntimeError("No se pudo crear el reproductor")
        release_media(media)
        media=None
        top=tk.Frame(window,bg="#122337")
        top.pack(fill="x",padx=16,pady=(12,8))
        tk.Label(top,text="Videocistoscopia · Original verificado",bg="#122337",fg="white",font=("Segoe UI",15,"bold")).pack(side="left")
        tk.Label(top,text="LibVLC · decodificación por software",bg="#122337",fg="#b9d7ef",font=("Segoe UI",10)).pack(side="right")
        video=tk.Frame(window,bg="black")
        video.pack(fill="both",expand=True,padx=12)
        bottom=tk.Frame(window,bg="#122337")
        bottom.pack(fill="x",padx=16,pady=12)
        progress=ttk.Scale(bottom,from_=0,to=1000)
        progress.pack(fill="x",pady=(0,8))
        dragging=[False]
        def seek_start(event):
            dragging[0]=True
        def seek_end(event):
            total=length(player)
            if total>0:
                set_time(player,int(total*float(progress.get())/1000))
            dragging[0]=False
        progress.bind("<ButtonPress-1>",seek_start)
        progress.bind("<ButtonRelease-1>",seek_end)
        row=tk.Frame(bottom,bg="#122337")
        row.pack(fill="x")
        def toggle():
            s=state(player)
            if s==3:
                pause(player,1)
            elif s==4:
                pause(player,0)
            else:
                if s==6:
                    stop(player)
                play(player)
        play_button=ttk.Button(row,text="Pausa",command=toggle)
        play_button.pack(side="left",padx=(0,8))
        clock=tk.StringVar(value="00:00 / 00:00")
        tk.Label(row,textvariable=clock,bg="#122337",fg="white",font=("Segoe UI",11)).pack(side="left")
        ttk.Label(row,text="Volumen").pack(side="left",padx=(18,4))
        slider=ttk.Scale(row,from_=0,to=100,command=lambda v:volume(player,int(float(v))))
        slider.set(80)
        slider.pack(side="left",padx=(0,12))
        speeds=ttk.Combobox(row,values=("0.5","0.75","1.0","1.25","1.5","2.0"),width=5,state="readonly")
        speeds.set("1.0")
        speeds.bind("<<ComboboxSelected>>",lambda e:rate(player,float(speeds.get())))
        speeds.pack(side="left")
        full=[False]
        def fullscreen(event=None):
            full[0]=not full[0]
            window.attributes("-fullscreen",full[0])
        def escape(event=None):
            if full[0]:
                fullscreen()
        ttk.Button(row,text="Pantalla completa",command=fullscreen).pack(side="right",padx=4)
        ttk.Button(row,text="Cerrar",command=window.destroy).pack(side="right",padx=4)
        window.bind("<F11>",fullscreen)
        window.bind("<Escape>",escape)
        window.bind("<space>",lambda e:toggle() if e.widget==window else None)
        status=tk.StringVar(value="Abriendo original local…")
        tk.Label(bottom,textvariable=status,bg="#122337",fg="#b9d7ef",anchor="w").pack(fill="x",pady=(8,0))
        window.update_idletasks()
        set_hwnd(player,P(video.winfo_id()))
        volume(player,80)
        kernel=ctypes.WinDLL("kernel32",use_last_error=True)
        open_process=bind(kernel,"OpenProcess",P,ctypes.c_uint,I,ctypes.c_uint)
        wait=bind(kernel,"WaitForSingleObject",ctypes.c_uint,P,ctypes.c_uint)
        close_handle=bind(kernel,"CloseHandle",I,P)
        parent_handle=open_process(0x00100000,0,parent_pid)
        if not parent_handle:
            raise RuntimeError("No se pudo vincular el reproductor al programa clínico")
        if play(player)!=0:
            raise RuntimeError("LibVLC rechazó la reproducción")
        def fmt(ms):
            sec=max(0,ms)//1000
            return f"{sec//60:02d}:{sec%60:02d}"
        def tick():
            if wait(parent_handle,0)!=0x102:
                window.destroy()
                return
            s=state(player)
            total=length(player)
            current=get_time(player)
            if total>0 and not dragging[0]:
                progress.set(max(0,min(1000,1000*current/total)))
            clock.set(fmt(current)+" / "+fmt(total))
            play_button.configure(text="Pausa" if s==3 else "Reproducir")
            status.set("Error de decodificación VLC. Prueba Abrir en Windows." if s==7 else
                       "Original local · sin conversiones ni envíos" if s in (3,4,6) else "Cargando video…")
            window.after(250,tick)
        tick()
        window.mainloop()
    except Exception:
        messagebox.showerror("Reproductor clínico","No se pudo iniciar LibVLC. Comprueba que VLC 3 de 64 bits esté instalado. Puedes usar Abrir en Windows.",parent=window)
    finally:
        if player:
            stop(player)
            release_player(player)
        if media:
            release_media(media)
        if instance:
            release(instance)
        if parent_handle:
            close_handle(parent_handle)
        dll_dir.close()
        try:
            window.destroy()
        except tk.TclError:
            pass

if __name__=="__main__":
    if os.name=="nt" and len(sys.argv)==4:
        try:
            root=install_with_window(int(sys.argv[3])) if sys.argv[1]=="AUTO" else Path(sys.argv[1])
            os.environ["VLC_PLUGIN_PATH"]=str(root/"plugins")
            run_player(root,Path(sys.argv[2]),int(sys.argv[3]))
        except Exception as error:
            message=str(error) if isinstance(error,RuntimeError) else "No se pudo abrir el reproductor nativo. Comprueba la conexión y los componentes de Python."
            ctypes.windll.user32.MessageBoxW(None,message,"Reproductor clínico",0x10)
