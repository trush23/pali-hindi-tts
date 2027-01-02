"""Make the audiobook of one sutta: render what is new or changed, then build the file.

    python -m sutta_audio mn4                 # from the palitts env
    python -m sutta_audio mn4 --build-only
    python -m sutta_audio mn2 --lang hi      # Trush's Hindi translation; gu for Gujarati
    python -m sutta_audio mn4 --plan         # who reads each segment, nothing rendered
    python -m sutta_audio --voices           # voice ids for the cast file

Each backend renders in its own conda env (ENVS), all at the same time: Parler runs on the
CPU and Indic-Speak on the GPU, so they do not slow each other much.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys

from listening_test import REPO_ROOT

ENVS = {"syspin": "palitts", "mms": "palitts", "parler": "palitts-parler", "indicspeak": "palitts-indicspeak",
        "maya": "palitts-maya"}

PARTIAL = 5  # untranslated segments let through: closing lines ("the second sutta is finished") are often left out


# Limits on the Mac's GPU memory, as shares of what Apple recommends. Without them (and without emptying
# the cache after each line) Indic-Speak grew to 19-22 GB on an 18 GB Mac and swapped; with both, 9-13 GB.
MPS_LIMITS = {"PYTORCH_MPS_HIGH_WATERMARK_RATIO": "0.85", "PYTORCH_MPS_LOW_WATERMARK_RATIO": "0.6"}


def helper_env() -> dict:
    """Environment for the helper processes of a translation. Pali runs keep the defaults: not tried there."""
    return {**MPS_LIMITS, **os.environ} if os.environ.get("SUTTA_LANG", "pli") != "pli" else dict(os.environ)


def _python(env: str) -> list[str]:
    """A command that runs python in a conda env. SUTTA_AUDIO_PY_<ENV> overrides it."""
    override = os.environ.get(f"SUTTA_AUDIO_PY_{env.upper().replace('-', '_')}")
    if override:
        return [override]
    conda = os.environ.get("CONDA_EXE") or shutil.which("conda") or "/opt/anaconda3/bin/conda"
    return [conda, "run", "--no-capture-output", "-n", env, "python"]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("sutta", nargs="?")
    ap.add_argument("--voices", action="store_true", help="list the voice ids a cast can use")
    ap.add_argument("--build-only", action="store_true")
    ap.add_argument("--plan", action="store_true", help="list each segment's speaker and voice, then stop")
    ap.add_argument("--allow-draft", action="store_true", help="render a cast file still marked draft")
    ap.add_argument("--serial", action="store_true", help="render one backend at a time")
    ap.add_argument("--lang", choices=["pli", "hi", "gu"], help="text to read (default: $SUTTA_LANG, else pli)")
    ap.add_argument("--allow-partial", action="store_true", help="make a sutta whose translation is unfinished")
    a = ap.parse_args()
    if a.lang:
        os.environ["SUTTA_LANG"] = a.lang  # before .render is imported; the helper processes inherit it
    if a.voices:
        from .render import known_voices

        for v in known_voices().values():
            if v.backend in ENVS:
                print(f"{v.id:42} {v.gender}  {v.language:10} {v.backend}")
        return
    if not a.sutta:
        ap.error("name a sutta, e.g. mn4")

    from .build import build
    from .lang import PALI, current
    from .render import backends, cast_files, plan
    from .text import load_sutta, refresh_translation, untranslated

    lang = current()
    if lang != PALI:
        if not a.build_only:
            refresh_translation(a.sutta, lang)
        if gaps := untranslated(a.sutta, lang):
            print(f"  note: {len(gaps)} segments have no translation: {', '.join(gaps[:5])}{' ...' if len(gaps) > 5 else ''}")
            if len(gaps) > PARTIAL and not (a.plan or a.allow_partial):
                sys.exit(f"{a.sutta}: the {lang} translation is unfinished. Pass --allow-partial to make it anyway.")
        if a.plan and not cast_files()[1]:  # no voices chosen yet
            for seg in load_sutta(a.sutta):
                print(f"{seg.scid:12} {seg.role:10} {' | '.join(seg.chunks)}")
            return

    rows = plan(a.sutta)  # prints notes on the speaker assignment once
    if a.plan:
        for seg, vc in rows:
            print(f"{seg.scid:12} {seg.role:9} {vc.clips} {vc.speed:.0%} {vc.semitones:+g} st"
                  f"{f' formants {vc.formants:g}' if vc.formants != 1 else ''}  {seg.iast[:40]}")
        return
    from .text import load_config

    if load_config(a.sutta).get("draft") and not a.allow_draft:
        sys.exit(f"{a.sutta}: the cast file is a draft (speakers guessed). Check it, set \"draft\": false, "
                 "or pass --allow-draft.")
    if not a.build_only:
        procs = []
        for b in sorted(backends(a.sutta)):
            cmd = _python(ENVS[b]) + ["-u", "-m", "sutta_audio.render", a.sutta, "--backend", b]
            print("$", " ".join(cmd))
            p = subprocess.Popen(cmd, cwd=REPO_ROOT, env=helper_env())
            if a.serial:
                p.wait()
            procs.append((b, p))
        failed = [b for b, p in procs if p.wait() != 0]
        if failed:
            sys.exit(f"rendering failed for: {', '.join(failed)}")
    if any(vc.convert_to for _, vc in rows):
        from .convert import convert

        convert(a.sutta)
    build(a.sutta)


if __name__ == "__main__":
    main()
