import os
import sys
import pathlib
import subprocess
import threading
import queue
import tkinter as tk
from tkinter import ttk, messagebox
import hashlib

BASE = pathlib.Path(sys.executable).parent if getattr(sys, "frozen", False) else pathlib.Path(__file__).resolve().parent
RUNTIME = BASE / "Runtime"
PY = RUNTIME / "python.exe"
LOG = BASE / "telepites.log"
REQ = BASE / "requirements.txt"
q = queue.Queue()
gpu_requested = "--gpu" in sys.argv
mode_file = BASE / "compute_runtime.txt"
try:
    gpu_requested = gpu_requested or mode_file.read_text().strip() == "cuda"
except OSError:
    pass
root = tk.Tk()
root.title("AI Szinkron Fordító – indítás")
if (BASE / "app.ico").is_file():
    root.iconbitmap(str(BASE / "app.ico"))
root.geometry("640x350")
ttk.Label(root, text="AI Szinkron Fordító", font=("Segoe UI", 19)).pack(pady=16)
status = ttk.Label(root, text="Futtatókörnyezet ellenőrzése…")
status.pack()
bar = ttk.Progressbar(root, mode="indeterminate")
bar.pack(fill="x", padx=25, pady=12)
bar.start(12)
box = tk.Text(root, height=9, wrap="word")
box.pack(fill="both", expand=True, padx=20, pady=10)
env = os.environ.copy()
env["PATH"] = str(BASE / "ffmpeg") + os.pathsep + str(RUNTIME) + os.pathsep + env.get("PATH", "")
env["HF_HOME"] = str(BASE / "Models")
env["TTS_HOME"] = str(BASE / "Models")
env["AI_SZINKRON_ROOT"] = str(BASE)
env["PYTHONUTF8"] = "1"
env["PATH"] = str(RUNTIME / "Lib" / "site-packages" / "torch" / "lib") + os.pathsep + env["PATH"]
env["PIP_DISABLE_PIP_VERSION_CHECK"] = "1"
def execute(args):
    with subprocess.Popen([str(PY), *args], cwd=BASE, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", creationflags=subprocess.CREATE_NO_WINDOW) as p:
        with LOG.open("a", encoding="utf-8") as log:
            for line in p.stdout:
                log.write(line)
                log.flush()
                q.put(("line", line))
        if p.wait():
            raise RuntimeError("A telepítés nem sikerült. Részletek: " + str(LOG))
def work():
    try:
        if not PY.is_file() or not (BASE/"ffmpeg"/"ffmpeg.exe").is_file():
            raise RuntimeError("Hiányos telepítés: Runtime vagy FFmpeg nem található.")
        global gpu_requested
        if not gpu_requested:
            # Detect NVIDIA driver without importing an uninstalled PyTorch.
            candidates = ["nvidia-smi", str(pathlib.Path(os.environ.get("SystemRoot", "C:\\Windows")) / "System32" / "nvidia-smi.exe"), str(pathlib.Path(os.environ.get("ProgramFiles", "C:\\Program Files")) / "NVIDIA Corporation" / "NVSMI" / "nvidia-smi.exe")]
            for candidate in candidates:
                try:
                    result = subprocess.run([candidate, "--query-gpu=name,driver_version", "--format=csv,noheader"], capture_output=True, text=True, timeout=15, creationflags=subprocess.CREATE_NO_WINDOW)
                    if result.returncode == 0 and result.stdout.strip():
                        gpu_requested = True
                        q.put(("line", "NVIDIA GPU felismerve: " + result.stdout.strip() + "\\n"))
                        break
                except (OSError, subprocess.TimeoutExpired):
                    pass
        marker=RUNTIME / "installed.sha"
        digest=hashlib.sha256(REQ.read_bytes() + b"windows-wheel-v1" + (b"cuda126" if gpu_requested else b"cpu")).hexdigest()
        if not marker.exists() or marker.read_text()!=digest:
            q.put(("status","AI-összetevők telepítése (első indítás)…"))
            if gpu_requested:
                q.put(("status","NVIDIA CUDA 12.6 futtatókörnyezet telepítése…"))
                execute(["-m","pip","install","--no-cache-dir","torch==2.6.0+cu126","torchaudio==2.6.0+cu126","--index-url","https://download.pytorch.org/whl/cu126"])
            else:
                execute(["-m","pip","install","--no-cache-dir","torch==2.6.0","torchaudio==2.6.0","--index-url","https://download.pytorch.org/whl/cpu"])
            execute(["-m","pip","install","--no-cache-dir","-r",str(REQ)])
            execute(["-m","pip","install","--no-deps","resemblyzer==0.1.4"])
            # Resemblyzer declares the original webrtcvad distribution; the Windows wheel provides the same import.
            execute(["-c","import webrtcvad; webrtcvad.Vad(2)"])
            execute(["-c","import torch, torchaudio, faster_whisper, transformers, TTS, resemblyzer, soundfile, demucs"])
            if gpu_requested:
                execute(["-c","import torch, ctranslate2; assert torch.cuda.is_available(), \"CUDA not available\"; torch.zeros(1,device=\"cuda\"); assert ctranslate2.get_cuda_device_count()>0; print(torch.cuda.get_device_name(0))"])
            mode_file.write_text("cuda" if gpu_requested else "cpu")
            marker.write_text(digest)
        q.put(("status","Program indítása…"))
        child_env = env.copy()
        for key in list(child_env):
            if key.startswith("_PYI_") or key == "_MEIPASS2":
                child_env.pop(key, None)
        child_env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
        import ctypes
        if os.name == "nt":
            ctypes.windll.kernel32.SetDllDirectoryW(None)
        subprocess.Popen([str(RUNTIME/"pythonw.exe"),str(BASE/"app.py")],cwd=BASE,env=child_env,creationflags=subprocess.CREATE_NO_WINDOW)
        q.put(("done",""))
    except Exception as e:
        q.put(("error",str(e)))
def poll():
    while not q.empty():
        kind,msg=q.get()
        if kind=="line":
            box.insert("end",msg); box.see("end")
        elif kind=="status":
            status.config(text=msg)
        elif kind=="done":
            root.destroy(); return
        elif kind=="error":
            bar.stop(); status.config(text="Telepítési hiba")
            messagebox.showerror("AI Szinkron Fordító",msg)
            ttk.Button(root,text="Bezárás",command=root.destroy).pack(pady=4)
            return
    root.after(100,poll)
root.protocol("WM_DELETE_WINDOW",lambda: messagebox.showinfo("Telepítés","A folyamat közben ne zárd be az ablakot."))
threading.Thread(target=work,daemon=True).start()
root.after(100,poll)
root.mainloop()
