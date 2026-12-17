# pali-hindi-tts

Text-to-speech for Buddhist suttas in **Pali** and their **Hindi** translations.

## Goal

A typical sutta opens with a narrator ("Evaṃ me sutaṃ…" / "ऐसा मैंने सुना…") and then moves into a dialogue,
usually between two people: the Buddha or a senior disciple, and an interlocutor.

1. **Working model:** read a sutta (Pali and/or Hindi) aloud with a single good-quality voice.
2. **Multi-voice:** segment the text into narrator and speakers, and give each participant a distinct voice.

## Approach

Built in Python, with Jupyter notebooks for experiments. Open-source models and texts only.
Candidates to evaluate (not yet chosen):

- TTS: AI4Bharat Indic TTS / IndicF5, Bhashini
- Texts: SuttaCentral, VRI (Vipassana Research Institute) Tipitaka

## Status

- `docs/tts-survey.md`: survey of voices, texts and the test plan.
- `listening_test/` + `notebooks/pali_voice_listening_test.ipynb`: blind MOS test of candidate voices for Pali (see [listening_test/README.md](listening_test/README.md)).
