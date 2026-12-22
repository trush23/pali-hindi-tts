"""Render the test segments with each candidate voice, with caching.

Usage (from the repo root):

    python -m listening_test.render --backend syspin mms aditi      # env: palitts
    python -m listening_test.render --backend parler                # env: palitts-parler

Output: cache/audio/<voice_id>/<scid>.wav (raw model output) and
cache/audio/<voice_id>/manifest.json, which records the exact text each voice
received, any character substitutions, audio length and synthesis time.
A clip is re-rendered only if the text sent to the model changes.
A backend that fails is reported and skipped; the others carry on.
"""

from __future__ import annotations

import argparse
import json
import time
import traceback
import urllib.request
import zlib

from . import AUDIO_DIR
from .segments import Segment, fit_to_vocab, load_segments, to_script
from .voices import Voice, voices_by_backend


OUT_DIR = AUDIO_DIR  # round2.py points this at its own folder


def _seed(scid: str) -> int:
    return zlib.crc32(scid.encode()) & 0x7FFFFFFF


def _script_text(s, v: Voice) -> str:
    """Text for this voice: an explicit respelling if the item has one, else converted IAST."""
    scripts = getattr(s, "scripts", None)
    return scripts[v.script] if scripts else to_script(s.clean_iast, v.script)


class Cache:
    def __init__(self, voice: Voice):
        self.dir = OUT_DIR / voice.id
        self.dir.mkdir(parents=True, exist_ok=True)
        self.path = self.dir / "manifest.json"
        self.data = json.loads(self.path.read_text()) if self.path.exists() else {}
        self.data.setdefault("voice", voice.__dict__ | {"extra": voice.extra})
        self.data.setdefault("clips", {})

    def wav(self, seg: Segment):
        return self.dir / f"{seg.scid.replace(':', '_')}.wav"

    def fresh(self, seg: Segment, text: str) -> bool:
        c = self.data["clips"].get(seg.scid)
        return bool(c) and c.get("text") == text and self.wav(seg).exists()

    def put(self, seg: Segment, **info):
        self.data["clips"][seg.scid] = {"file": self.wav(seg).name, **info}
        self.path.write_text(json.dumps(self.data, ensure_ascii=False, indent=1))


def _write_wav(path, audio, sr):
    import soundfile as sf

    sf.write(str(path), audio, sr, subtype="PCM_16")


TRIES = 6
# Coqui's default (1.0) varies sound lengths so much that SYSPIN Kannada M skips words.
SYSPIN_DURATION_NOISE = 0.4


def _failed(wav, sr, iast: str) -> bool:
    """True for clips that are near-silent or far too short to contain the text."""
    return wav.size < 2 or abs(wav).max() < 0.03 or len(iast) / (wav.size / sr) > 30


def _generate(synth, sr: int, s, label: str):
    """Call synth(seed) until no word seems to be missing or broken in two. Returns (wav, info).

    If every try looks incomplete, keep the one with the fewest problem words and
    record them in the manifest under "suspect".
    """
    import numpy as np

    from .check_words import problem_words

    best = None
    for attempt in range(TRIES):
        t0 = time.time()
        wav = np.asarray(synth(_seed(getattr(s, "seed_key", s.scid)) + attempt), dtype="float32").squeeze()
        dt = time.time() - t0
        if _failed(wav, sr, s.clean_iast):
            print(f"  {label} {s.scid}: failed generation, attempt {attempt + 1}")
            continue
        bad = problem_words(wav, sr, s.clean_iast)
        if best is None or len(bad) < len(best[1]["suspect"]):
            best = wav, {"sr": sr, "seconds": len(wav) / sr, "synth_s": round(dt, 2),
                         "attempts": attempt + 1, "suspect": bad}
        if not bad:
            break
        print(f"  {label} {s.scid}: {bad}, attempt {attempt + 1}")
    if best is None:
        raise RuntimeError(f"{label} {s.scid}: no usable audio in {TRIES} tries")
    return best


def _device(mps: bool = True) -> str:
    """cuda (Colab and other NVIDIA machines), else mps (Apple) where the model works there, else cpu."""
    import torch

    if torch.cuda.is_available():
        return "cuda"
    return "mps" if mps and torch.backends.mps.is_available() else "cpu"


def render_syspin(voices, segs):
    from huggingface_hub import hf_hub_download
    import torch
    from TTS.utils.synthesizer import Synthesizer

    for v in voices:
        cache = Cache(v)
        cfg_path = hf_hub_download(v.model, "config.json")
        cfg = json.load(open(cfg_path))
        vocab = set(cfg["characters"]["characters"]) | set(cfg["characters"]["punctuations"])
        synth = None
        for s in segs:
            text, subs = fit_to_vocab(_script_text(s, v), vocab)
            if cache.fresh(s, text):
                continue
            if synth is None:
                synth = Synthesizer(
                    tts_checkpoint=hf_hub_download(v.model, "best_model.pth"),
                    tts_config_path=cfg_path,
                    use_cuda=_device() == "cuda",
                )
                synth.tts_model.inference_noise_scale_dp = SYSPIN_DURATION_NOISE
            def speak(seed):
                torch.manual_seed(seed)
                return synth.tts(text)

            wav, info = _generate(speak, synth.output_sample_rate, s, v.id)
            _write_wav(cache.wav(s), wav, info["sr"])
            cache.put(s, text=text, subs=subs, duration_noise=SYSPIN_DURATION_NOISE, **info)
        print(f"  {v.id}: ok")


def render_mms(voices, segs):
    import torch
    from transformers import AutoTokenizer, VitsModel

    for v in voices:
        cache = Cache(v)
        tok = AutoTokenizer.from_pretrained(v.model)
        vocab = set(tok.get_vocab())
        model = None
        for s in segs:
            text, subs = fit_to_vocab(_script_text(s, v), vocab)
            if cache.fresh(s, text):
                continue
            if model is None:
                model = VitsModel.from_pretrained(v.model).eval()
            torch.manual_seed(_seed(getattr(s, "seed_key", s.scid)))
            t0 = time.time()
            with torch.no_grad():
                wav = model(**tok(text, return_tensors="pt")).waveform[0].numpy()
            dt = time.time() - t0
            sr = model.config.sampling_rate
            _write_wav(cache.wav(s), wav, sr)
            cache.put(s, text=text, subs=subs, sr=sr, seconds=len(wav) / sr, synth_s=round(dt, 2))
        print(f"  {v.id}: ok")


def render_parler(voices, segs):
    import torch
    from parler_tts import ParlerTTSForConditionalGeneration
    from transformers import AutoTokenizer

    # Not on MPS: there the audio decoder fails with "Output channels > 65536 not
    # supported", and PYTORCH_ENABLE_MPS_FALLBACK=1 does not avoid it (torch 2.5.1).
    device = _device(mps=False)
    repo = "ai4bharat/indic-parler-tts"
    model = tok = desc_tok = None
    for v in voices:
        cache = Cache(v)
        desc = v.extra["description"]
        for s in segs:
            text = _script_text(s, v)
            key = f"{text} || {desc}"
            if cache.fresh(s, key):
                continue
            if model is None:
                model = ParlerTTSForConditionalGeneration.from_pretrained(repo).to(device)
                tok = AutoTokenizer.from_pretrained(repo)
                desc_tok = AutoTokenizer.from_pretrained(model.config.text_encoder._name_or_path)
            d = desc_tok(desc, return_tensors="pt").to(device)
            p = tok(text, return_tensors="pt").to(device)

            def speak(seed):
                torch.manual_seed(seed)
                with torch.no_grad():
                    out = model.generate(
                        input_ids=d.input_ids,
                        attention_mask=d.attention_mask,
                        prompt_input_ids=p.input_ids,
                        prompt_attention_mask=p.attention_mask,
                    )
                return out.cpu().numpy()

            wav, info = _generate(speak, model.config.sampling_rate, s, v.id)
            _write_wav(cache.wav(s), wav, info["sr"])
            cache.put(s, text=key, subs={}, device=device, **info)
        print(f"  {v.id}: ok")


def render_indicspeak(voices, segs):
    """Indic-Speak from the official gated repo, using its own inference.py."""
    import sys

    import torch
    from huggingface_hub import snapshot_download

    repo = snapshot_download("bodhan-ai/indic-speak", ignore_patterns=["*.pyc", "*.png"])
    sys.path.insert(0, repo)
    tts = None
    for v in voices:
        cache = Cache(v)
        for s in segs:
            text = _script_text(s, v)
            if cache.fresh(s, text):
                continue
            if tts is None:
                from inference import TTS

                # The repo loads its decoder with weights_only=False, which can run code. Force the safe mode.
                load = torch.load
                torch.load = lambda *a, **k: load(*a, **{**k, "weights_only": True})
                try:
                    tts = TTS(repo, device=_device())
                finally:
                    torch.load = load
            # ~82 tokens per second of audio; the cap stops runaway generations
            cap = int(82 * (len(s.clean_iast) / 5 + 3))

            def speak(seed):
                return tts(text, speaker=v.extra["speaker"], seed=seed, max_new_tokens=cap)

            wav, info = _generate(speak, tts.sample_rate, s, v.id)
            _write_wav(cache.wav(s), wav, info["sr"])
            cache.put(s, text=text, subs={}, **info)
        print(f"  {v.id}: ok")


SCV_API = "https://www.api.sc-voice.net/scv"


def render_aditi(voices, segs):
    """Fetch SuttaCentral Voice's own Pali audio (AWS Polly Aditi) for each segment."""
    import io

    import soundfile as sf

    for v in voices:
        cache = Cache(v)
        for s in segs:
            sutta = s.scid.split(":")[0]
            if cache.fresh(s, s.iast):
                continue
            url = f"{SCV_API}/play/segment/{sutta}/en/sujato/{s.scid}/Amy/Aditi"
            with urllib.request.urlopen(url, timeout=60) as r:
                info = json.load(r)
            guid = info["segment"]["audio"]["pli"]
            with urllib.request.urlopen(f"{SCV_API}/audio/{sutta}/pli/ms/Aditi/{guid}", timeout=60) as r:
                mp3 = r.read()
            wav, sr = sf.read(io.BytesIO(mp3))
            _write_wav(cache.wav(s), wav, sr)
            cache.put(s, text=s.iast, subs={}, sr=sr, seconds=len(wav) / sr, synth_s=None, guid=guid)
            time.sleep(0.3)  # be polite to the SC-Voice server
        print(f"  {v.id}: ok")


BACKENDS = {
    "syspin": render_syspin,
    "mms": render_mms,
    "parler": render_parler,
    "aditi": render_aditi,
    "indicspeak": render_indicspeak,
}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--backend", nargs="+", choices=list(BACKENDS), default=["syspin", "mms", "aditi"])
    ap.add_argument("--voice", nargs="*", help="only these voice ids")
    args = ap.parse_args(argv)
    segs = load_segments()
    failed = []
    for b in args.backend:
        voices = [v for v in voices_by_backend(b) if not args.voice or v.id in args.voice]
        print(f"[{b}] {len(voices)} voices x {len(segs)} segments")
        try:
            BACKENDS[b](voices, segs)
        except Exception as e:  # keep going with other backends
            failed.append(b)
            print(f"[{b}] FAILED: {e.__class__.__name__}: {e}")
            traceback.print_exc(limit=2)
    if failed:
        print("Skipped backends:", ", ".join(failed))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
