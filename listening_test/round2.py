"""Second, short test with the top five voices of round 1.

Part A (30 screens): does a respelling fix ññ, "ca" and ḷ? Each screen has one
phrase in one voice, spelled three ways, in shuffled order. Each clip is marked
right / almost / wrong. All spellings of a phrase share a random seed.

Part B (15 clips): how easy is each voice to follow, and is the pace right?
Round-1 clips at 100%, 85% and 70% speed, slowed with the same pitch-preserving
time stretch for every voice. Voice x speed x segment is a Latin square.

    python -m listening_test.round2 --backend syspin     # env: palitts
    python -m listening_test.round2 --backend parler     # env: palitts-parler
    python -m listening_test.round2 --stretch            # env: palitts
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import time
from dataclasses import dataclass

from . import AUDIO_DIR, CACHE_DIR, RESULTS_DIR
from .segments import to_script
from .voices import all_voices

OUT = CACHE_DIR / "round2"
PRON_PATH = RESULTS_DIR / "round2_pronunciation.csv"
EASE_PATH = RESULTS_DIR / "round2_ease.csv"

TOP = [
    "parler_sanskrit_aryan",
    "syspin_kannada_f",
    "syspin_kannada_m",
    "parler_kannada_anu",
    "parler_kannada_suresh",
]

# issue, phrase id, IAST, and (variant, {script: (find, replace)}). Phrases are cut from MN 4;
# two drop words so that only one problem sound is left in the phrase.
_NN = [("as is", {}),
       ("ny", {"Devanagari": ("ञ्ञ", "न्य"), "Kannada": ("ಞ್ಞ", "ನ್ಯ")}),
       ("nny", {"Devanagari": ("ञ्ञ", "न्न्य"), "Kannada": ("ಞ್ಞ", "ನ್ನ್ಯ")})]
_L = [("as is", {}),
      ("l", {"Devanagari": ("ळ", "ल"), "Kannada": ("ಳ", "ಲ")}),
      ("d-flap", {"Devanagari": ("ळ", "ड़"), "Kannada": ("ಳ", "ಡ")})]
PHRASES = [
    ("ññ", "nn1", "kiṃ nu kho ahaṃ aññadatthu bhayapaṭikaṅkhī viharāmi", _NN),
    ("ññ", "nn2", "na kho panāhaṃ duppañño", _NN),
    ("ca", "ca1", "cātuddasī pañcadasī aṭṭhamī ca pakkhassa", [
        ("as is", {}),
        ("joined to next word", {"Devanagari": (" च ", " च"), "Kannada": (" ಚ ", " ಚ")}),
        ("extra a", {"Devanagari": (" च ", " चअ "), "Kannada": (" ಚ ", " ಚಅ ")})]),
    ("ca", "ca2", "bhagavantaṃ etadavoca", [
        ("as is", {}),
        ("extra a", {"Devanagari": ("वोच", "वोचअ"), "Kannada": ("ವೋಚ", "ವೋಚಅ")}),
        ("long ā", {"Devanagari": ("वोच", "वोचा"), "Kannada": ("ವೋಚ", "ವೋಚಾ")})]),
    ("ḷ", "l1", "soḷasapariyāyaṃ niṭṭhitaṃ", _L),
    ("ḷ", "l2", "na kho panāhaṃ eḷamūgo", _L),
]
EASE_SEGMENTS = ["mn4:2.3", "mn4:21.1", "mn4:22-26.2"]
SPEEDS = [1.0, 0.85, 0.7]


@dataclass(frozen=True)
class Item:
    scid: str
    clean_iast: str
    scripts: dict
    seed_key: str


def items() -> list[Item]:
    out = []
    for _, pid, iast, variants in PHRASES:
        base = {sc: to_script(iast + ".", sc) for sc in ("Devanagari", "Kannada")}
        for i, (name, subs) in enumerate(variants):
            scripts = dict(base)
            for sc, (a, b) in subs.items():
                if a not in scripts[sc]:
                    raise ValueError(f"{pid}/{name}: {a!r} not in {scripts[sc]!r}")
                scripts[sc] = scripts[sc].replace(a, b)
            out.append(Item(f"{pid}_{i}", iast, scripts, pid))
    return out


def render(backend: str):
    from . import render as base

    base.OUT_DIR = OUT
    base.BACKENDS[backend]([v for v in all_voices() if v.backend == backend and v.id in TOP], items())


def stretched_path(voice: str, scid: str, speed: float):
    return OUT / "pace" / f"{voice}__{scid.replace(':', '_')}__{int(speed * 100)}.wav"


def stretch():
    import numpy as np
    import soundfile as sf
    from pedalboard import time_stretch

    for voice, scid, speed in ease_design():
        dst = stretched_path(voice, scid, speed)
        dst.parent.mkdir(parents=True, exist_ok=True)
        x, sr = sf.read(AUDIO_DIR / voice / f"{scid.replace(':', '_')}.wav", dtype="float32")
        # 100% clips go through the same step, so processing does not mark the slowed ones
        y = time_stretch(x[np.newaxis, :], sr, stretch_factor=speed)[0]
        sf.write(dst, y, sr)
    print(f"{len(ease_design())} pace clips")


def ease_design():
    n = len(SPEEDS)
    return [(v, EASE_SEGMENTS[(i + j) % n], SPEEDS[j]) for i, v in enumerate(TOP) for j in range(n)]


def pron_screens(seed: int = 7):
    """Shuffled screens: (voice, phrase tuple, shuffled variant indices)."""
    rng = random.Random(seed)
    out = []
    for v in TOP:
        for ph in PHRASES:
            order = list(range(len(ph[3])))
            rng.shuffle(order)
            out.append((v, ph, order))
    rng.shuffle(out)
    return out


def ease_screens(seed: int = 7):
    out = ease_design()
    random.Random(seed).shuffle(out)
    return out


def read(path):
    if not path.exists():
        return []
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def append(path, rows: list[dict]):
    path.parent.mkdir(parents=True, exist_ok=True)
    new = not path.exists()
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        if new:
            w.writeheader()
        w.writerows(rows)


def save_pron(rater, voice, phrase, marks: dict[int, str]):
    issue, pid, _, variants = phrase
    append(PRON_PATH, [{"rater": rater, "voice": voice, "issue": issue, "phrase": pid,
                        "variant": variants[i][0], "mark": m,
                        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S")} for i, m in marks.items()])


def save_ease(rater, voice, scid, speed, ease: int, pace: str):
    append(EASE_PATH, [{"rater": rater, "voice": voice, "scid": scid, "speed": speed, "ease": ease,
                        "pace": pace, "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S")}])


def check():
    """Every clip exists, is not silent, and each spelling really reached the voice."""
    import soundfile as sf

    for v in TOP:
        clips = json.loads((OUT / v / "manifest.json").read_text())["clips"]
        for _, pid, _, variants in PHRASES:
            texts = {clips[f"{pid}_{i}"]["text"] for i in range(len(variants))}
            assert len(texts) == len(variants), f"{v} {pid}: spellings collapsed: {texts}"
            for i in range(len(variants)):
                x, sr = sf.read(OUT / v / f"{pid}_{i}.wav")
                assert abs(x).max() > 0.03 and len(x) / sr > 0.7, f"{v} {pid}_{i}: bad audio"
    for d in ease_design():
        assert stretched_path(*d).exists(), d
    print("round 2 clips OK")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--backend", choices=["syspin", "parler"])
    ap.add_argument("--stretch", action="store_true")
    a = ap.parse_args()
    if a.backend:
        render(a.backend)
    if a.stretch:
        stretch()
