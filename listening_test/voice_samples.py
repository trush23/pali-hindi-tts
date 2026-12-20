"""One short labeled line (mn4:1.2) in each top-ten voice, plus untested deep, calm voices.

    python -m listening_test.voice_samples --render indicspeak    # env: palitts-indicspeak
    python -m listening_test.voice_samples --render parler        # env: palitts-parler
    python -m listening_test.voice_samples --export    # env: palitts
"""

from __future__ import annotations

import argparse
import json

from . import AUDIO_DIR, CACHE_DIR
from .cast_sample import SPEED
from .segments import load_segments
from .voices import Voice

OUT = CACHE_DIR / "voice_samples"
LINE = "mn4:1.2"

TOP_TEN = [
    "indicspeak_sanskrit_bharati", "parler_sanskrit_aryan", "syspin_kannada_f", "syspin_kannada_m",
    "parler_kannada_anu", "parler_kannada_suresh", "parler_hindi_divya", "syspin_bhojpuri_f",
    "syspin_hindi_f", "parler_chhattisgarhi_bhanu",
]
# Indic-Speak voices its authors describe as low and calm; not rated in the listening tests
EXTRA = {"Aryaman": ("Sanskrit", "M"), "Chaoba": ("Manipuri", "M"), "Adarsh": ("Kannada", "M"),
         "Deepika": ("Kannada", "F"), "Thoibi": ("Manipuri", "F")}


def _voice(name: str) -> Voice:
    lang, g = EXTRA[name]
    return Voice(id=f"indicspeak_{lang.lower()}_{name.lower()}", backend="indicspeak", language=lang,
                 gender=g, script="Devanagari", model="bodhan-ai/indic-speak",
                 license="Indic Open Model License v1.0 + Llama 3.2 Community License",
                 extra={"speaker": name})


# Their round-1 clips pause inside anāthapiṇḍikassa, so these two get a new take here
REMAKE = ["parler_hindi_divya", "parler_chhattisgarhi_bhanu"]


def render(backend: str):
    from . import render as base

    base.OUT_DIR = OUT
    segs = [s for s in load_segments() if s.scid == LINE]
    voices = base.voices_by_backend(backend)
    if backend == "indicspeak":
        voices += [_voice(n) for n in EXTRA]
    else:
        voices = [v for v in voices if v.id in REMAKE]
    base.BACKENDS[backend](voices, segs)


def export():
    import io

    import numpy as np
    import soundfile as sf
    from pedalboard import time_stretch
    from pedalboard.io import AudioFile

    from .rating import normalized_wav_bytes

    (OUT / "page").mkdir(parents=True, exist_ok=True)
    for vid in TOP_TEN + [_voice(n).id for n in EXTRA]:
        d = (OUT if vid.startswith("indicspeak") or vid in REMAKE else AUDIO_DIR) / vid
        clip = json.loads((d / "manifest.json").read_text())["clips"][LINE]
        assert not clip.get("suspect"), vid
        x, sr = sf.read(io.BytesIO(normalized_wav_bytes(str(d / clip["file"]))), dtype="float32")
        x = time_stretch(x[np.newaxis, :], sr, stretch_factor=SPEED)[0]
        with AudioFile(str(OUT / "page" / f"{vid}.mp3"), "w", sr, num_channels=1, quality=96) as f:
            f.write(x[np.newaxis, :])
        print(vid, round(len(x) / sr, 1), "s")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--render", choices=["indicspeak", "parler"])
    ap.add_argument("--export", action="store_true")
    a = ap.parse_args()
    if a.render:
        render(a.render)
    if a.export:
        export()
