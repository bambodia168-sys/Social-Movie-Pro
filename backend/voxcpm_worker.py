"""JSON-lines worker executed only in the user's optional VoxCPM virtualenv."""
import contextlib
import json
import sys

def main():
    # Library startup and inference logs must not corrupt the JSON protocol.
    protocol=sys.stdout
    model=None
    for line in sys.stdin:
        try:
            req=json.loads(line)
            with contextlib.redirect_stdout(sys.stderr):
                if model is None:
                    from voxcpm import VoxCPM
                    model=VoxCPM(voxcpm_model_path=sys.argv[1],enable_denoiser=False,
                                 optimize=False,device=sys.argv[2])
                import soundfile as sf
                audio=model.generate(text=req["text"],seed=req["seed"],normalize=False,
                                     denoise=False,cfg_value=2.0,inference_timesteps=20)
                sf.write(req["output"],audio,model.tts_model.sample_rate)
            response={"ok":True}
        except Exception as exc:
            response={"ok":False,"error":str(exc)[:400]}
        print(json.dumps(response),file=protocol,flush=True)

if __name__=="__main__": main()
