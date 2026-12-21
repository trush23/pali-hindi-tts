"""The first exchange of MN 44 (mn44:2.1 to 2.6), to hear Dhammadinnā's voices in conversation.

    python -m listening_test.mn44_exchange --render indicspeak   # env: palitts-indicspeak
    python -m listening_test.mn44_exchange --render parler       # env: palitts-parler
    python -m listening_test.mn44_exchange --convert             # env: palitts
"""

from __future__ import annotations

import argparse

NARRATOR = VOICE_B = "indicspeak_sanskrit_bharati"
VISAKHA = "indicspeak_sanskrit_aryaman"  # Trush's choice
VOICE_A = "parler_kannada_anu"
DIVYA = "parler_hindi_divya"


def segments():
    from sutta_audio.text import load_sutta

    return [s for s in load_sutta("mn44") if s.scid.split("~")[0] in [f"mn44:2.{k}" for k in range(1, 7)]]


def lines(*roles):
    return [i for s in segments() if s.role in roles for i in s.items()]


def render(backend: str):
    from sutta_audio.render import RAW_DIR, known_voices

    from . import render as base

    base.OUT_DIR = RAW_DIR
    jobs = {"indicspeak": [(VOICE_B, lines("narrator", "dhammadinna")), (VISAKHA, lines("visakha"))],
            "parler": [(VOICE_A, lines("dhammadinna"))]}[backend]
    for vid, items in jobs:
        base.BACKENDS[backend]([known_voices()[vid]], items)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--render", choices=["indicspeak", "parler"])
    ap.add_argument("--convert", action="store_true")
    a = ap.parse_args()
    if a.render:
        render(a.render)
    if a.convert:
        from sutta_audio.convert import convert_items

        for source in (VOICE_A, VOICE_B):
            convert_items(lines("dhammadinna"), source, DIVYA)
