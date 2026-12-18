"""Experimental episode-local pitch groups, NOT identity recognition or diarization."""
import array
import math
import wave
import sys
from statistics import median
from config import FFMPEG
import subprocess

def pitch(samples, rate=4000):
    if len(samples)<400: return None
    avg=sum(samples)/len(samples)
    values=[x-avg for x in samples]
    if sum(x*x for x in values)/len(values)<40000: return None
    scores=[]
    for lag in range(int(rate/350),int(rate/75)+1):
        a=values[:-lag]; b=values[lag:]
        norm=math.sqrt(sum(x*x for x in a)*sum(y*y for y in b))
        scores.append((sum(x*y for x,y in zip(a,b))/norm if norm else 0,lag))
    best=max(x[0] for x in scores)
    if best<.75:return None
    for i in range(1,len(scores)-1):
        score,lag=scores[i]
        if score>=max(.75,best*.90) and score>=scores[i-1][0] and score>=scores[i+1][0]: return rate/lag
    return None

def suggest(vocals,segments):
    """Use short decoded samples per line. Only propose groups for reviewed projects."""
    clusters=[]
    for row in segments:
        length=min(1.2,max(0,row["end"]-row["start"]))
        if length<.2: continue
        raw=subprocess.run([FFMPEG,"-v","error","-ss",str(row["start"]),"-t",str(length),"-i",str(vocals),"-vn","-ac","1","-ar","4000","-f","s16le","pipe:1"],capture_output=True,check=True,timeout=20).stdout
        pcm=array.array("h",raw)
        if sys.byteorder!="little": pcm.byteswap()
        values=[p for start in range(0,len(pcm)-800,800) if (p:=pitch(pcm[start:start+800])) is not None]
        if not values: continue
        hz=median(values)
        if max(values)/min(values)>1.5: continue
        candidates=[(abs(math.log(hz/c)),i) for i,c in enumerate(clusters)]
        distance,index=min(candidates,default=(999,-1))
        if distance>.19:
            if len(clusters)>=8: continue
            index=len(clusters);clusters.append(hz)
        else: clusters[index]=.8*clusters[index]+.2*hz
        row["speaker"]=f"Suggested group {index+1:02d}"
        row["voice"]=(("male","supporting_male","extra_male") if hz<165 else ("female","supporting_female","extra_female"))[index%3]
    return segments
