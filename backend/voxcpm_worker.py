"""JSON-lines worker executed only in the user's optional VoxCPM virtualenv."""
import contextlib
import json
import inspect
import random
import sys
from pathlib import Path

def supports_seed(model):
    """Public generate is a **kwargs wrapper in VoxCPM 2.0.3."""
    try:
        public = inspect.signature(model.generate).parameters
        if "seed" in public:
            return True
        if not any(p.kind == inspect.Parameter.VAR_KEYWORD for p in public.values()):
            return False
        params = inspect.signature(model._generate).parameters
        return "seed" in params or any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())
    except (AttributeError, TypeError, ValueError):
        return None

def seed_legacy(seed):
    # This runs in the isolated, single-request-at-a-time inference worker.
    # Older VoxCPM releases use the global generators rather than a seed kwarg.
    import numpy as np
    import torch
    random.seed(seed)
    np.random.seed(seed % (2**32))
    torch.manual_seed(seed)

class CompatibleGeneration:
    def __init__(self, model):
        self.model = model
        self.seed_supported = supports_seed(model)

    def reference_supported(self):
        try:
            public=inspect.signature(self.model.generate).parameters
            if "reference_wav_path" in public: return True
            if not any(p.kind==inspect.Parameter.VAR_KEYWORD for p in public.values()): return False
            return "reference_wav_path" in inspect.signature(self.model._generate).parameters
        except (AttributeError, TypeError, ValueError):
            return False

    def generate(self, text, seed, steps=20, reference=None):
        kwargs = dict(text=text, normalize=False, denoise=False,
                      cfg_value=2.0, inference_timesteps=steps)
        if reference: kwargs["reference_wav_path"]=str(reference)
        if self.seed_supported is not False:
            try:
                result = self.model.generate(**kwargs, seed=seed)
                self.seed_supported = True
                return result
            except TypeError as exc:
                # Only retry the exact unsupported seed keyword. Other
                # inference errors must remain visible, never masked.
                if "unexpected keyword argument 'seed'" not in str(exc):
                    raise
                self.seed_supported = False
        seed_legacy(seed)
        return self.model.generate(**kwargs)

def main():
    # Library startup and inference logs must not corrupt the JSON protocol.
    protocol=sys.stdout
    model=None
    generator=None
    for line in sys.stdin:
        try:
            req=json.loads(line)
            with contextlib.redirect_stdout(sys.stderr):
                if model is None:
                    from voxcpm import VoxCPM
                    model=VoxCPM(voxcpm_model_path=sys.argv[1],enable_denoiser=False,
                                 optimize=False,device=sys.argv[2])
                    generator=CompatibleGeneration(model)
                import soundfile as sf
                reference=None
                if req.get("reference") and generator.reference_supported():
                    # A synthetic reference, not a clone of a real actor. Reuse
                    # the same voice design across utterances and application runs.
                    reference=Path(req["reference"])
                    reference.parent.mkdir(parents=True,exist_ok=True)
                    if not reference.is_file():
                        temp=reference.with_suffix(".partial.wav")
                        try:
                            anchor=generator.generate(req["reference_text"],req["seed"],20)
                            sf.write(str(temp),anchor,model.tts_model.sample_rate)
                            temp.replace(reference)
                        finally:
                            temp.unlink(missing_ok=True)
                audio=generator.generate(req["text"],req["seed"],req.get("steps",20),reference)
                sf.write(req["output"],audio,model.tts_model.sample_rate)
            response={"ok":True}
        except Exception as exc:
            response={"ok":False,"error":str(exc)[:400]}
        print(json.dumps(response),file=protocol,flush=True)

if __name__=="__main__": main()
