"""Mix two voices: the pronunciation of one, the voice quality of another (voice conversion).

    python -m listening_test.voice_mix --render parler    # env: palitts-parler
    python -m listening_test.voice_mix --render syspin    # env: palitts
    python -m listening_test.voice_mix --convert          # env: palitts
    python -m listening_test.voice_mix --measure          # env: palitts

Tried on Dhammadinnā's lines in MN 44: Anu (or SYSPIN Kannada F) speaks, Divya's voice is put on.
Conversion only needs audio, so the two voices can come from different model families.
"""

from __future__ import annotations

import argparse
import json
from dataclasses import replace

from . import AUDIO_DIR, CACHE_DIR
from .voices import all_voices

OUT = CACHE_DIR / "voice_mix"
LINES = ["mn44:2.3", "mn44:2.4", "mn44:5.3", "mn44:5.4", "mn44:14.2"]
TARGET = "parler_hindi_divya"
SOURCES = ["parler_kannada_anu", "syspin_kannada_f"]
# coqui-tts model names
METHODS = {"knnvc": "voice_conversion_models/multilingual/multi-dataset/knnvc",
           "openvoice": "voice_conversion_models/multilingual/multi-dataset/openvoice_v2"}


# Divya reading Kannada script: inside one Parler model the speaker's name and the script are
# separate inputs, so the text can pull the pronunciation toward Kannada with no conversion
KANNADA_TEXT = f"{TARGET}_kannada_text"
SHAPED = "parler_kannada_anu_shaped"  # Anu, only lowered: her sounds are untouched


def _voices():
    vs = {v.id: v for v in all_voices()}
    return [vs[i] for i in SOURCES + [TARGET]] + [replace(vs[TARGET], id=KANNADA_TEXT, script="Kannada")]


def items():
    from sutta_audio.text import load_sutta

    return [i for s in load_sutta("mn44") if s.scid in LINES for i in s.items()]


def render(backend: str):
    from . import render as base

    base.OUT_DIR = OUT
    voices = [v for v in _voices() if v.backend == backend]
    base.BACKENDS[backend](voices, items())


def reference() -> str:
    """Divya's clips from round 1 (MN 4), joined and leveled: about 2.5 minutes, none of the
    lines converted here. One file, because kNN-VC's silence trimming empties very short clips."""
    import numpy as np
    import soundfile as sf

    parts = []
    for p in sorted((AUDIO_DIR / TARGET).glob("*.wav")):
        x, sr = sf.read(p, dtype="float32")
        x = x[np.flatnonzero(np.abs(x) > 0.003)[0]: np.flatnonzero(np.abs(x) > 0.003)[-1]]
        parts += [x * 0.07 / np.sqrt(np.mean(x**2)), np.zeros(sr // 5, dtype="float32")]
    f = OUT / f"reference_{TARGET}.wav"
    sf.write(f, np.clip(np.concatenate(parts), -0.99, 0.99), sr)
    return str(f)


def _load(path, *_, **__):
    """torchaudio.load without torchcodec, which needs a system FFmpeg this Mac lacks."""
    import soundfile as sf
    import torch

    x, sr = sf.read(str(path), dtype="float32", always_2d=True)
    return torch.from_numpy(x.T.copy()), sr


def convert(methods):
    import numpy as np
    import soundfile as sf
    import torchaudio
    from TTS.api import TTS

    torchaudio.load = _load
    ref = reference()

    from .check_words import problem_words

    for method in methods:
        vc = TTS(METHODS[method])
        for src in SOURCES:
            out = OUT / f"{src}__{TARGET}__{method}"
            out.mkdir(parents=True, exist_ok=True)
            clips = json.loads((OUT / src / "manifest.json").read_text())["clips"]
            for i in items():
                f = clips[i.scid]["file"]
                vc.voice_conversion_to_file(source_wav=str(OUT / src / f), target_wav=ref,
                                            file_path=str(out / f))
                x, sr = sf.read(out / f, dtype="float32")
                print(method, src, i.scid, f"{len(np.atleast_1d(x)) / sr:.1f}s", problem_words(x, sr, i.clean_iast))


def lower():
    import soundfile as sf

    from .voice_shaping import shape

    (OUT / SHAPED).mkdir(exist_ok=True)
    for i in items():
        f = i.scid.replace(":", "_") + ".wav"
        x, sr = sf.read(OUT / "parler_kannada_anu" / f, dtype="float32")
        sf.write(OUT / SHAPED / f, shape(x, sr, speed=1.0, semitones=-4.0, formants=0.95), sr)


def measure():
    """Numbers to go with the listening: does the result sound like Divya, and are the sounds still
    the source's? Similarity is a speaker model's cosine (WavLM). Sounds are the phones a
    multilingual recognizer hears, compared with the phones it hears in the source clip."""
    import librosa
    import numpy as np
    import torch
    from huggingface_hub import hf_hub_download
    from transformers import AutoFeatureExtractor, AutoModelForCTC, WavLMForXVector

    from .check_words import _align

    sv_id, ph_id = "microsoft/wavlm-base-plus-sv", "facebook/wav2vec2-lv-60-espeak-cv-ft"
    sv_fx, sv = AutoFeatureExtractor.from_pretrained(sv_id), WavLMForXVector.from_pretrained(sv_id).eval()
    ph_fx, ph = AutoFeatureExtractor.from_pretrained(ph_id), AutoModelForCTC.from_pretrained(ph_id).eval()
    names = {v: k for k, v in json.load(open(hf_hub_download(ph_id, "vocab.json"))).items()}

    def load(p):
        return librosa.load(p, sr=16000)[0]

    @torch.inference_mode()
    def speaker(x):
        e = sv(**sv_fx(x, sampling_rate=16000, return_tensors="pt")).embeddings[0]
        return e / e.norm()

    @torch.inference_mode()
    def phones(x):
        ids = ph(ph_fx(x, sampling_rate=16000, return_tensors="pt").input_values).logits[0].argmax(-1).tolist()
        keep = [i for k, i in enumerate(ids) if k == 0 or i != ids[k - 1]]
        return [names[i] for i in keep if not names[i].startswith("<")]

    def distance(a, b):
        row = list(range(len(b) + 1))
        for i, x in enumerate(a, 1):
            prev, row[0] = row[0], i
            for j, y in enumerate(b, 1):
                prev, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, prev + (x != y))
        return row[-1] / max(1, len(a))

    ref = load(OUT / f"reference_{TARGET}.wav")
    divya = sum(speaker(ref[k:k + 160000]) for k in range(0, len(ref) - 160000, 160000))
    divya = divya / divya.norm()
    files = {i.scid: (i.scid.replace(":", "_") + ".wav", i.clean_iast) for i in items()}
    said = {src: {k: phones(load(OUT / src / f)) for k, (f, _) in files.items()} for src in SOURCES}
    print(f"{'voice':52} like Divya  pitch Hz  word score  phones changed from source")
    for name in [TARGET, KANNADA_TEXT, SHAPED] + [n for src in SOURCES for n in [src] + [f"{src}__{TARGET}__{m}" for m in METHODS]]:
        src = next((x for x in SOURCES if name.startswith(x)), SOURCES[0])
        sim, f0, words, dist = [], [], [], []
        for k, (f, iast) in files.items():
            x = load(OUT / name / f)
            sim.append(float(speaker(x) @ divya))
            p = librosa.yin(x, fmin=100, fmax=400, sr=16000)
            rms = librosa.feature.rms(y=x, frame_length=2048, hop_length=512)[0][:len(p)]
            f0.append(np.median(p[:len(rms)][rms > 0.3 * rms.max()]))
            words += [w[1] for w in _align(x, 16000, iast)]
            dist.append(distance(said[src][k], phones(x)))
        print(f"{name:52} {np.mean(sim):8.2f} {np.mean(f0):9.0f} {np.mean(words):10.2f} {np.mean(dist):12.0%}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--render", choices=["parler", "syspin"])
    ap.add_argument("--convert", action="store_true")
    ap.add_argument("--method", nargs="+", choices=list(METHODS), default=list(METHODS))
    ap.add_argument("--lower", action="store_true", help="Anu 4 semitones lower, formants 5% lower")
    ap.add_argument("--measure", action="store_true")
    a = ap.parse_args()
    if a.render:
        render(a.render)
    if a.convert:
        convert(a.method)
    if a.lower:
        lower()
    if a.measure:
        measure()
