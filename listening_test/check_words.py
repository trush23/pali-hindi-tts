"""Find words a TTS clip probably skipped or broke in two, by forced alignment.

Meta's MMS aligner (torchaudio MMS_FA, weights CC-BY-NC-4.0) scores how well each
romanized Pali word matches the audio it is aligned to. A word that was never
spoken scores near 0; spoken words score about 0.8. It is a screen, not proof:
it can miss a skip, and can flag a word that is only badly pronounced.

A break is a quiet stretch inside a word. Double consonants (tth, kk) have a short
natural closure, so only stretches of PAUSE seconds or more count, and only a pause past
pause_limit (REMAKE_PAUSE, longer for very long compounds) counts as a problem. A gap before the
last letter is ignored: there the aligner often misplaces the pause after the word.
"""

from __future__ import annotations

import functools
import os
import re
import unicodedata

THRESHOLD = 0.25
PAUSE = 0.2  # shortest pause inside a word that is noted
REMAKE_PAUSE = 0.5  # shortest that causes a retake (Trush, 2026-12-28: fewer retakes)
END_FRAMES = 6  # 10 ms each
QUIET_DB = -35  # relative to the loud parts of the clip


def romanize(word: str) -> str:
    w = unicodedata.normalize("NFD", word.lower())
    return re.sub("[^a-z]", "", "".join(c for c in w if not unicodedata.combining(c)))


def _device() -> str:
    """cpu unless PALI_CHECK_DEVICE=cuda and there is an NVIDIA GPU (40 times faster on a T4)."""
    import torch

    return "cuda" if os.environ.get("PALI_CHECK_DEVICE") == "cuda" and torch.cuda.is_available() else "cpu"


@functools.lru_cache(maxsize=1)
def _aligner():
    import torchaudio

    b = torchaudio.pipelines.MMS_FA
    return b.get_model().eval().to(_device()), b.get_tokenizer(), b.get_aligner()


def _align(wav, sr: int, iast: str):
    """Yield (word, score, longest pause inside the word in seconds)."""
    import numpy as np
    import torch
    import torchaudio

    model, tok, align = _aligner()
    words = [w for w in re.split(r"[\s,.;:?!]+", iast) if romanize(w)]
    x = torch.tensor(np.asarray(wav, dtype="float32"))[None]
    x = torchaudio.functional.resample(x, sr, 16000)
    with torch.inference_mode():
        emission, _ = model(x.to(next(model.parameters()).device))
    emission = emission.float().cpu()
    spans = align(emission[0], tok([romanize(w) for w in words]))

    y, hop = x[0].numpy(), 160
    rms = np.array([np.sqrt(np.mean(y[i:i + 2 * hop] ** 2) + 1e-12) for i in range(0, len(y) - 2 * hop, hop)])
    quiet = 20 * np.log10(rms / np.percentile(rms, 95)) < QUIET_DB
    per_frame = len(y) / emission.shape[1] / hop
    for w, sp in zip(words, spans):
        score = sum(t.score * (t.end - t.start) for t in sp) / sum(t.end - t.start for t in sp)
        longest = run = 0
        last = int(sp[-1].start * per_frame)
        for k in range(int(sp[0].start * per_frame), last + 1):
            if k < last and quiet[min(k, len(quiet) - 1)]:
                run += 1
                continue
            # a pause that runs up to (about) the last letter belongs to the word's end
            if last - k > END_FRAMES:
                longest = max(longest, run)
            run = 0
        yield w, score, longest * hop / 16000


def pause_limit(word: str) -> float:
    """Longest pause inside a word that is let through: REMAKE_PAUSE, more for very long compounds
    (12 ms a letter, so a 60-letter compound may pause 0.72 s)."""
    return max(REMAKE_PAUSE, 0.012 * len(romanize(word)))


def short_pause(problem: str) -> bool:
    """True for a 'word (pause 0.31s)' entry under that word's limit (entries made before the limit existed)."""
    m = re.fullmatch(r"(.+) \(pause ([\d.]+)s\)", problem)
    return bool(m) and float(m[2]) < pause_limit(m[1])


def problem_words(wav, sr: int, iast: str, short: list | None = None) -> list[str]:
    """Words that seem to be missing, or to have a long pause in the middle (worth a retake).

    Pauses from PAUSE up to the word's limit are only noted: appended to `short` when given.
    """
    try:
        found = list(_align(wav, sr, iast))
    except (RuntimeError, ValueError):  # clip too short to hold the text
        return [f"{w} (missing)" for w in re.split(r"[\s,.;:?!]+", iast) if romanize(w)]
    bad = []
    for w, score, pause in found:
        if score < THRESHOLD:
            bad.append(f"{w} (missing)")
        elif pause >= pause_limit(w):
            bad.append(f"{w} (pause {pause:.2f}s)")
        elif pause >= PAUSE and short is not None:
            short.append(f"{w} (pause {pause:.2f}s)")
    return bad
