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
import os
import re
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


# Indic-Speak sometimes holds or repeats a sound until the length cap, leaving words out;
# the word check can miss this because the aligner stretches the words over it. Good clips
# run at 6 or more IAST letters per second (MN 4, MN 44); such runaways at under 4.
MIN_RATE = 4.5


def _too_slow(wav, sr: int, iast: str) -> list[str]:
    rate = len(iast) / (len(wav) / sr)
    return [f"too slow ({rate:.1f} letters/s): a held or repeated sound"] if rate < MIN_RATE else []


# A take spoken much slower than the voice usually speaks has usually looped or held a sound
# (MN 45 5.8 said one phrase six times at 53% of the usual pace; good takes ran at 70% or more).
# The usual pace is the median over the voice's saved clips, in letters of the text it was sent.
PACE_SHARE = 0.75  # Trush, 2026-12-28 (0.7 at first; MN 34 lines at 56-66% sounded wrong once sped up)
PACE_MIN_CHARS = 20  # clips this long or longer set the usual pace; shorter ones vary more with their pauses
PACE_CHECK_MIN_CHARS = 8  # but pieces down to this length are checked (MN 34 12.8 was 17 letters at 56%)
PACE_MIN_CLIPS = 20  # saved clips needed before the usual pace is trusted
_NOT_LETTERS = re.compile(r"[\s,.;:?!।॥—–\-‘’“”'\"()]")


def _chars(text: str) -> int:
    return len(_NOT_LETTERS.sub("", text))


def usual_pace(clips: dict) -> float | None:
    """Median letters per second over a voice's saved clips without problems, or None if too few."""
    import statistics

    rates = [_chars(c["text"]) / c["seconds"] for c in clips.values()
             if c.get("seconds") and not c.get("suspect") and _chars(c.get("text", "")) >= PACE_MIN_CHARS]
    return statistics.median(rates) if len(rates) >= PACE_MIN_CLIPS else None


def _slow_for_voice(seconds: float, text: str, usual: float | None) -> list[str]:
    if usual is None or _chars(text) < PACE_CHECK_MIN_CHARS:
        return []
    share = _chars(text) / seconds / usual
    return [f"slow for this voice ({share:.0%} of its usual pace)"] if share < PACE_SHARE else []


def _sound_runs(wav, sr: int, frame=0.02, gap=0.15, quiet_db=-35) -> list[float]:
    """Lengths in seconds of the stretches of sound between quiet gaps of `gap` seconds or more."""
    import numpy as np

    h = int(sr * frame)
    y = np.asarray(wav, dtype="float32")
    e = np.array([np.sqrt(np.mean(y[i:i + h] ** 2) + 1e-12) for i in range(0, len(y) - h, h)])
    if e.size == 0:
        return []
    loud = 20 * np.log10(e / np.percentile(e, 95)) > quiet_db
    out, start, last, quiet = [], None, 0, 0
    for i, on in enumerate(loud):
        if on:
            if start is None:
                start = i
            elif quiet * frame >= gap:
                out.append((last - start + 1) * frame)
                start = i
            last, quiet = i, 0
        else:
            quiet += 1
    if start is not None:
        out.append((last - start + 1) * frame)
    return out


LIST_PIECE = 64  # sutta_audio.text cuts lists into pieces of up to 60 letters


def _extra_phrases(wav, sr: int, iast: str) -> list[str]:
    """For a short piece of a list whose items end alike ("sāṇānipi dhāreti, masāṇānipi dhāreti,"):
    more long stretches of sound (1 s or more) than items means an item was said twice.
    Only for pieces of up to LIST_PIECE letters: longer items have pauses of their own."""
    from .check_words import romanize

    items = [c for c in re.split(r"[,;.]", iast) if romanize(c)]
    if len(iast) > LIST_PIECE or len(items) < 2 or len({romanize(c.split()[-1]) for c in items}) != 1:
        return []
    n = sum(r >= 1.0 for r in _sound_runs(wav, sr))
    return [f"{n} spoken phrases for {len(items)} list items: one said twice"] if n > len(items) else []


def _rank(bad: list[str], seconds: float):
    """Fewer problems first; between takes that are only too slow, the shorter."""
    return len(bad), seconds if any("slow" in b for b in bad) else 0.0


def _generate(synth, sr: int, s, label: str, extra=None, first: int = 0):
    """Call synth(seed) until no word seems to be missing or broken in two. Returns (wav, info).

    If every try looks incomplete, keep the one with the fewest problem words and
    record them in the manifest under "suspect".
    """
    import numpy as np

    from .check_words import problem_words

    best = None
    for attempt in range(first, first + TRIES):
        t0 = time.time()
        wav = np.asarray(synth(_seed(getattr(s, "seed_key", s.scid)) + attempt), dtype="float32").squeeze()
        dt = time.time() - t0
        if _failed(wav, sr, s.clean_iast):
            print(f"  {label} {s.scid}: failed generation, attempt {attempt + 1}")
            continue
        short = []
        bad = problem_words(wav, sr, s.clean_iast, short) + (extra(wav, sr, s.clean_iast) if extra else [])
        if best is None or _rank(bad, len(wav) / sr) < _rank(best[1]["suspect"], best[1]["seconds"]):
            best = wav, {"sr": sr, "seconds": len(wav) / sr, "synth_s": round(dt, 2),
                         "attempts": attempt + 1, "suspect": bad, "pauses": short}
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


# Lines Indic-Speak makes at once. 1 (the default) is one line at a time, as the clips so
# far were made. On a Colab T4, 16 at once took 2.75 s per second of audio against 4.18.
INDICSPEAK_BATCH = int(os.environ.get("PALI_INDICSPEAK_BATCH", "1"))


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
        todo, made = [], []
        usual = usual_pace(cache.data["clips"])  # None for a voice with few saved clips: checked at the end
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
            made.append((s, text))
            if INDICSPEAK_BATCH > 1:
                todo.append((s, text, _cap(s)))
                continue
            _indicspeak_one(tts, v, cache, s, text, usual)
        if todo:
            _indicspeak_batched(tts, v, cache, todo, INDICSPEAK_BATCH, usual)
        if usual is None and made and (usual := usual_pace(cache.data["clips"])):
            # The usual pace is known only now: retake this run's lines that fall well below it.
            for s, text in made:
                c = cache.data["clips"][s.scid]
                if _slow_for_voice(c["seconds"], text, usual):
                    print(f"  {v.id} {s.scid}: {_slow_for_voice(c['seconds'], text, usual)[0]}, retaking")
                    _indicspeak_one(tts, v, cache, s, text, usual, first=TRIES, keep=c)
        print(f"  {v.id}: ok")


def _cap(s) -> int:
    """~82 tokens per second of audio; the cap stops runaway generations."""
    return int(82 * (len(s.clean_iast) / 5 + 3))


SPLIT_RETRY_GAP = 0.25  # seconds of silence between the two halves of a line made in halves


def _halves(iast: str, text: str):
    """Cut a line in two, after the comma nearest its middle or else at its middle word:
    ((iast, text), (iast, text)), or None if it is too short or its two spellings do not match word for word."""
    w, d = iast.split(), text.split()
    if len(w) < 4 or len(w) != len(d):
        return None
    mid = len(w) / 2
    commas = [i + 1 for i, x in enumerate(w[:-1]) if x.endswith((",", ";")) and len(w) / 4 <= i + 1 <= len(w) * 3 / 4]
    k = min(commas, key=lambda i: abs(i - mid)) if commas else round(mid)
    return (" ".join(w[:k]), " ".join(d[:k])), (" ".join(w[k:]), " ".join(d[k:]))


def _indicspeak_take(tts, v, s, text, usual, first=0):
    import torch

    def speak(seed):
        try:
            return tts(text, speaker=v.extra["speaker"], seed=seed, max_new_tokens=_cap(s))
        finally:  # else the Mac's GPU memory grows from line to line until it swaps
            if torch.backends.mps.is_available():
                torch.mps.empty_cache()

    def checks(wav, sr, iast):
        return _too_slow(wav, sr, iast) + _slow_for_voice(len(wav) / sr, text, usual) + _extra_phrases(wav, sr, iast)

    return _generate(speak, tts.sample_rate, s, v.id, extra=checks, first=first)


def _indicspeak_one(tts, v, cache, s, text, usual, first=0, keep=None):
    """Make one line, retaking it while a check fails. `keep`: a saved take, replaced only by a better one.

    If words are still missing after every try, the line is made again in two halves (each with its
    own tries), joined with a short pause; that is kept if it has fewer problems (MN 34 11.1)."""
    import numpy as np
    from types import SimpleNamespace

    wav, info = _indicspeak_take(tts, v, s, text, usual, first)
    if any("(missing)" in b for b in info["suspect"]) and (halves := _halves(s.clean_iast, text)):
        print(f"  {v.id} {s.scid}: words still missing after {TRIES} tries, making it in two halves")
        key, parts = getattr(s, "seed_key", s.scid), []
        for n, (iast_h, text_h) in enumerate(halves, 1):
            sub = SimpleNamespace(scid=f"{s.scid}/{n}", clean_iast=iast_h, seed_key=f"{key}/{n}")
            parts.append(_indicspeak_take(tts, v, sub, text_h, usual, first))
        sr = parts[0][1]["sr"]
        joined = np.concatenate([parts[0][0], np.zeros(int(sr * SPLIT_RETRY_GAP), dtype="float32"), parts[1][0]])
        suspect = parts[0][1]["suspect"] + parts[1][1]["suspect"]
        if _rank(suspect, len(joined) / sr) < _rank(info["suspect"], info["seconds"]):
            wav, info = joined, {"sr": sr, "seconds": len(joined) / sr,
                                 "synth_s": round(sum(p[1]["synth_s"] for p in parts), 2),
                                 "attempts": info["attempts"] + sum(p[1]["attempts"] for p in parts),
                                 "suspect": suspect, "pauses": parts[0][1]["pauses"] + parts[1][1]["pauses"],
                                 "halves": [iast for iast, _ in halves]}
    if keep and _rank(info["suspect"], info["seconds"]) >= _rank(keep.get("suspect", []) +
                                                                 _slow_for_voice(keep["seconds"], text, usual),
                                                                 keep["seconds"]):
        return
    _write_wav(cache.wav(s), wav, info["sr"])
    cache.put(s, text=text, subs={}, **info)


def _indicspeak_batched(tts, v, cache, todo, batch: int, usual: float | None = None):
    """Make several lines in one generate call, with the same checks and retakes as _generate.

    Lines of similar length go together, so short lines wait little for long ones. A line
    that fails a check goes back in the queue with a new seed, up to TRIES times; if every
    try fails, the take with the fewest problems is kept and recorded under "suspect".
    """
    import numpy as np
    import torch
    from inference import build_prompt, ids_to_codes

    from .check_words import problem_words

    tok, dev, sr = tts.tok, tts.device, tts.sample_rate
    pad = tok.eos_token_id
    stops = (tts._eos, tok.eos_token_id)
    queue = {s.scid: dict(s=s, text=text, cap=cap, tries=0, best=None,
                          prompt=build_prompt(tok, text, v.extra["speaker"])) for s, text, cap in todo}
    print(f"  {v.id}: {len(queue)} lines, {batch} at a time")
    lost = []

    def run(group, seed):
        width = max(len(j["prompt"]) for j in group)
        ids = torch.tensor([[pad] * (width - len(j["prompt"])) + j["prompt"] for j in group], device=dev)
        mask = torch.tensor([[0] * (width - len(j["prompt"])) + [1] * len(j["prompt"]) for j in group], device=dev)
        torch.manual_seed(seed)
        with torch.no_grad():
            gen = tts.lm.generate(input_ids=ids, attention_mask=mask, max_new_tokens=max(j["cap"] for j in group),
                                  eos_token_id=list(stops), pad_token_id=pad,
                                  do_sample=True, temperature=0.6, top_p=0.9, top_k=50)
        out = []
        for r, j in enumerate(group):
            new = gen[r].tolist()[width:]
            end = next((k for k, t in enumerate(new) if t in stops), None)
            useful = new[:end][: j["cap"]]  # a line's own cap, even if the group ran longer
            try:
                with torch.no_grad():
                    z = tts.snac.quantizer.from_codes(ids_to_codes(useful, tts._base, dev))
                    wav = tts.vocos(z.float())[0, 0].clamp(-1, 1).float().cpu().numpy()
            except ValueError:  # too few codes to decode
                wav = np.zeros(1, "float32")
            out.append((wav, end is None or end > j["cap"]))
        return out

    while queue:
        pending = sorted(queue.values(), key=lambda j: j["cap"])
        k = 0
        while k < len(pending):
            group = pending[k:k + batch]
            first = group[0]
            seed = _seed(getattr(first["s"], "seed_key", first["s"].scid)) + 1000 * first["tries"]
            t0 = time.time()
            try:
                rows = run(group, seed)
            except torch.cuda.OutOfMemoryError:
                if batch == 1:
                    raise
                batch = max(1, batch // 2)
                torch.cuda.empty_cache()
                print(f"  {v.id}: out of GPU memory, now {batch} at a time")
                continue
            except RuntimeError as e:  # NaN from padded rows with sdpa (seen on Apple GPUs)
                if "probability tensor" not in str(e) or tts.lm.config._attn_implementation == "eager":
                    raise
                tts.lm.set_attn_implementation("eager")
                print(f"  {v.id}: sdpa gave NaN with padding, switching to eager attention")
                continue
            dt = time.time() - t0
            k += len(group)
            for j, (wav, capped) in zip(group, rows):
                s = j["s"]
                j["tries"] += 1
                if _failed(wav, sr, s.clean_iast):
                    print(f"  {v.id} {s.scid}: failed generation, attempt {j['tries']}")
                    bad = None
                else:
                    short = []
                    bad = (problem_words(wav, sr, s.clean_iast, short) + _too_slow(wav, sr, s.clean_iast)
                           + _slow_for_voice(len(wav) / sr, j["text"], usual) + _extra_phrases(wav, sr, s.clean_iast))
                    if capped and not any(b.startswith("too slow") for b in bad):
                        bad.append("ran to the length cap")
                    if j["best"] is None or _rank(bad, len(wav) / sr) < _rank(j["best"][1]["suspect"],
                                                                             j["best"][1]["seconds"]):
                        j["best"] = wav, {"sr": sr, "seconds": len(wav) / sr, "synth_s": round(dt / len(group), 2),
                                          "attempts": j["tries"], "suspect": bad, "pauses": short,
                                          "batch": len(group), "seed": seed}
                    if bad:
                        print(f"  {v.id} {s.scid}: {bad}, attempt {j['tries']}")
                if bad == [] or j["tries"] >= TRIES:
                    del queue[s.scid]
                    if j["best"] is None:
                        lost.append(s.scid)
                        continue
                    wav, info = j["best"]
                    _write_wav(cache.wav(s), wav, sr)
                    cache.put(s, text=j["text"], subs={}, **info)
    if lost:
        raise RuntimeError(f"{v.id}: no usable audio in {TRIES} tries for {', '.join(lost)}")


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


def render_maya(voices, segs):
    """Maya 2 Native on Apple silicon, through the MLX port maya2-mlx (Hindi, Gujarati and others)."""
    from maya2_mlx import Maya2TTS

    tts = None
    for v in voices:
        cache = Cache(v)
        for s in segs:
            text = _script_text(s, v)
            if cache.fresh(s, text):
                continue
            if tts is None:
                tts = Maya2TTS.from_pretrained(v.model)

            def speak(seed):  # numbers are already words in our text, so its own rewriting stays off
                return tts.generate(text, lang=v.extra["lang"], voice=v.extra["speaker"], normalize=False, seed=seed)

            def cut(wav, sr, iast):  # its guard against loops ends a line early; so does the length cap
                return [f"stopped early ({r})" for r in tts.last_info["stops"] if not str(r).startswith("aeos")]

            wav, info = _generate(speak, 24000, s, v.id, extra=cut)
            _write_wav(cache.wav(s), wav, info["sr"])
            cache.put(s, text=text, subs={}, rtf=tts.last_info["rtf"], **info)
        print(f"  {v.id}: ok")


BACKENDS = {
    "syspin": render_syspin,
    "mms": render_mms,
    "parler": render_parler,
    "aditi": render_aditi,
    "indicspeak": render_indicspeak,
    "maya": render_maya,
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
