"""Make one Indic-Speak piece on its own, starting from another seed offset, and save it
to the voice's manifest: python -m sutta_audio.tools.one_piece mn10:14.1#1 indicspeak_sanskrit_aryaman 900

Used when a piece crashes Indic-Speak every time on its usual seeds. Run it in the Indic-Speak env."""
import sys

import torch
from huggingface_hub import snapshot_download

from listening_test import render as base
from sutta_audio import render as sr


def main(scid, vid, first):
    base.OUT_DIR = sr.RAW_DIR
    by_id = sr.known_voices()
    v = by_id[vid]
    repo = snapshot_download("bodhan-ai/indic-speak", ignore_patterns=["*.pyc", "*.png"])
    sys.path.insert(0, repo)
    from inference import TTS
    load = torch.load
    torch.load = lambda *a, **k: load(*a, **{**k, "weights_only": True})
    tts = TTS(repo, device=base._device())
    torch.load = load
    cache = base.Cache(v)
    usual = base.usual_pace(cache.data["clips"])
    items = {i.scid: i for seg, vc in sr.plan(scid.split(":")[0], voices=by_id) if vc.voice == vid for i in seg.items()}
    s = items[scid]
    base._indicspeak_one(tts, v, cache, s, base._script_text(s, v), usual, first=first)
    clip = cache.data["clips"][scid]
    print("saved", scid, clip["seconds"], clip["suspect"], flush=True)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], int(sys.argv[3]))
