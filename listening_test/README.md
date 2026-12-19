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
