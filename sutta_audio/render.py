"""Render every chunk of a sutta with the voice cast for its speaker. Run once per backend,
each in its own env (python -m sutta_audio runs them all):

    python -m sutta_audio.render mn4 --backend parler        # env: palitts-parler
    python -m sutta_audio.render mn4 --backend indicspeak    # env: palitts-indicspeak

Raw model output goes to cache/sutta/raw/<voice>/, one wav per chunk, with a manifest that
records the text sent to the model. listening_test.render does the work: a clip is made again
only when its text changes, and each take is word-checked and retried (up to 6 tries) if a
word seems missing or broken by a pause.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import dataclass, replace

from listening_test import CACHE_DIR

from .lang import PALI, check_script, current

RAW_DIR = CACHE_DIR / "sutta" / ("" if current() == PALI else current()) / "raw"
DEFAULT_SPEED = 0.85


@dataclass(frozen=True)
class Voicing:
    """How one speaker sounds: the voice that renders the text, then speed, pitch and formants."""
    voice: str
    speed: float = DEFAULT_SPEED
    semitones: float = 0.0
    formants: float = 1.0  # 0.93 = formants 7% lower, an older, larger-sounding voice
    convert_to: str = ""  # put this voice's sound on the rendered clip (see convert.py)
    treble: float = 0.0  # dB added above 3 kHz, for a crisper sound
    even: bool = False  # even out this speaker's pace from line to line (build.even_pace)

    @property
    def clips(self) -> str:
        """The folder under RAW_DIR with the clips to build from."""
        return f"{self.voice}__{self.convert_to}__openvoice" if self.convert_to else self.voice


def _prompt_voice(base, prompt: str):
    """A Parler voice with its own description. {name} in the prompt becomes the speaker's name."""
    name = base.id.split("_")[2].capitalize()  # parler_<language>_<name>
    desc = prompt.format(name=name)
    tag = hashlib.sha1(desc.encode()).hexdigest()[:8]
    return replace(base, id=f"{base.id}_custom_{tag}", extra={"description": desc})


def known_voices() -> dict:
    """Every voice the listening tests made: the rated ones, the extra Indic-Speak ones, and the
    Parler voices with "deep" and "older" descriptions."""
    from listening_test.voice_samples import EXTRA, _voice
    from listening_test.voice_shaping import prompt_voices
    from listening_test.voices import all_voices

    from .lang import voices

    return {v.id: v for v in all_voices() + [_voice(n) for n in EXTRA] + prompt_voices() + voices()}


def _load(name: str) -> dict:
    from .text import CASTS_DIR

    p = CASTS_DIR / name
    d = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    return {k: v for k, v in d.items() if not k.startswith("_")}


def cast_files() -> tuple[dict, dict]:
    """(characters, default voices). A translation has its own voices, in casts/<lang>/, and shares
    with the Pali only what kind of character each one is."""
    chars, lang = _load("_characters.json"), current()
    if lang == PALI:
        return chars, _load("_defaults.json")
    own = _load(f"{lang}/_characters.json")
    return ({k: {**{f: c[f] for f in ("type", "variant") if f in c}, **own.get(k, {})}
             for k, c in {**own, **chars}.items()}, _load(f"{lang}/_defaults.json"))


def _entry(e) -> dict:
    if isinstance(e, str):
        return {"voice": e}
    if isinstance(e, (list, tuple)) and e and isinstance(e[0], str) and not isinstance(e[-1], dict):
        return dict(zip(("voice", "semitones", "speed"), e))
    return dict(e)


TWEAKS = ("speed", "semitones", "formants", "treble", "even_pace", "prompt", "lines")


def cast_of(cfg: dict) -> dict:
    """Who sounds how, in this order:
    1. the sutta's own "cast";
    2. a character's own voice in casts/_characters.json (meant for the important disciples);
    3. the voice for the character's type in casts/_defaults.json. A type may list a few voices
       (brahmin, wanderer): characters of that type in one sutta take them in turn, or the one
       their "variant" names. A character's speed, semitones or formants in _characters.json
       change that voice a little, so two brahmins on one voice still sound different."""
    if cfg["cast"] == "default":
        from listening_test.cast_sample import CASTS, DEFAULT_CAST

        return CASTS[DEFAULT_CAST]
    cast = dict(cfg["cast"])
    chars, defaults = cast_files()
    used: dict[str, int] = {}
    order = list(dict.fromkeys(["narrator"] + cfg.get("speeches", []) + list(cfg.get("roles", {}).values())))
    for role in order:
        if role in cast:
            continue
        ch = chars.get(role, {})
        if ch.get("voice"):
            entry = _entry(ch["voice"])
        else:
            kind = role if role in defaults else ch.get("type", "person")
            pool = defaults.get(kind)
            if pool is None:
                raise KeyError(f"no voice for {role!r} (type {kind!r}): add it to the cast, "
                               "_characters.json or _defaults.json")
            pool = pool if isinstance(pool, list) and pool and isinstance(pool[0], dict) else [pool]
            k = ch.get("variant", used.get(kind, 0))
            used[kind] = used.get(kind, 0) + 1
            entry = _entry(pool[k % len(pool)])
        entry.update({t: ch[t] for t in TWEAKS if t in ch})
        cast[role] = entry
    return cast


def voicing(cast: dict, role: str, scid: str, voices: dict) -> Voicing:
    """A cast entry is one of:
      "parler_sanskrit_aryan"                               a voice id, at the default speed
      ["indicspeak_sanskrit_bharati", -2.0]                 voice id, semitones (, speed)
      {"voice": ..., "speed": 0.75, "semitones": -2, "formants": 0.93, "prompt": "..."}
    "prompt" (Parler voices only) replaces the voice description, e.g. "{name}, an elderly man
    with a deep voice, speaks slowly and calmly." "lines" in an entry, or "_lines" in the cast,
    sets the speed of single segments: {"mn4:2.3": 0.9}.
    "convert_to": a second voice id; the first voice's pronunciation gets the second one's sound.
    "treble": dB added above 3 kHz.
    "even_pace": true speeds up or slows down single lines that are much slower or faster than
    the speaker's usual pace.
    New voices from prompts are added to `voices`."""
    if role not in cast:
        raise KeyError(f"the cast has no voice for {role!r}")
    entry = _entry(cast[role])
    vid = entry["voice"]
    if vid not in voices:
        raise KeyError(f"cast for {role!r}: unknown voice {vid!r}")
    check_script(voices[vid], current())
    if entry.get("prompt"):
        if voices[vid].backend != "parler":
            raise ValueError(f"cast for {role!r}: prompts only work with Parler voices, not {vid}")
        v = _prompt_voice(voices[vid], entry["prompt"])
        # same description as a voice made before (e.g. Suresh "older"): use its clips
        same = [k for k, o in voices.items() if k.startswith(vid + "_") and o.extra == v.extra]
        vid = same[0] if same else v.id
        voices.setdefault(vid, v)
    target = entry.get("convert_to", "")
    if target and target not in voices:
        raise KeyError(f"cast for {role!r}: unknown voice {target!r} in convert_to")
    lines = {**cast.get("_lines", {}), **entry.get("lines", {})}
    return Voicing(vid, float(lines.get(scid, entry.get("speed", DEFAULT_SPEED))),
                   float(entry.get("semitones", 0.0)), float(entry.get("formants", 1.0)),
                   target, float(entry.get("treble", 0.0)), bool(entry.get("even_pace", False)))


def plan(sutta: str, warn=print, voices: dict | None = None):
    """[(segment, Voicing)] for the whole sutta."""
    from .text import load_config, load_sutta

    voices = known_voices() if voices is None else voices
    cast = cast_of(load_config(sutta))
    return [(s, voicing(cast, s.role, s.scid, voices)) for s in load_sutta(sutta, warn=warn)]


def render(sutta: str, backend: str):
    from listening_test import render as base

    base.OUT_DIR = RAW_DIR
    by_id = known_voices()
    jobs: dict[str, list] = {}
    for seg, vc in plan(sutta, voices=by_id):
        jobs.setdefault(vc.voice, []).extend(seg.items())
    for vid, items in jobs.items():
        if by_id[vid].backend == backend:
            print(f"[{backend}] {vid}: {len(items)} chunks")
            base.BACKENDS[backend]([by_id[vid]], items)


def backends(sutta: str) -> set[str]:
    by_id = known_voices()
    return {by_id[vc.voice].backend for _, vc in plan(sutta, warn=lambda *_: None, voices=by_id)}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("sutta")
    ap.add_argument("--backend", required=True)
    a = ap.parse_args()
    render(a.sutta, a.backend)
