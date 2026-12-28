"""Speed test: Indic-Speak one line at a time (as the pipeline does) against several lines at once.

    python -m sutta_audio.bench generate mn44 --lines 12 --batch 1 4 8 16   # env: palitts-indicspeak
    python -m sutta_audio.bench stages mn44                                  # env: palitts

"generate" takes the first --lines Indic-Speak chunks of the sutta and makes them once per batch
size. Batch 1 is exactly the pipeline's call (same text, seed and settings), so its clips match the
pipeline's takes. Larger batches give other takes of the same voices. Each batch size records the
model time, the decode time, tokens per second, peak GPU memory and GPU use (from nvidia-smi).

"stages" times the other steps on the batch 1 clips: the word check's model on the CPU (as now) and
on the GPU, and the OpenVoice mix for lines whose cast has "convert_to".

Nothing here touches the pipeline's clips. Output: cache/bench/<sutta>/b<n>/*.wav, results.json.
"""

from __future__ import annotations

import argparse
import json
import statistics
import subprocess
import threading
import time

from listening_test import CACHE_DIR

OUT = CACHE_DIR / "bench"


class GpuUse:
    """Samples nvidia-smi's GPU use (%) every 0.2 s while running."""

    def __init__(self):
        self.samples, self._stop = [], threading.Event()

    def __enter__(self):
        def run():
            while not self._stop.is_set():
                try:
                    r = subprocess.run(["nvidia-smi", "--query-gpu=utilization.gpu", "--format=csv,noheader,nounits"],
                                       capture_output=True, text=True, timeout=5)
                    self.samples.append(float(r.stdout.split()[0]))
                except Exception:
                    return
                self._stop.wait(0.2)

        self._t = threading.Thread(target=run, daemon=True)
        self._t.start()
        return self

    def __exit__(self, *_):
        self._stop.set()
        self._t.join()

    @property
    def mean(self):
        return round(statistics.mean(self.samples), 1) if self.samples else None


def _jobs(sutta: str, n: int):
    """The first n Indic-Speak chunks: (item, voice, text, seed, cap) exactly as the pipeline makes them."""
    from listening_test.render import _script_text, _seed

    from .render import known_voices, plan

    by_id = known_voices()
    jobs = []
    for seg, vc in plan(sutta, warn=lambda *_: None, voices=by_id):
        v = by_id[vc.voice]
        if v.backend != "indicspeak":
            continue
        for i in seg.items():
            jobs.append(dict(item=i, voice=v, text=_script_text(i, v),
                             seed=_seed(getattr(i, "seed_key", i.scid)),
                             cap=int(82 * (len(i.clean_iast) / 5 + 3)), convert_to=vc.convert_to))
    return jobs[:n]


def generate(sutta: str, lines: int, batches: list[int], max_tokens: int | None = None):
    import sys

    import numpy as np
    import soundfile as sf
    import torch
    from huggingface_hub import snapshot_download

    from listening_test.render import _device

    repo = snapshot_download("bodhan-ai/indic-speak", ignore_patterns=["*.pyc", "*.png"])
    sys.path.insert(0, repo)
    from inference import TTS, build_prompt, ids_to_codes

    load = torch.load
    torch.load = lambda *a, **k: load(*a, **{**k, "weights_only": True})
    try:
        tts = TTS(repo, device=_device())
    finally:
        torch.load = load
    dev, tok = tts.device, tts.tok
    cuda = dev == "cuda"
    pad = tok.eos_token_id
    jobs = _jobs(sutta, lines)
    for j in jobs:
        j["prompt"] = build_prompt(tok, j["text"], j["voice"].extra["speaker"], "")
        if max_tokens:
            j["cap"] = min(j["cap"], max_tokens)
    out_dir = OUT / sutta
    rpath = out_dir / "results.json"
    results = {}  # a new test starts fresh
    results["gpu"] = torch.cuda.get_device_name() if cuda else dev
    results["bf16_native"] = bool(cuda and torch.cuda.get_device_capability()[0] >= 8)
    results["lines"] = [j["item"].scid for j in jobs]

    def sync():
        if cuda:
            torch.cuda.synchronize()

    def run_batch(group):
        """One generate call for these jobs (left-padded). Returns (lm_s, dec_s, steps, [(wav, tokens, capped)])."""
        width = max(len(j["prompt"]) for j in group)
        ids = torch.tensor([[pad] * (width - len(j["prompt"])) + j["prompt"] for j in group], device=dev)
        mask = torch.tensor([[0] * (width - len(j["prompt"])) + [1] * len(j["prompt"]) for j in group], device=dev)
        cap = max(j["cap"] for j in group)
        torch.manual_seed(group[0]["seed"])  # batch 1: the pipeline's seed for that line
        sync()
        t0 = time.time()
        with torch.no_grad():
            gen = tts.lm.generate(input_ids=ids, attention_mask=mask, max_new_tokens=cap,
                                  eos_token_id=[tts._eos, tok.eos_token_id], pad_token_id=pad,
                                  do_sample=True, temperature=0.6, top_p=0.9, top_k=50)
        sync()
        lm_s = time.time() - t0
        rows, t0 = [], time.time()
        for r, j in enumerate(group):
            new = gen[r].tolist()[width:]
            stop = [k for k, t in enumerate(new) if t in (tts._eos, tok.eos_token_id)]
            useful = new[: stop[0]] if stop else new
            try:
                with torch.no_grad():
                    z = tts.snac.quantizer.from_codes(ids_to_codes(useful, tts._base, dev))
                    wav = tts.vocos(z.float())[0, 0].clamp(-1, 1).float().cpu().numpy()
            except ValueError:
                wav = np.zeros(1, "float32")
            rows.append((wav, len(useful), not stop))
        sync()
        return lm_s, time.time() - t0, gen.shape[1] - width, rows

    run_batch(jobs[:1])  # warm-up, not counted
    attn = ["sdpa"]
    for b in batches:
        # lines of similar length together, so short lines wait less for long ones
        order = sorted(jobs, key=lambda j: j["cap"]) if b > 1 else jobs
        groups = [order[k:k + b] for k in range(0, len(order), b)]
        d = out_dir / f"b{b}"
        d.mkdir(parents=True, exist_ok=True)
        lm = dec = tokens = steps = audio = capped = 0
        if cuda:
            torch.cuda.empty_cache()
            torch.cuda.reset_peak_memory_stats()
        try:
            with GpuUse() as use:
                for g in groups:
                    try:
                        lm_s, dec_s, n_steps, rows = run_batch(g)
                    except RuntimeError as e:  # NaN from padded rows (seen with sdpa on Apple GPUs)
                        if "probability tensor" not in str(e) or attn[0] == "eager":
                            raise
                        attn[0] = "eager"
                        tts.lm.set_attn_implementation("eager")
                        results["attention"] = "eager (sdpa gave NaN with padding)"
                        print("sdpa gave NaN with padding: switching to eager attention", flush=True)
                        lm_s, dec_s, n_steps, rows = run_batch(g)
                    lm, dec, steps = lm + lm_s, dec + dec_s, steps + n_steps
                    for j, (wav, n_tok, cut) in zip(g, rows):
                        sf.write(d / f"{j['item'].scid.replace(':', '_')}.wav", wav, tts.sample_rate, subtype="PCM_16")
                        tokens, audio, capped = tokens + n_tok, audio + len(wav) / tts.sample_rate, capped + cut
        except torch.cuda.OutOfMemoryError:
            results[f"b{b}"] = {"error": "out of GPU memory"}
            print(f"batch {b}: out of GPU memory")
            torch.cuda.empty_cache()
            continue
        r = {"lm_s": round(lm, 1), "decode_s": round(dec, 1), "audio_s": round(audio, 1),
             "tokens": tokens, "steps": steps, "tokens_per_s": round(tokens / lm, 1),
             "steps_per_s": round(steps / lm, 1), "s_per_audio_s": round((lm + dec) / audio, 2),
             "hit_cap": capped, "gpu_use_pct": use.mean, "attention": attn[0],
             "peak_gpu_gb": round(torch.cuda.max_memory_allocated() / 2**30, 1) if cuda else None}
        results[f"b{b}"] = r
        print(f"batch {b}: {r}", flush=True)
        rpath.write_text(json.dumps(results, indent=1))


def stages(sutta: str):
    """Word check (model part) on CPU and GPU, and OpenVoice, timed on the batch 1 clips."""
    import numpy as np
    import soundfile as sf
    import torch
    import torchaudio

    from listening_test.check_words import _aligner, problem_words

    from .convert import MODEL, _torchaudio_load, reference

    out_dir = OUT / sutta
    rpath = out_dir / "results.json"
    results = json.loads(rpath.read_text())
    jobs = {j["item"].scid: j for j in _jobs(sutta, len(results["lines"]))}
    clips = [(scid, out_dir / "b1" / f"{scid.replace(':', '_')}.wav") for scid in results["lines"]]
    audio = sum(sf.info(p).duration for _, p in clips)
    model, _, _ = _aligner()
    t = {"audio_s": round(audio, 1)}

    def emissions(device):
        m = model.to(device)
        start = time.time()
        for _, p in clips:
            x, sr = sf.read(p, dtype="float32")
            x = torchaudio.functional.resample(torch.tensor(x)[None], sr, 16000).to(device)
            with torch.inference_mode():
                m(x)
        if device == "cuda":
            torch.cuda.synchronize()
        return time.time() - start

    t["word_check_full_cpu_s"] = round(sum(
        _timed(problem_words, *sf.read(p, dtype="float32"), jobs[scid]["item"].clean_iast) for scid, p in clips), 1)
    t["word_check_model_cpu_s"] = round(emissions("cpu"), 1)
    if torch.cuda.is_available():
        emissions("cuda")  # warm-up
        t["word_check_model_gpu_s"] = round(emissions("cuda"), 1)
        model.to("cpu")
    from TTS.api import TTS

    torchaudio.load = _torchaudio_load
    vc = TTS(MODEL).to("cuda" if torch.cuda.is_available() else "cpu")
    todo = [(scid, p) for scid, p in clips if jobs[scid]["convert_to"]]
    if todo:
        tmp = out_dir / "mix_try.wav"
        refs = {jobs[s]["convert_to"]: reference(jobs[s]["convert_to"]) for s, _ in todo}
        start, mixed = time.time(), 0.0
        for scid, p in todo:
            vc.voice_conversion_to_file(source_wav=str(p), target_wav=refs[jobs[scid]["convert_to"]], file_path=str(tmp))
            mixed += sf.info(p).duration
        t["openvoice_s"] = round(time.time() - start, 1)
        t["openvoice_audio_s"] = round(mixed, 1)
        tmp.unlink()
    results["stages"] = t
    print("stages:", t)
    rpath.write_text(json.dumps(results, indent=1))


def _timed(f, *a):
    start = time.time()
    f(*a)
    return time.time() - start


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", choices=["generate", "stages"])
    ap.add_argument("sutta")
    ap.add_argument("--lines", type=int, default=12)
    ap.add_argument("--batch", type=int, nargs="+", default=[1, 4, 8, 16])
    ap.add_argument("--max-tokens", type=int, help="cap each line (quick checks only)")
    a = ap.parse_args()
    if a.step == "generate":
        generate(a.sutta, a.lines, a.batch, a.max_tokens)
    else:
        stages(a.sutta)
