"""Demo: make a voice lower or older, by processing the audio or by Parler's description prompt.

    python -m listening_test.voice_shaping --prompts    # env: palitts-parler
    python -m listening_test.voice_shaping --process    # env: palitts

Processing works on any voice. The description prompt only exists for Indic Parler-TTS voices.
"""

from __future__ import annotations

import argparse
import io
import json
from dataclasses import replace

from . import AUDIO_DIR, CACHE_DIR
from .cast_sample import SPEED
from .segments import load_segments
from .voice_samples import LINE, OUT as SAMPLES, REMAKE
from .voices import all_voices

OUT = CACHE_DIR / "voice_shaping"
PAGE = SAMPLES / "page"
SLOW = 0.75
OLDER = dict(semitones=-2.0, formants=0.93, speed=0.78)

QUALITY = "The recording is of very high quality, very clear and close up, with no background noise."
PROMPTS = {
    "deep": "{name} speaks slowly in a very low-pitched, deep and calm voice, with a slightly expressive tone. " + QUALITY,
    "older": "{name}, an elderly {person} with a deep, aged voice, speaks slowly, gently and calmly at a low pitch. " + QUALITY,
}
PROMPT_VOICES = {"parler_sanskrit_aryan": "Aryan", "parler_kannada_suresh": "Suresh",
                 "parler_chhattisgarhi_bhanu": "Bhanu", "parler_kannada_anu": "Anu", "parler_hindi_divya": "Divya"}

# voice -> {version: settings}
PROCESS = {
    "indicspeak_sanskrit_bharati": {"lower2": dict(semitones=-2.0), "lower4": dict(semitones=-4.0), "older": OLDER},
    "syspin_kannada_f": {"lower2": dict(semitones=-2.0), "older": OLDER},
    "indicspeak_kannada_deepika": {"older": OLDER},
    "indicspeak_manipuri_thoibi": {"older": OLDER},
    "parler_sanskrit_aryan": {"older": OLDER},
    "indicspeak_sanskrit_aryaman": {"older": OLDER},
    "indicspeak_manipuri_chaoba": {"older": OLDER},
    "syspin_kannada_m": {"slow": dict(speed=SLOW)},
    "parler_kannada_suresh": {"slow": dict(speed=SLOW)},
    "parler_chhattisgarhi_bhanu": {"slow": dict(speed=SLOW)},
}


def shape(x, sr: int, speed: float = SPEED, semitones: float = 0.0, formants: float = 1.0):
    """Change speed, pitch and formants separately. formants=0.93 means 7% lower.

    Resampling lowers pitch, formants and speed together; the time stretch then puts pitch
    and speed where they should be while keeping the (already lowered) formants.
    """
    import librosa
    import numpy as np
    from pedalboard import time_stretch

    if formants != 1.0:
        x = librosa.resample(x, orig_sr=sr, target_sr=round(sr / formants))
        semitones = semitones - 12 * float(np.log2(formants))
    return time_stretch(x[np.newaxis, :], sr, stretch_factor=speed / formants,
                        pitch_shift_in_semitones=semitones)[0]


def prompt_voices():
    """Parler voices with the "deep" and "older" descriptions, as voice ids <voice>_prompt_<kind>."""
    by_id = {v.id: v for v in all_voices()}
    made = []
    for vid, name in PROMPT_VOICES.items():
        for kind, text in PROMPTS.items():
            desc = text.format(name=name, person="man" if by_id[vid].gender == "M" else "woman")
            made.append(replace(by_id[vid], id=f"{vid}_prompt_{kind}", extra={"description": desc}))
    return made


def prompts():
    from . import render as base

    base.OUT_DIR = OUT
    segs = [s for s in load_segments() if s.scid == LINE]
    base.BACKENDS["parler"](prompt_voices(), segs)


def process():
    import soundfile as sf
    from pedalboard.io import AudioFile

    from .rating import normalized_wav_bytes

    def save(src, name, **kw):
        x, sr = sf.read(io.BytesIO(normalized_wav_bytes(str(src))), dtype="float32")
        y = shape(x, sr, **kw)
        with AudioFile(str(PAGE / f"{name}.mp3"), "w", sr, num_channels=1, quality=96) as f:
            f.write(y[None, :])

    fn = f"{LINE.replace(':', '_')}.wav"
    for vid, versions in PROCESS.items():
        root = SAMPLES if vid.startswith("indicspeak") or vid in REMAKE else AUDIO_DIR
        for kind, kw in versions.items():
            save(root / vid / fn, f"{vid}_{kind}", **kw)
    for vid in PROMPT_VOICES:
        for kind in PROMPTS:
            d = OUT / f"{vid}_prompt_{kind}"
            print(d.name, json.loads((d / "manifest.json").read_text())["clips"][LINE]["suspect"])
            save(d / fn, d.name)  # same 85% speed as the plain samples


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--prompts", action="store_true")
    ap.add_argument("--process", action="store_true")
    a = ap.parse_args()
    if a.prompts:
        prompts()
    if a.process:
        process()
