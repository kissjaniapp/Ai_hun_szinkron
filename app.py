import os
import pathlib
import tempfile
import subprocess
import threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import queue
import wave
import json
import time
import sys
import winsound
import shutil
from types import SimpleNamespace
from profiles import choose_reference, profile_dialog
from voice_library import library_dialog
from timing import speech_window, tempo_plan, equivalent_candidates
from audio_mix import separate, mix_soundtrack

ROOT = pathlib.Path(os.environ.get("AI_SZINKRON_ROOT", str(pathlib.Path(os.environ.get("LOCALAPPDATA", str(pathlib.Path.home()))) / "AI_Szinkron")))
CACHE = ROOT / "Cache"
CACHE.mkdir(parents=True, exist_ok=True)
ROOT.mkdir(parents=True, exist_ok=True)
os.environ.setdefault("HF_HOME", str(ROOT / "models"))
os.environ.setdefault("TTS_HOME", str(ROOT / "models"))
MODEL = "tts_models/multilingual/multi-dataset/xtts_v2"

def run(*args):
    subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y", *map(str,args)], check=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))

def dub(source, target, lang, reference, gpu, log, profiles=None, sample_start=0, sample_duration=30, progress=lambda stage, pct, detail: None, preview=False):
    import torch
    import numpy as np
    import soundfile as sf
    from faster_whisper import WhisperModel
    from transformers import MarianMTModel, MarianTokenizer
    from TTS.api import TTS
    if gpu == "NVIDIA GPU" and not torch.cuda.is_available():
        raise RuntimeError("A GPU módhoz CUDA-s PyTorch szükséges. Használd a GPU telepítése gombot, majd indítsd újra a programot.")
    device = "cuda" if gpu != "CPU" and torch.cuda.is_available() else "cpu"
    if device == "cuda":
        torch.zeros(1, device="cuda")
    progress("Hang előkészítése", None, "GPU: " + torch.cuda.get_device_name(0) if device == "cuda" else "CPU")
    log("Eszköz: " + device)
    with tempfile.TemporaryDirectory(prefix="dub-", dir=CACHE) as folder:
        d = pathlib.Path(folder)
        if reference:
            log("Magyar hangminta kinyerése hang- vagy videófájlból...")
            prepared = d / "reference.wav"
            run("-ss", sample_start, "-i", reference, "-t", sample_duration, "-map", "0:a:0", "-vn", "-ac", "1", "-ar", "24000", prepared)
            if sf.info(prepared).duration < 6:
                raise ValueError("A kiválasztott magyar hangmintának legalább 6 másodpercesnek kell lennie.")
            reference = str(prepared)
        stereo = d / "original.wav"
        run("-i", source, "-map", "0:a:0", "-vn", "-ac", "2", "-ar", "44100", stereo)
        progress("Beszéd és háttér elkülönítése", None, "Demucs modell betöltése")
        vocals, background = separate(stereo, d, device, log, lambda f: progress("Beszéd és háttér elkülönítése", 5+25*f, f"{f*100:.0f}%"))
        audio = d / "input.wav"
        run("-i", vocals, "-ac", "1", "-ar", "16000", audio)
        log("Beszédfelismerés...")
        progress("Beszédfelismerés", None, "Whisper modell betöltése / letöltése")
        # CTranslate2 needs CUDA 12 cuBLAS and cuDNN 9, provided by compatible PyTorch wheels on Windows.
        whisper = WhisperModel("small", device=device, compute_type="float16" if device == "cuda" else "int8")
        segments, info = whisper.transcribe(str(audio), language=lang, task="translate" if lang == "ja" else "transcribe", vad_filter=True)
        duration_total = max(float(info.duration or 0), 0.001)
        collected = []
        for seg in segments:
            collected.append(seg)
            progress("Beszédfelismerés", min(39, 30 + 9 * seg.end / duration_total), f"Felismert beszéd: {seg.end:.0f} / {duration_total:.0f} mp")
        segments = collected
        if preview and segments:
            # Score candidate 30-second windows by recognized speech coverage.
            width = min(30.0, duration_total)
            last = max(0.0, duration_total-width)
            candidates = {0.0, last}
            for seg in segments:
                candidates.add(max(0.0,min(last,seg.start)))
                candidates.add(max(0.0,min(last,seg.end-width)))
            def score(t):
                return sum(max(0.0,min(t+width,x.end)-max(t,x.start)) for x in segments)
            begin = max(sorted(candidates), key=score)
            finish = begin+width
            log(f"Próbaszinkron: {begin:.1f}–{finish:.1f} mp (legtöbb felismert beszéd).")
            clip = d / "preview_input.wav"
            run("-ss",begin,"-i",audio,"-t",width,"-ac",1,"-ar",16000,clip)
            audio = clip
            for name, original in [("stereo", stereo), ("background", background)]:
                cropped = d / (name+"_preview.wav")
                run("-ss",begin,"-i",original,"-t",width,"-ac",2,"-ar",44100,cropped)
                if name == "stereo":
                    stereo = cropped
                else:
                    background = cropped
            # Keep entire sentences inside the selected window, prefer those with most overlap.
            segments = [SimpleNamespace(start=max(0.0,x.start-begin),end=min(width,x.end-begin),text=x.text) for x in segments if x.start>=begin-0.01 and x.end<=finish+0.01]
            if not segments:
                raise RuntimeError("A próbaablakban nincs teljes beszédszakasz.")
        progress("Fordítómodell", 40, "Beszédfelismerés kész")
        if not segments:
            raise RuntimeError("Nem található beszéd.")
        if info.language not in ("ja", "en"):
            raise RuntimeError("Csak angol és japán bemenet támogatott.")
        del whisper
        mid = "Helsinki-NLP/opus-mt-en-hu"
        log("Fordítómodell betöltése...")
        tok = MarianTokenizer.from_pretrained(mid)
        translator = MarianMTModel.from_pretrained(mid).to(device).eval()
        progress("Hangmodell", None, "Magyar hangmodell betöltése / letöltése")
        log("Hangmodell betöltése...")
        os.environ["COQUI_TOS_AGREED"] = "1"  # A felhasználó a felületen elfogadta.
        tts = TTS(MODEL).to(device)
        if "hu" not in tts.languages:
            raise RuntimeError("A letöltött modell nem támogatja a magyar nyelvet.")
        progress("Fordítás és hanggenerálás", 45, f"0 / {len(segments)} szakasz")
        started = time.monotonic()
        sr = 24000
        # A hangsáv mérete a film hosszával arányos, lemezre írjuk.
        out = d / "dub.wav"
        ref = d / "ref.wav"
        cursor = 0
        replaced_intervals = []
        with wave.open(str(audio), "rb") as wav:
            total = wav.getnframes() / wav.getframerate()
        with sf.SoundFile(out, mode="w", samplerate=sr, channels=1, subtype="PCM_16") as stream:
            def silence(count):
                while count > 0:
                    n = min(count, sr * 10)
                    stream.write(np.zeros(n, dtype=np.float32))
                    count -= n
            for i, seg in enumerate(segments):
                elapsed = time.monotonic() - started
                remaining = elapsed / i * (len(segments)-i) if i else 0
                progress("Fordítás és hanggenerálás", 45 + 50*i/len(segments), f"{i} / {len(segments)} szakasz · becsült hátralévő: {remaining/60:.1f} perc" if i else f"0 / {len(segments)} szakasz")
                start = max(cursor, round(seg.start * sr))
                next_start = segments[i+1].start if i+1 < len(segments) else None
                end, limit = speech_window(start, seg.end, next_start, round(total * sr), sr)
                if not seg.text.strip():
                    continue
                inputs = tok([seg.text], return_tensors="pt", padding=True, truncation=True).to(device)
                with torch.inference_mode():
                    hu = tok.batch_decode(translator.generate(**inputs, max_new_tokens=256), skip_special_tokens=True)[0]
                log(f"{i+1}/{len(segments)}: {hu}")
                if not hu.strip():
                    continue
                matched = choose_reference(profiles, str(audio), seg.start, seg.end) if profiles else None
                if matched:
                    sample = matched
                elif reference:
                    sample = reference
                else:
                    raise RuntimeError("Nincs alapértelmezett magyar hang. Válassz hangot az adatbázisban vagy adj meg magyar mintát.")
                raw = d / "line.wav"
                fitted = d / "fit.wav"
                tts.tts_to_file(text=hu, speaker_wav=str(sample), language="hu", file_path=str(raw))
                length = sf.info(raw).duration
                slot = max(0.001, (end-start)/sr)
                available = max(0.001, (limit-start)/sr)
                ratio, expected = tempo_plan(length, slot, available)
                if expected > available + 0.05:
                    with torch.inference_mode():
                        variants = tok.batch_decode(translator.generate(**inputs, max_new_tokens=256, num_beams=4, num_return_sequences=4, length_penalty=0.7), skip_special_tokens=True)
                    candidate_file = d / "candidate.wav"
                    for candidate in equivalent_candidates(hu, variants)[:2]:
                        tts.tts_to_file(text=candidate, speaker_wav=str(sample), language="hu", file_path=str(candidate_file))
                        candidate_length = sf.info(candidate_file).duration
                        if 0 < candidate_length < length:
                            candidate_file.replace(raw)
                            length = candidate_length
                            hu = candidate
                            ratio, expected = tempo_plan(length, slot, available)
                            log("Rövidebb fordítási változat: " + hu)
                        if expected <= available + 0.05:
                            break
                if expected > available + 0.05:
                    log(f"Időzítési eltérés: a teljes mondat megmarad, várható csúszás {expected-available:.2f} mp.")
                elif expected > slot + 0.05:
                    log("A következő megszólalás előtti szünet felhasználva.")
                run("-i", raw, "-af", f"atempo={ratio}", "-ar", sr, "-ac", 1, fitted)
                data, _ = sf.read(fitted, dtype="float32")
                silence(start-cursor)
                stream.write(data)
                cursor = start + len(data)
                replaced_intervals.append((seg.start, seg.end))
            silence(max(0, round(total*sr)-cursor))
        progress("Háttérzene és effektek visszakeverése", None, "Sztereó magyar hangsáv készítése")
        speech441 = d / "speech441.wav"
        mixed = d / "mixed.wav"
        run("-i",out,"-ac",2,"-ar",44100,speech441)
        mix_soundtrack(stereo, background, speech441, replaced_intervals, mixed)
        if preview:
            shutil.copyfile(mixed, target)
            progress("Kész", 100, "Próbaszinkron elkészült; lejátszható.")
            return
        progress("MKV mentése", None, "Időzített hangsáv és videó egyesítése")
        log("MKV mentése: eredeti és magyar hangsáv...")
        run("-i", source, "-i", mixed, "-map", "0:v:0", "-map", "0:a:0", "-map", "1:a:0",
            "-c:v", "copy", "-c:a:0", "copy", "-c:a:1", "aac", "-b:a:1", "160k",
            "-metadata:s:a:1", "language=hun", "-metadata:s:a:1", "title=AI magyar",
            "-disposition:a:0", "0", "-disposition:a:1", "default", target)
        log("Elkészült: " + str(target))
        progress("Kész", 100, "A film elkészült.")

def main():
    root = tk.Tk()
    if (ROOT / "app.ico").is_file():
        root.iconbitmap(default=str(ROOT / "app.ico"))
    root.title("AI Szinkron Fordító – v0.6.1 kísérleti")
    root.geometry("960x850")
    frame = ttk.Frame(root, padding=16)
    frame.pack(fill="both", expand=True)
    source, target, ref = (tk.StringVar() for _ in range(3))
    profile = tk.StringVar(value=str(ROOT / "Profiles" / "library.json") if (ROOT / "Profiles" / "library.json").exists() else "")
    lang = tk.StringVar(value="en")
    gpu = tk.StringVar(value="Automatikus")
    acceptance = ROOT / "accepted_terms_v1.txt"
    terms = "AI Szinkron Fordító – hangfelhasználás és modelllicenc v1"
    try:
        accepted = acceptance.read_text(encoding="utf-8").strip() == terms
    except OSError:
        accepted = False
    if not accepted:
        accepted = messagebox.askyesno("Első indítás – felhasználási feltételek", "Csak olyan hangmintát használj, amelynek felhasználására jogosult vagy. Az XTTS-v2 modell licence: https://huggingface.co/coqui/XTTS-v2/blob/main/LICENSE.txt\n\nElolvastad és elfogadod a modell licencfeltételeit, és vállalod a jogszerű hangfelhasználást?", parent=root)
        if not accepted:
            root.destroy()
            return
        try:
            acceptance.write_text(terms, encoding="utf-8")
        except OSError as exc:
            messagebox.showwarning("Beállítás mentése", "Az elfogadás nem menthető: " + str(exc), parent=root)
    consent = tk.BooleanVar(value=accepted)
    def field(label, var, choose):
        row = ttk.Frame(frame); row.pack(fill="x", pady=5)
        ttk.Label(row, text=label, width=34).pack(side="left")
        ttk.Entry(row, textvariable=var).pack(side="left", fill="x", expand=True)
        ttk.Button(row, text="Tallózás", command=lambda: var.set(choose() or var.get())).pack(side="left")
    field("1. Fordítandó videó", source, lambda: filedialog.askopenfilename(filetypes=[("Videó", "*.mp4 *.mkv *.avi *.mov *.webm *.m4v *.ts"), ("Minden fájl", "*.*")]))
    field("2. Magyar referencia (opció)", ref, lambda: filedialog.askopenfilename(filetypes=[("Hang és videó", "*.wav *.mp3 *.flac *.m4a *.aac *.ogg *.ac3 *.mp4 *.mkv *.avi *.mov *.webm *.m4v *.ts"), ("Minden fájl", "*.*")]))
    sample_start = tk.StringVar(value="0")
    sample_duration = tk.StringVar(value="30")
    sample_row = ttk.Frame(frame); sample_row.pack(fill="x", pady=4)
    ttk.Label(sample_row, text="Referencia kezdete (mp)").pack(side="left")
    ttk.Entry(sample_row, textvariable=sample_start, width=8).pack(side="left", padx=5)
    ttk.Label(sample_row, text="Referencia hossza (6–60 mp)").pack(side="left")
    ttk.Entry(sample_row, textvariable=sample_duration, width=8).pack(side="left", padx=5)
    def choose_output():
        initial = pathlib.Path(source.get()).stem + "_magyar.mkv" if source.get() else "szinkronizalt.mkv"
        return filedialog.asksaveasfilename(defaultextension=".mkv", initialfile=initial, filetypes=[("MKV videó", "*.mkv")])
    field("3. Szinkronizált videó mentése", target, choose_output)
    ttk.Label(frame, text="A kép változatlan marad: eredeti felbontás, képkockasebesség és videokódolás.").pack(anchor="w", pady=3)
    field("Hangprofil gyűjtemény", profile, lambda: filedialog.askopenfilename(filetypes=[("Profil", "*.json")]))
    ttk.Button(frame, text="Magyar hangprofil készítése két filmből", command=lambda: profile_dialog(root, ROOT, consent.get(), profile)).pack(anchor="w")
    ttk.Button(frame, text="Videó hangelemzése / Szinkronhang-adatbázis / Tesztelő", command=lambda: library_dialog(root, ROOT, consent.get(), profile, ref)).pack(anchor="w", pady=5)
    ttk.Label(frame, text="Forrásnyelv").pack(anchor="w")
    ttk.Combobox(frame, textvariable=lang, values=["en","ja"], state="readonly").pack(anchor="w")
    device_row = ttk.Frame(frame); device_row.pack(fill="x", pady=4)
    ttk.Label(device_row, text="Számítási mód").pack(side="left")
    ttk.Combobox(device_row, textvariable=gpu, values=["Automatikus","CPU","NVIDIA GPU"], state="readonly", width=18).pack(side="left", padx=8)
    def gpu_test():
        try:
            import torch
            import ctranslate2
            if not torch.cuda.is_available():
                raise RuntimeError("CUDA nem érhető el. A GPU telepítése gombbal telepíthető a CUDA-s környezet.")
            torch.zeros(1, device="cuda")
            if ctranslate2.get_cuda_device_count() < 1:
                raise RuntimeError("A Whisper CUDA eszköze nem érhető el.")
            messagebox.showinfo("GPU ellenőrzése", torch.cuda.get_device_name(0) + "\nPyTorch CUDA: " + str(torch.version.cuda) + "\nCTranslate2 GPU elérhető.", parent=root)
        except Exception as exc:
            messagebox.showerror("GPU ellenőrzése", str(exc), parent=root)
    ttk.Button(device_row, text="GPU ellenőrzése", command=gpu_test).pack(side="left", padx=4)
    def install_gpu():
        if str(button["state"]) == "disabled":
            return
        if messagebox.askyesno("GPU telepítése", "A CUDA-s PyTorch több GB letöltést igényelhet. A program bezárul, majd a grafikus indító telepíti a GPU csomagot. Folytatod?", parent=root):
            exe = ROOT / "AI_Szinkron_Fordito.exe"
            if not exe.is_file():
                messagebox.showerror("Hiba", "Nem található a grafikus indító."); return
            restart_env = os.environ.copy()
            for key in list(restart_env):
                if key.startswith("_PYI_") or key == "_MEIPASS2":
                    restart_env.pop(key, None)
            restart_env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
            subprocess.Popen([str(exe), "--gpu"], cwd=ROOT, env=restart_env, creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
            root.destroy()
    ttk.Button(device_row, text="GPU telepítése", command=install_gpu).pack(side="left", padx=4)
    stage_text = tk.StringVar(value="Feldolgozásra vár")
    detail_text = tk.StringVar(value="")
    percent_text = tk.StringVar(value="0%")
    ttk.Label(frame, textvariable=stage_text, font=("Segoe UI", 11, "bold")).pack(anchor="w")
    ttk.Label(frame, text="Hang → Szétválasztás → Beszédfelismerés → Fordítás → Hanggenerálás → Keverés → Mentés").pack(anchor="w")
    progress_row = ttk.Frame(frame); progress_row.pack(fill="x", pady=4)
    progress_bar = ttk.Progressbar(progress_row, maximum=100, mode="determinate"); progress_bar.pack(side="left", fill="x", expand=True)
    ttk.Label(progress_row, textvariable=percent_text, width=9).pack(side="left")
    ttk.Label(frame, textvariable=detail_text).pack(anchor="w")
    ttk.Label(frame, text="Kísérleti: beszédcsere, háttérzene és effektek visszakeverése; eredeti hangsáv megmarad.", wraplength=740).pack(anchor="w")
    logbox = tk.Text(frame, height=12); logbox.pack(fill="both", expand=True)
    messages = queue.Queue()
    def poll():
        while not messages.empty():
            kind, msg = messages.get()
            if kind == "progress":
                stage, pct, detail = msg
                stage_text.set(stage); detail_text.set(detail)
                progress_bar.stop()
                if pct is None:
                    progress_bar.config(mode="indeterminate"); progress_bar.start(12); percent_text.set("Dolgozik")
                else:
                    progress_bar.config(mode="determinate", value=pct); percent_text.set(f"{pct:.0f}%")
                continue
            if kind == "error":
                progress_bar.stop(); stage_text.set("Hiba"); percent_text.set("Hiba")
            logbox.insert("end", msg+"\n"); logbox.see("end")
            if kind == "done":
                button.config(state="normal")
                preview_button.config(state="normal")
                play_button.config(state="normal" if preview_file.is_file() else "disabled")
        root.after(100,poll)
    preview_file = CACHE / "probaszinkron.wav"
    def play_preview():
        if preview_file.is_file():
            winsound.PlaySound(str(preview_file), winsound.SND_FILENAME | winsound.SND_ASYNC)
    def start(preview=False):
        s,t,r = source.get(),target.get(),ref.get()
        if preview:
            t = str(preview_file)
        if not consent.get() or not pathlib.Path(s).is_file() or (not preview and not t.lower().endswith(".mkv")) or pathlib.Path(s).resolve()==pathlib.Path(t).resolve() or (r and not pathlib.Path(r).is_file()):
            messagebox.showerror("Hiba", "Ellenőrizd a filmfájlt, a külön MKV kimenetet, a hangmintát és az engedélyt."); return
        if not preview and pathlib.Path(t).exists() and not messagebox.askyesno("Felülírás", "Felülírható a kimenet?"): return
        l,g = lang.get(),gpu.get()
        selected_profile = profile.get()
        try:
            profiles = json.loads(pathlib.Path(selected_profile).read_text(encoding="utf-8")) if selected_profile else None
            a = float(sample_start.get().replace(",", "."))
            duration = float(sample_duration.get().replace(",", "."))
            import math
            if not math.isfinite(a) or not math.isfinite(duration) or a < 0 or not 6 <= duration <= 60:
                raise ValueError("A minta kezdete nem lehet negatív, hossza 6–60 másodperc legyen.")
            if not r and profiles:
                a = 0
                duration = 60
                r = profiles.get("voices", {}).get(profiles.get("default"), "")
            if not r or not pathlib.Path(r).is_file():
                raise ValueError("Válassz alapértelmezett magyar hangot vagy adj meg magyar hangmintát.")
        except Exception as e:
            messagebox.showerror("Profilhiba", str(e)); return
        winsound.PlaySound(None,0)
        button.config(state="disabled")
        preview_button.config(state="disabled")
        play_button.config(state="disabled")
        if preview:
            preview_file.unlink(missing_ok=True)
        def worker():
            try: dub(s,t,l,r,g,lambda x:messages.put(("log",x)),profiles,a,duration,lambda stage,pct,detail:messages.put(("progress",(stage,pct,detail))),preview=preview)
            except Exception as e: messages.put(("error","Hiba: "+str(e)))
            finally: messages.put(("done","Feldolgozás vége."))
        threading.Thread(target=worker,daemon=True).start()
    actions = ttk.Frame(frame); actions.pack(pady=8)
    preview_button = ttk.Button(actions,text="Minta (30 mp)",command=lambda:start(True)); preview_button.pack(side="left",padx=5)
    play_button = ttk.Button(actions,text="Minta lejátszása",command=play_preview,state="disabled"); play_button.pack(side="left",padx=5)
    ttk.Button(actions,text="Leállítás (lejátszás)",command=lambda:winsound.PlaySound(None,0)).pack(side="left",padx=5)
    button = ttk.Button(actions,text="Teljes videó szinkronizálása",command=start); button.pack(side="left",padx=5)
    poll(); root.mainloop()

if __name__ == "__main__":
    main()
