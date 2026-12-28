"""Bharati's pronunciation with the sound of Anu, Divya and SYSPIN Kannada F, on three of
Dhammadinnā's lines (MN 44).

    python -m listening_test.bharati_mix --render     # env: palitts-indicspeak
    python -m listening_test.bharati_mix --convert    # env: palitts
"""

from __future__ import annotations

import argparse

SOURCE = "indicspeak_sanskrit_bharati"
TARGETS = ["parler_kannada_anu", "parler_hindi_divya", "syspin_kannada_f"]
LINES = ["mn44:2.3", "mn44:5.4", "mn44:14.2"]


def items():
    from sutta_audio.text import load_sutta

    return [i for s in load_sutta("mn44") if s.scid in LINES for i in s.items()]


def render():
    from sutta_audio.render import RAW_DIR, known_voices

    from . import render as base

    base.OUT_DIR = RAW_DIR
    base.BACKENDS["indicspeak"]([known_voices()[SOURCE]], items())


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--render", action="store_true")
    ap.add_argument("--convert", action="store_true")
    a = ap.parse_args()
    if a.render:
        render()
    if a.convert:
        from sutta_audio.convert import convert_items

        for t in TARGETS:
            convert_items(items(), SOURCE, t)
