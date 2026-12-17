# Pali + Hindi sutta TTS: survey and recommended stack

_Status: research only, no app code. Facts checked on the web on 2026-12-17. Model cards change often; re-check licenses before any distribution._

Legend: **[V]** = verified on a primary source (model card, repo, paper) during this survey. **[U]** = uncertain / my inference, verify before relying on it.

---

## 0. TL;DR

| Layer | Recommendation | Why |
|---|---|---|
| Pali text | SuttaCentral `bilara-data` root (Mahāsaṅgīti, IAST) | Segment-ID aligned with translations, 5,764 root files, clean JSON [V] |
| Hindi text | Your own CC0 MN translations in `bilara-data` (7 suttas, same segment IDs; TTS is accessibility use, which SuttaCentral's AI policy permits) + Rahul Sankrityayan (public domain in India since 2024) for coverage | Segment alignment for free; see §3 |
| Transliteration | `aksharamukha` `IASTPali → Devanagari` after normalizing `ṁ → ṃ` | Only combo that got ṁ→ं **and** ḷ→ळ right in my test (§2.2) [V] |
| Pali voice candidates | Sanskrit, Kannada; test Maithili/Magahi/Bhojpuri/Chhattisgarhi via **SYSPIN VITS** (MIT) | Owner's empirical note and hypothesis (§2.4) |
| TTS v0 (prototype) | **AI4Bharat Indic Parler-TTS** (Apache-2.0, 0.9B) | Hindi + **Sanskrit** speakers, text-prompted voice control → per-character voices without cloning [V] |
| TTS v1 (quality) | **Indic-Speak** (3.78B, 23 langs, 95 voices, Sanskrit preview, MLX port) or **IndicF5** (MIT, cloning, MLX port) | Better MOS / fixed named voices / runs on Apple Silicon via MLX [V] |
| Baseline / fallback | IIT-M **Fastspeech2_HS** (CC-BY-4.0, Hindi + Sanskrit M/F, CPU-friendly) | The engine behind Bhashini; tiny, deterministic |
| Comparison baseline | **SuttaCentral Voice** (AWS Polly; Aditi hi-IN for Hindi/Pali) | Existing production reference to beat (§2, §5) |
| Speaker tagging | Rule-based quote state machine on **Pali** + LLM pass only for speaker naming; propagate labels to Hindi by segment ID | Pali quotes are balanced (3,316 open / 3,316 close in MN) [V] |

---

## 1. Hindi TTS models

| Model | Code / weights license | Size | Hindi voices | Sanskrit | Voice control | Published quality | Mac (Apple Silicon) |
|---|---|---|---|---|---|---|---|
| **Indic Parler-TTS** (AI4Bharat + HF) | Apache-2.0 [V] | 0.9B [V] | 4 named: Rohit, Divya (recommended), Aman, Rani [V] | Yes, speaker "Aryan"; 19.9 h / 8,720 utts training [V] | Natural-language description (gender, pitch, pace, reverb, emotion) + named speaker [V] | NSS (native-speaker score, MOS-like, %): Hindi 84.79, Sanskrit 99.79 [V] | PyTorch CPU/MPS works per sample code (CUDA optional) [V]; speed not published [U] |
| **Indic-Speak** (Bodhan AI / AI4Bharat, 2026) | Indic Open Model License v1.0 + Llama 3.2 Community License [V]. Commercial OK; share-alike on derivatives; written permission for hosted API [V] | 3.78B LM (Llama-3.2-3B + SNAC) [V] | Hindi: Kavya (F), Amit (M); any voice can speak any language [V] | Preview tier: Aryaman, Bharati [V] | 95 fixed voices, **no cloning** [V] | NORESQA-MOS 4.46 ± 0.26; WER/CER 26.49 / 17.86 (all-language) [V] | Community MLX bf16 port: ~28 tok/s on M3 Max 36 GB, 7.6 GB weights [V] |
| **IndicF5** (AI4Bharat) | MIT, gated on HF [V] | 0.4B [V] | Zero-shot cloning from a reference clip + its transcript [V] | **No** (11 langs incl. Hindi, Marathi) [V] | Cloning (consent required by terms) [V] | No MOS on card ("near-human") [V] | Community MLX port, Apple-Silicon only, "0.2–0.7× realtime" on base M4 [V] (unclear if that is RTF or speed factor [U]) |
| **Indic-TTS** FastPitch + HiFi-GAN (AI4Bharat, 2022) | Code MIT [V]; checkpoint license not stated [U] | small (<100M) [U] | M + F, 13 langs [V] | No [V] | Gender only | Hindi MOS 4.00 vs ground truth 4.33 (paper Table 1) [V] | CPU fine [U] |
| **Fastspeech2_HS** (IIT-M / Bhashini) | CC-BY-4.0 [V] | small [U] | M + F, 22 kHz and 48 kHz [V] | **Yes, M + F (48 kHz branch)** [V] | Gender only | Not on README [U] | CPU fine [U] |
| **Bhashini** (MeitY) | Hosted API platform; registration needed. Its TTS is the IIT-M Fastspeech2_HS family above [V/U] | – | – | – | – | – | Cloud API, not local |
| **Coqui XTTS-v2** | Coqui Public Model License (non-commercial) [V]; Coqui (company) shut down Jan 2024, code maintained in `idiap/coqui-ai-TTS` fork [U] | ~0.5B [U] | Hindi supported; 6 s reference cloning [V] | No | Cloning | Hindi quality weaker than Indic-specific models in community reports [U] | CPU/MPS, slow [U] |
| **MMS-TTS** `facebook/mms-tts-hin` (VITS) | CC-BY-NC-4.0 [V] | 36.3M [V] | 1 voice; stochastic duration (fix seed) [V] | `mms-tts-san` exists [U] | None | – | Trivially on CPU |
| **Veena** (Maya Research) | Apache-2.0 stated, but card header also says "proprietary" — conflict [V] | 3B [V] | 4 voices (Hindi/English) [V] | No | Fixed voices | MOS 4.2 (self-reported) [V] | GPU recommended [V] |
| **svara-TTS** (Kenpath, Orpheus-based) | Model license not stated on blog [V] | 3B [V] | ~50 training speakers, gender-anchored blends [V] | Yes, ~51 h [V] | Prompted | None published [V] | GPU [U] |
| **Vāgdhenu** (IISc) | Apache-2.0 + BigVGAN terms [V] | 337M (IndicF5-based) [V] | – | **Sanskrit chant only**, single speaker [V] | – | Expert MOS ≈ 4.6 [V] | Not stated |

Notes
- AI4Bharat's own Parler-TTS and IndicF5 cards now say **Indic-Speak is recommended** over them [V].
- MOS numbers are **not comparable across rows**: different raters, test sets and scales (NSS %, NORESQA-MOS, human MOS).

### 1.1 Baseline: SuttaCentral Voice (SC-Voice)
- SuttaCentral's own sutta reader (`sc-voice`), built on **AWS Polly** (commercial cloud TTS) [V].
- Voices: **Aditi (hi-IN)** is the closest match for Pali ("full Hindi phonemes", but conversational cadence and wrong vowel lengths); Raveena (en-IN), Amy (en-GB, the default recitation voice), Russell (en-AU), Matthew (en-US) [V]. Aditi is a Polly *standard* (non-neural) voice [U].
- Has a hand-curated pronunciation-fix workflow for Pali [V].
- Use: render the same 20 test segments through SC-Voice / Polly Aditi and include them in the blind MOS comparison (§6). Any open model we pick should match or beat Aditi on Pali and Hindi.

## 2. Pali

No production Pali TTS exists that I could find [U: absence is hard to prove]. Prior art: SuttaCentral's SC-Voice uses AWS Polly **Aditi (hi-IN)** as its best Pali voice — "full Hindi phonemes", but conversational cadence and wrong vowel lengths [V].

### 2.1 Options

| Route | Pros | Cons |
|---|---|---|
| Pali in Devanagari → **Sanskrit** voice (Parler "Aryan", Indic-Speak preview, Fastspeech2_HS sa) | No Hindi schwa-deletion; full vowel-length contrast; conjuncts trained | Sanskrit pronunciation of `v`, `ṃ`; no `ḷ` in classical Sanskrit models [U] |
| Pali in Devanagari → **Hindi** voice | Best-quality voices | **Schwa deletion** (viharati → "vihart-i" risk) [U]; Hindi stress/rhythm. Vāgdhenu authors avoided Devanagari for this reason [V] |
| Pali in Devanagari → **Marathi** voice | Native `ळ` phoneme | Same schwa issue in part [U]; fewer voices |
| Fine-tune on Pali chant audio (later) | Best fidelity | Needs ~5–20 h aligned audio [U]; licensing of recordings |

**Recommended:** Sanskrit or Kannada voice for Pali (eastern-language voices to be tested, §2.4), Hindi voice for Hindi. A/B test against Hindi voice on 20 segments with a simple MOS sheet.

### 2.2 Transliteration (tested here, Python 3.13)

Input: `Evaṁ me sutaṁ … Āḷavī, kaḷevara, ṭhāna, ñāṇa, saṅgha`

| Tool / scheme | ṁ | ḷ | Result |
|---|---|---|---|
| `indic_transliteration` `IAST→DEVANAGARI` | ꣳ (U+A8F3, Vedic anusvara) ✗ | ऌ (vocalic l) ✗ | `एवꣳ`, `आऌअवी` |
| `aksharamukha` `IAST→Devanagari` | ं ✓ | ऌ ✗ | |
| `aksharamukha` `IASTPali→Devanagari` raw | left as `ṁ` ✗ | ळ ✓ | |
| **`aksharamukha` `IASTPali` after `s.replace('ṁ','ṃ')`** | ं ✓ | ळ ✓ | `एवं मे सुतं … आळवी, कळेवर, ठान, ञाण, सङ्घ` ✓ |

Also: punctuation `.` → `।`; strip SuttaCentral’s `—`, curly quotes and trailing `ti` quote markers before synthesis (keep them for segmentation, §4).

### 2.3 Pronunciation caveats
1. Vowel length: long = 2× short (SC-Voice guidance) [V]; TTS models will not guarantee this.
2. Niggahīta `ṃ`: assimilates to following stop (saṃgha ≈ saṅgha); models render `ं` with Hindi/Sanskrit rules, acceptable [U].
3. `ḷ/ळ`: absent from Hindi; Hindi voices may say `ल` [U].
4. `v`: Theravāda traditions vary (v/w) — choose by voice, not text.
5. No schwa deletion in Pali; prefer Sanskrit voices or insert virama-safe text.
6. Abbreviations (`pe`, `…pa…`) in roots expand to repeated passages; decide skip vs. expand.

### 2.4 Kannada and eastern Indo-Aryan voices for Pali

Practitioner observation (from the project owner): Pali read by **Kannada**-trained voices tends to sound better than by Hindi voices. That was originally because no other options existed. Owner's hypothesis: languages near the Pali homeland (**Maithili, Bhojpuri, Magahi, Awadhi, Chhattisgarhi**) may do even better. Magahi is the modern language of the old Magadha region. A plausible mechanism is that Kannada and Sanskrit readers do not delete schwas and keep full vowels, whereas Hindi does delete schwas [U: untested]. Vāgdhenu's authors route Sanskrit through Kannada script to avoid Hindi schwa deletion [V].

Voice availability (verified on model cards, 2026-12-17):

| Model | License | Kannada | Maithili | Bhojpuri | Magahi | Chhattisgarhi | Awadhi |
|---|---|---|---|---|---|---|---|
| **SYSPIN VITS** (IISc SPIRE lab) | MIT (card) [V] | M + F [V] | M + F [V] | M + F [V] | M + F [V] | M + F [V] | – |
| Indic Parler-TTS | Apache-2.0 | Suresh, Anu (+ Chetan, Vidya) [V] | official, no named speaker [V] | – | – | unofficial: Bhanu, Champa [V] | – |
| Indic-Speak | Indic OML v1.0 | Adarsh, Deepika [V] | preview: Madhukar, Vaidehi [V] | – | – | – | – |
| IndicF5 | MIT | cloning [V] | – | – | – | – | – |
| Fastspeech2_HS / Bhashini | CC-BY-4.0 | M + F [V] | listed in coverage table [V] | – | – | – | – |
| DhVaani-0.5 (ARTPARK-IISc, ZipVoice, 0.1B, cloning) | CC-BY-NC-4.0, gated [V] | yes [V] | yes [V] | yes [V] | yes [V] | yes [V] | – |
| MMS-TTS (VITS, 1 voice) | CC-BY-NC-4.0 | `kan` [U] | `mai` [V] | `bho` not confirmed (page failed) [U] | `mag` [V] | `hne` [V] | `awa` [V] |

- **SYSPIN** is the most useful find: 11 languages with male and female VITS voices each, including Bhojpuri, Magahi, Maithili, Chhattisgarhi and Kannada. They load with `coqui-tts` and are small enough for a Mac CPU [U]. Note that the repo swaps the Telugu M/F labels [V].
- **Awadhi** has only MMS (non-commercial, single voice).

**Training data per voice** (data size is a confound in the listening test; record it next to each arm):

| Model | Hindi | Kannada | Sanskrit | Maithili | Bhojpuri | Magahi | Chhattisgarhi | Awadhi |
|---|---|---|---|---|---|---|---|---|
| SYSPIN corpus, human-checked h, M / F [V] | 55.0 / 54.9 | 49.3 / 52.4 | – | 55.8 / 59.7 | 48.0 / 49.1 | 54.7 / 51.4 | 49.8 / 54.8 | – |
| Indic Parler-TTS, total h (all speakers) [V] | 107.0 | 125.0 | 19.9 | not listed | – | – | 80.1 | – |
| MMS-TTS (one Bible-reading speaker) | ~32 h average per language (sd 19) across MMS-lab; per-language figure not published [V/U] | | | | | | | |

- SYSPIN also has 3–14 h per speaker of non-human-checked data [V]. The released VITS checkpoints are said to be trained on "SySpin data", but the exact hours used are not stated [U].
- The SYSPIN voices are **not** small (about 50 h per speaker). Indic Parler's Sanskrit (19.9 h) is the smallest set among the main candidates.
- MMS is a single-speaker model trained on read New Testament audio, so expect liturgical prosody.

**Which project did the owner remember?** I am not certain. The best fit for "all those languages" is **Meta MMS-TTS**, the only one that covers all five eastern languages including Awadhi. Its data is ~32 h per language on average, with one speaker and Bible readings, which is small for a VITS voice. **SYSPIN** covers four of the five but has ~50 h per voice. **DhVaani** covers four but is a cloning model.

- **VAANI** (IISc/ARTPARK) is a CC-BY-4.0 speech dataset: 31,278 h recorded, 2,122 h transcribed, 105 languages [V]. It is useful for fine-tuning later. No TTS models are released from it.

## 3. Text sources

| Source | Content | License | Notes |
|---|---|---|---|
| **SuttaCentral `bilara-data`** (branch `published`) | Mahāsaṅgīti Pali root, IAST, 5,764 sutta root files; translations in 33 language folders [V] | Translations CC0 (`LICENSE.md`) [V]; root text: SC says public domain [U, re-verify on suttacentral.net/licensing] | Segment IDs (`mn1:1.2`) align root ↔ translation ↔ HTML [V] |
| **Hindi in bilara-data** | `translation/hi/trush/sutta/mn/`: MN 1, 2, 3, 4, 9, 10, 118 as of 2026-12-17 (1,375 segments); **growing**, as translation is ongoing. Gujarati: 9 MN suttas [V] | CC0. The statement asking that it not be used for AI is SuttaCentral's standard policy text, which makes an exception for accessibility; TTS is accessibility use [confirmed by translator] | Translated by the project owner (trush23). Cleared for this app. |
| **VRI / tipitaka.org** (`VipassanaTech/tipitaka-xml`) | Chaṭṭha Saṅgāyana; Devanagari master + `romn` and other scripts, XML [V] | No license file; README: "freely available for **non-commercial** use", attribute VRI [V] | Not segment-aligned with any Hindi; Hindi PDFs (Suttasaar, Dhammapada, AN vol 1) on tipitaka.org/hindi-docs, no license stated [V] |
| **Dhamma Society (World Tipiṭaka, Roman script)** | Full Tipiṭaka, Roman | Terms not found [U] | Lower priority |
| **Rahul Sankrityayan** (d. 14 Apr 1963) Hindi MN etc. | Hindi translations | **Public domain in India from 1 Jan 2024** (life + 60) — listed on "2024 in Indian public domain" [V]. US/other status unclear [U]; co-translator or later-editor contributions may carry separate copyright [U] | Needs OCR (scans on archive.org / IGNCA) [U]; not segment-aligned → align with Pali using sentence alignment |

**Corpus growth:** the Hindi set will keep growing. The pipeline must not hard-code sutta IDs. It should discover available suttas at run time by globbing `translation/hi/trush/**/*_translation-hi-trush.json` in a pulled `bilara-data` checkout (or reading `_publication.json`, entry `scpub60`). The set of playable suttas = Pali roots ∩ Hindi files found. Re-pull `bilara-data` (`git pull` on branch `published`) to pick up new translations; cache audio by segment content hash so edited segments re-synthesize and unchanged ones don't.

## 4. Speaker segmentation

Measured on MN Pali root (27,195 segments) [V]:
- 31.6 % of segments contain quote marks; `“` = `”` = 3,316 (balanced), nested `‘` 4,282 → quote nesting depth ≥ 2 is common (reported speech inside speech).
- Only 3.1 % contain an explicit speech verb (`avoca`, `etadavoca`, `āha`, `āmantesi`, `abhāsi`, `paccassosuṁ`).
- Hindi segments with quotes: 78 / 1,375 (5.7 %) → Hindi punctuation is **not** reliable for turns; tag on Pali and propagate by segment ID.

Pipeline:
1. **Rule-based (deterministic)**: stack-based quote parser over Pali segments → each span gets `{level: narrator|speech|nested_speech}`. Opening `Evaṁ me sutaṁ` = reciter (Ānanda).
2. **Speaker naming**: heuristics first (vocative `bhikkhave` → Buddha; `bhante` → disciple addressing Buddha; subject of preceding speech verb), then an **LLM pass** per sutta given the whole dialogue to resolve remaining turns → JSON `{segment_id: speaker}`.
3. Human review in a Jupyter widget for the first ~20 suttas; measure agreement (accuracy vs. hand labels) before trusting the LLM on the rest.
4. Nested speech (`‘…’`): default to the outer speaker's voice; optional "quoted" style.

## 5. Multi-voice approach

| Role | Voice (Parler v0) | Voice (Indic-Speak / IndicF5 v1) |
|---|---|---|
| Narrator / reciter | Sanskrit "Aryan" (Pali), Hindi "Rohit", slow, calm description | Aryaman / Amit, or cloned reference |
| Buddha | Deep, slow, low-pitch male description | Fixed voice or cloned, consent-cleared reference |
| Disciple / interlocutor | Different male timbre (Aman) | Bharati / Kavya for female interlocutors |
| Others (kings, devas, brahmins) | Pool of 2–3 descriptions, assigned by speaker hash | Same |

- Parler is stochastic: fix seed + identical description per character for consistency [U: verify drift across long passages].
- Output per segment → concatenate with 150–300 ms pauses; Pali segment then Hindi segment (interleaved) or full Pali then full Hindi as a user option.
- Cache by `(segment_id, lang, voice, model_version)` hash.

## 6. Next steps (not done)
1. Notebook: load MN 1 from bilara-data, transliterate, synthesize 20 segments with Parler (Sanskrit + Hindi voices) on the Mac; time it (RTF).
2. Blind listening test (you, MOS 1–5, randomized order, same 20 Pali segments rendered in Devanagari, plus Kannada script for Kannada voices):
   - Arms: SC-Voice/Polly Aditi (baseline) · Hindi (Parler Rohit) · Sanskrit (Parler Aryan) · Kannada (Parler Suresh, SYSPIN) · Maithili (SYSPIN, Indic-Speak Madhukar) · Magahi (SYSPIN) · Bhojpuri (SYSPIN) · Chhattisgarhi (SYSPIN, Parler Bhanu).
   - Hypotheses: H1, Kannada or Sanskrit > Hindi for Pali; H2, eastern languages (Magahi/Maithili/Bhojpuri) ≥ Kannada/Sanskrit.
   - Control for model quality: SYSPIN has Hindi + Kannada + eastern voices from one architecture, so compare languages *within SYSPIN* to separate language effect from model effect.
   - With 20 segments × 1 rater, only large differences (≈ ≥0.5 MOS) are meaningful [U]; add raters if results are close.
   - Hindi text: Hindi voices only (good models already exist).
3. Build the quote parser and evaluate on MN 1–10.

## Sources
- Indic Parler-TTS: https://huggingface.co/ai4bharat/indic-parler-tts
- Indic-Speak: https://huggingface.co/bodhan-ai/indic-speak ; MLX port: https://huggingface.co/iniquitous/indic-speak-mlx-bf16
- IndicF5: https://huggingface.co/ai4bharat/IndicF5 ; MLX port: https://huggingface.co/yogenghodke/indic-f5-mlx
- Indic-TTS: https://github.com/AI4Bharat/Indic-TTS ; paper https://arxiv.org/pdf/2211.09536
- Fastspeech2_HS: https://github.com/smtiitm/Fastspeech2_HS
- XTTS-v2: https://huggingface.co/coqui/XTTS-v2
- MMS-TTS Hindi: https://huggingface.co/facebook/mms-tts-hin
- Veena: https://huggingface.co/maya-research/Veena
- svara-TTS: https://huggingface.co/blog/kenpath/svara-tts-open-multilingual-speech-for-india
- Vāgdhenu: https://huggingface.co/leastgrey/vagdhenu
- SC-Voice voices: https://unpkg.com/sc-voice@2.8.19/docs/en/201-voices.md
- bilara-data: https://github.com/suttacentral/bilara-data
- tipitaka-xml: https://github.com/vipassanatech/tipitaka-xml ; Hindi docs https://tipitaka.org/hindi-docs
- SYSPIN models: https://github.com/labspire/Syspin ; https://huggingface.co/SYSPIN/vits_Hindi_Male
- DhVaani: https://huggingface.co/ARTPARK-IISc/DhVaani-0.5 ; VAANI dataset: https://vaani.iisc.ac.in/dataset/syspindataset
- MMS: https://huggingface.co/facebook/mms-tts-mag , -hne, -awa, -mai
- Indian public domain 2024: https://en.wikipedia.org/wiki/2024_in_Indian_public_domain
- Transliteration: https://github.com/indic-transliteration/indic_transliteration_py , https://github.com/virtualvinodh/aksharamukha/
