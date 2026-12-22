"""Does Indic-Speak read ध (dh) as थ (th)? Short Pali words with dh and no other t/d sounds,
written four ways, read by Bharati and Aryaman, then checked by a phone recognizer.

    python -m listening_test.dh_test --render     # env: palitts-indicspeak
    python -m listening_test.dh_test --measure    # env: palitts
"""

from __future__ import annotations

import argparse
import json

from . import CACHE_DIR

OUT = CACHE_DIR / "dh_test"
VOICES = ["Bharati", "Aryaman"]
WORDS = "Sādhu, bodhi, dhammo, dhārehi, Dhammadinnā."  # IAST
VARIANTS = {
    "ध (as now)": "साधु, बोधि, धम्मो, धारेहि, धम्मदिन्ना.",
    "द्ह (d + h)": "साद्हु, बोद्हि, द्हम्मो, द्हारेहि, द्हम्मदिन्ना.",
    "Kannada ಧ": "ಸಾಧು, ಬೋಧಿ, ಧಮ್ಮೋ, ಧಾರೇಹಿ, ಧಮ್ಮದಿನ್ನಾ.",
    "Latin dh": "Sādhu, bodhi, dhammo, dhārehi, Dhammadinnā.",
}
SEEDS = [1, 2]


def render():
    import sys

    import soundfile as sf
    import torch
    from huggingface_hub import snapshot_download

    repo = snapshot_download("bodhan-ai/indic-speak", ignore_patterns=["*.pyc", "*.png"])
    sys.path.insert(0, repo)
    from inference import TTS

    from .render import _device

    load = torch.load
    torch.load = lambda *a, **k: load(*a, **{**k, "weights_only": True})
    try:
        tts = TTS(repo, device=_device())
    finally:
        torch.load = load
    OUT.mkdir(parents=True, exist_ok=True)
    for v in VOICES:
        for n, (name, text) in enumerate(VARIANTS.items()):
            for seed in SEEDS:
                f = OUT / f"{v}_{n}_{seed}.wav"
                if not f.exists():
                    sf.write(f, tts(text, speaker=v, seed=seed, max_new_tokens=900), tts.sample_rate)
                print(v, name, seed, "ok")


def measure():
    import librosa
    import torch
    from huggingface_hub import hf_hub_download
    from transformers import AutoFeatureExtractor, AutoModelForCTC

    ph_id = "facebook/wav2vec2-lv-60-espeak-cv-ft"
    fx, ph = AutoFeatureExtractor.from_pretrained(ph_id), AutoModelForCTC.from_pretrained(ph_id).eval()
    names = {v: k for k, v in json.load(open(hf_hub_download(ph_id, "vocab.json"))).items()}

    @torch.inference_mode()
    def phones(path):
        x = librosa.load(path, sr=16000)[0]
        ids = ph(fx(x, sampling_rate=16000, return_tensors="pt").input_values).logits[0].argmax(-1).tolist()
        keep = [i for k, i in enumerate(ids) if k == 0 or i != ids[k - 1]]
        return [names[i] for i in keep if not names[i].startswith("<")]

    # the text has 5 dh and one other dental (the d of -dinnā), no t or th
    print(f"{'':10} {'variant':14} voiced d/dʱ  voiceless t/tʰ   (of about 6 heard)")
    for v in VOICES:
        for n, name in enumerate(VARIANTS):
            d = t = 0
            for seed in SEEDS:
                p = phones(OUT / f"{v}_{n}_{seed}.wav")
                d += sum(1 for s in p if s.startswith(("d", "ð")))
                t += sum(1 for s in p if s.startswith(("t", "θ")))
            print(f"{v:10} {name:14} {d / len(SEEDS):6.1f}  {t / len(SEEDS):10.1f}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--render", action="store_true")
    ap.add_argument("--measure", action="store_true")
    a = ap.parse_args()
    if a.render:
        render()
    if a.measure:
        measure()
