"""Private native clinical video player using installed LibVLC 3.x.
No clinical URLs, cloud upload, transcoding, or third-party Python package.
The caller must verify patient ownership and original bytes before opening.
"""
from __future__ import annotations

import ctypes
import os
from pathlib import Path
import subprocess
import sys
import threading

_LOCK = threading.Lock()
_CHILD = None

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

def native_command(python, script, root, source, parent_pid):
    return [str(python), str(script), str(root), str(source), str(parent_pid)]

def launch_verified(source):
    """Start an isolated player process; caller already checked source SHA256."""
    global _CHILD
    source = Path(source).resolve(strict=True)
    if not source.is_file() or source.suffix.lower() != ".mp4":
        raise RuntimeError("Original MP4 local inválido")
    root = locate_vlc()
    if root is None:
        raise RuntimeError("VLC no está instalado. Instala VLC 3 de 64 bits desde videolan.org y vuelve a pulsar Reproducir con VLC.")
    with _LOCK:
        if _CHILD is not None and _CHILD.poll() is None:
            raise RuntimeError("Cierra la ventana VLC anterior antes de abrir otro video.")
        env = dict(os.environ)
        # Restrict VLC to the installed local plugin directory.
        env["VLC_PLUGIN_PATH"] = str(root/"plugins")
        _CHILD = subprocess.Popen(
            native_command(sys.executable, Path(__file__).resolve(), root, source, os.getpid()),
            cwd=str(root), env=env, stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            shell=False, creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    return {"ok": True, "engine": "libvlc", "started": True}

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
            run_player(Path(sys.argv[1]),Path(sys.argv[2]),int(sys.argv[3]))
        except Exception:
            ctypes.windll.user32.MessageBoxW(None,"No se pudo abrir el reproductor nativo. Comprueba VLC de 64 bits y los componentes de Python.","Reproductor clínico",0x10)
