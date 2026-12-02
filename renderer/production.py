"""Score a set of live recordings, animate the miniature, then mix and screen it."""
import json
import csv
import math
import os
import re
import shutil
import subprocess
import time
import wave
from functools import lru_cache
from pathlib import Path

import numpy as np
import requests
from PIL import Image, ImageStat

ROOT = Path(__file__).resolve().parents[1]
THEMES = {"station": ("The Last Departure", "An empty platform wakes for a train that runs on sound."),
          "observatory": ("The Listening Sky", "An observatory listens for a signal and answers with a turn of its telescope."),
          "stage": ("After the Curtain", "A tiny theatre comes to life for a performance played by the room itself.")}
RATE = 24000

def blender_path():
    candidates = [os.getenv("BLENDER_BIN"), shutil.which("blender")]
    candidates.extend(str(p) for p in (ROOT/".runtime").rglob("blender.exe"))
    return next((s for s in candidates if s and Path(s).is_file()), None)

def audio(path):
    with wave.open(str(path)) as f:
        sr = f.getframerate()
        x = np.frombuffer(f.readframes(f.getnframes()),dtype="<i2").astype(float)/32768
    if sr != RATE:
        x = np.interp(np.arange(max(1,round(len(x)*RATE/sr)))*sr/RATE, np.arange(len(x)), x)
    return x

def features(x):
    n = 240
    padded = np.pad(x,(0,(-len(x)) % n))
    energy = np.sqrt(np.mean(padded.reshape(-1,n)**2,axis=1))
    # Contrast against the local floor to distinguish a tap from steady room tone.
    floor = max(.002, float(energy.max())*.035)
    active = np.flatnonzero(energy>floor)
    events = []
    for i,level in enumerate(energy):
        prior = energy[max(0,i-9):max(0,i-1)]
        onset = level > max(floor*2, float(energy.max())*.13, (np.median(prior)*2.6 if len(prior) else 0))
        if onset and (not events or i/100-events[-1]>.14):
            events.append(i/100)
    duration=len(x)/RATE
    density = len(active)/max(1,len(energy))
    kind="impact" if events and (density<.55 or duration<.65) else ("sweep" if density>.6 else "texture")
    spectrum = abs(np.fft.rfft(x[::4]))
    centroid=float(np.sum(spectrum*np.fft.rfftfreq(len(x[::4]),4/RATE))/max(1,spectrum.sum()))
    return {"kind":kind,"duration":round(duration,2),"hits":events[:20],"tone":"bright" if centroid>1300 else "low","energy":round(float(energy.mean()),3),"sound_labels":sound_labels(x)}

@lru_cache(maxsize=1)
def acoustic_model():
    directory=ROOT/".runtime"/"yamnet"
    if not (directory/"yamnet.onnx").is_file():
        return None
    import onnxruntime as ort
    settings=ort.SessionOptions()
    settings.intra_op_num_threads=2
    session=ort.InferenceSession(str(directory/"yamnet.onnx"),settings,providers=["CPUExecutionProvider"])
    with (directory/"yamnet_class_map.csv").open(encoding="utf8") as f:
        names=[row["display_name"] for row in csv.DictReader(f)]
    return session,names

def sound_labels(x):
    acoustic=acoustic_model()
    if acoustic is None:
        return []
    session,names=acoustic
    samples=np.interp(np.arange(0,len(x),RATE/16000),np.arange(len(x)),x).astype("float32")
    samples=np.pad(samples,(0,max(0,15600-len(samples))))
    scores=session.run(["output_0"],{"waveform":samples})[0].mean(axis=0)
    return [names[i] for i in np.argsort(scores)[-3:][::-1] if scores[i]>.08]

@lru_cache(maxsize=1)
def speech_model():
    target = ROOT/".runtime"/"whisper-tiny"
    if not (target/"model.bin").is_file():
        return None
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        return None
    return WhisperModel(str(target), device="cpu",compute_type="int8",cpu_threads=3)

def transcribe(path):
    model = speech_model()
    if not model:
        return ""
    samples = audio(path)
    pcm = np.interp(np.arange(0, len(samples), RATE / 16000), np.arange(len(samples)), samples).astype("float32")
    parts,_ = model.transcribe(pcm,beam_size=2,vad_filter=True,condition_on_previous_text=False)
    return " ".join(p.text.strip() for p in parts if p.no_speech_prob<.65 and p.avg_logprob>-1.25)[:240]

def direct(genre, observations):
    auto=genre.casefold()=="auto"
    kinds=[o["kind"] for o in observations]
    inferred="Mystery" if "voice" in kinds else ("Science fiction" if "sweep" in kinds else "Fable")
    genre = inferred if auto else genre
    theme="observatory" if re.search(r"sci|space|cosm",genre,re.I) else ("stage" if re.search(r"rom|com|fable|music",genre,re.I) else "station")
    title,story=THEMES[theme]
    output={"genre":genre,"title":title,"premise":story,"theme":theme,"director":"Procedural director"}
    endpoint=os.getenv("DIRECTOR_URL","http://127.0.0.1:8092/v1/chat/completions")
    prompt=("Direct a short tactile miniature film in exactly one location. Select one: a clockwork railway station (station), "
            "a brass orrery (observatory), or a revolving paper moon (stage). A bell, signal lamp and radio exist in every world. "
            "Stage each recording in sequence. Choose an executable action per recording: bell (mallet strikes), "
            "signal (lamp pulses), receiver (radio needle responds), or motion (train travels, orrery turns, or paper moon revolves). "
            "Make the final action resolve a tiny mystery. Describe only what those actual props can perform. "
            "Return a JSON object containing title, premise, theme, genre, and actions, an array of action names in recording order. "
            "The theme must exactly match station, observatory or stage. Genre: "+("choose automatically" if auto else genre)+
            ". Observed recordings: "+json.dumps(observations,ensure_ascii=False))
    try:
        strings={k:{"type":"string"} for k in ("title","premise","genre")}
        schema={"type":"object","properties":{**strings,"theme":{"enum":list(THEMES)},
                "actions":{"type":"array","minItems":len(observations),"maxItems":len(observations),
                           "items":{"enum":["bell","signal","receiver","motion"]}}},"required":[*strings,"theme","actions"],"additionalProperties":False}
        response=requests.post(endpoint,json={"messages":[{"role":"user","content":prompt+" /no_think"}],"max_tokens":320,"temperature":.65,
            "response_format":{"type":"json_schema","json_schema":{"name":"film_plan","schema":schema}},"chat_template_kwargs":{"enable_thinking":False}},timeout=(2,100))
        response.raise_for_status()
        raw=response.json()["choices"][0]["message"]["content"]
        obj=json.loads(raw)
        if obj["theme"] in THEMES and all(isinstance(obj[k],str) and obj[k].strip() for k in ("title","premise","genre")):
            output.update(title=obj["title"][:80],premise=obj["premise"][:360],theme=obj["theme"],genre=obj["genre"][:50] if auto else genre,director="Qwen · local")
            actions=obj.get("actions")
            if isinstance(actions,list) and len(actions)==len(observations) and all(isinstance(a,str) and a in ("bell","signal","receiver","motion") for a in actions):
                output["actions"]=actions
    except (requests.RequestException,ValueError,KeyError,IndexError,TypeError):
        pass
    return output

def write_wav(path,x):
    with wave.open(str(path),"wb") as w:
        w.setparams((1,2,RATE,0,"NONE",""))
        w.writeframes((np.clip(x,-.98,.98)*32767).astype("<i2").tobytes())

def blank_frame(path):
    try:
        with Image.open(path) as image:
            image.thumbnail((96,54))
            return max(ImageStat.Stat(image.convert("RGB")).stddev)<2
    except (OSError,ValueError):
        return True

def review_shots(blender,folder,frames,plan,update):
    fps=plan["fps"]
    total=round(plan["duration"]*fps)
    starts={1, max(1,round((plan["duration"]-1.16)*fps)+1)}
    for cue in plan["cues"]:
        frame=max(1,round((cue["start"]-.23)*fps)+1)
        if frame>=fps//2:
            starts.add(frame)
    boundaries=sorted(starts)+[total+1]
    reports=[]
    for first,stop in zip(boundaries,boundaries[1:]):
        # Inspect opening, middle and closing frames of each camera setup.
        probes={first,(first+stop-1)//2,stop-1}
        broken=lambda: any(blank_frame(frames/f"{f:04d}.png") for f in probes)
        fixed=False
        if broken():
            update(step=f"Reframing shot at {first/fps:.1f}s")
            repair=folder/"repair.json"
            repair.write_text(json.dumps({**plan,"repair_range":[first,stop-1]}),encoding="utf8")
            with (folder/"repair.log").open("a",encoding="utf8") as log:
                subprocess.run([blender,"-b","--python-exit-code","2","-P",str(ROOT/"renderer/miniature.py"),"--",str(repair),str(frames)],check=True,stdout=log,stderr=subprocess.STDOUT)
            if broken():
                raise RuntimeError("A shot is still blank after its second camera setup.")
            fixed=True
        reports.append({"first_frame":first,"last_frame":stop-1,"reframed":fixed})
    (folder/"review.json").write_text(json.dumps(reports),encoding="utf8")

def score(folder,brief,update):
    files=sorted(folder.glob("take-*.wav"))
    samples=[audio(p) for p in files]
    obs=[features(x) for x in samples]
    for p, entry in zip(files,obs):
        words=transcribe(p)
        if words:
            entry.update(kind="voice",words=words)
    lo,hi={"short":(8,12),"medium":(15,20),"long":(30,30)}[brief["format"]]
    duration=max(lo,min(hi,round(sum(o["duration"] for o in obs)+2)))
    direction=direct(brief["genre"],obs)
    defaults=[{"impact":"bell" if i%2==0 else "signal","voice":"receiver"}.get(o["kind"],"motion") for i,o in enumerate(obs)]
    actions=direction.pop("actions",defaults)
    out=np.zeros(RATE*duration)
    weights=np.array([max(.7,o["duration"]) for o in obs])**.75
    spans=weights/weights.sum()*(duration-1.35)
    at=.65
    cues=[]
    for i,(x,o,span) in enumerate(zip(samples,obs,spans)):
        # Reserve a little air between consecutive takes. Compress long clips with
        # pitch-preserving atempo so voiced words and overtones keep their pitch.
        available=max(.2,span-.12)
        speed=max(1.,len(x)/RATE/available)
        if speed>1.005:
            p=folder/f"fit-{i}.wav"
            chain=[]
            factor=speed
            while factor>2:
                chain.append("atempo=2");factor/=2
            chain.append(f"atempo={factor:.6f}")
            subprocess.run(["ffmpeg","-loglevel","error","-y","-i",str(files[i]),"-af",",".join(chain),"-ar",str(RATE),str(p)],check=True)
            x=audio(p)
        offset=round(at*RATE)
        x=x[:min(len(out)-offset,round(available*RATE))]
        fade=min(int(.008*RATE),len(x)//2)
        if fade:
            x=x.copy()
            x[:fade]*=np.linspace(0,1,fade)
            x[-fade:]*=np.linspace(1,0,fade)
        out[offset:offset+len(x)] += x
        end=at+len(x)/RATE
        cues.append({"take":i+1,"start":round(at,3),"end":round(end,3),"kind":o["kind"],"action":actions[i],"tone":o["tone"],
                "hits":[round(at+h/speed,3) for h in o["hits"] if at+h/speed<end],"words":o.get("words","")})
        at+=span
    peak=max(.001,float(np.max(abs(out))))
    write_wav(folder/"mix.wav",out*min(2.2,.90/peak))
    plan={**direction,"duration":duration,"fps":int(os.getenv("FILM_FPS","24")),"width":int(os.getenv("FILM_WIDTH","1280")),
          "height":int(os.getenv("FILM_HEIGHT","720")),"cues":cues}
    (folder/"plan.json").write_text(json.dumps(plan,ensure_ascii=False),encoding="utf8")
    return plan

def produce(folder,brief,update):
    update(state="working",step="Listening to the takes",progress=4)
    blender=blender_path()
    if not blender:
        raise RuntimeError("Blender is unavailable. Set BLENDER_BIN and restart the studio.")
    plan=score(folder,brief,update)
    frames=folder/"frames";frames.mkdir(exist_ok=True)
    count=round(plan["duration"]*plan["fps"])
    update(step="Rendering the miniature",progress=12,plan=plan)
    with (folder/"blender.log").open("w",encoding="utf8") as log:
        proc=subprocess.Popen([blender,"-b","--python-exit-code","2","-P",str(ROOT/"renderer/miniature.py"),"--",str(folder/"plan.json"),str(frames)],stdout=log,stderr=subprocess.STDOUT)
        while proc.poll() is None:
            n=len(list(frames.glob("*.png")))
            # Reading the previous frame avoids a partially written PNG.
            if n>1 and (n%12<5 or not (folder/"preview.jpg").exists()):
                candidate=frames/f"{n-1:04d}.png"
                if candidate.is_file():
                    with Image.open(candidate) as im:
                        im.thumbnail((800,450))
                        im.convert("RGB").save(folder/"preview.tmp",format="JPEG",quality=83)
                    (folder/"preview.tmp").replace(folder/"preview.jpg")
            update(progress=min(91,12+round(79*n/count)),frame=n,total=count)
            time.sleep(1.5)
    if proc.returncode or not (frames/f"{count:04d}.png").is_file():
        raise RuntimeError("Blender stopped before completing the shot. See the local blender.log.")
    update(step="Reviewing the picture and mixing the master",progress=93)
    review_shots(blender,folder,frames,plan,update)
    movie=folder/"film.mp4"
    subprocess.run(["ffmpeg","-loglevel","error","-y","-framerate",str(plan["fps"]),"-start_number","1","-i",str(frames/"%04d.png"),"-i",str(folder/"mix.wav"),
        "-map","0:v:0","-map","1:a:0","-c:v","libx264","-preset","veryfast","-crf","17","-pix_fmt","yuv420p","-c:a","aac","-b:a","192k","-movflags","+faststart",str(movie)],check=True)
    info=json.loads(subprocess.check_output(["ffprobe","-v","error","-show_streams","-show_format","-of","json",str(movie)]))
    if {s["codec_type"] for s in info["streams"]}!={"video","audio"} or abs(float(info["format"]["duration"])-plan["duration"])>.12:
        raise RuntimeError("The exported film failed its audio or duration check.")
    shutil.rmtree(frames)

