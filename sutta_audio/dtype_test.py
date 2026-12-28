"""Number-format test: Indic-Speak in bfloat16 (as now) against float16, one line at a time.

    python -m sutta_audio.dtype_test mn6 --lines mn6:0.1 mn6:4.1#1 ...   # env: palitts-indicspeak

A T4 has no native bfloat16, so the model may run much faster in float16. float16 holds a smaller
range of numbers, so a layer can overflow: that shows up as an error while sampling (NaN), silence,
or babble. Each line is made once per format with the pipeline's own text, seed and length cap, so
the bfloat16 take is the pipeline's first take of that line. Each take gets the pipeline's checks
(word check and the too-slow check), but no retakes: the point is to compare like with like.

The model is loaded once in bfloat16 and then converted, so both formats start from the same weights.
Nothing here touches the audiobook clips. Output: cache/dtype_test/<sutta>/<format>/*.wav, results.json.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import warnings

from listening_test import CACHE_DIR

OUT = CACHE_DIR / "dtype_test"


def run(sutta: str, lines: list[str], formats: list[str]):
    import numpy as np
    import soundfile as sf
    import torch
    from huggingface_hub import snapshot_download

    from listening_test.check_words import problem_words
    from listening_test.render import _device, _failed, _too_slow

    from .bench import _jobs

    jobs = {j["item"].scid: j for j in _jobs(sutta, 10**6)}
    missing = [s for s in lines if s not in jobs]
    if missing:
        sys.exit(f"not Indic-Speak lines of {sutta}: {', '.join(missing)}")
    jobs = [jobs[s] for s in lines]

    repo = snapshot_download("bodhan-ai/indic-speak", ignore_patterns=["*.pyc", "*.png"])
    sys.path.insert(0, repo)
    from inference import TTS

    load = torch.load
    torch.load = lambda *a, **k: load(*a, **{**k, "weights_only": True})
    try:
        tts = TTS(repo, device=_device())
    finally:
        torch.load = load
    cuda = tts.device == "cuda"
    sr = tts.sample_rate
    out_dir = OUT / sutta
    out_dir.mkdir(parents=True, exist_ok=True)
    results = {"gpu": torch.cuda.get_device_name() if cuda else tts.device,
               "bf16_native": bool(cuda and torch.cuda.get_device_capability()[0] >= 8),
               "lines": lines, "formats": {}}
    rpath = out_dir / "results.json"

    def sync():
        if cuda:
            torch.cuda.synchronize()

    for fmt in formats:
        tts.lm.to(getattr(torch, fmt))
        d = out_dir / fmt
        d.mkdir(exist_ok=True)
        # warm-up, not counted
        tts(jobs[0]["text"], speaker=jobs[0]["voice"].extra["speaker"], seed=0, max_new_tokens=100)
        if cuda:
            torch.cuda.reset_peak_memory_stats()
        rows, gen_s, audio_s = [], 0.0, 0.0
        for j in jobs:
            s = j["item"]
            row = {"scid": s.scid, "voice": j["voice"].id}
            sync()
            t0 = time.time()
            try:
                with warnings.catch_warnings(record=True) as w:
                    warnings.simplefilter("always")
                    wav = tts(j["text"], speaker=j["voice"].extra["speaker"], seed=j["seed"],
                              max_new_tokens=j["cap"])
                row["hit_cap"] = any("max_new_tokens" in str(x.message) for x in w)
            except RuntimeError as e:  # "probability tensor contains either inf, nan or element < 0"
                sync()
                row.update(error=f"{e.__class__.__name__}: {str(e)[:120]}", s=round(time.time() - t0, 1))
                rows.append(row)
                print(f"  {fmt} {s.scid}: {row['error']}", flush=True)
                continue
            sync()
            dt = time.time() - t0
            wav = np.asarray(wav, dtype="float32")
            nan = bool(np.isnan(wav).any())
            wav = np.nan_to_num(wav)
            sf.write(d / f"{s.scid.replace(':', '_')}.wav", wav, sr, subtype="PCM_16")
            sec = len(wav) / sr
            gen_s, audio_s = gen_s + dt, audio_s + sec
            row.update(s=round(dt, 1), audio_s=round(sec, 1), s_per_audio_s=round(dt / sec, 2),
                       nan=nan, silent=bool(_failed(wav, sr, s.clean_iast)),
                       problems=[] if _failed(wav, sr, s.clean_iast)
                       else problem_words(wav, sr, s.clean_iast) + _too_slow(wav, sr, s.clean_iast))
            rows.append(row)
            print(f"  {fmt} {s.scid}: {row}", flush=True)
        results["formats"][fmt] = {
            "lines": rows, "gen_s": round(gen_s, 1), "audio_s": round(audio_s, 1),
            "s_per_audio_s": round(gen_s / audio_s, 2) if audio_s else None,
            "errors": sum("error" in r for r in rows), "nan": sum(bool(r.get("nan")) for r in rows),
            "silent": sum(bool(r.get("silent")) for r in rows), "hit_cap": sum(bool(r.get("hit_cap")) for r in rows),
            "with_problems": sum(bool(r.get("problems")) for r in rows),
            "peak_gpu_gb": round(torch.cuda.max_memory_allocated() / 2**30, 1) if cuda else None}
        print(fmt, {k: v for k, v in results["formats"][fmt].items() if k != "lines"}, flush=True)
        rpath.write_text(json.dumps(results, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("sutta")
    ap.add_argument("--lines", nargs="+", required=True, help="chunk ids, e.g. mn6:4.1#1")
    ap.add_argument("--formats", nargs="+", default=["bfloat16", "float16"], choices=["bfloat16", "float16", "float32"])
    a = ap.parse_args()
    run(a.sutta, a.lines, a.formats)
