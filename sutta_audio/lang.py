"""Which text is read: the Pali root ("pli", the default) or Trush's Hindi ("hi") or Gujarati ("gu").

    python -m sutta_audio mn2 --lang hi        # or: SUTTA_LANG=hi sutta_audio/autoresume.sh mn2

The language travels in the environment variable SUTTA_LANG, so every helper process (one per voice
backend), the conversion step and the restart scripts all see the same one. Each translation has its
own folders, because segment ids are the same in every language: cache/sutta/<lang>/ for clips and
casts/<lang>/ for voices. The Pali paths are unchanged.

spoken() turns a translated segment into text a voice can read: no quote marks, numbers as words,
dashes and "…" as pauses. latin() spells it in Latin letters with the uroman package, which is how
the word check's aligner was trained to see every language.
"""

from __future__ import annotations

import functools
import os
import re
import unicodedata
from dataclasses import dataclass

PALI = "pli"


@dataclass(frozen=True)
class Lang:
    code: str
    name: str
    script: str  # aksharamukha name
    letters: str  # regex class of its letters and signs, without digits and dandas
    full_stop: str
    album: str
    translator: str = "trush"  # folder in bilara-data
    max_chars: int = 130  # about 15 s of speech: one letter here is about 1.2 Latin letters
    split_chars: int = 50


LANGS = {
    "hi": Lang("hi", "Hindi", "Devanagari", "\u0900-\u0963\u0970-\u097f", "।", "मज्झिम निकाय"),
    "gu": Lang("gu", "Gujarati", "Gujarati", "\u0a80-\u0ae5\u0af9-\u0aff", ".", "મજ્ઝિમ નિકાય"),
}


def current() -> str:
    code = os.environ.get("SUTTA_LANG") or PALI
    if code != PALI and code not in LANGS:
        raise ValueError(f"SUTTA_LANG={code!r}: use {PALI}, {', '.join(LANGS)}")
    return code


# 0 to 99. Hindi and Gujarati have a word of their own for each.
NUMBERS = {
    "hi": """शून्य एक दो तीन चार पाँच छह सात आठ नौ
दस ग्यारह बारह तेरह चौदह पंद्रह सोलह सत्रह अठारह उन्नीस
बीस इक्कीस बाईस तेईस चौबीस पच्चीस छब्बीस सत्ताईस अट्ठाईस उनतीस
तीस इकतीस बत्तीस तैंतीस चौंतीस पैंतीस छत्तीस सैंतीस अड़तीस उनतालीस
चालीस इकतालीस बयालीस तैंतालीस चौवालीस पैंतालीस छियालीस सैंतालीस अड़तालीस उनचास
पचास इक्यावन बावन तिरपन चौवन पचपन छप्पन सत्तावन अट्ठावन उनसठ
साठ इकसठ बासठ तिरसठ चौंसठ पैंसठ छियासठ सड़सठ अड़सठ उनहत्तर
सत्तर इकहत्तर बहत्तर तिहत्तर चौहत्तर पचहत्तर छिहत्तर सतहत्तर अठहत्तर उन्यासी
अस्सी इक्यासी बयासी तिरासी चौरासी पचासी छियासी सत्तासी अट्ठासी नवासी
नब्बे इक्यानवे बानवे तिरानवे चौरानवे पंचानवे छियानवे सत्तानवे अट्ठानवे निन्यानवे""".split(),
    "gu": """શૂન્ય એક બે ત્રણ ચાર પાંચ છ સાત આઠ નવ
દસ અગિયાર બાર તેર ચૌદ પંદર સોળ સત્તર અઢાર ઓગણીસ
વીસ એકવીસ બાવીસ ત્રેવીસ ચોવીસ પચ્ચીસ છવ્વીસ સત્તાવીસ અઠ્ઠાવીસ ઓગણત્રીસ
ત્રીસ એકત્રીસ બત્રીસ તેત્રીસ ચોત્રીસ પાંત્રીસ છત્રીસ સાડત્રીસ આડત્રીસ ઓગણચાલીસ
ચાલીસ એકતાલીસ બેતાલીસ તેતાલીસ ચુંમાલીસ પિસ્તાલીસ છેતાલીસ સુડતાલીસ અડતાલીસ ઓગણપચાસ
પચાસ એકાવન બાવન ત્રેપન ચોપન પંચાવન છપ્પન સત્તાવન અઠ્ઠાવન ઓગણસાઠ
સાઠ એકસઠ બાસઠ ત્રેસઠ ચોસઠ પાંસઠ છાસઠ સડસઠ અડસઠ અગણોસિત્તેર
સિત્તેર એકોતેર બોતેર તોંતેર ચુંમોતેર પંચોતેર છોંતેર સિત્યોતેર ઇઠ્યોતેર ઓગણએંસી
એંસી એક્યાસી બ્યાસી ત્યાસી ચોર્યાસી પંચાસી છ્યાસી સત્યાસી અઠ્યાસી નેવ્યાસી
નેવું એકાણું બાણું ત્રાણું ચોરાણું પંચાણું છન્નું સત્તાણું અઠ્ઠાણું નવ્વાણું""".split(),
}


def number_words(n: int, lang: str) -> str:
    """0 to 999, enough for sutta and section numbers."""
    words = NUMBERS[lang]
    if n < 100:
        return words[n]
    if n > 999:
        raise ValueError(f"number too large to spell: {n}")
    hundreds, rest = divmod(n, 100)
    if lang == "hi":
        out = f"{words[hundreds]} सौ"
    else:  # એકસો, બસો, ત્રણસો
        out = {1: "એક", 2: "બ"}.get(hundreds, words[hundreds]) + "સો"
    return f"{out} {words[rest]}" if rest else out


def _numbers(t: str, lang: str) -> str:
    def say(digits: str) -> str:  # "४.१" -> "चार, एक"
        return ", ".join(number_words(int(p), lang) for p in digits.split(".") if p)

    # a section number at the start, "४.१. ..." or "१.१ ...", ends like a sentence
    t = re.sub(r"^\s*(\d+(?:\.\d+)*)\.?\s+(?=\S)", lambda m: say(m[1]) + ". ", t)
    return re.sub(r"\d+(?:\.\d+)*", lambda m: say(m[0]), t)


def fix_typing(t: str, lang: str) -> str:
    """Characters that look right on the page but are a different character, so a voice misreads them.
    Nothing else in the translation is changed."""
    t = unicodedata.normalize("NFC", t).replace("\u200c", "").replace("\u00a0", " ").replace("\u2212", "—")
    if lang == "gu":  # the digit two typed for the letter ra, "વિહા૨" for "વિહાર": a voice says "be"
        a = LANGS["gu"].letters
        t = re.sub(f"(?<=[{a}])૨|૨(?=[{a}])", "ર", t)
    if lang == "hi":  # visarga typed for a colon, "कहाः" (but not in "दुःख")
        t = re.sub(r"(?<=ा)ः(?=\s|$)", ":", t)
    return t


def spoken(raw: str, lang: str) -> str:
    """A translated segment as a voice should read it."""
    stop = LANGS[lang].full_stop
    t = fix_typing(raw, lang)
    t = re.sub(r"[“”‘’\"']", "", t)
    t = _numbers(t, lang)
    t = re.sub(r"\s*[—–]\s*|\s+-\s+|\s*…\s*", ", ", t)
    t = re.sub(r"\s+", " ", t)
    t = re.sub(r"\s+([,;:.?!।])", r"\1", t)
    t = re.sub(r"([,;:?!।])(?=[^\s,;:.?!।])", r"\1 ", t)
    t = re.sub(r"[,;:]+(?=\s*[,;:.?!।])", "", t)  # "शब्द,," or "शब्द,।"
    t = re.sub(r"\s+([,;:.?!।])", r"\1", t).strip(" ,;:")
    if lang == "hi":
        t = re.sub(r"\.(?=\s|$)", "।", t)
    if t and t[-1] not in ".?!।":
        t += stop
    return t if has_letters(t) else ""


def has_letters(t: str) -> bool:
    return bool(re.search(r"[^\W\d_]", t))


@functools.lru_cache(maxsize=1)
def _uroman():
    try:
        import uroman
    except ImportError as e:
        raise ImportError("Hindi and Gujarati need the uroman package: pip install uroman==1.3.1.1") from e
    return uroman.Uroman()


@functools.lru_cache(maxsize=None)
def _latin_word(w: str) -> str:
    w = w.replace("ઃ", "h")  # uroman knows this sign in Devanagari only
    return _uroman().romanize_string(w).replace(" ", "").replace("।", ".")


def latin(text: str) -> str:
    """Latin spelling, word for word (the word check and the retakes rely on equal word counts)."""
    return " ".join(_latin_word(w) for w in text.split())


def _voice(vid: str, backend: str, language: str, gender: str, name: str):
    from listening_test.voices import PARLER_DESCRIPTION, Voice

    script = {"Gujarati": "Gujarati"}.get(language, "Devanagari")
    if backend == "parler":
        return Voice(vid, backend, language, gender, script, "ai4bharat/indic-parler-tts", "Apache-2.0",
                     extra={"description": PARLER_DESCRIPTION.format(name=name)})
    return Voice(vid, backend, language, gender, script, "bodhan-ai/indic-speak",
                 "Indic Open Model License v1.0 + Llama 3.2 Community License", extra={"speaker": name})


def voices() -> list:
    """Hindi and Gujarati voices the Pali listening tests did not use. Genders of the Indic-Speak
    voices go by the names: the model card does not state them."""
    rows = [("parler", "Hindi", "M", "Aman"), ("parler", "Hindi", "F", "Rani"),
            ("parler", "Gujarati", "M", "Yash"), ("parler", "Gujarati", "F", "Neha"),
            ("indicspeak", "Hindi", "M", "Amit"), ("indicspeak", "Hindi", "F", "Kavya"),
            ("indicspeak", "Gujarati", "M", "Parth"), ("indicspeak", "Gujarati", "F", "Dhara")]
    return [_voice(f"{b}_{lang.lower()}_{n.lower()}", b, lang, g, n) for b, lang, g, n in rows] + _maya()


def _maya() -> list:
    """The calm voices of Maya 2 Native (synthetic personas), each in Hindi and in Gujarati."""
    from listening_test.voices import Voice

    return [Voice(f"maya_{l.name.lower()}_{n.lower()}", "maya", l.name, g, l.script, "maya-research/maya2-native",
                  "Apache-2.0", extra={"speaker": n, "lang": code})
            for code, l in LANGS.items() if code != PALI
            for n, g in (("Vasant", "M"), ("Anirban", "M"), ("Malini", "F"), ("Vaidehi", "F"))]


def check_script(voice, lang: str):
    """Indic-Speak and Parler voices read any script. SYSPIN and MMS voices know only their own."""
    if lang != PALI and voice.backend not in ("indicspeak", "parler") and voice.script != LANGS[lang].script:
        raise ValueError(f"{voice.id} cannot read {LANGS[lang].name}; use it in convert_to, for its sound only")
