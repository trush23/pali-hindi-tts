"""A short sample of a sutta with its whole cast, to settle the voices before making all of it.

    python -m sutta_audio.sample mn3 --lang hi            # env: palitts; makes the clips, then the page
    python -m sutta_audio.sample mn3 --lang hi --page     # only the page, from the clips made so far

samples/<lang>_<sutta>.json lists passages ("from" and "to" are segment ids) and, for each, versions
that change some voices of the cast. The raw clips are those the whole sutta uses, so none is made twice.
The page is output/sample_<lang>_<sutta>.html, with the audio inside.
"""

from __future__ import annotations

import argparse
import base64
import html
import json
import os
import subprocess
import sys
from pathlib import Path


def _spec(sutta: str) -> dict:
    from .lang import current

    return json.loads((Path(__file__).parent / "samples" / f"{current()}_{sutta}.json").read_text(encoding="utf-8"))


def _rows(sutta: str, part: dict, version: dict, voices: dict):
    """[(segment, Voicing)] of one passage with one version's voices."""
    from listening_test.voice_shaping import PROMPTS

    from .render import cast_of, voicing
    from .text import load_config, load_sutta

    cast = dict(cast_of(load_config(sutta)))
    for role, entry in version["cast"].items():
        entry = dict(entry)
        if entry.get("prompt") in PROMPTS:
            person = "woman" if voices[entry["voice"]].gender == "F" else "man"
            entry["prompt"] = PROMPTS[entry["prompt"]].replace("{person}", person)
        cast[role] = entry
    segs = load_sutta(sutta, warn=lambda *_: None)
    ids = [s.scid.split("~")[0] for s in segs]
    first, last = ids.index(part["from"]), len(ids) - 1 - ids[::-1].index(part["to"])
    return [(s, voicing(cast, s.role, s.scid, voices)) for s in segs[first:last + 1]]


def _every_row(sutta: str, voices: dict):
    return [r for p in _spec(sutta)["parts"] for v in p["versions"] for r in _rows(sutta, p, v, voices)]


def make(sutta: str, backend: str):
    from listening_test import render as base

    from .render import RAW_DIR, known_voices

    base.OUT_DIR = RAW_DIR
    voices = known_voices()
    jobs: dict[str, dict] = {}
    for seg, vc in _every_row(sutta, voices):
        jobs.setdefault(vc.voice, {}).update({i.scid: i for i in seg.items()})
    for vid, items in jobs.items():
        if voices[vid].backend == backend:
            print(f"[{backend}] {vid}: {len(items)} chunks")
            base.BACKENDS[backend]([voices[vid]], list(items.values()))


def mix(sutta: str):
    """Put another voice's sound on the clips of the voices that have "convert_to"."""
    from .convert import convert_items
    from .render import known_voices

    jobs: dict[tuple, dict] = {}
    for seg, vc in _every_row(sutta, known_voices()):
        if vc.convert_to:
            jobs.setdefault((vc.voice, vc.convert_to), {}).update({i.scid: i for i in seg.items()})
    for (voice, target), items in jobs.items():
        convert_items(list(items.values()), voice, target)


def _audio(rows):
    import numpy as np

    from . import build as b

    out, prev, doubts = [], None, []
    for seg, vc in rows:
        x, bad = b.segment_clip(seg, vc, b._manifest(vc.clips))
        doubts += [(seg.scid, vc.clips, bad)] if bad else []
        if prev is not None:
            gap = (b.GAP_NEW_SPEAKER if seg.role != prev.role
                   else b.GAP_NEW_PARAGRAPH if b._paragraph(seg.scid) != b._paragraph(prev.scid) else b.GAP_SAME_SPEAKER)
            out.append(np.zeros(int(b.SR * gap), dtype="float32"))
        out.append(x)
        prev = seg
    return np.concatenate(out), doubts


PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title><style>
:root {{ color-scheme: light dark; }}
body {{ font: 1.05rem/1.6 system-ui, sans-serif; background: light-dark(#faf8f4, #1b1a18); color: light-dark(#262420, #ece8e0); margin: 0; }}
main {{ max-width: 44rem; margin: 0 auto; padding: 1.5rem 1rem 4rem; }}
h1 {{ font-size: 1.5rem; }} h2 {{ font-size: 1.2rem; margin-top: 2rem; }} h3 {{ font-size: 1rem; margin: 1rem 0 .25rem; }}
audio {{ width: 100%; }} summary {{ cursor: pointer; margin-top: 1rem; }}
</style></head><body><main><h1>{title}</h1>
<p>Synthetic speech, not a human recording.</p>{body}</main></body></html>
"""


def page(sutta: str, bitrate: int = 64) -> Path:
    import tempfile

    import soundfile as sf

    from . import build as b
    from .lang import current
    from .render import known_voices

    b.CLIPS_DIR = b.CLIPS_DIR.parent / "sample_clips"  # the finished sutta's clips stay as they are
    spec, voices, body = _spec(sutta), known_voices(), []
    for part in spec["parts"]:
        body.append(f"<h2>{html.escape(part['title'])}</h2>")
        for version in part["versions"]:
            rows = _rows(sutta, part, version, voices)
            x, doubts = _audio(rows)
            with tempfile.TemporaryDirectory() as tmp:
                sf.write(f"{tmp}/a.wav", x, b.SR, subtype="PCM_16")
                subprocess.run([b._ffmpeg(), "-v", "error", "-y", "-i", f"{tmp}/a.wav", "-b:a", f"{bitrate}k",
                                f"{tmp}/a.mp3"], check=True)
                data = base64.b64encode(Path(f"{tmp}/a.mp3").read_bytes()).decode()
            label = html.escape(version["label"])
            body.append(f'<h3>{label}</h3><audio controls preload="none" aria-label="{label}" '
                        f'src="data:audio/mpeg;base64,{data}"></audio>')
            print(f"  {version['label']}: {len(x) / b.SR:.0f} s" + (f", doubtful: {doubts}" if doubts else ""))
        text = "".join(f"<p>{html.escape(s.raw)}</p>" for s, _ in rows)
        body.append(f'<details><summary>Text</summary><div lang="{current()}">{text}</div></details>')
    b.OUT_DIR.mkdir(exist_ok=True)
    dest = b.OUT_DIR / f"sample_{current()}_{sutta}.html"
    dest.write_text(PAGE.format(title=html.escape(spec["title"]), body="".join(body)), encoding="utf-8")
    print(f"{dest}: {dest.stat().st_size / 1e6:.1f} MB")
    return dest


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("sutta")
    ap.add_argument("--lang", required=True, choices=["hi", "gu"])
    ap.add_argument("--backend", help="make one backend's clips, in this env")
    ap.add_argument("--page", action="store_true")
    a = ap.parse_args()
    os.environ["SUTTA_LANG"] = a.lang  # before .render is imported
    if a.backend:
        return make(a.sutta, a.backend)
    if not a.page:
        from listening_test import REPO_ROOT

        from .__main__ import ENVS, _python, helper_env
        from .render import known_voices
        from .text import refresh_translation

        refresh_translation(a.sutta, a.lang)
        voices = known_voices()
        for b in sorted({voices[vc.voice].backend for _, vc in _every_row(a.sutta, voices)}):  # one at a time: memory
            cmd = _python(ENVS[b]) + ["-u", "-m", "sutta_audio.sample", a.sutta, "--lang", a.lang, "--backend", b]
            print("$", " ".join(cmd), flush=True)
            if subprocess.run(cmd, cwd=REPO_ROOT, env=helper_env()).returncode:
                sys.exit(f"{b} failed; run this again to go on from the clips already made")
        mix(a.sutta)
    page(a.sutta)


if __name__ == "__main__":
    main()
