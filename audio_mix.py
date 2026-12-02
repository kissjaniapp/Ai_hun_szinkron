"""Experimental dialogue separation. Demucs is a music-vocal model, not a perfect film dialogue separator."""
import pathlib
import os

def separate(source, folder, device, log, progress=None):
    import torch
    import numpy as np
    import soundfile as sf
    from demucs.pretrained import get_model
    from demucs.apply import apply_model
    folder = pathlib.Path(folder)
    torch.hub.set_dir(str(pathlib.Path(os.environ.get("AI_SZINKRON_ROOT",folder)) / "Models" / "torch"))
    model = get_model("htdemucs").to(device).eval()
    rate = model.samplerate
    vocals = folder / "vocals.wav"
    background = folder / "background.wav"
    with sf.SoundFile(source) as src:
        if src.samplerate != rate or src.channels != 2:
            raise ValueError("A szeparáláshoz 44,1 kHz sztereó WAV szükséges.")
        total = len(src)
        chunk, context = rate * 45, rate * 3
        with sf.SoundFile(vocals,"w",rate,2,subtype="PCM_16") as v, sf.SoundFile(background,"w",rate,2,subtype="PCM_16") as b:
            for start in range(0,total,chunk):
                end=min(total,start+chunk)
                left=max(0,start-context)
                right=min(total,end+context)
                src.seek(left)
                data=src.read(right-left,dtype="float32",always_2d=True)
                mix=torch.from_numpy(data.T.copy())
                mono=mix.mean(0)
                mean=mono.mean()
                std=mono.std(unbiased=False).clamp_min(1e-5)
                normalized=(mix-mean)/std
                with torch.inference_mode():
                    stems=apply_model(model,normalized[None],device=device,shifts=0,split=True,overlap=0.25,progress=False)[0].cpu()
                voice=(stems[model.sources.index("vocals")]*std+mean).T.numpy()
                a,z=start-left,end-left
                voice=voice[a:z]
                original=data[a:z]
                v.write(np.clip(voice,-1,1))
                b.write(np.clip(original-voice,-1,1))
                if progress:
                    progress(end/max(1,total))
    del model
    if device=="cuda":
        torch.cuda.empty_cache()
    log("Beszéd/ének és háttér szétválasztása elkészült.")
    return vocals,background

def mix_soundtrack(original, background, speech, intervals, output):
    """Keep original audio outside translated speech, with 80ms fades at replacement boundaries."""
    import numpy as np
    import soundfile as sf
    with sf.SoundFile(original) as src, sf.SoundFile(background) as bg, sf.SoundFile(speech) as dub:
        rate=src.samplerate
        if bg.samplerate!=rate or dub.samplerate!=rate:
            raise ValueError("Eltérő mintavételi frekvencia.")
        total=max(len(src),len(dub))
        fade=round(rate*.08)
        ranges=sorted((max(0,round(a*rate)),max(0,round(b*rate))) for a,b in intervals if b>a)
        merged=[]
        for a,b in ranges:
            if merged and a<=merged[-1][1]+2*fade:
                merged[-1]=(merged[-1][0],max(b,merged[-1][1]))
            else:
                merged.append((a,b))
        def block(f,n):
            x=f.read(n,dtype="float32",always_2d=True)
            return np.pad(x,((0,n-len(x)),(0,0)))
        with sf.SoundFile(output,"w",rate,2,subtype="PCM_16") as out:
            idx=0
            for pos in range(0,total,rate*5):
                n=min(rate*5,total-pos)
                a=block(src,n); b=block(bg,n); d=block(dub,n)
                x=np.arange(pos,pos+n)
                mask=np.zeros(n,dtype=np.float32)
                while idx<len(merged) and merged[idx][1]+fade<=pos:
                    idx+=1
                j=idx
                while j<len(merged) and merged[j][0]-fade<pos+n:
                    lo,hi=merged[j]
                    mask=np.maximum(mask,np.clip(np.minimum((x-lo+fade)/max(1,fade),(hi+fade-x)/max(1,fade)),0,1))
                    j+=1
                result=a*(1-mask[:,None])+b*mask[:,None]+d
                out.write(np.clip(result,-1,1))
