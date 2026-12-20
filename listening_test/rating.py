"""Blinding, rating queue, and MOS analysis for the listening test.

Blinding:
- Each clip gets an opaque id (a hash of voice id + segment id + a secret salt).
  The ratings CSV stores only that id; the key that maps it back to a voice
  lives in results/blind_key.json and is read only by `unblind()`.
- Every clip is resampled to 22.05 kHz mono and loudness-matched, and the
  audio is embedded in the notebook as bytes, so file names, sample rates and
  volume do not give the voice away. The Pali text is shown in IAST only.

Order: balanced blocks. In block b every voice appears once, each with a
different segment, in shuffled order. After k blocks every voice has k ratings,
so an unfinished session is still balanced. Voices added later (e.g. Parler)
simply join the remaining blocks; already rated clips are skipped.

Reliability: a few clips are repeated near the end (test-retest), and the
analysis reports how often the two ratings agree.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import random
import secrets
import time
from dataclasses import dataclass

import numpy as np

from . import AUDIO_DIR, RESULTS_DIR

TARGET_SR = 22050
TARGET_RMS_DBFS = -23.0
N_REPEATS = 12  # test-retest clips

KEY_PATH = RESULTS_DIR / "blind_key.json"
RATINGS_PATH = RESULTS_DIR / "ratings.csv"
FIELDS = ["clip", "rating", "rater", "timestamp", "repeat", "seconds_to_rate"]


@dataclass
class Clip:
    uid: str
    voice_id: str
    scid: str
    path: str


def _salt() -> str:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    if KEY_PATH.exists():
        return json.loads(KEY_PATH.read_text())["salt"]
    salt = secrets.token_hex(8)
    KEY_PATH.write_text(json.dumps({"salt": salt, "clips": {}}, indent=1))
    return salt


def collect_clips(voice_ids: list[str] | None = None) -> list[Clip]:
    """Find all rendered clips in cache/audio and (re)write the blind key."""
    salt = _salt()
    key = json.loads(KEY_PATH.read_text())
    clips = []
    for man in sorted(AUDIO_DIR.glob("*/manifest.json")):
        m = json.loads(man.read_text())
        vid = m["voice"]["id"]
        if voice_ids and vid not in voice_ids:
            continue
        for scid, c in m["clips"].items():
            p = man.parent / c["file"]
            if not p.exists():
                continue
            uid = hashlib.sha1(f"{salt}|{vid}|{scid}".encode()).hexdigest()[:10]
            clips.append(Clip(uid, vid, scid, str(p)))
            key["clips"][uid] = {"voice": vid, "scid": scid}
    KEY_PATH.write_text(json.dumps(key, indent=1))
    return clips


def build_queue(clips: list[Clip], seed: int) -> list[tuple[Clip, bool]]:
    """Balanced-block order plus a few repeats. Returns (clip, is_repeat)."""
    rng = random.Random(seed)
    by_voice: dict[str, list[Clip]] = {}
    for c in clips:
        by_voice.setdefault(c.voice_id, []).append(c)
    for v in by_voice.values():
        v.sort(key=lambda c: c.scid)
        rng.shuffle(v)
    n_blocks = max(len(v) for v in by_voice.values())
    order: list[tuple[Clip, bool]] = []
    for b in range(n_blocks):
        block = [v[b] for v in by_voice.values() if b < len(v)]
        rng.shuffle(block)
        order.extend((c, False) for c in block)
    repeats = rng.sample(clips, min(N_REPEATS, len(clips)))
    # spread the repeats over the last third of the session
    start = len(order) * 2 // 3
    for c in repeats:
        order.insert(rng.randint(start, len(order)), (c, True))
    return order


def load_ratings() -> list[dict]:
    if not RATINGS_PATH.exists():
        return []
    with open(RATINGS_PATH, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def save_rating(uid: str, rating: int, rater: str, repeat: bool, seconds: float = 0.0):
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    new = not RATINGS_PATH.exists()
    with open(RATINGS_PATH, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        if new:
            w.writeheader()
        w.writerow(
            {
                "clip": uid,
                "rating": rating,
                "rater": rater,
                "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
                "repeat": int(repeat),
                "seconds_to_rate": round(seconds, 1),
            }
        )


def pending(queue, ratings, rater: str):
    """Queue items this rater has not rated yet (repeats count separately)."""
    done = {(r["clip"], r["repeat"]) for r in ratings if r["rater"] == rater}
    return [(c, rep) for c, rep in queue if (c.uid, str(int(rep))) not in done]


def normalized_wav_bytes(path: str) -> bytes:
    """Mono, 22.05 kHz, RMS-matched, 16-bit WAV bytes for blind playback."""
    import soundfile as sf
    from scipy.signal import resample_poly

    x, sr = sf.read(path, always_2d=True)
    x = x.mean(axis=1)
    if sr != TARGET_SR:
        g = np.gcd(int(sr), TARGET_SR)
        x = resample_poly(x, TARGET_SR // g, int(sr) // g)
    # trim silence at both ends (threshold -50 dBFS) so lead-in doesn't identify a model
    env = np.abs(x)
    idx = np.where(env > 10 ** (-50 / 20))[0]
    if len(idx):
        pad = int(0.15 * TARGET_SR)
        x = x[max(0, idx[0] - pad) : idx[-1] + pad]
    rms = np.sqrt(np.mean(x**2)) or 1e-9
    x = x * (10 ** (TARGET_RMS_DBFS / 20) / rms)
    x = np.clip(x, -0.99, 0.99)
    buf = io.BytesIO()
    sf.write(buf, x, TARGET_SR, format="WAV", subtype="PCM_16")
    return buf.getvalue()


# ---------- analysis (after rating) ----------


def unblind(rater: str | None = None):
    """Ratings joined with voice metadata, as a pandas DataFrame."""
    import pandas as pd

    from .voices import all_voices

    key = json.loads(KEY_PATH.read_text())["clips"]
    meta = {v.id: v for v in all_voices()}
    rows = []
    for r in load_ratings():
        if rater and r["rater"] != rater:
            continue
        k = key.get(r["clip"])
        if not k:
            continue
        v = meta.get(k["voice"])
        rows.append(
            {
                "voice": k["voice"],
                "scid": k["scid"],
                "rating": int(r["rating"]),
                "repeat": bool(int(r["repeat"])),
                "rater": r["rater"],
                "backend": v.backend if v else "?",
                "language": v.language if v else "?",
                "gender": v.gender if v else "?",
                "script": v.script if v else "?",
                "train_hours": v.train_hours if v else "?",
            }
        )
    return pd.DataFrame(rows)


def mos_table(df, by: str | list[str]):
    """Mean opinion score with a t-based 95% CI per group (first ratings only)."""
    import pandas as pd
    from scipy import stats

    d = df[~df["repeat"]]
    out = []
    for g, x in d.groupby(by):
        r = x["rating"].to_numpy(float)
        n = len(r)
        m = r.mean()
        if n > 1:
            se = r.std(ddof=1) / np.sqrt(n)
            h = stats.t.ppf(0.975, n - 1) * se
        else:
            h = np.nan
        out.append({**dict(zip([by] if isinstance(by, str) else by, g if isinstance(g, tuple) else (g,))),
                    "n": n, "MOS": round(m, 2), "ci95_low": round(m - h, 2), "ci95_high": round(m + h, 2)})
    return pd.DataFrame(out).sort_values("MOS", ascending=False).reset_index(drop=True)


def paired_language_effect(df, backend: str = "syspin"):
    """Within one model family, compare languages on the same segments.

    For each language, the per-segment mean (over M and F voices) minus the
    per-segment mean of Hindi; mean difference with a paired-t 95% CI. This
    separates the language effect from the model effect (survey §6, H1/H2).
    """
    import pandas as pd
    from scipy import stats

    d = df[(~df["repeat"]) & (df["backend"] == backend)]
    piv = d.groupby(["scid", "language"])["rating"].mean().unstack()
    if "Hindi" not in piv:
        return pd.DataFrame()
    out = []
    for lang in piv.columns:
        if lang == "Hindi":
            continue
        diff = (piv[lang] - piv["Hindi"]).dropna().to_numpy()
        n = len(diff)
        if n < 2:
            continue
        m = diff.mean()
        h = stats.t.ppf(0.975, n - 1) * diff.std(ddof=1) / np.sqrt(n)
        p = stats.ttest_1samp(diff, 0).pvalue
        out.append({"language": lang, "vs": "Hindi", "n_segments": n, "mean_diff": round(m, 2),
                    "ci95_low": round(m - h, 2), "ci95_high": round(m + h, 2), "p": round(p, 3)})
    return pd.DataFrame(out).sort_values("mean_diff", ascending=False).reset_index(drop=True)


def test_retest(df):
    """Agreement between first and repeated ratings of the same clip."""
    import pandas as pd

    rep = df[df["repeat"]]
    first = df[~df["repeat"]].drop_duplicates(["voice", "scid"]).set_index(["voice", "scid"])["rating"]
    pairs = [(first.get((r.voice, r.scid)), r.rating) for r in rep.itertuples()]
    pairs = [(a, b) for a, b in pairs if a is not None]
    if not pairs:
        return {"n": 0}
    a, b = np.array(pairs).T
    return {
        "n": len(pairs),
        "exact_agreement": round(float(np.mean(a == b)), 2),
        "within_1": round(float(np.mean(np.abs(a - b) <= 1)), 2),
        "mean_abs_diff": round(float(np.mean(np.abs(a - b))), 2),
    }
