"""Small local voice-reference profiles; manual alignment, experimental speaker matching."""
import json
import pathlib
import subprocess
import uuid
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

def extract(source, start, duration, target):
    subprocess.run(["ffmpeg","-nostdin","-loglevel","error","-y","-ss",str(start),"-i",str(source),"-t",str(duration),"-vn","-ac","1","-ar","16000",str(target)],check=True,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))

def embedding(path, start=0, end=None):
    import numpy as np
    import soundfile as sf
    from resemblyzer import VoiceEncoder, preprocess_wav
    global encoder
    if encoder is None:
        encoder = VoiceEncoder(device="cpu")
    with sf.SoundFile(path) as f:
        rate=f.samplerate
        f.seek(min(len(f),max(0,int(start*rate))))
        data=f.read(-1 if end is None else max(0,int((end-start)*rate)),dtype="float32")
    if len(data)<rate*1.5:
        return None
    if data.ndim>1:
        data=data.mean(axis=1)
    data=preprocess_wav(data,source_sr=rate)
    if len(data)<16000:
        return None
    return encoder.embed_utterance(data).tolist()

encoder=None

def choose_reference(profiles, audio, start, end):
    import numpy as np
    vector=embedding(audio,start,end)
    if vector is None:
        return None
    scores=[]
    for p in profiles.get("speakers",[]):
        target=pathlib.Path(p["hungarian"])
        if target.is_file():
            scores.append((float(np.dot(vector,p["embedding"])),str(target)))
    scores.sort(reverse=True)
    if not scores or scores[0][0]<0.78:
        return None
    if len(scores)>1 and scores[0][0]-scores[1][0]<0.05:
        return None
    return scores[0][1]

def profile_dialog(parent, root, consent, output):
    if not consent:
        messagebox.showerror("Engedély","Először fogadd el a hangfelhasználási feltételeket.")
        return
    window=tk.Toplevel(parent)
    window.title("Hangprofil készítése – kézi párosítás")
    values={k:tk.StringVar() for k in ("name","original","hungarian","original_start","hungarian_start","duration")}
    values["original_start"].set("0")
    values["hungarian_start"].set("0")
    values["duration"].set("8")
    labels={"name":"Szereplő neve","original":"Eredeti film","hungarian":"Magyar film","original_start":"Eredeti kezdőidő (mp)","hungarian_start":"Magyar kezdőidő (mp)","duration":"Minta hossza (mp)"}
    for i,(k,v) in enumerate(values.items()):
        ttk.Label(window,text=labels[k]).grid(row=i,column=0,padx=5,pady=4)
        ttk.Entry(window,textvariable=v,width=52).grid(row=i,column=1)
        if k in ("original","hungarian"):
            ttk.Button(window,text="Tallózás",command=lambda v=v:v.set(filedialog.askopenfilename(parent=window) or v.get())).grid(row=i,column=2)
    ttk.Label(window,text="Ugyanannak a szereplőnek tiszta, egyedüli beszédét válaszd ki mindkét filmből.\nA párosítás kézi, a későbbi felismerés kísérleti.").grid(row=6,columnspan=3,pady=8)
    def save():
        try:
            name=values["name"].get().strip()
            a=float(values["original_start"].get()); b=float(values["hungarian_start"].get()); dur=float(values["duration"].get())
            if not name or min(a,b)<0 or not 3<=dur<=20:
                raise ValueError("Név, nem negatív kezdőidő és 3–20 mp szükséges.")
            directory=root/"Profiles"
            directory.mkdir(exist_ok=True)
            index=pathlib.Path(output.get()) if output.get() else directory/"speakers.json"
            data=json.loads(index.read_text(encoding="utf-8")) if index.exists() else {"speakers":[]}
            import tempfile
            with tempfile.TemporaryDirectory(dir=directory) as tmp:
                orig=pathlib.Path(tmp)/"original.wav"
                extract(values["original"].get(),a,dur,orig)
                vec=embedding(str(orig))
                if vec is None:
                    raise ValueError("Nem elég tiszta beszéd az eredeti mintában.")
                hu=directory/(uuid.uuid4().hex+".wav")
                extract(values["hungarian"].get(),b,dur,hu)
            data["speakers"].append({"name":name,"embedding":vec,"hungarian":str(hu)})
            pending=index.with_suffix(".tmp")
            pending.write_text(json.dumps(data,ensure_ascii=False),encoding="utf-8")
            pending.replace(index)
            output.set(str(index))
            messagebox.showinfo("Profil","A hangprofil mentve.",parent=window)
        except Exception as e:
            messagebox.showerror("Hiba",str(e),parent=window)
    ttk.Button(window,text="Szereplő hozzáadása",command=save).grid(row=7,columnspan=3,pady=10)
