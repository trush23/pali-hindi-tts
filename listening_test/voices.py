"""Candidate voices for the Pali listening test.

Each voice has a stable id (used for cache folders and unblinding), the backend
that renders it, the model repo, the language it was trained on, the script it
reads, and the training data size where known (a confound; see docs/tts-survey.md).
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Voice:
    id: str
    backend: str  # syspin | mms | parler | aditi
    language: str  # training language of the voice
    gender: str  # M | F | ?
    script: str  # aksharamukha target script the voice reads
    model: str  # HF repo or service
    license: str
    train_hours: str = "?"
    extra: dict = field(default_factory=dict)


SYSPIN_LANGS = {
    # language: (script, hours M, hours F) from the SYSPIN corpus card (human-checked)
    "Hindi": ("Devanagari", "55.0", "54.9"),
    "Kannada": ("Kannada", "49.3", "52.4"),
    "Maithili": ("Devanagari", "55.8", "59.7"),
    "Bhojpuri": ("Devanagari", "48.0", "49.1"),
    "Magahi": ("Devanagari", "54.7", "51.4"),
    "Chhattisgarhi": ("Devanagari", "49.8", "54.8"),
    # Not in the brief: added because the rater is a Gujarati speaker and it costs nothing.
    "Gujarati": ("Gujarati", "?", "?"),
}

MMS_LANGS = {
    # iso: (language, script). No Sanskrit or Bhojpuri MMS-TTS model exists on HF.
    "hin": ("Hindi", "Devanagari"),
    "kan": ("Kannada", "Kannada"),
    "mai": ("Maithili", "Devanagari"),
    "mag": ("Magahi", "Devanagari"),
    "hne": ("Chhattisgarhi", "Devanagari"),
    "awa": ("Awadhi", "Devanagari"),
    "guj": ("Gujarati", "Gujarati"),
}

# Indic Parler-TTS named speakers (model card). Language decides the script.
PARLER_SPEAKERS = [
    ("Sanskrit", "Aryan", "M", "Devanagari", "19.9"),
    ("Hindi", "Rohit", "M", "Devanagari", "107.0"),
    ("Hindi", "Divya", "F", "Devanagari", "107.0"),
    ("Kannada", "Suresh", "M", "Kannada", "125.0"),
    ("Kannada", "Anu", "F", "Kannada", "125.0"),
    ("Chhattisgarhi", "Bhanu", "M", "Devanagari", "80.1"),
]

PARLER_DESCRIPTION = (
    "{name} speaks slowly and calmly in a clear, close-sounding recording "
    "with very little background noise and a moderate pitch."
)


def all_voices() -> list[Voice]:
    voices: list[Voice] = []
    for lang, (script, hm, hf) in SYSPIN_LANGS.items():
        for g, h in (("M", hm), ("F", hf)):
            gname = "Male" if g == "M" else "Female"
            voices.append(
                Voice(
                    id=f"syspin_{lang.lower()}_{g.lower()}",
                    backend="syspin",
                    language=lang,
                    gender=g,
                    script=script,
                    model=f"SYSPIN/vits_{lang}_{gname}",
                    license="MIT",
                    train_hours=h,
                )
            )
    for iso, (lang, script) in MMS_LANGS.items():
        voices.append(
            Voice(
                id=f"mms_{iso}",
                backend="mms",
                language=lang,
                gender="?",
                script=script,
                model=f"facebook/mms-tts-{iso}",
                license="CC-BY-NC-4.0",
                train_hours="~32 avg",
            )
        )
    for lang, name, g, script, h in PARLER_SPEAKERS:
        voices.append(
            Voice(
                id=f"parler_{lang.lower()}_{name.lower()}",
                backend="parler",
                language=lang,
                gender=g,
                script=script,
                model="ai4bharat/indic-parler-tts",
                license="Apache-2.0",
                train_hours=h,
                extra={"description": PARLER_DESCRIPTION.format(name=name)},
            )
        )
    voices.append(
        Voice(
            id="scvoice_aditi",
            backend="aditi",
            language="Hindi (Polly)",
            gender="F",
            script="IAST",
            model="SuttaCentral Voice / AWS Polly Aditi",
            license="audio served by SC-Voice",
        )
    )
    # Added for round 3: the female Sanskrit voice
    voices.append(
        Voice(
            id="indicspeak_sanskrit_bharati",
            backend="indicspeak",
            language="Sanskrit",
            gender="F",
            script="Devanagari",
            model="bodhan-ai/indic-speak",
            license="Indic Open Model License v1.0 + Llama 3.2 Community License",
            extra={"speaker": "Bharati"},
        )
    )
    return voices


def voices_by_backend(backend: str) -> list[Voice]:
    return [v for v in all_voices() if v.backend == backend]
