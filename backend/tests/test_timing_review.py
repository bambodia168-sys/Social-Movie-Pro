"""Regression for 6.48x speech overflow and safe gap borrowing."""
import asyncio
from pathlib import Path
from unittest.mock import patch
import pytest
import audio_sync
import pipeline
import database
import server

def test_gap_limits_and_overlap():
    rows=[{"start":0,"end":.5},{"start":2,"end":3}]
    assert audio_sync.available_slot(rows,0,4)==2
    assert audio_sync.available_slot(rows,1,4)==2
    assert audio_sync.available_slot([{"start":0,"end":1},{"start":.5,"end":2}],0,3)==1
    assert audio_sync.available_slot([{"start":0,"end":.5}],0,30)==2.5
    assert audio_sync.available_slot([{"start":0,"end":3},{"start":1,"end":2}],1,5)==1

@pytest.mark.parametrize("next_start,review", [(3.0,False),(.55,True)])
def test_pipeline_648x(tmp_path,next_start,review):
    source=tmp_path/"source.mp4"; source.touch()
    job={"id":"job","source_path":str(source),"output_dir":str(tmp_path),"output_path":str(tmp_path/"out.mp4"),"mode":"auto","consent":1}
    rows=[{"id":"first","start":0,"end":.5,"khmer":"សួស្តី","voice":"male"},{"id":"second","start":next_start,"end":next_start+.5,"khmer":"ល្អ","voice":"male"}]
    async def speak(text,wav,voice):
        wav.parent.mkdir(parents=True,exist_ok=True); wav.write_text("3.24" if text=="សួស្តី" else ".3")
    def length(path):
        path=Path(path)
        return float(path.read_text()) if path.suffix==".wav" and path.exists() else 5.
    def normalize(wav,out,slot):
        actual=length(wav)
        if actual/slot>1.30: raise audio_sync.TimingOverflow("manual review required")
        out.parent.mkdir(parents=True,exist_ok=True);out.write_text(str(min(actual,slot)))
    with patch.object(pipeline,"extract"),patch.object(pipeline,"separate",return_value=("vocals","bg")),patch.object(pipeline,"speak",speak),patch.object(pipeline,"duration",length),patch.object(pipeline,"normalize_segment",side_effect=normalize),patch.object(pipeline,"mix_timeline") as mix,patch.object(pipeline,"render",return_value="out") as render:
        result=asyncio.run(pipeline.process_job(job,rows,lambda *args:None))
        if review:
            assert result["review_required"]
            assert result["timing_issues"][0]["id"]=="first"
            assert "3.24s" in result["timing_issues"][0]["message"]
            mix.assert_not_called();render.assert_not_called()
        else:
            assert result["output"]=="out"
            mix.assert_called_once();render.assert_called_once()
            assert rows[0]["end"]==.5  # original timestamps stay unchanged
            assert "00:00:02," in (tmp_path/"job/khmer.srt").read_text(encoding="utf-8")

def test_review_persisted_and_queue_continues(tmp_path):
    with patch.object(database,"DATABASE",tmp_path/"test.db"):
        database.init()
        with database.connection() as db:
            db.execute("INSERT INTO projects (id,name,source_dir,output_dir) VALUES ('p','test','','')")
            for i in range(2):
                db.execute("INSERT INTO jobs (id,project_id,episode,source_path,mode,consent) VALUES (?,?,?,?,?,?)",(str(i),"p",i,"fake.mp4","auto",1))
            db.execute("INSERT INTO segments (id,job_id,start,end,khmer) VALUES ('s','0',0,.5,'text')")
        async def fake(job,segments,report,save):
            if job["id"]=="0":
                return {"review_required":True,"segments":segments,"timing_issues":[{"id":"s","message":"Line 1 needs timing review"}]}
            return {"output":"fake"}
        with patch.object(server,"process_job",fake):
            asyncio.run(server.queue_loop("p"))
        with database.connection() as db:
            assert db.execute("SELECT status,stage FROM jobs WHERE id='0'").fetchone()[:]==("awaiting_review","timing_review")
            assert db.execute("SELECT timing_warning FROM segments WHERE id='s'").fetchone()[0]=="Line 1 needs timing review"
            assert db.execute("SELECT status FROM jobs WHERE id='1'").fetchone()[0]=="completed"
        server.active.add("0")
        try: assert server.batch_status("Bearer "+server.TOKEN)["busy"]
        finally: server.active.discard("0")

def test_real_ffmpeg_648x(tmp_path):
    import subprocess
    source=tmp_path/"speech.wav"; output=tmp_path/"aligned.wav"
    subprocess.run(["ffmpeg","-v","error","-y","-f","lavfi","-i","sine=f=440:d=3.24",str(source)],check=True)
    with pytest.raises(audio_sync.TimingOverflow):
        audio_sync.normalize_segment(source,output,.5)
    assert not output.exists()
    audio_sync.normalize_segment(source,output,2.5)
    assert 2.45 < audio_sync.duration(output) <= 2.52

def test_repetitive_translation_detection_and_single_line():
    from dialogue_quality import is_repetitive
    from subtitles import export_srt
    assert is_repetitive("ច " * 100)
    assert is_repetitive("ខ្មែរ " * 30)
    assert not is_repetitive("សួស្តី អ្នកសុខសប្បាយទេ?")
    assert "សួស្តី អ្នក" in export_srt([{"start":0,"end":1,"khmer":"សួស្តី\nអ្នក"}])

def test_auto_rate_retry(tmp_path):
    source=tmp_path/"source.mp4"; source.touch()
    job={"id":"job","source_path":str(source),"output_dir":str(tmp_path),"output_path":str(tmp_path/"out.mp4"),"mode":"auto","consent":1,"auto_timing":True}
    rows=[{"id":"first","start":0,"end":.5,"khmer":"សួស្តី","voice":"male"},{"id":"second","start":1,"end":1.5,"khmer":"ល្អ","voice":"male"}]
    boosts=[]
    async def speak(text,wav,voice,rate_boost=0):
        boosts.append(rate_boost)
        wav.parent.mkdir(parents=True,exist_ok=True)
        wav.write_text(str((1.6 if not rate_boost else 1.1) if text=="សួស្តី" else .3))
    def length(path):
        path=Path(path)
        return float(path.read_text()) if path.suffix==".wav" and path.exists() else 5.
    def normalize(wav,out,slot):
        assert length(wav)/slot<=1.30
        out.parent.mkdir(parents=True,exist_ok=True);out.write_text(str(min(length(wav),slot)))
    with patch.object(pipeline,"extract"),patch.object(pipeline,"separate",return_value=("vocals","bg")),patch.object(pipeline,"speak",speak),patch.object(pipeline,"duration",length),patch.object(pipeline,"normalize_segment",side_effect=normalize),patch.object(pipeline,"mix_timeline"),patch.object(pipeline,"render",return_value="out"):
        result=asyncio.run(pipeline.process_job(job,rows,lambda *args:None))
    assert result["output"]=="out"
    assert 20 in boosts
    assert rows[0]["end"]==.5

def test_reflow_uses_preceding_silence_and_preserves_length():
    rows=[{"start":1,"end":2},{"start":2,"end":3},{"start":3.2,"end":4}]
    lengths=[.4,2.,1.2]
    plan=audio_sync.reflow_dialogue(rows,lengths,4.)
    assert plan is not None
    assert plan[1][0]<2
    assert all(d/slot<=1.30 for d,(start,slot) in zip(lengths,plan))
    assert all(start+slot<=next_start+1e-8 for (start,slot),(next_start,_) in zip(plan,plan[1:]))
    assert all(start>=0 and start+slot<=4.+1e-8 for start,slot in plan)
    assert rows[1]["start"]==2

def test_reflow_impossible_without_dialogue_loss():
    assert audio_sync.reflow_dialogue([{"start":0,"end":.5},{"start":.5,"end":1}], [4.,4.],1.) is None

def test_auto_reflow_pipeline(tmp_path):
    source=tmp_path/"source.mp4"; source.touch()
    job={"id":"job","source_path":str(source),"output_dir":str(tmp_path),"output_path":str(tmp_path/"out.mp4"),"mode":"auto","consent":1,"auto_timing":True}
    rows=[{"id":"first","start":1,"end":2,"khmer":"សួស្តី","voice":"male"},{"id":"second","start":2,"end":3,"khmer":"ល្អ","voice":"male"},{"id":"third","start":3.2,"end":4,"khmer":"បាទ","voice":"male"}]
    async def speak(text,wav,voice,rate_boost=0):
        wav.parent.mkdir(parents=True,exist_ok=True)
        wav.write_text(str(2.0 if text=="ល្អ" else 1.2 if text=="បាទ" else .4))
    def length(path):
        path=Path(path)
        return float(path.read_text()) if path.suffix==".wav" and path.exists() else 4.
    def normalize(wav,out,slot):
        if length(wav)/slot>1.30: raise audio_sync.TimingOverflow("too long")
        out.parent.mkdir(parents=True,exist_ok=True);out.write_text(str(min(length(wav),slot)))
    stages=[]
    with patch.object(pipeline,"extract"),patch.object(pipeline,"separate",return_value=("vocals","bg")),patch.object(pipeline,"speak",speak),patch.object(pipeline,"duration",length),patch.object(pipeline,"normalize_segment",side_effect=normalize),patch.object(pipeline,"mix_timeline") as mix,patch.object(pipeline,"render",return_value="out"):
        result=asyncio.run(pipeline.process_job(job,rows,lambda stage,progress:stages.append(stage)))
    assert result["output"]=="out"
    assert "reflowing_timeline" in stages
    clips=mix.call_args.args[1]
    assert clips[1][1]<2
    assert len(clips)==3
    assert rows[1]["start"]==2

def test_trim_only_digital_edge_padding(tmp_path):
    import wave, struct
    raw=tmp_path/"raw.wav"; trimmed=tmp_path/"trim.wav"
    rate=8000
    samples=[0]*4000+[1500]*2000+[0]*1600+[-1500]*2000+[0]*4000
    with wave.open(str(raw),"wb") as w:
        w.setparams((1,2,rate,0,"NONE","not compressed"))
        w.writeframes(struct.pack("<"+"h"*len(samples),*samples))
    assert audio_sync.trim_digital_padding(raw,trimmed)==trimmed
    with wave.open(str(trimmed),"rb") as r:
        result=struct.unpack("<"+"h"*r.getnframes(),r.readframes(r.getnframes()))
    assert result.count(1500)==2000 and result.count(-1500)==2000
    first=result.index(1500); last=result.index(-1500)
    assert last-first==3600
    assert audio_sync.duration(trimmed)<audio_sync.duration(raw)

def test_real_reflow_ffmpeg_nonoverlap(tmp_path):
    import subprocess
    rows=[{"start":1,"end":2},{"start":2,"end":3},{"start":3.2,"end":4}]
    raw=[]
    for i,d in enumerate([.4,2.,1.2]):
        path=tmp_path/f"voice{i}.wav"
        subprocess.run(["ffmpeg","-v","error","-y","-f","lavfi","-i",f"sine=f=440:d={d}",str(path)],check=True)
        raw.append(path)
    plan=audio_sync.reflow_dialogue(rows,[audio_sync.duration(p) for p in raw],4.)
    assert plan is not None
    ends=[]
    for i,(start,slot) in enumerate(plan):
        out=tmp_path/f"aligned{i}.wav"
        audio_sync.normalize_segment(raw[i],out,slot)
        ends.append(start+audio_sync.duration(out))
    assert all(end<=plan[i+1][0]+.001 for i,end in enumerate(ends[:-1]))
    assert ends[-1]<=4.001
