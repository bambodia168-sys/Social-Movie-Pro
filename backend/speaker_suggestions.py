"""Lightweight episode-local acoustic casting suggestions, not identity recognition.

Pitch, pitch variation and spectral brightness are imperfect similarity features.
They cannot establish a real person's gender, age, relationship or dramatic role.
Explicit bracketed character cues can suggest a role; otherwise speaking time
ranks lead-like/supporting styles. Uncertain choices remain editable.
"""
import array
import math
import re
import subprocess
import sys
from statistics import median
from config import FFMPEG
from voices import VOICES

def pitch(samples, rate=4000):
    if len(samples)<400: return None
    avg=sum(samples)/len(samples)
    values=[x-avg for x in samples]
    if sum(x*x for x in values)/len(values)<40000: return None
    scores=[]
    for lag in range(int(rate/500),int(rate/65)+1):
        a=values[:-lag]; b=values[lag:]
        norm=math.sqrt(sum(x*x for x in a)*sum(y*y for y in b))
        scores.append((sum(x*y for x,y in zip(a,b))/norm if norm else 0,lag))
    best=max(x[0] for x in scores)
    if best<.72:return None
    for i in range(1,len(scores)-1):
        score,lag=scores[i]
        if score>=max(.72,best*.90) and score>=scores[i-1][0] and score>=scores[i+1][0]: return rate/lag
    return None

def features(pcm):
    frames=[pcm[i:i+800] for i in range(0,len(pcm)-799,800)]
    measured=[]
    for frame in frames:
        hz=pitch(frame)
        if hz is None: continue
        energy=sum(x*x for x in frame)
        if not energy: continue
        brightness=math.sqrt(sum((b-a)**2 for a,b in zip(frame,frame[1:]))/energy)
        measured.append((hz,brightness))
    if not measured or len(measured)<2: return None
    hz=median(x[0] for x in measured)
    spread=median(abs(math.log(x[0]/hz)) for x in measured)
    base=(math.log(hz),median(x[1] for x in measured),spread,len(measured)/max(1,len(frames)))
    # Spectral shape provides an extra similarity cue beyond pitch. It is
    # deliberately not a biometric identity/age/gender classifier.
    try:
        import numpy as np
        samples=np.asarray(pcm,dtype=float)
        windows=samples[:len(samples)//400*400].reshape(-1,400)
        power=np.abs(np.fft.rfft(windows*np.hanning(400),axis=1))**2
        bands=np.stack([power[:,a:b].sum(axis=1) for a,b in ((8,25),(25,50),(50,85),(85,120),(120,170),(170,200))],axis=1)
        valid=bands.sum(axis=1)>0
        if valid.any():
            fractions=bands[valid]/bands[valid].sum(axis=1,keepdims=True)
            return base+tuple(np.median(np.sqrt(fractions),axis=0).tolist())
    except ImportError:
        pass
    return base

# Only explicit tags, not dialogue talking *about* a family member.
CUES={
    'daughter':'daughter','女儿':'daughter','son':'son','儿子':'son','sister':'sister','姐姐':'sister','妹妹':'sister','brother':'brother','哥哥':'brother','弟弟':'brother',
    'old man':'old_man','老人男':'old_man','老爷爷':'old_man','old lady':'old_lady','老妇人':'old_lady',
    'grandfather':'grandfather','爷爷':'grandfather','外公':'grandfather','grandmother':'grandmother','奶奶':'grandmother','外婆':'grandmother',
    'father':'father','爸爸':'father','mother':'mother','妈妈':'mother',
    'male child':'boy','boy':'boy','男孩':'boy','female child':'girl','girl':'girl','女孩':'girl',
    'crowd':'crowd','众人':'crowd','人群':'crowd','合声':'crowd','male narrator':'narrator_male','female narrator':'narrator_female',
    'lead male':'male','lead female':'female','supporting male':'supporting_male','supporting female':'supporting_female',
    'teen male':'teen_male','teen female':'teen_female','male announcer':'announcer_male','female announcer':'announcer_female',
    'male villain':'villain_male','female villain':'villain_female',
}
def explicit_cue(row):
    match=re.match(r"^\s*[\[【(（]([^\]】)）]{1,40})[\]】)）]",row.get("chinese","") or "")
    return CUES.get(match.group(1).strip().lower()) if match else None

def casting_prefix(job):
    # Episode-local names avoid accidental cross-episode cast mapping.
    return f"Auto {job['id'][:8]} · Speaker"

def can_assign(row):
    return not row.get("approved") and row.get("cast_origin","unassigned") != "manual"

def _distance(a,b):
    basic=((a[0]-b[0])/.30)**2+((a[1]-b[1])/.45)**2+((a[2]-b[2])/.25)**2
    spectral=sum((x-y)**2 for x,y in zip(a[4:],b[4:]))/.65**2
    return math.sqrt(basic+spectral)

def assign_features(segments, observations, prefix="Auto speaker"):
    """Assign deterministic episode-local acoustic groups; never replace manual/approved rows."""
    clusters=[]
    for line_index,(row,obs) in enumerate(zip(segments,observations),1):
        if not can_assign(row): continue
        span=max(0,row["end"]-row["start"])
        row.update(cast_origin="auto",cast_confidence="low",cast_note="No reliable acoustic match; review this voice.")
        cue=explicit_cue(row)
        if obs is None and not cue:
            row.update(speaker=f"{prefix} · Uncertain {line_index:03d}",voice="neutral")
            continue
        # Explicit role tags constrain clusters. Untagged lines cannot invent roles.
        candidates=[(_distance(obs,c["feature"]),i) for i,c in enumerate(clusters)
                    if obs is not None and c["feature"] is not None and c["cue"]==cue]
        if cue and obs is None:
            candidates=[(0,i) for i,c in enumerate(clusters) if c["cue"]==cue and c["feature"] is None]
        distance,index=min(candidates,default=(999,-1))
        if distance>1.0:
            if len(clusters)>=24:
                row.update(speaker=f"{prefix} · Uncertain {line_index:03d}",voice=cue or "neutral",cast_note="Too many acoustic groups; review this voice.")
                continue
            index=len(clusters);clusters.append(dict(feature=obs,cue=cue,rows=[],seconds=0))
        cluster=clusters[index];cluster["rows"].append((row,obs,distance));cluster["seconds"]+=span
        if obs is not None:
            n=len(cluster["rows"])
            if n>1: cluster["feature"]=tuple((a*(n-1)+b)/n for a,b in zip(cluster["feature"],obs))
    ranked={}
    for index,c in enumerate(clusters):
        hz=math.exp(c["feature"][0]) if c["feature"] else 0
        register="high" if hz>=260 else "higher" if hz>=170 else "lower"
        c["register"]=register
        if not c["cue"]: ranked.setdefault(register,[]).append(index)
    pools={"lower":["male","supporting_male","extra_male","mature_male","young_adult_male"],
           "higher":["female","supporting_female","extra_female","mature_female","young_adult_female"],
           "high":["neutral"]}
    chosen={}
    for register,indices in ranked.items():
        for rank,index in enumerate(sorted(indices,key=lambda i:(-clusters[i]["seconds"],i))):
            pool=pools[register]; chosen[index]=pool[rank%len(pool)]
    for index,c in enumerate(clusters):
        for row,obs,distance in c["rows"]:
            voice=c["cue"] or chosen[index]
            reliable=obs is not None and obs[3]>=.5 and obs[2]<.17 and (distance<=.75 or len(c["rows"])>=2)
            confidence="medium" if (reliable and c["register"]!="high") or c["cue"] else "low"
            note=("Explicit transcript character tag; verify the role." if c["cue"] else
                  "High register alone cannot identify age or gender; select and lock the correct character voice." if c["register"]=="high" else
                  "Acoustic similarity and dialogue time; review character and voice.")
            row.update(speaker=f"{prefix} {index+1:02d}",voice=voice,cast_confidence=confidence,cast_note=note)
    return segments

def suggest(vocals,segments,prefix="Auto speaker",checkpoint=None):
    observations=[]
    for row in segments:
        if checkpoint: checkpoint()
        length=min(2.4,max(0,row["end"]-row["start"]))
        if not can_assign(row) or length<.4:
            observations.append(None);continue
        try:
            raw=subprocess.run([FFMPEG,"-v","error","-ss",str(row["start"]),"-t",str(length),"-i",str(vocals),"-vn","-ac","1","-ar","4000","-f","s16le","pipe:1"],capture_output=True,check=True,timeout=20).stdout
            pcm=array.array("h",raw)
            if sys.byteorder!="little": pcm.byteswap()
            observations.append(features(pcm))
        except (OSError,ValueError,subprocess.SubprocessError):
            observations.append(None)
    return assign_features(segments,observations,prefix)
