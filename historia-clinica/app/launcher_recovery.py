"""Recover the official Historia launcher from the already trusted app channel.

No clinical data, environment or databases are read. The exact release assets
are pinned in this app version. No installer runs before an explicit operator
request, verified download and normal closure of the active launcher.
"""
from __future__ import annotations
import ctypes
import hashlib
import os
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

VERSION="1.0.11"
PREFIX="https://github.com/fanserick-star/recepcion-dr-revelo-updates/releases/download/historia-launcher-v1.0.11/"
ASSETS={
    "INSTALAR_LAUNCHER_HISTORIA_CLINICA_DR_REVELO_V1_0_11.exe":(156404810,"1ce709cb79babffaf6ab2b7aa3305a11d0bbb6bea31337066eb70448f6566f72"),
    "HistoriaLauncherUpdater.exe":(35106568,"b01f1592b672a1a1832e0dbb688ecaeeaea9cbba0b45540abe8fbfa740b7ba41"),
}
INSTALLER,HELPER=ASSETS
ROOT=Path(r"C:\Historia Clinica Dr Revelo")
CHUNK=256*1024
TOTAL=sum(v[0] for v in ASSETS.values())

def checked_file(path, size, digest):
    path=Path(path)
    if not path.is_file() or path.is_symlink() or path.stat().st_size!=size:return False
    h=hashlib.sha256()
    with path.open("rb") as file:
        while block:=file.read(CHUNK):h.update(block)
    return h.hexdigest()==digest

def download_release(directory,progress):
    received=0
    for name,(size,digest) in ASSETS.items():
        path=directory/name
        temp=directory/(name+".part")
        h=hashlib.sha256()
        count=0
        try:
            req=urllib.request.Request(PREFIX+name,headers={"User-Agent":"DrRevelo-Historia-Launcher-Recovery","Accept-Encoding":"identity"})
            with urllib.request.urlopen(req,timeout=35) as response, temp.open("xb") as out:
                if not response.geturl().startswith("https://"):raise RuntimeError("Descarga no segura")
                while block:=response.read(CHUNK):
                    count+=len(block)
                    if count>size:raise RuntimeError("Tamaño de actualización incorrecto")
                    out.write(block);h.update(block);progress(received+count)
                out.flush();os.fsync(out.fileno())
            if count!=size or h.hexdigest()!=digest:raise RuntimeError("La descarga no coincide con el SHA-256 oficial")
            os.replace(temp,path)
            received+=count
        finally:temp.unlink(missing_ok=True)

def verified_root(root):
    root=Path(root).resolve()
    if os.name!="nt" or root!=ROOT.resolve() or not (root/"app.py").is_file() or not (root/"HistoriaClinicaLauncher.exe").is_file():
        raise RuntimeError("No se encontró la instalación oficial de Historia Clínica")
    return root

def launcher_handles(root):
    """Identify only the exact installed executable, not an unrelated window."""
    from ctypes import wintypes as w
    kernel=ctypes.WinDLL("kernel32",use_last_error=True)
    user=ctypes.WinDLL("user32",use_last_error=True)
    kernel.OpenProcess.argtypes=[w.DWORD,w.BOOL,w.DWORD];kernel.OpenProcess.restype=w.HANDLE
    kernel.QueryFullProcessImageNameW.argtypes=[w.HANDLE,w.DWORD,w.LPWSTR,ctypes.POINTER(w.DWORD)];kernel.QueryFullProcessImageNameW.restype=w.BOOL
    kernel.CloseHandle.argtypes=[w.HANDLE];kernel.CloseHandle.restype=w.BOOL
    kernel.WaitForSingleObject.argtypes=[w.HANDLE,w.DWORD];kernel.WaitForSingleObject.restype=w.DWORD
    user.GetWindowThreadProcessId.argtypes=[w.HWND,ctypes.POINTER(w.DWORD)]
    handles={};seen=set()
    target=os.path.normcase(str(root/"HistoriaClinicaLauncher.exe"))
    CALLBACK=ctypes.WINFUNCTYPE(w.BOOL,w.HWND,w.LPARAM)
    @CALLBACK
    def collect(hwnd,_):
        pid=w.DWORD()
        user.GetWindowThreadProcessId(hwnd,ctypes.byref(pid))
        if not pid.value or pid.value in seen:return True
        seen.add(pid.value)
        handle=kernel.OpenProcess(0x00100000|0x1000,False,pid.value)
        if not handle:return True
        buf=ctypes.create_unicode_buffer(32768);length=w.DWORD(len(buf))
        if kernel.QueryFullProcessImageNameW(handle,0,buf,ctypes.byref(length)) and os.path.normcase(buf.value)==target:
            handles[pid.value]=handle
        else:kernel.CloseHandle(handle)
        return True
    user.EnumWindows.argtypes=[CALLBACK,w.LPARAM];user.EnumWindows.restype=w.BOOL
    user.EnumWindows(collect,0)
    return kernel,handles

def worker(root,directory):
    root=verified_root(root)
    directory=Path(directory).resolve()
    # Only a recovery-created temporary folder and the exact pinned assets.
    if directory.parent!=Path(tempfile.gettempdir()).resolve() or not directory.name.startswith("DrReveloHistoriaRecovery_"):
        raise RuntimeError("Carpeta de recuperación inválida")
    for name,(size,digest) in ASSETS.items():
        if not checked_file(directory/name,size,digest):raise RuntimeError("Actualización no verificada")
    kernel,handles=launcher_handles(root)
    try:
        if len(handles)!=1:raise RuntimeError("No se pudo identificar el launcher abierto")
        handle=next(iter(handles.values()))
        # No force-close and no installer if the clinician leaves the app open.
        if kernel.WaitForSingleObject(handle,180000)!=0:raise RuntimeError("Cierre de Historia cancelado o agotó el tiempo")
    finally:
        for h in handles.values():kernel.CloseHandle(h)
    # Recheck after waiting, before passing the verified assets to Windows.
    for name,(size,digest) in ASSETS.items():
        if not checked_file(directory/name,size,digest):raise RuntimeError("Actualización modificada")
    k,remaining=launcher_handles(root)
    try:
        if remaining:raise RuntimeError("Historia se volvió a abrir; se canceló la instalación")
    finally:
        for h in remaining.values():k.CloseHandle(h)
    args=subprocess.list2cmdline(["--parent","0","--installer",str(directory/INSTALLER),"--launcher",str(root/"HistoriaClinicaLauncher.exe"),"--root",str(root),"--log",str(root/"data"/"historia_launcher_recovery.log")])
    shell=ctypes.WinDLL("shell32",use_last_error=True)
    shell.ShellExecuteW.argtypes=[ctypes.c_void_p,ctypes.c_wchar_p,ctypes.c_wchar_p,ctypes.c_wchar_p,ctypes.c_wchar_p,ctypes.c_int]
    shell.ShellExecuteW.restype=ctypes.c_void_p
    result=shell.ShellExecuteW(None,"runas",str(directory/HELPER),args,str(directory),1)
    if not result or result<=32:raise RuntimeError("Windows no autorizó la actualización")

class LauncherRecovery:
    def __init__(self,root):
        self.root=Path(root)
        self.lock=threading.Lock()
        self.directory=None
        self.state="idle"
        self.done=0
        self.error=""
        self.started=0

    def status(self):
        with self.lock:
            if self.state=="waiting-close" and time.monotonic()-self.started>190:
                self.state="ready"
            return {"state":self.state,"bytes":self.done,"total":TOTAL,"version":VERSION,"error":self.error}

    def begin(self):
        verified_root(self.root)
        with self.lock:
            if self.state in ("downloading","ready","waiting-close"):return
            self.state="downloading";self.done=0;self.error=""
            self.directory=Path(tempfile.mkdtemp(prefix="DrReveloHistoriaRecovery_"))
        def progress(n):
            with self.lock:self.done=n
        def run():
            try:
                download_release(self.directory,progress)
                with self.lock:self.state="ready"
            except Exception:
                with self.lock:self.state="error";self.error="No se pudo descargar y verificar el launcher oficial. Reintenta cuando haya conexión."
        threading.Thread(target=run,daemon=True,name="launcher-recovery-download").start()

    def install(self):
        root=verified_root(self.root)
        with self.lock:
            if self.state!="ready" or self.directory is None:raise RuntimeError("La actualización todavía no está lista")
            directory=self.directory
            k,handles=launcher_handles(root)
            try:
                if len(handles)!=1:raise RuntimeError("No se encontró el launcher abierto")
            finally:
                for h in handles.values():k.CloseHandle(h)
            subprocess.Popen([sys.executable,str(Path(__file__).resolve()),"--recover",str(root),str(directory)],
                cwd=str(root),stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                shell=False,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
            self.state="waiting-close";self.started=time.monotonic()

if __name__=="__main__" and len(sys.argv)==4 and sys.argv[1]=="--recover":
    try:worker(sys.argv[2],sys.argv[3])
    except Exception:
        # No automatic retries, no force close. The old app remains usable.
        try:
            ctypes.windll.user32.MessageBoxW(None,"No se completó la actualización. Abre Historia normalmente y vuelve a intentarlo.","Actualización de Historia",0x10)
        except Exception:pass
