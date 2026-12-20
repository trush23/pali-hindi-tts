"""A short multi-voice sample: the opening of MN 4 (mn4:1.1 to 2.12).

Uses what the listening tests settled: ññ spelled "ny", 85% speed, and a check for
skipped or broken words. DEFAULT_CAST ("suresh") is the cast Trush approved for MN 4.

    python -m listening_test.cast_sample --render syspin        # env: palitts
    python -m listening_test.cast_sample --render parler        # env: palitts-parler
    python -m listening_test.cast_sample --render indicspeak    # env: palitts-indicspeak
    python -m listening_test.cast_sample --mix                  # env: palitts
"""

from __future__ import annotations

import argparse
import json

from . import CACHE_DIR
from .round2 import Item
from .segments import load_segments, to_script
from .voices import all_voices

OUT = CACHE_DIR / "cast_sample"
SPEED = 0.85
SR = 24000

_ids = ["1.1", "1.2"] + [f"2.{i}" for i in range(1, 13)]
_role = ["narrator"] * 4 + ["brahmin"] * 2 + ["buddha"] * 3 + ["brahmin"] * 2 + ["buddha"] * 3
ROLES = {f"mn4:{i}": r for i, r in zip(_ids, _role)}

CASTS = {
    # Trush's casts. A role is a voice id, or (voice id, semitones, speed); speed defaults
    # to SPEED. "_lines" sets the speed of single lines.
    "chosen": {"narrator": ("indicspeak_sanskrit_bharati", -2.0), "buddha": "parler_sanskrit_aryan",
               "brahmin": "indicspeak_sanskrit_aryaman",
               "_lines": {"mn4:2.3": 0.90, "mn4:2.4": 0.90}},  # his first speech was a little slow
    # Approved: Suresh with the Parler description that asks for an older voice (about 132 Hz),
    # at 75%, so the brahmin contrasts with Aryan (Aryaman sounded too similar)
    "suresh": {"narrator": ("indicspeak_sanskrit_bharati", -2.0), "buddha": "parler_sanskrit_aryan",
               "brahmin": ("parler_kannada_suresh_prompt_older", 0.0, 0.75)},
    "narrator_kannada_f": {"narrator": "syspin_kannada_f", "buddha": "parler_sanskrit_aryan",
                           "brahmin": "parler_kannada_suresh"},
    "narrator_bharati": {"narrator": "indicspeak_sanskrit_bharati", "buddha": "parler_sanskrit_aryan",
                         "brahmin": "parler_kannada_suresh"},
}


DEFAULT_CAST = "suresh"


def _vid(entry) -> str:
    return entry if isinstance(entry, str) else entry[0]


def _items(roles: set[str]) -> list[Item]:
    out = []
    for s in load_segments(selected=ROLES):
        if s.role in roles:
            text = s.clean_iast
            scripts = {"Devanagari": to_script(text, "Devanagari").replace("ञ्ञ", "न्य"),
                       "Kannada": to_script(text, "Kannada").replace("ಞ್ಞ", "ನ್ಯ")}
            out.append(Item(s.scid, text, scripts, s.scid))
    return out


def render(backend: str):
    from . import render as base

    from .voice_samples import EXTRA, _voice  # imports SPEED from here, so not at the top
    from .voice_shaping import prompt_voices

    base.OUT_DIR = OUT
    for v in all_voices() + [_voice(n) for n in EXTRA] + prompt_voices():
        roles = {r for c in CASTS.values() for r, vid in c.items() if not r.startswith("_") and _vid(vid) == v.id}
        if v.backend == backend and roles:
            base.BACKENDS[backend]([v], _items(roles))


def recheck():
    """Forget clips that fail the current word check, so the next --render makes them again."""
    import soundfile as sf

    from .check_words import problem_words

    for m in OUT.glob("*/manifest.json"):
        d = json.loads(m.read_text())
        for i in _items(set(ROLES.values())):
            c = d["clips"].get(i.scid)
            if c and (bad := problem_words(*sf.read(m.parent / c["file"], dtype="float32"), i.clean_iast)):
                print(m.parent.name, i.scid, bad)
                del d["clips"][i.scid]
        m.write_text(json.dumps(d, ensure_ascii=False, indent=1))


def mix(only: str | None = None):
    import numpy as np
    import soundfile as sf
    from pedalboard import time_stretch
    from scipy.signal import resample_poly

    for name, cast in CASTS.items():
        if only and name != only:
            continue
        parts, prev = [], None
        for scid, role in ROLES.items():
            entry = (cast[role],) if isinstance(cast[role], str) else cast[role]
            vid, semitones, speed = (*entry, *(0.0, SPEED)[len(entry) - 1:])
            speed = cast.get("_lines", {}).get(scid, speed)
            d = OUT / vid
            clip = json.loads((d / "manifest.json").read_text())["clips"][scid]
            if clip["suspect"]:
                print(f"  note: {vid} {scid}: {clip['suspect']}")
            assert not any("missing" in w for w in clip["suspect"]), scid
            x, sr = sf.read(d / clip["file"], dtype="float32")
            x = time_stretch(x[np.newaxis, :], sr, stretch_factor=speed,
                             pitch_shift_in_semitones=semitones)[0]
            g = np.gcd(sr, SR)
            x = resample_poly(x, SR // g, sr // g)
            loud = np.where(np.abs(x) > 10 ** (-45 / 20))[0]
            x = x[max(0, loud[0] - SR // 20): loud[-1] + SR // 10]
            x = np.clip(x * 10 ** (-23 / 20) / np.sqrt(np.mean(x**2)), -0.99, 0.99)
            if prev:
                parts.append(np.zeros(int(SR * (0.8 if role != prev else 0.4))))
            parts.append(x)
            prev = role
        y = np.concatenate(parts)
        sf.write(OUT / f"mn4_opening_{name}.wav", y, SR, subtype="PCM_16")
        print(name, round(len(y) / SR, 1), "s")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--render", choices=["syspin", "parler", "indicspeak"])
    ap.add_argument("--recheck", action="store_true")
    ap.add_argument("--mix", action="store_true")
    a = ap.parse_args()
    if a.recheck:
        recheck()
    if a.render:
        render(a.render)
    if a.mix:
        mix()
