"""The MN 4 opening with mixed voices (pronunciation of one voice, sound of another).

    python -m listening_test.mix_dialogue --render    # env: palitts-indicspeak
    python -m listening_test.mix_dialogue --mix       # env: palitts

Tentative cast (samples-page mix numbers): narrator mix 6 (Aryaman's pronunciation, plain
Suresh's voice) in version A or mix 8 (Aryaman's pronunciation, SYSPIN Kannada male's voice) in
version B, from the same Aryaman takes, Buddha mix 5 (Aryaman's pronunciation, Aryan's voice), brahmin mix 11
(plain Suresh's pronunciation, Chaoba's voice) as a placeholder. Aryaman's line-to-line pace is
evened out as in sutta_audio.build.even_pace, and the Buddha's overall pace is matched to Aryan's
in the approved version.
"""

from __future__ import annotations

import argparse
import json

from .cast_sample import OUT as CAST, ROLES, SPEED, SR, _items
from .male_mix import MODEL, reference

OUT = CAST.parent / "mix_dialogue"
CAST_MIX = {  # role: (pronunciation voice, sound voice, speed)
    "narrator": ("indicspeak_sanskrit_aryaman", "parler_kannada_suresh", SPEED),
    "buddha": ("indicspeak_sanskrit_aryaman", "parler_sanskrit_aryan", SPEED),
    "brahmin": ("parler_kannada_suresh", "indicspeak_manipuri_chaoba", 0.75),
}
# Versions differ only in the narrator's sound
VERSIONS = {"a": "parler_kannada_suresh", "b": "syspin_kannada_m"}
EVEN = {"indicspeak_sanskrit_aryaman"}
PACE_OF = {"buddha": "parler_sanskrit_aryan"}  # match the overall pace of this voice's clips


def render():
    from . import render as base
    from .voice_samples import _voice

    base.OUT_DIR = CAST
    roles = {r for r, (p, _, _) in CAST_MIX.items() if p == "indicspeak_sanskrit_aryaman"}
    base.BACKENDS["indicspeak"]([_voice("Aryaman")], _items(roles))


def convert(cast=CAST_MIX):
    import soundfile as sf
    import torch
    import torchaudio
    from TTS.api import TTS

    from sutta_audio.convert import _torchaudio_load

    from .check_words import problem_words

    torchaudio.load = _torchaudio_load
    model, refs = TTS(MODEL), {}
    items = {i.scid: i for i in _items(set(ROLES.values()))}
    for scid, role in ROLES.items():
        src, tgt, _ = cast[role]
        clip = CAST / src / json.loads((CAST / src / "manifest.json").read_text())["clips"][scid]["file"]
        out = OUT / f"{src}__{tgt}" / clip.name
        if out.exists() and out.stat().st_mtime > clip.stat().st_mtime:
            continue
        out.parent.mkdir(parents=True, exist_ok=True)
        refs[tgt] = refs.get(tgt) or reference(tgt)
        best = None
        for k in range(6):
            torch.manual_seed(k)
            model.voice_conversion_to_file(source_wav=str(clip), target_wav=refs[tgt], file_path=str(out))
            x, sr = sf.read(out, dtype="float32")
            bad = problem_words(x, sr, items[scid].clean_iast)
            if best is None or len(bad) < len(best[1]):
                best = x, bad
            if not bad:
                break
        sf.write(out, best[0], sr, subtype="PCM_16")
        print(scid, role, f"{src}__{tgt}", best[1], flush=True)


def speeds() -> dict:
    """Speed for each line: the role's speed, evened out for EVEN voices, pace-matched for PACE_OF."""
    import statistics

    import soundfile as sf

    from sutta_audio.build import EVEN_LIMITS, EVEN_WITHIN, _syllables

    items = {i.scid: i for i in _items(set(ROLES.values()))}

    def secs(vid, scid):
        d = CAST / vid
        return sf.info(d / json.loads((d / "manifest.json").read_text())["clips"][scid]["file"]).duration

    sp = {}
    for role, (src, _, speed) in CAST_MIX.items():
        lines = [k for k, r in ROLES.items() if r == role]
        for k in lines:
            sp[k] = speed
        if src in EVEN:
            rate = {k: _syllables(items[k].clean_iast) / secs(src, k) for k in lines if _syllables(items[k].clean_iast) >= 6}
            mid = statistics.median(rate.values())
            for k, r in rate.items():
                f = mid / r
                if abs(f - 1) > EVEN_WITHIN:
                    sp[k] = speed * min(max(f, EVEN_LIMITS[0]), EVEN_LIMITS[1])
        if role in PACE_OF:
            want = sum(secs(PACE_OF[role], k) for k in lines) / SPEED
            have = sum(secs(src, k) / sp[k] for k in lines)
            for k in lines:
                sp[k] *= have / want
    return sp


def mix():
    for name, narrator in VERSIONS.items():
        cast = {**CAST_MIX, "narrator": (CAST_MIX["narrator"][0], narrator, CAST_MIX["narrator"][2])}
        mix_one(cast, f"mn4_opening_mixed_{name}")


def mix_one(cast, name):
    import numpy as np
    import soundfile as sf
    from pedalboard import time_stretch
    from pedalboard.io import AudioFile
    from scipy.signal import resample_poly

    convert(cast)
    sp, parts, prev = speeds(), [], None
    for scid, role in ROLES.items():
        src, tgt, _ = cast[role]
        x, sr = sf.read(OUT / f"{src}__{tgt}" / f"{scid.replace(':', '_')}.wav", dtype="float32")
        x = time_stretch(x[np.newaxis, :], sr, stretch_factor=sp[scid])[0]
        g = np.gcd(sr, SR)
        x = resample_poly(x, SR // g, sr // g)
        loud = np.where(np.abs(x) > 10 ** (-45 / 20))[0]
        x = x[max(0, loud[0] - SR // 20): loud[-1] + SR // 10]
        x = np.clip(x * 10 ** (-23 / 20) / np.sqrt(np.mean(x**2)), -0.99, 0.99)
        if prev:
            parts.append(np.zeros(int(SR * (0.8 if role != prev else 0.4))))
        parts.append(x.astype("float32"))
        prev = role
    y = np.concatenate(parts).astype("float32")
    sf.write(OUT / f"{name}.wav", y, SR, subtype="PCM_16")
    page = CAST.parent / "voice_samples" / "page" / f"{name}.mp3"
    with AudioFile(str(page), "w", SR, num_channels=1, quality=96) as f:
        f.write(y[None, :])
    print(name, round(len(y) / SR, 1), "s")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--render", action="store_true")
    ap.add_argument("--mix", action="store_true")
    a = ap.parse_args()
    if a.render:
        render()
    if a.mix:
        mix()
