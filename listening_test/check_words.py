"""Find words a TTS clip probably skipped, by forced alignment.

Meta's MMS aligner (torchaudio MMS_FA, weights CC-BY-NC-4.0) scores how well each
romanized Pali word matches the audio it is aligned to. A word that was never
spoken scores near 0; spoken words score about 0.8. It is a screen, not proof:
it can miss a skip, and can flag a word that is only badly pronounced.
"""

from __future__ import annotations

import functools
import re
import unicodedata

THRESHOLD = 0.25


def romanize(word: str) -> str:
    w = unicodedata.normalize("NFD", word.lower())
    return re.sub("[^a-z]", "", "".join(c for c in w if not unicodedata.combining(c)))


@functools.lru_cache(maxsize=1)
def _aligner():
    import torchaudio

    b = torchaudio.pipelines.MMS_FA
    return b.get_model().eval(), b.get_tokenizer(), b.get_aligner()


def word_scores(wav, sr: int, iast: str) -> list[tuple[str, float]]:
    import numpy as np
    import torch
    import torchaudio

    model, tok, align = _aligner()
    words = [w for w in re.split(r"[\s,.;:?!]+", iast) if romanize(w)]
    x = torch.tensor(np.asarray(wav, dtype="float32"))[None]
    x = torchaudio.functional.resample(x, sr, 16000)
    with torch.inference_mode():
        emission, _ = model(x)
    spans = align(emission[0], tok([romanize(w) for w in words]))
    return [(w, sum(t.score * (t.end - t.start) for t in s) / sum(t.end - t.start for t in s))
            for w, s in zip(words, spans)]


def suspect_words(wav, sr: int, iast: str) -> list[str]:
    try:
        return [w for w, score in word_scores(wav, sr, iast) if score < THRESHOLD]
    except (RuntimeError, ValueError):  # clip too short to hold the text
        return [w for w in re.split(r"[\s,.;:?!]+", iast) if romanize(w)]
