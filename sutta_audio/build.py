"""Join a sutta's rendered chunks into one clip per segment, then into one audiobook file.

    python -m sutta_audio.build mn4        # env: palitts

Per segment: the chunks are trimmed and joined, slowed and pitch-shifted as the cast says,
and leveled. The result is cached in cache/sutta/clips/<sutta>/ under a hash of its inputs,
so a segment is processed again only when its audio or its settings change.

Output, in output/:
  <sutta>_<lang>.m4b     AAC, 48 kbps mono, with chapter markers (plays in any player; rename
                         to .m4a if a player ignores .m4b)
  <sutta>_<lang>.json    start and end time of every segment, its speaker, voice and text,
                         and any word the check still doubts
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import tempfile

from listening_test import REPO_ROOT

from .lang import LANGS, PALI, current
from .render import RAW_DIR, plan

CLIPS_DIR = RAW_DIR.parent / "clips"
OUT_DIR = REPO_ROOT / "output"
SR = 24000
BITRATE = 48000
LEVEL_DB = -23  # RMS, as in the cast sample

# silence in seconds
GAP_CHUNK_COMMA = 0.15
GAP_CHUNK_SENTENCE = 0.35
GAP_SAME_SPEAKER = 0.4
GAP_NEW_PARAGRAPH = 0.7
GAP_NEW_SPEAKER = 0.8
GAP_NEW_CHAPTER = 1.6
LEAD_IN = 0.5

VERSION = 1  # bump to remake every clip after a change to the processing below


def _trim(x, sr):
    import numpy as np

    loud = np.where(np.abs(x) > 10 ** (-45 / 20))[0]
    if not len(loud):
        return x[:0]
    return x[max(0, loud[0] - sr // 50): loud[-1] + sr // 20]


def _manifest(vid: str) -> dict:
    p = RAW_DIR / vid / "manifest.json"
    return json.loads(p.read_text())["clips"] if p.exists() else {}


def segment_clip(seg, vc, clips: dict):
    """The finished clip for one segment, from cache if nothing changed. Returns (audio, doubts)."""
    import numpy as np
    import soundfile as sf
    from scipy.signal import resample_poly

    from listening_test.voice_shaping import shape

    vid = vc.clips
    items = seg.items()
    missing = [i.scid for i in items if i.scid not in clips]
    if missing:
        raise FileNotFoundError(f"{vid}: not rendered yet: {', '.join(missing)}")
    entries = [clips[i.scid] for i in items]
    # newer settings count only when used, so clips made before they existed stay valid
    settings = {k: v for k, v in vc.__dict__.items() if v or k not in ("convert_to", "treble", "even")}
    key = hashlib.sha1(json.dumps([VERSION, settings, entries], sort_keys=True,
                                  ensure_ascii=False).encode()).hexdigest()[:16]
    from listening_test.check_words import short_pause

    # pauses under the word's limit were only noted (older clips list them under "suspect")
    doubts = [w for e in entries for w in e.get("suspect", []) if not short_pause(w)]
    out = CLIPS_DIR / seg.scid.split(":")[0] / f"{seg.scid.replace(':', '_')}.{key}.wav"
    if out.exists():
        return sf.read(out, dtype="float32")[0], doubts

    parts = []
    for i, (item, e) in enumerate(zip(items, entries)):
        x, sr = sf.read(RAW_DIR / vid / e["file"], dtype="float32")
        if x.ndim > 1:
            x = x.mean(axis=1)
        x = _trim(x, sr)
        g = np.gcd(sr, SR)
        parts.append(resample_poly(x, SR // g, sr // g).astype("float32"))
        if i < len(items) - 1:
            gap = GAP_CHUNK_SENTENCE if item.clean_iast[-1] in ".?!;:" else GAP_CHUNK_COMMA
            parts.append(np.zeros(int(SR * gap / vc.speed), dtype="float32"))
    x = np.concatenate(parts)
    x = shape(x, SR, speed=vc.speed, semitones=vc.semitones, formants=vc.formants)
    if vc.treble:
        from pedalboard import HighShelfFilter

        x = HighShelfFilter(cutoff_frequency_hz=3000, gain_db=vc.treble)(x, SR)
    x = _trim(x, SR)
    x = np.clip(x * 10 ** (LEVEL_DB / 20) / np.sqrt(np.mean(x**2) + 1e-12), -0.99, 0.99).astype("float32")
    out.parent.mkdir(parents=True, exist_ok=True)
    for old in out.parent.glob(f"{seg.scid.replace(':', '_')}.*.wav"):
        old.unlink()
    sf.write(out, x, SR, subtype="PCM_16")
    return x, doubts


EVEN_WITHIN = 0.10  # lines within 10% of the speaker's median pace are left alone
EVEN_LIMITS = (0.85, 1.15)  # and no line is changed by more than this (1.25 until MN 34: more sounded rushed)


def _syllables(iast: str) -> int:
    import re

    return len(re.findall(r"[aāiīuūeo]", iast.lower()))


def even_pace(rows, manifests: dict):
    """For speakers with "even_pace": scale each line's speed toward the speaker's median
    pace (syllables per second of the rendered clips)."""
    import statistics
    from dataclasses import replace

    rate = {}
    for seg, vc in rows:
        if vc.even and _syllables(seg.iast) >= 6:
            clips = manifests.setdefault(vc.clips, _manifest(vc.clips))
            secs = sum(clips[i.scid]["seconds"] for i in seg.items() if i.scid in clips)
            if secs:
                rate[seg.scid] = _syllables(seg.iast) / secs
    out = []
    for seg, vc in rows:
        if seg.scid in rate:
            mid = statistics.median(r for (s, v) in rows if s.role == seg.role and (r := rate.get(s.scid)))
            f = mid / rate[seg.scid]
            if abs(f - 1) > EVEN_WITHIN:
                vc = replace(vc, speed=round(vc.speed * min(max(f, EVEN_LIMITS[0]), EVEN_LIMITS[1]), 3))
        out.append((seg, vc))
    return out


def _paragraph(scid: str) -> str:
    return scid.split(":")[1].rsplit(".", 1)[0]


def _ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    import imageio_ffmpeg

    return imageio_ffmpeg.get_ffmpeg_exe()


def _encode(wav_path, m4b_path, chapters, total: float, meta: dict):
    """AAC via Apple's encoder when present (better at low bitrates), else ffmpeg's; then add
    chapters and tags with ffmpeg, without re-encoding."""
    ff = _ffmpeg()
    with tempfile.TemporaryDirectory() as tmp:
        aac = f"{tmp}/audio.m4a"
        if shutil.which("afconvert"):
            subprocess.run(["afconvert", "-f", "m4af", "-d", "aac", "-b", str(BITRATE), "-s", "3",
                            str(wav_path), aac], check=True)
        else:
            subprocess.run([ff, "-v", "error", "-y", "-i", str(wav_path), "-c:a", "aac",
                            "-b:a", str(BITRATE), aac], check=True)

        def esc(s):
            return "".join("\\" + c if c in "=;#\\\n" else c for c in str(s))

        lines = [";FFMETADATA1"] + [f"{k}={esc(v)}" for k, v in meta.items()]
        for k, (start, title) in enumerate(chapters):
            end = chapters[k + 1][0] if k + 1 < len(chapters) else total
            lines += ["[CHAPTER]", "TIMEBASE=1/1000", f"START={int(start * 1000)}",
                      f"END={int(end * 1000)}", f"title={esc(title)}"]
        meta_path = f"{tmp}/meta.txt"
        with open(meta_path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
        subprocess.run([ff, "-v", "error", "-y", "-i", aac, "-i", meta_path, "-map", "0:a",
                        "-map_metadata", "1", "-map_chapters", "1", "-c", "copy", "-f", "ipod",
                        str(m4b_path)], check=True)


def build(sutta: str, keep_wav: bool = False):
    import numpy as np
    import soundfile as sf

    from .text import load_config

    cfg = load_config(sutta)
    chapter_at = dict(cfg.get("chapters", []))
    manifests: dict[str, dict] = {}
    parts, report, chapters, doubts_all = [np.zeros(int(SR * LEAD_IN), dtype="float32")], [], [], []
    t, prev = LEAD_IN, None
    for seg, vc in even_pace(plan(sutta), manifests):
        vid = vc.clips
        clips = manifests.setdefault(vid, _manifest(vid))
        x, doubts = segment_clip(seg, vc, clips)
        from listening_test.check_words import short_pause

        pauses = [w for i in seg.items() for w in clips[i.scid].get("pauses", [])
                  + [w for w in clips[i.scid].get("suspect", []) if short_pause(w)]]
        if prev is not None:
            gap = (GAP_NEW_CHAPTER if seg.scid in chapter_at
                   else GAP_NEW_SPEAKER if seg.role != prev.role
                   else GAP_NEW_PARAGRAPH if _paragraph(seg.scid) != _paragraph(prev.scid)
                   else GAP_SAME_SPEAKER)
            parts.append(np.zeros(int(SR * gap), dtype="float32"))
            t += gap
        if seg.scid in chapter_at or not chapters:
            chapters.append((t if chapters else 0.0, chapter_at.get(seg.scid, cfg.get("title", sutta))))
        parts.append(x)
        dur = len(x) / SR
        report.append({"scid": seg.scid, "start": round(t, 3), "end": round(t + dur, 3), "role": seg.role,
                       "voice": vid, "semitones": vc.semitones, "speed": vc.speed, "formants": vc.formants, "text": seg.raw,
                       "chunks": list(seg.chunks), "doubtful_words": doubts, "short_pauses": pauses})
        if doubts:
            doubts_all.append((seg.scid, vid, doubts))
        t += dur
        prev = seg
    parts.append(np.zeros(int(SR * LEAD_IN), dtype="float32"))
    y = np.concatenate(parts)
    total = len(y) / SR

    OUT_DIR.mkdir(exist_ok=True)
    name = f"{sutta}_{current()}"
    wav = OUT_DIR / f"{name}.wav"
    sf.write(wav, y, SR, subtype="PCM_16")
    cast = sorted({(r["role"], r["voice"]) for r in report})
    source = ("Pali root text: SuttaCentral bilara-data (Mahāsaṅgīti)." if current() == PALI else
              f"{LANGS[current()].name} translation: {LANGS[current()].translator}, SuttaCentral bilara-data (CC0).")
    meta = {"title": cfg.get("title", sutta), "album": cfg.get("album", ""), "artist": "pali-hindi-tts",
            "genre": "Audiobook", "language": current(),
            "comment": source + " Voices: "
                       + "; ".join(f"{r}: {v}" for r, v in cast)}
    m4b = OUT_DIR / f"{name}.m4b"
    _encode(wav, m4b, chapters, total, meta)
    if not keep_wav:
        wav.unlink()
    (OUT_DIR / f"{name}.json").write_text(json.dumps(
        {"sutta": sutta, "seconds": round(total, 2), "chapters": [{"start": round(s, 3), "title": n} for s, n in chapters],
         "segments": report}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{m4b.name}: {total / 60:.1f} min, {len(report)} segments, {len(chapters)} chapters, "
          f"{m4b.stat().st_size / 1e6:.1f} MB")
    for scid, vid, d in doubts_all:
        print(f"  still doubtful after retries: {scid} ({vid}): {d}")
    if n := sum(bool(r["short_pauses"]) for r in report):
        print(f"  {n} segments have a short pause inside a word (not retaken; listed in {name}.json)")
    return m4b


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("sutta")
    ap.add_argument("--keep-wav", action="store_true")
    a = ap.parse_args()
    build(a.sutta, a.keep_wav)
