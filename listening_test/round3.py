"""Short follow-up to round 2: redo the skipped-word voice and add Bharati.

- SYSPIN Kannada M, re-made with steadier timing: the two Part A screens whose
  clips had skipped words, and its three Part B clips.
- Indic-Speak Bharati (Sanskrit, F): all six Part A phrases and three Part B clips.
- Two clips from round-2 winners, on segments they did not have there, as anchors.

    python -m listening_test.round3 --backend syspin         # env: palitts
    python -m listening_test.round3 --backend indicspeak     # env: palitts-indicspeak
    python -m listening_test.round3 --stretch                # env: palitts

Same functions as round2, so the notebook works the same way.
"""

from __future__ import annotations

import argparse
import json
import random
import time

from . import AUDIO_DIR, CACHE_DIR, RESULTS_DIR
from . import round2 as r2
from .round2 import EASE_SEGMENTS, PHRASES, append, read  # noqa: F401  (used by the notebook)
from .segments import load_segments
from .voices import all_voices

OUT = CACHE_DIR / "round3"
PRON_PATH = RESULTS_DIR / "round3_pronunciation.csv"
EASE_PATH = RESULTS_DIR / "round3_ease.csv"

REDO = "syspin_kannada_m"
NEW = "indicspeak_sanskrit_bharati"
PRON = {REDO: ["nn1", "l2"], NEW: [p[1] for p in PHRASES]}
EASE = [d for d in r2.ease_design() if d[0] == REDO] + [
    (NEW, "mn4:2.3", 1.0),
    (NEW, "mn4:21.1", 0.85),
    (NEW, "mn4:22-26.2", 0.7),
    ("parler_sanskrit_aryan", "mn4:22-26.2", 0.85),
    ("syspin_kannada_f", "mn4:2.3", 0.85),
]


def render(backend: str):
    from . import render as base

    base.OUT_DIR = OUT
    segs = [s for s in load_segments() if s.scid in EASE_SEGMENTS]
    for v in all_voices():
        if v.backend == backend and v.id in PRON:
            items = [i for i in r2.items() if i.seed_key in PRON[v.id]]
            base.BACKENDS[backend]([v], items + segs)


def stretched_path(voice: str, scid: str, speed: float):
    return OUT / "pace" / f"{voice}__{scid.replace(':', '_')}__{int(speed * 100)}.wav"


def stretch():
    import numpy as np
    import soundfile as sf
    from pedalboard import time_stretch

    for voice, scid, speed in EASE:
        dst = stretched_path(voice, scid, speed)
        dst.parent.mkdir(parents=True, exist_ok=True)
        src = (OUT if voice in PRON else AUDIO_DIR) / voice / f"{scid.replace(':', '_')}.wav"
        x, sr = sf.read(src, dtype="float32")
        sf.write(dst, time_stretch(x[np.newaxis, :], sr, stretch_factor=speed)[0], sr)
    print(f"{len(EASE)} pace clips")


def pron_screens(seed: int = 11):
    rng = random.Random(seed)
    out = []
    for v, pids in PRON.items():
        for ph in PHRASES:
            if ph[1] in pids:
                order = list(range(len(ph[3])))
                rng.shuffle(order)
                out.append((v, ph, order))
    rng.shuffle(out)
    return out


def ease_screens(seed: int = 11):
    out = list(EASE)
    random.Random(seed).shuffle(out)
    return out


def _now():
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def save_pron(rater, voice, phrase, marks: dict[int, str]):
    issue, pid, _, variants = phrase
    append(PRON_PATH, [{"rater": rater, "voice": voice, "issue": issue, "phrase": pid,
                        "variant": variants[i][0], "mark": m, "timestamp": _now()} for i, m in marks.items()])


def save_ease(rater, voice, scid, speed, ease: int, pace: str, quality: int):
    append(EASE_PATH, [{"rater": rater, "voice": voice, "scid": scid, "speed": speed, "ease": ease,
                        "pace": pace, "quality": quality, "timestamp": _now()}])


def check():
    """Every clip exists, is not silent, and has no word that seems to be missing."""
    import soundfile as sf

    for v, pids in PRON.items():
        clips = json.loads((OUT / v / "manifest.json").read_text())["clips"]
        want = [i.scid for i in r2.items() if i.seed_key in pids] + EASE_SEGMENTS
        for k in want:
            x, sr = sf.read(OUT / v / clips[k]["file"])
            assert abs(x).max() > 0.03 and len(x) / sr > 0.7, f"{k}: bad audio"
            assert not clips[k]["suspect"], f"{k}: a word may be missing"
    for d in EASE:
        assert stretched_path(*d).exists()
    print("round 3 clips OK")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--backend", choices=["syspin", "indicspeak"])
    ap.add_argument("--stretch", action="store_true")
    a = ap.parse_args()
    if a.backend:
        render(a.backend)
    if a.stretch:
        stretch()
