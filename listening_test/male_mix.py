"""Male voice mixes: the pronunciation of one voice with the sound of another (OpenVoice v2).

    python -m listening_test.male_mix --render-chaoba    # env: palitts-indicspeak
    python -m listening_test.male_mix                    # env: palitts

Pronunciation from Aryan, Aryaman, Suresh or Bharati; sound from those three, Chaoba or the SYSPIN
Kannada male. Each mix reads the samples-page line (mn4:1.2) and is word-checked, with up to six
tries. Page files: cache/voice_samples/page/mix_<source>__<target>.mp3, at 85% speed.
"""

from __future__ import annotations

import io
import json

from . import AUDIO_DIR, CACHE_DIR
from .voice_samples import LINE, OUT as SAMPLES

OUT = CACHE_DIR / "male_mix"
PAGE = SAMPLES / "page"
SOURCES = ["parler_sanskrit_aryan", "indicspeak_sanskrit_aryaman", "parler_kannada_suresh",
           "indicspeak_sanskrit_bharati"]
TARGETS = SOURCES[:3] + ["indicspeak_manipuri_chaoba", "syspin_kannada_m"]
MODEL = "voice_conversion_models/multilingual/multi-dataset/openvoice_v2"
TRIES = 6


def source_clip(vid: str):
    root = SAMPLES if vid.startswith("indicspeak") else AUDIO_DIR
    return root / vid / f"{LINE.replace(':', '_')}.wav"


def reference_clips(vid: str) -> list:
    """Clips of the target voice, never the line being converted."""
    line = source_clip(vid).name
    if vid == "indicspeak_sanskrit_aryaman":  # his MN 44 lines
        clips = sorted((CACHE_DIR / "sutta" / "raw" / vid).glob("*.wav"))[:25]
    elif vid == "indicspeak_manipuri_chaoba":  # other MN 4 lines, made for this (render_chaoba)
        clips = sorted((OUT / vid).glob("*.wav"))
    else:  # round 1 (MN 4)
        clips = [p for p in sorted((AUDIO_DIR / vid).glob("*.wav")) if p.name != line]
    return clips


def reference(vid: str) -> str:
    import numpy as np
    import soundfile as sf
    from scipy.signal import resample_poly

    parts, sr = [], 24000
    for p in reference_clips(vid):
        x, r = sf.read(p, dtype="float32")
        if r != sr:
            g = np.gcd(r, sr)
            x = resample_poly(x, sr // g, r // g).astype("float32")
        loud = np.flatnonzero(np.abs(x) > 0.003)
        x = x[loud[0]: loud[-1]]
        parts += [x * 0.07 / np.sqrt(np.mean(x**2)), np.zeros(sr // 5, dtype="float32")]
    f = OUT / f"reference_{vid}.wav"
    y = np.concatenate(parts)
    sf.write(f, np.clip(y, -0.99, 0.99), sr, subtype="PCM_16")
    print(f"reference {vid}: {len(y) / sr:.0f} s")
    return str(f)


CHAOBA_LINES = ["mn4:2.2", "mn4:2.6", "mn4:2.11", "mn4:3.1", "mn4:20.3", "mn4:28.2"]


def render_chaoba():
    """A reference for Chaoba: six MN 4 lines (env palitts-indicspeak)."""
    from . import render as base
    from .segments import load_segments
    from .voice_samples import _voice

    base.OUT_DIR = OUT
    base.BACKENDS["indicspeak"]([_voice("Chaoba")], load_segments(selected={k: "reference" for k in CHAOBA_LINES}))


def convert(targets=None):
    import numpy as np
    import soundfile as sf
    import torch
    import torchaudio
    from pedalboard import time_stretch
    from pedalboard.io import AudioFile
    from TTS.api import TTS

    from sutta_audio.convert import _torchaudio_load

    from .cast_sample import SPEED
    from .check_words import problem_words
    from .rating import normalized_wav_bytes
    from .segments import load_segments

    torchaudio.load = _torchaudio_load
    model = TTS(MODEL)
    text = [s for s in load_segments() if s.scid == LINE][0].clean_iast
    targets = targets or TARGETS
    refs = {t: reference(t) for t in targets}
    rpath = OUT / "report.json"
    report = json.loads(rpath.read_text()) if rpath.exists() else {}
    for s in SOURCES:
        for t in targets:
            if s == t:
                continue
            name = f"{s}__{t}"
            out, best = OUT / f"{name}.wav", None
            for k in range(TRIES):
                torch.manual_seed(k)
                model.voice_conversion_to_file(source_wav=str(source_clip(s)), target_wav=refs[t], file_path=str(out))
                x, sr = sf.read(out, dtype="float32")
                bad = problem_words(x, sr, text)
                if best is None or len(bad) < len(best[1]):
                    best = x, bad, k + 1
                if not bad:
                    break
            x, bad, tries = best
            sf.write(out, x, sr, subtype="PCM_16")
            report[name] = {"attempts": tries, "suspect": bad}
            y, sr = sf.read(io.BytesIO(normalized_wav_bytes(str(out))), dtype="float32")
            y = time_stretch(y[np.newaxis, :], sr, stretch_factor=SPEED)
            with AudioFile(str(PAGE / f"mix_{name}.mp3"), "w", sr, num_channels=1, quality=96) as f:
                f.write(y)
            print(name, tries, bad, flush=True)
            rpath.write_text(json.dumps(report, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser()
    ap.add_argument("--render-chaoba", action="store_true")
    ap.add_argument("--targets", nargs="*")
    a = ap.parse_args()
    if a.render_chaoba:
        render_chaoba()
    else:
        convert(a.targets)
