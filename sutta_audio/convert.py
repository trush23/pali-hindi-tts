"""Put one voice's sound on another voice's pronunciation ("convert_to" in a cast entry).

    python -m sutta_audio.convert mn44        # env: palitts (python -m sutta_audio runs it too)

OpenVoice v2 (through coqui-tts) converts each rendered chunk. The target needs clips in
cache/audio/<voice>/ from the first listening test, which serve as the reference. Conversion can lose a word the source had, so
each chunk goes through the word check again and is converted again, up to six tries, with a new
seed. Conversion keeps the source's timing, so a problem the source clip already has (a pause
inside a word) comes back on every try: such problems do not count, and the tries stop once the
same words have failed three times. Results are cached in cache/sutta/raw/<voice>__<target>__openvoice/ and redone only when the
source clip changes.
"""

from __future__ import annotations

import argparse
import hashlib
import json

from listening_test import AUDIO_DIR, REPO_ROOT

from .render import RAW_DIR, plan

REFERENCES = REPO_ROOT / "sutta_audio" / "references"
MODEL = "voice_conversion_models/multilingual/multi-dataset/openvoice_v2"
TRIES = 6
SAME = 3  # stop once the same words fail this many times: the source likely causes it


def reference(target: str) -> str:
    """The target's round 1 clips (MN 4), leveled and joined into one file. Kept in the repo as
    references/<voice>.flac, so machines without those clips (Colab) use the same reference."""
    import numpy as np
    import soundfile as sf

    kept = REFERENCES / f"{target}.flac"
    if kept.exists():
        return str(kept)
    parts, sr = [], None
    for p in sorted((AUDIO_DIR / target).glob("*.wav")):
        x, sr = sf.read(p, dtype="float32")
        loud = np.flatnonzero(np.abs(x) > 0.003)
        x = x[loud[0]: loud[-1]]
        parts += [x * 0.07 / np.sqrt(np.mean(x**2)), np.zeros(sr // 5, dtype="float32")]
    if not parts:
        raise FileNotFoundError(f"no reference clips for {target} in {AUDIO_DIR / target}")
    REFERENCES.mkdir(exist_ok=True)
    sf.write(kept, np.clip(np.concatenate(parts), -0.99, 0.99), sr, subtype="PCM_16")
    return str(kept)


def _torchaudio_load(path, *_, **__):
    """torchaudio.load without torchcodec, which needs a system FFmpeg."""
    import soundfile as sf
    import torch

    x, sr = sf.read(str(path), dtype="float32", always_2d=True)
    return torch.from_numpy(x.T.copy()), sr


def _word(problem: str) -> str:
    """'saññā (pause 0.20s)' -> 'saññā'"""
    return problem.split(" (")[0]


def convert_items(items, source: str, target: str):
    """Convert the source voice's rendered clips of these items to the target's sound."""
    import soundfile as sf

    model = None
    src = json.loads((RAW_DIR / source / "manifest.json").read_text())["clips"]
    out = RAW_DIR / f"{source}__{target}__openvoice"
    out.mkdir(parents=True, exist_ok=True)
    mpath = out / "manifest.json"
    data = json.loads(mpath.read_text()) if mpath.exists() else {"source": source, "target": target, "clips": {}}
    ref = None
    for i in items:
        clip = RAW_DIR / source / src[i.scid]["file"]
        key = hashlib.sha1(clip.read_bytes()).hexdigest()[:16]
        old = data["clips"].get(i.scid)
        if old and old["from"] == key and (out / old["file"]).exists():
            continue
        if model is None:
            import torch
            import torchaudio
            from TTS.api import TTS

            from listening_test.check_words import problem_words

            torchaudio.load = _torchaudio_load
            model = TTS(MODEL).to("cuda" if torch.cuda.is_available() else "cpu")
        ref = ref or reference(target)
        x0, sr0 = sf.read(clip, dtype="float32")
        inherited = {_word(b) for b in problem_words(x0, sr0, i.clean_iast)}
        best, seen = None, []
        for k in range(TRIES):
            torch.manual_seed(k)
            tmp = out / "try.wav"
            model.voice_conversion_to_file(source_wav=str(clip), target_wav=ref, file_path=str(tmp))
            x, sr = sf.read(tmp, dtype="float32")
            short = []
            bad = problem_words(x, sr, i.clean_iast, short)
            new = [b for b in bad if _word(b) not in inherited]
            if best is None or len(new) < len(best[3]):
                best = x, bad, k + 1, new, short
            if not new:  # only what the source already had: another try cannot fix it
                break
            print(f"  {out.name} {i.scid}: {bad}, attempt {k + 1}")
            seen.append(sorted(_word(b) for b in new))
            if seen.count(seen[-1]) >= SAME:
                print(f"  {out.name} {i.scid}: the same problem {SAME} times, keeping the best try")
                break
        tmp.unlink()
        x, bad, k, _, short = best
        sf.write(out / clip.name, x, sr, subtype="PCM_16")
        data["clips"][i.scid] = {"file": clip.name, "from": key, "sr": sr, "seconds": len(x) / sr,
                                 "attempts": k, "suspect": bad, "pauses": short}
        mpath.write_text(json.dumps(data, ensure_ascii=False, indent=1))
    print(f"  {out.name}: ok")


def convert(sutta: str, only: set[str] | None = None):
    jobs: dict[tuple[str, str], list] = {}
    for seg, vc in plan(sutta, warn=lambda *_: None):
        if vc.convert_to and (only is None or seg.scid in only):
            jobs.setdefault((vc.voice, vc.convert_to), []).extend(seg.items())
    for (source, target), items in jobs.items():
        convert_items(items, source, target)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("sutta")
    ap.add_argument("--only", nargs="*", help="only these segment ids")
    a = ap.parse_args()
    convert(a.sutta, set(a.only) if a.only else None)
