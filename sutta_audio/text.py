"""A whole sutta from bilara-data: every segment, who speaks it, and what each voice reads.

Speakers come from the quote marks in the Pali root text. Text outside double quotes
(“ ”) is the narrator's. Each top-level quotation is one speech, and the sutta's config
lists who gives each speech, in order (casts/<sutta>.json, "speeches"). Single quotes
(‘ ’) are speech inside a speech, so they stay with the speaker. "roles" in the config
overrides single segments.

Long segments are split at punctuation into chunks a model can read in one go (Parler
stops at about 30 s). Each chunk is rendered and word-checked on its own, then the
chunks are joined back into one clip per segment.
"""

from __future__ import annotations

import json
import re
import urllib.error
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from listening_test import CACHE_DIR
from listening_test.round2 import Item
from listening_test.segments import BILARA_RAW, _fetch_json, clean_iast, to_script

from .lang import LANGS, PALI, current, has_letters, latin, spoken

CASTS_DIR = Path(__file__).resolve().parent / "casts"
MAX_CHARS = 160  # about 15 s of speech; well under Parler's 30 s limit
SPLIT_CHARS = 60  # for segments listed under "split" in the cast file


@dataclass(frozen=True)
class Seg:
    scid: str
    role: str
    raw: str  # as in bilara-data
    iast: str  # cleaned, speakable (a translation: its Latin spelling, for the word check)
    chunks: tuple[str, ...]  # as the voice reads it, before respelling
    latin: tuple[str, ...] = ()  # translations only: the chunks in Latin letters, word for word

    def items(self) -> list[Item]:
        """What the TTS backends render: one item per chunk."""
        out = []
        for i, text in enumerate(self.chunks):
            key = self.scid if len(self.chunks) == 1 else f"{self.scid}#{i + 1}"
            if self.latin:  # every voice gets the translation in its own script
                out.append(Item(key, self.latin[i], {s: text for s in ("Devanagari", "Gujarati", "Kannada")}, key))
            else:
                out.append(Item(key, text, respell(text), key))
        return out


def respell(iast: str) -> dict[str, str]:
    """The spellings the listening tests settled on: ññ read as "ny", ḷ kept as ळ / ಳ."""
    return {"Devanagari": to_script(iast, "Devanagari").replace("ञ्ञ", "न्य"),
            "Kannada": to_script(iast, "Kannada").replace("ಞ್ಞ", "ನ್ಯ")}


PALI_ONLY = ("cast", "split", "pieces", "auto_split", "draft", "title", "album", "note")


def load_config(sutta: str) -> dict:
    """The sutta's cast file. For a translation: who speaks when (speeches, roles, chapters) comes from
    the Pali file, and voices and anything else from casts/<lang>/<sutta>.json, if there is one."""
    cfg = json.loads((CASTS_DIR / f"{sutta}.json").read_text(encoding="utf-8"))
    lang = current()
    if lang == PALI:
        return cfg
    own = CASTS_DIR / lang / f"{sutta}.json"
    own = json.loads(own.read_text(encoding="utf-8")) if own.exists() else {}
    text = load_translation(sutta, lang)

    def heading(scid):  # as read, without its number: "१. देख के ..." -> "देख के ..."
        t = re.sub(r"^\s*[\d.]+\s+", "", text.get(scid, ""))
        return spoken(t, lang).rstrip(".।") if has_letters(t) else ""

    title = heading(next((k for k in text if k.endswith(":0.2")), ""))
    number = re.sub(r"^([a-z]+)(.*)$", lambda m: f"{m[1].upper()} {m[2]}", sutta)
    chapters = [[scid, title if k == 0 and title else (heading(scid) if ".0" in scid else "") or name]
                for k, (scid, name) in enumerate(cfg.get("chapters", []))]
    return {**{k: v for k, v in cfg.items() if k not in PALI_ONLY}, "cast": {},
            # the speakers were guessed, and the guess is not confirmed yet
            "draft": cfg.get("draft", False), "title": f"{title or cfg.get('title', sutta)} ({number})",
            "album": LANGS[lang].album, "chapters": chapters, **own}


def _translation_file(sutta: str, lang: str):
    nik, who = re.match(r"[a-z]+", sutta).group(0), LANGS[lang].translator
    name = f"{sutta}_translation-{lang}-{who}.json"
    return f"{BILARA_RAW}/translation/{lang}/{who}/sutta/{nik}/{name}", CACHE_DIR / "bilara" / name


def load_translation(sutta: str, lang: str) -> dict[str, str]:
    return _fetch_json(*_translation_file(sutta, lang))


def refresh_translation(sutta: str, lang: str, warn=print):
    """Get the newest version from GitHub, since the translations are still being edited. Only the lines
    that changed are made again. Offline, the last copy is used."""
    url, dest = _translation_file(sutta, lang)
    new = dest.with_suffix(".new")
    new.unlink(missing_ok=True)
    try:
        _fetch_json(url, new)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise SystemExit(f"{sutta}: no {LANGS[lang].name} translation on SuttaCentral yet") from e
        warn(f"  note: could not check for a newer translation ({e})")
    except urllib.error.URLError as e:
        warn(f"  note: could not check for a newer translation ({e.reason})")
    else:
        new.replace(dest)
    new.unlink(missing_ok=True)


def untranslated(sutta: str, lang: str) -> list[str]:
    """Segments with Pali words but no translation."""
    text = load_translation(sutta, lang)
    return [k for k, pali in load_root(sutta).items()
            if re.search(r"[a-zA-Zā-ṿ]", pali) and not has_letters(text.get(k, ""))]


def load_root(sutta: str) -> dict[str, str]:
    nik = re.match(r"[a-z]+", sutta).group(0)
    return _fetch_json(f"{BILARA_RAW}/root/pli/ms/sutta/{nik}/{sutta}_root-pli-ms.json",
                       CACHE_DIR / "bilara" / f"{sutta}_root-pli-ms.json")


def assign_roles(root: dict[str, str], speeches: list[str], overrides: dict[str, str] | None = None,
                 warn=print) -> dict[str, str]:
    """scid -> role, from the double quotes. A segment belongs to whoever is speaking when it starts,
    or to the speech it opens."""
    roles, depth, n = {}, 0, 0
    for scid, text in root.items():
        role = None
        if depth > 0:
            role = speeches[n - 1]
        for k, ch in enumerate(text):
            if ch == "“":
                if depth == 0:
                    n += 1
                    if n > len(speeches):
                        raise ValueError(f"{scid}: speech {n} starts, but the config lists only {len(speeches)}")
                    if role is None:
                        if text[:k].strip():
                            warn(f"  note: {scid} starts as narration and opens speech {n}; read by the speaker")
                        role = speeches[n - 1]
                depth += 1
            elif ch == "”":
                depth -= 1
                rest = re.sub(r"^(ti\b)?[\s.,;:!?’”]*", "", text[k + 1:]).strip()
                if depth == 0 and len(rest) > 3:
                    warn(f"  note: {scid} goes on after speech {n} ends: {rest[:40]!r}")
        roles[scid] = role or "narrator"
    if depth != 0:
        warn(f"  note: quotes do not balance at the end (depth {depth})")
    if n != len(speeches):
        raise ValueError(f"found {n} speeches, the config lists {len(speeches)}")
    roles.update(overrides or {})
    return roles


def _even_split(text: str, parts: int) -> list[str]:
    """Cut text at spaces into `parts` pieces of about equal length."""
    words, out, cur = text.split(), [], []
    target = len(text) / parts
    for w in words:
        if cur and len(" ".join(cur + [w])) > target * 1.1 and len(out) < parts - 1:
            out.append(" ".join(cur))
            cur = []
        cur.append(w)
    return out + [" ".join(cur)]


def _balanced(sentence: str, limit: int) -> list[str]:
    """One long sentence -> the fewest pieces under `limit`, of similar length, cut at commas if possible."""
    clauses = []
    for c in re.split(r"(?<=,)\s+", sentence):
        clauses += _even_split(c, -(-len(c) // limit)) if len(c) > limit else [c]
    n = -(-len(sentence) // limit)
    while True:
        target, out, cur = len(sentence) / n, [], ""
        for c in clauses:
            if cur and len(cur) + 1 + len(c) > min(limit, target * 1.25):
                out.append(cur)
                cur = c
            else:
                cur = f"{cur} {c}".strip()
        out.append(cur)
        if all(len(p) <= limit for p in out) or n > len(clauses):
            return out
        n += 1


def chunk(iast: str, limit: int = MAX_CHARS) -> tuple[str, ...]:
    """Split at sentence ends first, then at commas, into pieces of at most `limit` characters."""
    if len(iast) <= limit:
        return (iast,)
    out = []
    for sentence in re.split(r"(?<=[.?!;:।])\s+", iast):
        pieces = [sentence] if len(sentence) <= limit else _balanced(sentence, limit)
        for p in pieces:  # pack short sentences together again
            if out and len(out[-1]) + 1 + len(p) <= limit and out[-1][-1] in ".?!;:।":
                out[-1] += " " + p
            else:
                out.append(p)
    return tuple(out)


def speakable(scid: str, raw: str) -> str:
    t = clean_iast(raw)
    if re.search(r":0\.", scid):  # title lines, e.g. "Majjhima Nikāya 4": the voices cannot read digits
        t = re.sub(r"\s*\d+\s*", " ", t).strip()
    return t


def split_runs(root: dict[str, str], speeches: list[str]) -> dict[str, list[tuple[str, str]]]:
    """scid -> [(text, role)]: a segment that holds both narration and speech, such as
    "Bhadante”ti te bhikkhū bhagavato paccassosuṁ", is cut where the speech starts or ends,
    so each part gets its own voice. The quotative "ti" stays with the speech."""
    out, depth, n = {}, 0, 0
    for scid, text in root.items():
        runs, cur, role = [], "", (speeches[n - 1] if depth > 0 else "narrator")
        i = 0
        while i < len(text):
            ch = text[i]
            if ch == "“" and depth == 0:
                n += 1
                if cur.strip():
                    runs.append((cur, role))
                cur, role = "", speeches[n - 1]
            cur += ch
            if ch == "“":
                depth += 1
            elif ch == "”":
                depth -= 1
                if depth == 0:
                    m = re.match(r"(ti\b)?[\s.,;:!?’]*", text[i + 1:])
                    cur += m.group(0)
                    i += len(m.group(0))
                    runs.append((cur, role))
                    cur, role = "", "narrator"
            i += 1
        if cur.strip():
            runs.append((cur, role))
        merged = []
        for t, r in runs:  # a run with no letters (a dash, a quote mark) joins its neighbour
            if merged and (merged[-1][1] == r or not re.search(r"[a-zA-Zā-ṿ]", t)):
                merged[-1] = (merged[-1][0] + t, merged[-1][1])
            else:
                merged.append((t, r))
        out[scid] = merged or [(text, role)]
    return out


def list_like(iast: str, items: int = 6) -> bool:
    """A long list whose items end alike ("sāṇānipi dhāreti, masāṇānipi dhāreti, ..."): Indic-Speak
    tends to loop on these when they are long (MN 45 5.8), so they are made in short pieces."""
    parts = [p.split() for p in re.split(r"[,;]", iast) if re.search(r"[a-zA-Zā-ṿ]", p)]
    if len(parts) < items:
        return False
    ends = Counter(p[-1].strip(".?!:—").lower() for p in parts)
    n = ends.most_common(1)[0][1]
    return n >= items and n >= 0.6 * len(parts)


def pair_like(iast: str) -> bool:
    """Repeated pairs, "kusalo māradheyyassa kusalo amāradheyyassa, kusalo maccudheyyassa kusalo
    amaccudheyyassa": a word said twice in a clause, in two clauses or more. Indic-Speak drops one
    of the pair (MN 34 11.1, all six tries), so these are made in short pieces too."""
    n = 0
    for p in re.split(r"[,;.]", iast):
        words = Counter(w.lower() for w in re.findall(r"[^\W\d_]+", p) if len(w) >= 3)
        n += any(c >= 2 for c in words.values())
    return n >= 2


def translated_runs(pali: list[tuple[str, str]], text: str) -> list[tuple[str, str]] | None:
    """A translated segment cut like its Pali one, which holds narration and speech ("“भदंत”, भिक्षुओं ने
    जवाब दिया।"). The translation's own quote marks say where; None if they do not fit the Pali's."""
    speakers = [r for _, r in pali if r != "narrator"]
    out, pos = [], 0
    for m in re.finditer(r"“[^“”]*”[\s,;.?!।]*", text):
        if not speakers:
            return None
        out += [(text[pos:m.start()], "narrator"), (m[0], speakers.pop(0))]
        pos = m.end()
    out = [(t, r) for t, r in out + [(text[pos:], "narrator")] if has_letters(t)]
    return None if speakers or not out else out


def _join_scraps(chunks: tuple[str, ...], limit: int, scrap: int = 15) -> list[str]:
    """A lone word such as "आदरणीयों," is read with what follows it (or, at the end, what precedes it),
    even if that runs a little over the limit."""
    out = []
    for c in chunks:
        if out and min(len(out[-1]), len(c)) < scrap and len(out[-1]) + 1 + len(c) <= limit + scrap + 1:
            out[-1] += " " + c
        else:
            out.append(c)
    return out


def _load_translated(sutta: str, lang: str, warn=print) -> list[Seg]:
    """The translation's segments. It has too few quote marks to tell who speaks, so the speakers are
    the Pali's, segment by segment."""
    cfg, root, text = load_config(sutta), load_root(sutta), load_translation(sutta, lang)
    roles = assign_roles(root, cfg["speeches"], cfg.get("roles"), warn=lambda *_: None)
    runs = split_runs(root, cfg["speeches"])
    segs = []
    for scid in root:
        raw = text.get(scid, "")
        parts = [(raw, roles[scid])]
        if len(runs[scid]) > 1 and scid not in cfg.get("roles", {}) and has_letters(raw):
            cut = translated_runs(runs[scid], raw)
            if cut is None:
                warn(f"  note: {scid} has narration and speech, but its quote marks do not show where: {raw.strip()}")
            parts = cut or parts
        for k, (t, role) in enumerate(parts):
            t_spoken = spoken(t, lang)
            if not t_spoken:
                continue
            sid = scid if len(parts) == 1 else f"{scid}~{k + 1}"
            # (pair_like is not used: everyday words come twice in most Hindi and Gujarati clauses)
            small = sid in cfg.get("split", []) or (cfg.get("auto_split", True) and list_like(latin(t_spoken)))
            pieces = cfg.get("pieces", {}).get(sid)
            if pieces and " ".join(pieces).split() != t_spoken.split():
                raise ValueError(f"cast 'pieces' for {sid} do not match its text: {t_spoken}")
            limit = LANGS[lang].split_chars if small else LANGS[lang].max_chars
            chunks = tuple(pieces or _join_scraps(chunk(t_spoken, limit), limit))
            segs.append(Seg(sid, role, t.strip(), latin(t_spoken), chunks, tuple(latin(c) for c in chunks)))
    return segs


def load_sutta(sutta: str, warn=print) -> list[Seg]:
    if current() != PALI:
        return _load_translated(sutta, current(), warn)
    cfg = load_config(sutta)
    root = load_root(sutta)
    roles = assign_roles(root, cfg["speeches"], cfg.get("roles"), warn=lambda *_: None)
    runs = split_runs(root, cfg["speeches"])
    segs = []
    for scid, raw in root.items():
        parts = runs[scid] if scid not in cfg.get("roles", {}) else [(raw, roles[scid])]
        for k, (text, role) in enumerate(parts):
            iast = speakable(scid, text)
            if not re.search(r"[a-zA-Zā-ṿ]", iast):
                continue
            sid = scid if len(parts) == 1 else f"{scid}~{k + 1}"
            # "split": segments a voice keeps cutting short, rendered in smaller pieces; long lists too,
            # unless the cast says "auto_split": false (suttas made before this, kept as they were)
            small = sid in cfg.get("split", []) or (cfg.get("auto_split", True) and (list_like(iast) or pair_like(iast)))
            limit = SPLIT_CHARS if small else MAX_CHARS
            pieces = cfg.get("pieces", {}).get(sid)  # hand-cut pieces at natural phrase breaks
            if pieces:  # cut the cleaned text where the hand-made pieces end, word by word
                words, cut = iast.split(), []
                for p in pieces:
                    n = len(p.split())
                    cut.append(" ".join(words[:n]))
                    words = words[n:]
                if words or not all(cut):
                    raise ValueError(f"cast 'pieces' for {sid} do not match its text: {iast}")
                pieces = tuple(cut)
            segs.append(Seg(sid, role, text.strip(), iast, pieces or chunk(iast, limit)))
    return segs
