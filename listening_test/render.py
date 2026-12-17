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


def _seed(scid: str) -> int:
    return zlib.crc32(scid.encode()) & 0x7FFFFFFF


class Cache:
    def __init__(self, voice: Voice):
        self.dir = AUDIO_DIR / voice.id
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
            text, subs = fit_to_vocab(to_script(s.clean_iast, v.script), vocab)
            if cache.fresh(s, text):
                continue
            if synth is None:
                synth = Synthesizer(
                    tts_checkpoint=hf_hub_download(v.model, "best_model.pth"),
                    tts_config_path=cfg_path,
                    use_cuda=False,
                )
            torch.manual_seed(_seed(s.scid))
            t0 = time.time()
            wav = synth.tts(text)
            dt = time.time() - t0
            sr = synth.output_sample_rate
            _write_wav(cache.wav(s), wav, sr)
            cache.put(s, text=text, subs=subs, sr=sr, seconds=len(wav) / sr, synth_s=round(dt, 2))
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
            text, subs = fit_to_vocab(to_script(s.clean_iast, v.script), vocab)
            if cache.fresh(s, text):
                continue
            if model is None:
                model = VitsModel.from_pretrained(v.model).eval()
            torch.manual_seed(_seed(s.scid))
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

    device = "mps" if torch.backends.mps.is_available() else "cpu"
    repo = "ai4bharat/indic-parler-tts"
    model = tok = desc_tok = None
    for v in voices:
        cache = Cache(v)
        desc = v.extra["description"]
        for s in segs:
            text = to_script(s.clean_iast, v.script)
            key = f"{text} || {desc}"
            if cache.fresh(s, key):
                continue
            if model is None:
                model = ParlerTTSForConditionalGeneration.from_pretrained(repo).to(device)
                tok = AutoTokenizer.from_pretrained(repo)
                desc_tok = AutoTokenizer.from_pretrained(model.config.text_encoder._name_or_path)
            torch.manual_seed(_seed(s.scid))
            d = desc_tok(desc, return_tensors="pt").to(device)
            p = tok(text, return_tensors="pt").to(device)
            t0 = time.time()
            with torch.no_grad():
                out = model.generate(
                    input_ids=d.input_ids,
                    attention_mask=d.attention_mask,
                    prompt_input_ids=p.input_ids,
                    prompt_attention_mask=p.attention_mask,
                )
            dt = time.time() - t0
            wav = out.cpu().numpy().squeeze()
            sr = model.config.sampling_rate
            _write_wav(cache.wav(s), wav, sr)
            cache.put(s, text=key, subs={}, sr=sr, seconds=len(wav) / sr, synth_s=round(dt, 2), device=device)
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
