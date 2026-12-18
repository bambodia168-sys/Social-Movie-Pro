import pytest
import audio_sync

def test_reject_timing_overflow(monkeypatch, tmp_path):
    monkeypatch.setattr(audio_sync, "duration", lambda path: 3.0)
    with pytest.raises(ValueError, match="manual review required"):
        audio_sync.normalize_segment("audio.wav", tmp_path / "out.wav", 1.0)

def test_reject_invalid_background_volume():
    with pytest.raises(ValueError):
        audio_sync.mix_timeline("x.wav", [], "out.wav", -0.1)
