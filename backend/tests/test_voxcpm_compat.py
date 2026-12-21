"""Test old and new inference signatures without model downloads."""
from unittest.mock import patch
import pytest
import voxcpm_worker as worker

def test_legacy_signature_omits_seed_and_reseeds_each_request():
    calls=[]
    class Legacy:
        def generate(self, *args, **kwargs):
            return self._generate(*args, **kwargs)
        def _generate(self,text,normalize,denoise,cfg_value,inference_timesteps):
            calls.append((text,cfg_value,inference_timesteps))
            return "audio"
    with patch.object(worker,"seed_legacy") as seed:
        adapter=worker.CompatibleGeneration(Legacy())
        assert adapter.generate("សួស្តី",42)=="audio"
        assert adapter.generate("សុខសប្បាយ",77)=="audio"
        assert [c.args for c in seed.call_args_list]==[(42,),(77,)]
    assert calls==[("សួស្តី",2.0,20),("សុខសប្បាយ",2.0,20)]

def test_modern_signature_keeps_seed():
    class Modern:
        def generate(self,*args,**kw): return self._generate(*args,**kw)
        def _generate(self,text,normalize,denoise,cfg_value,inference_timesteps,seed): return seed
    with patch.object(worker,"seed_legacy") as seed:
        assert worker.CompatibleGeneration(Modern()).generate("សួស្តី",42)==42
        seed.assert_not_called()

def test_unknown_wrapper_retries_exact_seed_error_only_once():
    calls=[]
    class Unknown:
        def generate(self,**kw):
            calls.append(kw)
            if "seed" in kw:
                raise TypeError("VoxCPM._generate() got an unexpected keyword argument 'seed'")
            return "audio"
    with patch.object(worker,"seed_legacy") as seed:
        adapter=worker.CompatibleGeneration(Unknown())
        assert adapter.generate("a",1)=="audio"
        assert adapter.generate("b",2)=="audio"
        assert len(calls)==3 and "seed" in calls[0] and all("seed" not in c for c in calls[1:])
        assert seed.call_count==2

def test_unrelated_inference_error_is_not_retried():
    class Broken:
        def generate(self,**kw): raise TypeError("incompatible dtype")
    with patch.object(worker,"seed_legacy") as seed:
        with pytest.raises(TypeError,match="incompatible dtype"):
            worker.CompatibleGeneration(Broken()).generate("a",1)
        seed.assert_not_called()


def test_reference_and_fast_steps_supported():
    class Modern:
        def generate(self,**kwargs): return self._generate(**kwargs)
        def _generate(self,text,normalize,denoise,cfg_value,inference_timesteps,seed,reference_wav_path=None):
            return (seed,inference_timesteps,reference_wav_path)
    adapter=worker.CompatibleGeneration(Modern())
    assert adapter.reference_supported()
    assert adapter.generate("សួស្តី",123,10,"anchor.wav")== (123,10,"anchor.wav")
