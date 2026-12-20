# Pali voice listening test

A blind MOS test of candidate TTS voices reading Pali. The notebook is
[`notebooks/pali_voice_listening_test.ipynb`](../notebooks/pali_voice_listening_test.ipynb).

## What it tests

20 segments of MN 4 (narration, the brahmin Jāṇussoṇi, the Buddha), converted from
IAST with aksharamukha (`IASTPali`, after `ṁ → ṃ`) to Devanagari, or to Kannada or
Gujarati script for those voices. Quote marks are dropped; the quotative *ti* is kept.

| Family | Voices | License | Runs on the Mac |
|---|---|---|---|
| SYSPIN VITS (coqui-tts) | Hindi, Kannada, Maithili, Bhojpuri, Magahi, Chhattisgarhi, Gujarati × M/F | MIT | yes, CPU, ~0.15 RTF |
| MMS-TTS (transformers) | Hindi, Kannada, Maithili, Magahi, Chhattisgarhi, Awadhi, Gujarati | CC-BY-NC-4.0 | yes, CPU |
| Indic Parler-TTS | Sanskrit Aryan, Hindi Rohit/Divya, Kannada Suresh/Anu, Chhattisgarhi Bhanu | Apache-2.0 (gated) | yes, CPU, ~2.5 RTF; needs HF login |
| SC-Voice Aditi (AWS Polly) | baseline, fetched from SC-Voice's API | – | download only |

Not available: MMS has no Sanskrit (`san`) or Bhojpuri (`bho`) model. Gujarati is an
extra arm, not in the original plan.

Voices whose vocabulary lacks a letter get a fallback (`ळ → ल`, `। → ,`). The
manifest in each `cache/audio/<voice>/manifest.json` records exactly what each
voice received; the notebook shows a summary.

## Setup (Apple Silicon Mac)

Two conda envs, because Parler-TTS pins `transformers==4.46.1` and coqui-tts needs ≥ 4.57.
Put Homebrew git first on `PATH` (pip clones git repos and `/usr/bin/git` is broken on this Mac).

```bash
export PATH=/opt/homebrew/bin:$PATH
conda create -y -n palitts python=3.11
conda activate palitts
pip install -r listening_test/requirements.txt
python -m ipykernel install --user --name palitts --display-name "Python (palitts)"
```

```bash
conda create -y -n palitts-parler python=3.11
conda activate palitts-parler
pip install -r listening_test/requirements-parler.txt
```

Indic Parler-TTS is gated, so do this once before rendering it:

1. Sign in to Hugging Face and accept the terms at https://huggingface.co/ai4bharat/indic-parler-tts.
2. Run `conda activate palitts`, then `hf auth login`. Read access is enough, and no
   organization access is needed. Both envs use the saved login.

Parler runs on the CPU because its audio decoder fails on the Mac GPU (MPS) with
"Output channels > 65536 not supported". `PYTORCH_ENABLE_MPS_FALLBACK=1` does not fix that.

## Render, rate, score

```bash
python -m listening_test.render --backend aditi syspin mms
conda run -n palitts-parler python -m listening_test.render --backend parler
```

Then open the notebook with the `Python (palitts)` kernel. Ratings append to
`results/ratings.csv` after each click; `results/blind_key.json` maps clip ids to
voices (don't open it before you finish). Section 3 onward unblinds and reports MOS
with 95% CIs per voice, per language, and paired language effects within each model
family.

Audio in `cache/` is not committed.

## Round 1 result (2026-12-20, one rater, 20 clips per voice)

| Voice | MOS | 95% CI |
|---|---|---|
| Sanskrit Aryan (Parler) | 4.75 | 4.54-4.96 |
| Kannada F (SYSPIN) | 4.70 | 4.43-4.97 |
| Kannada M (SYSPIN) | 4.45 | 4.06-4.84 |
| Kannada Anu (Parler) | 4.45 | 4.17-4.73 |
| Kannada Suresh (Parler) | 4.40 | 4.08-4.72 |
| SC-Voice Aditi (baseline) | 1.40 | 1.16-1.64 |

All voices: `results/mos_per_voice.csv`. H1 held: within SYSPIN, Kannada beat Hindi by 0.68
(CI 0.34-1.01); within Parler, Sanskrit beat Hindi by 0.78 (CI 0.48-1.07). H2 did not: no eastern
language beat Hindi. The ratings are overall quality, not ease of following.

## Round 2: spelling, pace and ease

[`notebooks/pali_second_test.ipynb`](../notebooks/pali_second_test.ipynb), top five voices.
Part A compares three spellings each for `ññ`, `ca` and `ḷ`. Part B rates ease of following and
pace at 100%, 85% and 70% speed. To make the clips again:

```bash
python -m listening_test.round2 --backend syspin --stretch
conda run -n palitts-parler python -m listening_test.round2 --backend parler
```

## Round 2 result (2026-12-20)

| Voice | Ease (3 clips) |
|---|---|
| Sanskrit Aryan (Parler) | 4.67 |
| Kannada F (SYSPIN) | 4.67 |
| Kannada Anu, Suresh (Parler) | 4.33 each |
| Kannada M (SYSPIN) | 3.00 |

- `ññ`: spell it `न्य` / `ನ್ಯ`. Right in 9 of 10 clips, against 0 of 10 for `ञ्ञ`.
- `ḷ`: keep `ळ` / `ಳ` (9 of 10 right). `ल` and `ड़` are worse.
- `ca`: right in mid-phrase (5 of 5), weaker at the end of a phrase (2 of 5). No respelling clearly helped.
- Pace: 85% speed was easiest to follow (4.6). 70% was mostly too slow.

## Skipped words

SYSPIN Kannada M sometimes skipped words. Its random sound lengths (`inference_noise_scale_dp`,
default 1.0) were the cause, not input length. At 0.4, two runs of 265 words had no likely skips;
the default had 11, 4 and 0. `render.py` now uses 0.4 for all SYSPIN voices. It also checks every new
clip with forced alignment (`check_words.py`) and tries again if a word seems to be missing.
Round 1 and 2 clips are kept as they were rated.

## Round 3: redo

[`notebooks/pali_redo_test.ipynb`](../notebooks/pali_redo_test.ipynb): the fixed Kannada M voice, plus
Bharati, the female Sanskrit voice of Indic-Speak (`requirements-indicspeak.txt`). Bharati is slow on
an 18 GB M3 Pro: about 5 to 10 times the length of the audio.

### Round 3 result (2026-12-20)

| Voice | Ease (3 clips; anchors 1) | Quality |
|---|---|---|
| Sanskrit Bharati (Indic-Speak) | 5.00 | 5.00 |
| Sanskrit Aryan (Parler, anchor) | 5 | 5 |
| Kannada F (SYSPIN, anchor) | 5 | 5 |
| Kannada M (SYSPIN, skips fixed) | 3.33 | 4.67 |

- Bharati says `ññ` correctly with either spelling; `ळ` is again best for `ḷ`.
- Kannada M stayed hard to follow without the skips, and too fast even at 85%, so it is left out.

## Suggested casting (not yet confirmed)

Buddha: Aryan. Narrator: SYSPIN Kannada F, or Bharati. Main male speaker: Suresh.
Female speakers: Bharati, then Anu. `cast_sample.py` makes the opening of MN 4 both ways.

`voice_samples.py` makes one short labeled line in the ten best voices and five untested, deep or
calm Indic-Speak voices (Aryaman, Chaoba, Adarsh, Deepika, Thoibi).

`voice_shaping.py` makes lower, older-sounding and slower versions. Processing the audio works on any
voice and always gives the change asked for. Parler's description prompt is less predictable: with one
take each, "deep" left Aryan and Anu unchanged and made Divya higher, while "older" lowered Suresh,
Bhanu and Divya by about 2 semitones.

The word check now also finds pauses of 0.2 s or more inside a word and makes the clip again.

## Approved cast for MN 4

Trush approved this cast on 2026-12-20 (`DEFAULT_CAST` in `cast_sample.py`):

| Role | Voice | Settings |
|---|---|---|
| Narrator | Bharati (Indic-Speak) | 2 semitones lower, 85% speed |
| The Buddha | Aryan (Indic Parler-TTS) | Original voice, 85% speed |
| The brahmin | Suresh (Indic Parler-TTS) | Description asking for an elderly man's deep, calm voice (about 132 Hz), 75% speed |

The SYSPIN Kannada female narrator was dropped because of its pronunciation, and Aryaman as the
brahmin because he sounds too much like Aryan. Suresh, the other voices on the samples page and their
lower and older versions stay available for disciples, wanderers and other brahmins.
