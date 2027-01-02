"""A blind listening page for choosing the voices of a translation.

    python -m sutta_audio.voice_test --lang hi            # env: palitts; makes the clips, then the page
    python -m sutta_audio.voice_test --lang hi --page     # only the page, from the clips made so far
    python -m sutta_audio.voice_test --lang hi --reveal   # which voice each number was

Add --test maya for a follow-up test, voice_tests/<lang>_maya.json: it has its own page and numbers, and
uses the clips already made for voices that were in an earlier test.

voice_tests/<lang>.json lists the lines (real lines of the translation) and the candidates: a voice,
with "prompt" ("deep" or "older", Parler only) or "convert_to" (this voice's sound on the first one's
pronunciation), and "semitones" and "formants" as in a cast. "pace" below 1 has every voice speak slower. The page numbers the voices in shuffled order and plays them at one loudness and about
one pace, so neither gives a voice an edge. Clips go to cache/sutta/<lang>/voice_test/, apart from the
clips of finished suttas. A candidate that fails is left out and reported; the others carry on.
"""

from __future__ import annotations

import argparse
import base64
import html
import json
import os
import random
import subprocess
import sys
from pathlib import Path

CRASHES = 5  # runs per backend before going on without the rest
PACE = (0.8, 1.15)  # most a voice is slowed or sped up to reach the median pace


def _name(lang: str) -> str:
    """"hi", or "hi_maya" for the follow-up test "maya" ($SUTTA_VOICE_TEST, so the helper processes see it)."""
    test = os.environ.get("SUTTA_VOICE_TEST")
    return f"{lang}_{test}" if test else lang


def setup(lang: str) -> dict:
    return json.loads((Path(__file__).parent / "voice_tests" / f"{_name(lang)}.json").read_text(encoding="utf-8"))


def _prepare():
    """Point the shared renderer and converter at the test's own folder. Returns (spec, voicings, items)."""
    from listening_test import render as base
    from listening_test.voice_shaping import PROMPTS

    from . import convert, render
    from .lang import current
    from .text import load_sutta

    out = render.RAW_DIR.parent / "voice_test"
    base.OUT_DIR = convert.RAW_DIR = out
    spec, voices = setup(current()), render.known_voices()
    cast = []
    for c in spec["candidates"]:
        c = dict(c)
        if kind := c.get("prompt"):
            person = "woman" if voices[c["voice"]].gender == "F" else "man"
            c["prompt"] = PROMPTS[kind].replace("{person}", person)
        cast.append(render.voicing({"x": c}, "x", "", voices))
    want = spec["lines"]
    segs = {s.scid: s for sutta in dict.fromkeys(w.split(":")[0] for w in want)
            for s in load_sutta(sutta, warn=lambda *_: None)}
    return out, spec, cast, voices, [(w, segs[w], segs[w].items()) for w in want]


def make(backend: str):
    from listening_test import render as base

    _, _, cast, voices, lines = _prepare()
    items = [i for _, _, its in lines for i in its]
    mine = [voices[v] for v in dict.fromkeys(c.voice for c in cast) if voices[v].backend == backend]
    try:
        base.BACKENDS[backend](mine, items)  # together, so a large model is loaded once
        return []
    except Exception as e:
        print(f"  {backend}: {type(e).__name__}: {e}; trying the voices one by one")
    failed = []
    for v in mine:
        try:
            base.BACKENDS[backend]([v], items)
        except Exception as e:  # one voice must not stop the rest
            failed.append(v.id)
            print(f"  {v.id}: FAILED: {type(e).__name__}: {e}")
    return failed


def mix():
    from .convert import convert_items

    _, _, cast, _, lines = _prepare()
    items = [i for _, _, its in lines for i in its]
    for c in cast:
        if c.convert_to:
            try:
                convert_items(items, c.voice, c.convert_to)
            except Exception as e:
                print(f"  {c.clips}: FAILED: {type(e).__name__}: {e}")


def _joined(folder, items):
    """The line's pieces joined, trimmed, at 24 kHz; None if a piece was not made."""
    import numpy as np
    import soundfile as sf
    from scipy.signal import resample_poly

    from .build import GAP_CHUNK_COMMA, GAP_CHUNK_SENTENCE, SR, _trim

    man = folder / "manifest.json"
    clips = json.loads(man.read_text())["clips"] if man.exists() else {}
    parts = []
    for n, i in enumerate(items):
        if i.scid not in clips:
            return None
        x, sr = sf.read(folder / clips[i.scid]["file"], dtype="float32", always_2d=True)
        g = np.gcd(sr, SR)
        parts.append(resample_poly(_trim(x.mean(axis=1), sr), SR // g, sr // g).astype("float32"))
        if n < len(items) - 1:
            gap = GAP_CHUNK_SENTENCE if i.clean_iast[-1] in ".?!;:" else GAP_CHUNK_COMMA
            parts.append(np.zeros(int(SR * gap), dtype="float32"))
    return np.concatenate(parts)


def _label(c) -> str:
    """The clips' folder, plus the processing if there is any: two candidates can share one folder."""
    return c.clips + (f" {c.semitones:+g} st, formants {c.formants:g}" if c.semitones or c.formants != 1 else "")


def _key_path(out: Path) -> Path:
    test = os.environ.get("SUTTA_VOICE_TEST")
    return out / (f"key_{test}.json" if test else "key.json")


def page(bitrate: int = 64):
    """Blind page with the audio inside: output/voice_test_<lang>.html. Returns its path."""
    import statistics
    import tempfile

    import numpy as np
    import soundfile as sf
    from pedalboard import time_stretch

    from listening_test.voice_shaping import shape

    from .build import LEVEL_DB, OUT_DIR, SR, _ffmpeg
    from .lang import current

    out, spec, cast, _, lines = _prepare()
    made, tweak = {}, {}
    for c in cast:
        xs = [_joined(out / c.clips, its) for _, _, its in lines]
        if any(x is None for x in xs):
            print(f"  left out, not all clips made: {c.clips}")
        else:
            made[_label(c)] = xs
            tweak[_label(c)] = c
    if not made:
        sys.exit("no clips yet")
    secs = {k: sum(len(x) for x in xs) / SR for k, xs in made.items()}
    usual = statistics.median(secs.values())
    key_path = _key_path(out)  # kept, so a page made again keeps its numbers
    key = json.loads(key_path.read_text()) if key_path.exists() else []
    new = [k for k in made if k not in key]
    random.Random(f"voice test {_name(current())}").shuffle(new)
    key += new
    key_path.write_text(json.dumps(key, indent=1))

    cards = []
    with tempfile.TemporaryDirectory() as tmp:
        for n, k in enumerate(key, spec.get("first", 1)):
            if k not in made:
                continue
            speed = min(max(secs[k] / usual, PACE[0]), PACE[1]) * spec.get("pace", 1.0)
            players = []
            for j, x in enumerate(made[k]):
                if "formants" in k:
                    x = shape(x, SR, speed=speed, semitones=tweak[k].semitones, formants=tweak[k].formants)
                else:
                    x = time_stretch(x[np.newaxis, :], SR, stretch_factor=speed)[0]
                x = np.clip(x * 10 ** (LEVEL_DB / 20) / np.sqrt(np.mean(x**2) + 1e-12), -0.99, 0.99)
                sf.write(f"{tmp}/a.wav", x, SR, subtype="PCM_16")
                subprocess.run([_ffmpeg(), "-v", "error", "-y", "-i", f"{tmp}/a.wav", "-b:a", f"{bitrate}k",
                                f"{tmp}/a.mp3"], check=True)
                data = base64.b64encode(Path(f"{tmp}/a.mp3").read_bytes()).decode()
                players.append(f'<div class="clip"><span>Line {j + 1}</span><audio controls preload="none" '
                               f'aria-label="Voice {n}, line {j + 1}" src="data:audio/mpeg;base64,{data}"></audio></div>')
            cards.append((n, "".join(players)))
    template = (Path(__file__).parent / "voice_tests" / "page.html").read_text(encoding="utf-8")
    text = "".join(f"<li lang=\"{current()}\">{html.escape(' '.join(s.chunks))}</li>" for _, s, _ in lines)
    body = "".join(
        f'<fieldset data-n="{n}"><legend>Voice {n}</legend>{clips}'
        f'<div class="row"><label>Rating <select class="rate"><option value="">–</option>'
        + "".join(f"<option>{r}</option>" for r in range(5, 0, -1)) + "</select></label>"
        f'<label>Would suit <select class="role"><option value="">–</option><option>Buddha</option>'
        f"<option>narrator</option><option>monks</option><option>disciple</option><option>brahmin</option>"
        f"<option>woman or nun</option><option>nobody</option></select></label>"
        f'<label class="note">Note <input class="text" type="text"></label></div></fieldset>' for n, clips in cards)
    OUT_DIR.mkdir(exist_ok=True)
    dest = OUT_DIR / f"voice_test_{_name(current())}.html"
    dest.write_text(template.replace("{{title}}", html.escape(spec["title"])).replace("{{lines}}", text)
                    .replace("{{cards}}", body).replace("{{lang}}", current())
                    .replace("{{test}}", _name(current())), encoding="utf-8")
    print(f"{dest}: {len(cards)} voices, {dest.stat().st_size / 1e6:.1f} MB")
    return dest


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--lang", required=True, choices=["hi", "gu"])
    ap.add_argument("--test", help="a follow-up test: voice_tests/<lang>_<test>.json")
    ap.add_argument("--backend", help="make one backend's clips, in this env")
    ap.add_argument("--page", action="store_true")
    ap.add_argument("--reveal", action="store_true")
    a = ap.parse_args()
    os.environ["SUTTA_LANG"] = a.lang  # before .render is imported
    if a.test:
        os.environ["SUTTA_VOICE_TEST"] = a.test  # the helper processes inherit it
    if a.backend:
        sys.exit(1 if make(a.backend) else 0)
    if a.reveal:
        out, spec, *_ = _prepare()
        for n, k in enumerate(json.loads(_key_path(out).read_text()), spec.get("first", 1)):
            print(n, k)
        return
    if not a.page:
        from listening_test import REPO_ROOT

        from .__main__ import ENVS, _python, helper_env
        from .text import refresh_translation

        for sutta in dict.fromkeys(w.split(":")[0] for w in setup(a.lang)["lines"]):
            refresh_translation(sutta, a.lang)
        _, _, cast, voices, _ = _prepare()
        for b in sorted({voices[c.voice].backend for c in cast}, reverse=True):  # one at a time: memory
            cmd = _python(ENVS[b]) + ["-u", "-m", "sutta_audio.voice_test", "--lang", a.lang, "--backend", b]
            print("$", " ".join(cmd), flush=True)
            for _ in range(CRASHES):  # Indic-Speak sometimes crashes; clips already made are kept
                if subprocess.run(cmd, cwd=REPO_ROOT, env=helper_env()).returncode == 0:
                    break
            else:
                print(f"  {b}: not everything was made (run this again to retry)")
        mix()
    page()


if __name__ == "__main__":
    main()
