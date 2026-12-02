import json
import pathlib
import tempfile
import threading
import uuid
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog
import winsound
from profiles import embedding, extract

def library_dialog(parent, root, consent, profile_var, ref_var):
    if not consent:
        messagebox.showerror("Engedély", "Előbb fogadd el a hangfelhasználási és modellfeltételeket.")
        return
    folder = root / "Profiles"
    folder.mkdir(exist_ok=True)
    index = folder / "library.json"
    db = json.loads(index.read_text(encoding="utf-8")) if index.exists() else {"voices": {}, "speakers": [], "default": ""}
    db.setdefault("voices", {})
    db.setdefault("speakers", [])
    db.setdefault("default", "")
    window = tk.Toplevel(parent)
    window.title("Szinkronhang-adatbázis és tesztelő")
    window.geometry("850x650")
    window.transient(parent)
    window.grab_set()
    source = tk.StringVar()
    status = tk.StringVar(value="Válassz videót vagy adj hozzá magyar hangmintát.")
    selected_voice = tk.StringVar()
    default_voice = tk.StringVar(value=db["default"])
    rows = []
    temp = tempfile.TemporaryDirectory(prefix="analysis-", dir=root / "Cache")
    cache = pathlib.Path(temp.name)
    busy = False
    def close():
        if busy:
            return
        winsound.PlaySound(None, 0)
        temp.cleanup()
        window.destroy()
    window.protocol("WM_DELETE_WINDOW", close)
    def save():
        pending = index.with_suffix(".tmp")
        pending.write_text(json.dumps(db, ensure_ascii=False), encoding="utf-8")
        pending.replace(index)
        profile_var.set(str(index))
    def refresh():
        names = sorted(db["voices"])
        voice_box["values"] = names
        fallback_box["values"] = names
        if names and selected_voice.get() not in names:
            selected_voice.set(names[0])
    def add_voice():
        name = simpledialog.askstring("Magyar hang", "Hang neve:", parent=window)
        if not name or not name.strip():
            return
        name = name.strip()
        if name in db["voices"]:
            messagebox.showerror("Név", "Ez a név már létezik.", parent=window)
            return
        src = filedialog.askopenfilename(parent=window, title="Magyar hangminta vagy videó kiválasztása", filetypes=[("Hang és videó", "*.wav *.mp3 *.flac *.m4a *.aac *.ogg *.ac3 *.mp4 *.mkv *.avi *.mov *.webm *.m4v *.ts"), ("Minden fájl", "*.*")])
        if not src:
            return
        start = simpledialog.askfloat("Kezdőpont", "Kezdő idő másodpercben:", initialvalue=0, minvalue=0, parent=window)
        if start is None:
            return
        duration = simpledialog.askfloat("Minta", "Hossz másodpercben (6–60):", initialvalue=30, minvalue=6, maxvalue=60, parent=window)
        if duration is None:
            return
        target = folder / (uuid.uuid4().hex + ".wav")
        try:
            extract(src, start, duration, target)
            import soundfile as sf
            if sf.info(target).duration < 6:
                raise ValueError("A hangminta túl rövid.")
            db["voices"][name] = str(target)
            save()
            refresh()
            selected_voice.set(name)
        except Exception as e:
            target.unlink(missing_ok=True)
            messagebox.showerror("Hiba", str(e), parent=window)
    def set_default():
        name = default_voice.get()
        if name not in db["voices"]:
            return
        db["default"] = name
        ref_var.set(db["voices"][name])
        save()
    def task(fn, finish):
        nonlocal busy
        if busy:
            return
        busy = True
        import queue
        q = queue.Queue()
        def worker():
            try:
                q.put((True, fn()))
            except Exception as e:
                q.put((False, str(e)))
        def poll():
            nonlocal busy
            if q.empty():
                window.after(150, poll)
                return
            busy = False
            ok, result = q.get()
            if ok:
                finish(result)
            else:
                status.set("Hiba: " + result)
        threading.Thread(target=worker, daemon=True).start()
        window.after(150, poll)
    def analyze():
        src = source.get()
        if not pathlib.Path(src).is_file():
            return
        status.set("Beszélők elemzése…")
        def work():
            import numpy as np
            from faster_whisper import WhisperModel
            audio = cache / "source.wav"
            extract(src, 0, 86400, audio)
            model = WhisperModel("small", device="cpu", compute_type="int8")
            segments, _ = model.transcribe(str(audio), vad_filter=True)
            clusters = []
            for seg in segments:
                if seg.end-seg.start < 2:
                    continue
                end = min(seg.end, seg.start+12)
                vec = embedding(str(audio), seg.start, end)
                if vec is None:
                    continue
                scores = [float(np.dot(vec,c["embedding"])) for c in clusters]
                best = int(np.argmax(scores)) if scores else -1
                if best >= 0 and scores[best] >= 0.78:
                    c = clusters[best]
                    v = np.asarray(c["embedding"])*c["count"] + np.asarray(vec)
                    c["embedding"] = (v/np.linalg.norm(v)).tolist()
                    c["count"] += 1
                    c["seconds"] += seg.end-seg.start
                else:
                    sample = cache / (uuid.uuid4().hex+".wav")
                    extract(audio, seg.start, end-seg.start, sample)
                    clusters.append({"embedding":vec,"count":1,"seconds":seg.end-seg.start,"sample":str(sample)})
            audio.unlink(missing_ok=True)
            return clusters
        def finish(result):
            rows[:] = result
            tree.delete(*tree.get_children())
            for i,c in enumerate(rows):
                tree.insert("", "end", iid=str(i), values=(f"Beszélő {i+1}",round(c["seconds"],1),c["count"]))
            status.set(f"{len(rows)} kísérleti beszélőcsoport. Hallgasd meg és ellenőrizd.")
        task(work,finish)
    def current():
        selection = tree.selection()
        return rows[int(selection[0])] if selection else None
    def play_original():
        c = current()
        if c:
            winsound.PlaySound(c["sample"],winsound.SND_FILENAME|winsound.SND_ASYNC)
    def pair():
        c = current()
        name = selected_voice.get()
        if not c or name not in db["voices"]:
            return
        label = simpledialog.askstring("Párosítás","Eredeti beszélő neve:",parent=window)
        if not label:
            return
        db["speakers"].append({"name":label,"embedding":c["embedding"],"hungarian":db["voices"][name],"voice":name})
        save()
        status.set("Párosítás mentve: "+label+" → "+name)
    def test():
        name = selected_voice.get()
        content = test_text.get("1.0","end").strip()
        if name not in db["voices"] or not content:
            return
        reference = db["voices"][name]
        status.set("Magyar beszéd generálása…")
        def work():
            import os
            from TTS.api import TTS
            os.environ["COQUI_TOS_AGREED"]="1"
            model = TTS("tts_models/multilingual/multi-dataset/xtts_v2").to("cpu")
            if "hu" not in model.languages:
                raise RuntimeError("A modell nem támogatja a magyar nyelvet.")
            output = cache/"test.wav"
            winsound.PlaySound(None,0)
            model.tts_to_file(text=content,speaker_wav=reference,language="hu",file_path=str(output))
            return output
        def finish(output):
            status.set("Teszt elkészült.")
            winsound.PlaySound(str(output),winsound.SND_FILENAME|winsound.SND_ASYNC)
        task(work,finish)
    def export_test():
        import shutil
        p=cache/"test.wav"
        if p.exists():
            target=filedialog.asksaveasfilename(parent=window,defaultextension=".wav",filetypes=[("WAV","*.wav")])
            if target:
                shutil.copyfile(p,target)
    frame=ttk.Frame(window,padding=12);frame.pack(fill="both",expand=True)
    ttk.Label(frame,text="Eredeti videó").pack(anchor="w")
    line=ttk.Frame(frame);line.pack(fill="x")
    ttk.Entry(line,textvariable=source).pack(side="left",fill="x",expand=True)
    ttk.Button(line,text="Tallózás",command=lambda:source.set(filedialog.askopenfilename(parent=window) or source.get())).pack(side="left")
    ttk.Button(frame,text="Videó elemzése",command=analyze).pack(anchor="w",pady=4)
    tree=ttk.Treeview(frame,columns=("name","seconds","segments"),show="headings",height=6)
    for k,t in [("name","Beszélő"),("seconds","Beszéd (mp)"),("segments","Szakaszok")]:
        tree.heading(k,text=t)
    tree.pack(fill="x")
    ttk.Button(frame,text="Eredeti hang meghallgatása",command=play_original).pack(anchor="w")
    ttk.Label(frame,text="Magyar szinkronhang").pack(anchor="w")
    voice_box=ttk.Combobox(frame,textvariable=selected_voice,state="readonly");voice_box.pack(fill="x")
    ttk.Button(frame,text="Új magyar hang hozzáadása hangból vagy videóból",command=add_voice).pack(anchor="w")
    ttk.Button(frame,text="Kijelölt beszélő párosítása",command=pair).pack(anchor="w")
    ttk.Label(frame,text="Alapértelmezett hang ismeretlen beszélőkhöz").pack(anchor="w")
    fallback_box=ttk.Combobox(frame,textvariable=default_voice,state="readonly");fallback_box.pack(fill="x")
    ttk.Button(frame,text="Alapértelmezett hang mentése",command=set_default).pack(anchor="w")
    ttk.Label(frame,text="Magyar szöveg tesztelése").pack(anchor="w")
    test_text=tk.Text(frame,height=3);test_text.pack(fill="x")
    test_text.insert("1.0","Szia! Örülök, hogy találkoztunk.")
    ttk.Button(frame,text="Felolvasás",command=test).pack(side="left")
    ttk.Button(frame,text="Teszt mentése WAV-ba",command=export_test).pack(side="left")
    ttk.Label(frame,textvariable=status,wraplength=400).pack(side="left",padx=8)
    refresh()
