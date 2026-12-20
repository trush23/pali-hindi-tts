"""Test segments: load Pali from SuttaCentral bilara-data and convert script.

The test uses 20 segments of MN 4 (Bhayabherava Sutta). It has the three roles we
care about: the reciter (narration), an interlocutor (the brahmin Jāṇussoṇi) and
the Buddha. The selection also covers ḷ (eḷamūgo, Soḷasa), ñ, retroflexes,
long compounds and short exclamations.
"""

from __future__ import annotations

import json
import re
import urllib.request
from dataclasses import dataclass

from . import CACHE_DIR

BILARA_RAW = "https://raw.githubusercontent.com/suttacentral/bilara-data/published"

SUTTA = "mn4"

# segment id -> speaker role (hand-labelled for this test)
SELECTED: dict[str, str] = {
    "mn4:1.1": "narrator",
    "mn4:1.2": "narrator",
    "mn4:2.1": "narrator",
    "mn4:2.2": "narrator",
    "mn4:2.3": "brahmin",
    "mn4:2.5": "buddha",
    "mn4:2.8": "brahmin",
    "mn4:19.3": "buddha",
    "mn4:19.7": "buddha",
    "mn4:20.3": "buddha",
    "mn4:20.8": "buddha",
    "mn4:20.12": "buddha",
    "mn4:21.1": "buddha",
    "mn4:22-26.2": "buddha",
    "mn4:28.2": "buddha",
    "mn4:32.2": "buddha",
    "mn4:32.3": "buddha",
    "mn4:35.2": "brahmin",
    "mn4:35.4": "brahmin",
    "mn4:35.5": "brahmin",
}


@dataclass(frozen=True)
class Segment:
    scid: str
    role: str
    iast: str  # as in bilara-data, with ṁ
    hindi: str  # the user's translation, for display only

    @property
    def clean_iast(self) -> str:
        return clean_iast(self.iast)


def _fetch_json(url: str, dest) -> dict:
    if not dest.exists():
        dest.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(url, timeout=60) as r:
            dest.write_bytes(r.read())
    return json.loads(dest.read_text(encoding="utf-8"))


def load_segments(sutta: str = SUTTA, selected: dict[str, str] = SELECTED) -> list[Segment]:
    """Return the selected segments (cached under cache/bilara/)."""
    nik = re.match(r"[a-z]+", sutta).group(0)
    root = _fetch_json(
        f"{BILARA_RAW}/root/pli/ms/sutta/{nik}/{sutta}_root-pli-ms.json",
        CACHE_DIR / "bilara" / f"{sutta}_root-pli-ms.json",
    )
    hi = _fetch_json(
        f"{BILARA_RAW}/translation/hi/trush/sutta/{nik}/{sutta}_translation-hi-trush.json",
        CACHE_DIR / "bilara" / f"{sutta}_translation-hi-trush.json",
    )
    return [Segment(k, role, root[k].strip(), hi.get(k, "").strip()) for k, role in selected.items()]


def clean_iast(text: str) -> str:
    """Make bilara IAST speakable: drop quote marks, turn dashes into pauses.

    The quotative 'ti' is kept, because it is recited ("āpajjatī”ti" -> "āpajjatīti").
    ṁ becomes ṃ, which aksharamukha's IASTPali scheme needs to produce anusvara.
    """
    t = text.replace("ṁ", "ṃ")
    t = re.sub(r"[“”‘’\"]", "", t)
    t = re.sub(r"\s*[—–]\s*", ", ", t)
    t = re.sub(r"…\s*pe\s*…", "", t)
    t = re.sub(r"\s+", " ", t).strip()
    t = re.sub(r"[,;:]\s*$", ".", t)
    return t


def to_script(iast_clean: str, script: str) -> str:
    """IAST (with ṃ) -> Devanagari / Kannada / Gujarati via aksharamukha IASTPali."""
    from aksharamukha import transliterate

    if script == "IAST":
        return iast_clean
    return transliterate.process("IASTPali", script, iast_clean)


# Characters a voice's vocabulary may lack, and what to say instead.
# Velar nasal + virama -> anusvara, the usual modern spelling (सङ्घ -> संघ).
CLUSTER_FALLBACKS = {"ङ्": "ं", "ઙ્": "ં", "ಙ್": "ಂ"}

FALLBACKS = {
    "ळ": "ल",  # Pali ḷ; Hindi-family vocabularies lack it
    "ಳ": "ಲ",
    "ળ": "લ",
    "ण": "न",  # some MMS vocabularies (Chhattisgarhi) lack ṇ and ñ
    "ञ": "न",
    "ङ": "न",
    "ણ": "ન",
    "ઞ": "ન",
    "ઙ": "ન",
    "।": ",",
    "॥": ".",
    ";": ",",
    ":": ",",
}


def fit_to_vocab(text: str, vocab: set[str]) -> tuple[str, dict[str, int]]:
    """Replace or drop characters the voice cannot read.

    Returns the text and a count of each substitution, so that the manifest
    records what each voice actually received.
    """
    out, changes = [], {}
    for cl, rep in CLUSTER_FALLBACKS.items():
        if cl[0] not in vocab and rep in vocab and cl in text:
            changes[f"{cl}->{rep}"] = text.count(cl)
            text = text.replace(cl, rep)
    for ch in text:
        if ch in vocab or ch == " ":
            out.append(ch)
            continue
        rep = FALLBACKS.get(ch)
        if rep is not None and all(c in vocab or c == " " for c in rep):
            out.append(rep)
            key = f"{ch}->{rep}"
        elif rep is not None and rep in (",", ".") and "." in vocab:
            out.append(".")
            key = f"{ch}->."
        else:
            key = f"{ch}->(dropped)"
        changes[key] = changes.get(key, 0) + 1
    return re.sub(r"\s+", " ", "".join(out)).strip(), changes
